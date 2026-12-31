"""Database schema for the SkillCircle MVP.

SQLite through SQLAlchemy. Every MVP table is defined here, so the schema is reviewed in one place. Changing a table
that exists also needs a step in migrations.py; a new table does not.
"""
from datetime import datetime, timedelta, timezone

from flask_sqlalchemy import SQLAlchemy

from core.credits import UNITS_PER_CREDIT

db = SQLAlchemy()

LANGUAGES = ("hindi", "english", "tamil")
ROLES = ("student", "admin")


def now():
    return datetime.now(timezone.utc)


def utc_now():
    """Naive UTC, which is what the database hands back."""
    return now().replace(tzinfo=None)


def one_of(column, values):
    """CHECK constraint limiting a column to a fixed set of values."""
    return db.CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})")


class Credits(db.TypeDecorator):
    """Credits in Python, stored as a whole number of 1/32 credits so that no sum can drift."""
    impl = db.Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else round(value * UNITS_PER_CREDIT)

    def process_result_value(self, value, dialect):
        return None if value is None else value / UNITS_PER_CREDIT


# ---- accounts and profiles ------------------------------------------------------------------

def locked(model, ident):
    """The row, read while holding SQLite's write lock, so two requests can't both act on it.

    SQLite has no row locks and ignores SELECT ... FOR UPDATE. A write that changes nothing takes its
    one write lock, held until commit. Call this before reading anything the change depends on.
    """
    db.session.execute(db.text("UPDATE users SET id = id WHERE 0"))
    return db.session.get(model, ident, populate_existing=True)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="student")
    consented_at = db.Column(db.DateTime, nullable=False)  # data-use consent given at sign-up
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    # until a new account proves its email address; accounts from before the check carry on as they were
    email_unconfirmed = db.Column(db.Boolean, nullable=False, default=False)
    show_streak = db.Column(db.Boolean, nullable=False, default=False)  # lets others see their activity streak
    __table_args__ = (one_of("role", ROLES),)


class Suspension(db.Model):
    """Present while an admin keeps this account out."""
    __tablename__ = "suspensions"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    reason = db.Column(db.Text, nullable=False)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    at = db.Column(db.DateTime, nullable=False, default=now)


class AccountCode(db.Model):
    """The code last sent to an account's own address for one purpose, stored hashed. (EmailCode is for a college
    address.)"""
    __tablename__ = "account_codes"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    purpose = db.Column(db.String(10), primary_key=True)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    tries = db.Column(db.Integer, nullable=False, default=0)
    __table_args__ = (one_of("purpose", ("confirm", "reset")),)


class Teacher(db.Model):
    """A teacher account: a row means the user signed up on the teacher page. Nothing in it is verified."""
    __tablename__ = "teachers"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    qualification = db.Column(db.String(100), nullable=False)
    institution = db.Column(db.String(100), nullable=False, default="")
    level = db.Column(db.Integer, nullable=False, default=1)  # price level: the lowest until an admin raises it
    offers_discount = db.Column(db.Boolean, nullable=False, default=False)  # agreed to the prerequisite discount


def accounts_of(user_ids):
    """{user id: what others may see of a teacher account}, students left out. college_verified covers membership of
    a college only, never the qualification."""
    proofs = {v.user_id: v for v in Verification.query.filter(Verification.user_id.in_(user_ids))}
    return {t.user_id: dict(qualification=t.qualification, institution=t.institution,
                            college_verified=t.user_id in proofs,
                            college_domain=proofs[t.user_id].proof.split("@")[1]
                            if t.user_id in proofs and proofs[t.user_id].method == "email" else "")
            for t in Teacher.query.filter(Teacher.user_id.in_(user_ids))}


def account_of(user_id):
    """accounts_of for one person: None for a student."""
    return accounts_of([user_id]).get(user_id)


class Verification(db.Model):
    """A teacher account shown to belong to a college. `proof` is the college address or the ID card number,
    unique so that one of either verifies one account.
    A deleted account keeps only its hash (verification.py spent)."""
    __tablename__ = "verifications"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    method = db.Column(db.String(10), nullable=False)
    proof = db.Column(db.String(254), unique=True, nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("method", ("email", "id_card")),)


class EmailCode(db.Model):
    """The code last sent to a college address, stored hashed."""
    __tablename__ = "email_codes"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    email = db.Column(db.String(254), nullable=False)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    tries = db.Column(db.Integer, nullable=False, default=0)


class IdRequest(db.Model):
    """An ID card waiting for an admin. The image is a file, deleted with this row."""
    __tablename__ = "id_requests"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    id_number = db.Column(db.String(50), nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=now)


# ---- pricing, in credits ---------------------------------------------------------------------

class PriceChange(db.Model):
    """Every saved set of rates, never edited: the latest one is in force and the rest are the history."""
    __tablename__ = "price_changes"
    id = db.Column(db.Integer, primary_key=True)
    at = db.Column(db.DateTime, nullable=False, default=now)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    settings = db.Column(db.JSON, nullable=False)


class SessionPrice(db.Model):
    """The price locked when a session with a teacher account was booked, in whole credits."""
    __tablename__ = "session_prices"
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    level = db.Column(db.Integer, nullable=False)
    per_hour = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    discount = db.Column(db.Integer, nullable=False, default=0)  # percent taken off


class StudentProfile(db.Model):
    __tablename__ = "student_profiles"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    name = db.Column(db.String(100), nullable=False, default="")
    education_level = db.Column(db.String(100), nullable=False, default="")


class UserLanguage(db.Model):
    __tablename__ = "user_languages"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    language = db.Column(db.String(20), primary_key=True)
    __table_args__ = (one_of("language", LANGUAGES),)


class Availability(db.Model):
    """One free hour: day 0 = Monday ... 6 = Sunday; hour is when it starts, on the hour or at half past (9.5 is
    09:30). Two that overlap make one longer free time. Hours 0-3 are early the next
    morning (core/matching.py slot_of). Databases from before hourly slots: tools/convert_slots.py."""
    __tablename__ = "availability"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day = db.Column(db.Integer, primary_key=True)
    hour = db.Column(db.Float, primary_key=True)
    __table_args__ = (db.CheckConstraint("day BETWEEN 0 AND 6"), db.CheckConstraint("hour BETWEEN 0 AND 23.5"))


# ---- skills ---------------------------------------------------------------------------------

class Skill(db.Model):
    __tablename__ = "skills"
    id = db.Column(db.String(50), primary_key=True)  # e.g. "machine_learning"
    name = db.Column(db.String(100), unique=True, nullable=False)
    domain = db.Column(db.String(50), nullable=False)
    difficulty = db.Column(db.Float, nullable=False)
    __table_args__ = (db.CheckConstraint("difficulty BETWEEN 0 AND 1"),)


class SkillPrerequisite(db.Model):
    __tablename__ = "skill_prerequisites"
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True)
    prereq_id = db.Column(db.String(50), db.ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True)
    __table_args__ = (db.CheckConstraint("skill_id <> prereq_id"),)


class SkillOffered(db.Model):
    """A skill the user lists to teach. From M4, listing requires quiz mastery >= 0.85."""
    __tablename__ = "skills_offered"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), primary_key=True)
    reported_level = db.Column(db.Integer, nullable=False)  # self-reported, display only
    __table_args__ = (db.CheckConstraint("reported_level BETWEEN 1 AND 5"),)


class LearningGoal(db.Model):
    __tablename__ = "learning_goals"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), primary_key=True)
    target_level = db.Column(db.Integer, nullable=False)  # 3 / 4 / 5 = mastery 0.6 / 0.75 / 0.9
    __table_args__ = (db.CheckConstraint("target_level BETWEEN 3 AND 5"),)


# ---- assessment (M4) ------------------------------------------------------------------------

class Question(db.Model):
    """Question bank. Only approved questions are used in scored quizzes."""
    __tablename__ = "question_bank"
    id = db.Column(db.Integer, primary_key=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False, index=True)
    subtopic = db.Column(db.String(30))  # the part of its skill it tests (synthetic/subtopics.json), if tagged
    difficulty = db.Column(db.String(10), nullable=False)
    prompt = db.Column(db.Text, nullable=False)
    options = db.Column(db.JSON, nullable=False)  # list of answer strings
    answer_index = db.Column(db.Integer, nullable=False)
    explanation = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(10), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("difficulty", ("easy", "medium", "hard")),
                      one_of("status", ("pending", "approved", "rejected")))


class Quiz(db.Model):
    """An issued quiz and the questions it asked; answers are recorded as QuizAttempt rows. Teaching and unified
    tests have the kind "placement"."""
    __tablename__ = "quizzes"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), index=True)
    kind = db.Column(db.String(10), nullable=False)
    question_ids = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    submitted_at = db.Column(db.DateTime)
    teaching = db.Column(db.Boolean, nullable=False, default=False)  # a teaching test
    passed = db.Column(db.Boolean)  # of a teaching test, once answered; a void attempt never gets one
    subtopics = db.Column(db.JSON(none_as_null=True))  # of a unified test: what the user says they learned
    strikes = db.Column(db.Integer)  # in exam mode; none until the exam is started
    away = db.Column(db.Boolean, nullable=False, default=False)  # a strike is counted and they haven't returned
    __table_args__ = (db.Index("ix_quizzes_user_id_skill_id", "user_id", "skill_id"),
                      one_of("kind", ("placement", "pre", "post", "practice")))


class QuizAttempt(db.Model):
    __tablename__ = "quiz_attempts"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("question_bank.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), index=True)
    kind = db.Column(db.String(10), nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (db.Index("ix_quiz_attempts_user_id_skill_id", "user_id", "skill_id"),
                      one_of("kind", ("placement", "pre", "post", "practice")))


def teaching_passes(user_ids):
    """The (user, skill) pairs of these people with a passed teaching test."""
    rows = db.session.query(Quiz.user_id, Quiz.skill_id).filter(Quiz.user_id.in_(user_ids), Quiz.teaching, Quiz.passed)
    return {(user_id, skill_id) for user_id, skill_id in rows}


def passed_teaching(user_id, skill_id):
    """Whether the user has passed the teaching test for this skill."""
    return (user_id, skill_id) in teaching_passes([user_id])


def grant_teaching_pass(user_id, skill_id):
    """A passed teaching test without taking one, for demo accounts and tests. The caller commits."""
    db.session.add(Quiz(user_id=user_id, skill_id=skill_id, kind="placement", question_ids=[], submitted_at=now(),
                        teaching=True, passed=True))


class Mastery(db.Model):
    """Estimated share of the skill the user knows. No row means 0."""
    __tablename__ = "mastery"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), primary_key=True)
    p_known = db.Column(db.Float, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)
    __table_args__ = (db.CheckConstraint("p_known BETWEEN 0 AND 1"),)


# ---- matching, exchange, sessions (M7, M8, M10) ---------------------------------------------

class MatchRequest(db.Model):
    __tablename__ = "match_requests"
    id = db.Column(db.Integer, primary_key=True)
    learner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("status", ("pending", "accepted", "declined", "cancelled")),
                      db.CheckConstraint("learner_id <> teacher_id"))


class ExchangeCycle(db.Model):
    __tablename__ = "exchange_cycles"
    id = db.Column(db.Integer, primary_key=True)
    status = db.Column(db.String(10), nullable=False, default="proposed")
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    expires_at = db.Column(db.DateTime, nullable=False)  # all members must accept by then (48 h)
    __table_args__ = (one_of("status", ("proposed", "active", "dissolved", "completed")),)


class ExchangeCycleMember(db.Model):
    """Member user_id teaches skill_id to teaches_user_id within the cycle."""
    __tablename__ = "exchange_cycle_members"
    cycle_id = db.Column(db.Integer, db.ForeignKey("exchange_cycles.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    teaches_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    accepted = db.Column(db.Boolean, nullable=False, default=False)


class LearningSession(db.Model):
    __tablename__ = "sessions"
    id = db.Column(db.Integer, primary_key=True)
    match_request_id = db.Column(db.Integer, db.ForeignKey("match_requests.id"), index=True)
    cycle_id = db.Column(db.Integer, db.ForeignKey("exchange_cycles.id"), index=True)
    learner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    hours = db.Column(db.Float, nullable=False)
    mode = db.Column(db.String(10), nullable=False, default="online")
    location = db.Column(db.String(200), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="scheduled")
    learner_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    teacher_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    group_id = db.Column(db.Integer, db.ForeignKey("group_sessions.id"), index=True)  # one student's seat in it
    exam = db.Column(db.Boolean, nullable=False, default=False)  # the teacher turned exam mode on for its quizzes
    mastery_before = db.Column(db.Float)  # the learner's, at booking (for the stuck rule)
    mastery_after = db.Column(db.Float)   # and once settled
    learner_joined_at = db.Column(db.DateTime)
    teacher_joined_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)         # only if it started early, with both in
    end_asked_by = db.Column(db.Integer)        # who pressed "End session" first
    teaching_ended_at = db.Column(db.DateTime)  # only if both ended the teaching early
    ended_at = db.Column(db.DateTime)           # only if it ended before its time ran out

    @property
    def began_at(self):
        return self.started_at or self.starts_at

    @property
    def quiz_time(self):
        """10 minutes for an hour, and 5 more or fewer for each hour more or less."""
        return timedelta(minutes=5 + 5 * self.hours)

    @property
    def quiz_opens_at(self):
        """The post-quiz takes the last minutes of the session, or starts when both end the teaching early."""
        return self.teaching_ended_at or self.began_at + timedelta(hours=self.hours) - self.quiz_time

    @property
    def quiz_closes_at(self):
        return self.quiz_opens_at + self.quiz_time

    @property
    def ends_at(self):
        return self.ended_at or self.quiz_closes_at

    __table_args__ = (one_of("mode", ("online", "in_person")),
                      one_of("status", ("scheduled", "completed", "no_show_learner", "no_show_teacher",
                                        "no_show_both", "cancelled")),
                      db.CheckConstraint("hours > 0"),
                      db.CheckConstraint("learner_id <> teacher_id"))


class SessionAnswer(db.Model):
    """What each person said happened. Both are kept when they disagree, so an admin sees them."""
    __tablename__ = "session_answers"
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    outcome = db.Column(db.String(20), nullable=False)


class Review(db.Model):
    __tablename__ = "reviews"
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=False, default="")
    __table_args__ = (db.CheckConstraint("rating BETWEEN 1 AND 5"),)


# ---- credits, plans, notifications, safety (M5, M9, M10) ------------------------------------

class CreditEntry(db.Model):
    """Append-only ledger; a balance is the sum of a user's entries (core/credits.py)."""
    __tablename__ = "credit_ledger"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = db.Column("amount_32nds", Credits, nullable=False)
    reason = db.Column(db.String(10), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("reason", ("starter", "learn", "teach", "no_show", "refund",
                                        "purchase", "redeem", "bonus")),)


class Payout(db.Model):
    """A verified teacher's request to cash out credits. No bank details are kept: the admin pays outside the app."""
    __tablename__ = "payouts"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    credits = db.Column(db.Integer, nullable=False)
    rupees = db.Column(db.Integer, nullable=False)  # at the rate when asked
    status = db.Column(db.String(10), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("status", ("pending", "paid", "rejected")),)


class GroupSession(db.Model):
    """A teacher account's open class. "open" until its start, then "running", or "cancelled" (groups.py)."""
    __tablename__ = "group_sessions"
    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    hours = db.Column(db.Float, nullable=False)
    mode = db.Column(db.String(10), nullable=False)
    location = db.Column(db.String(200), nullable=False, default="")
    seats = db.Column(db.Integer, nullable=False)
    level = db.Column(db.Integer, nullable=False)
    per_hour = db.Column(db.Integer, nullable=False)  # credits for one seat, locked when the group opens
    status = db.Column(db.String(10), nullable=False, default="open")
    __table_args__ = (one_of("status", ("open", "running", "cancelled")),)


class StudyPlan(db.Model):
    __tablename__ = "study_plans"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    goal_skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), nullable=False)
    hours_per_week = db.Column(db.Float, nullable=False)
    target_date = db.Column(db.Date, nullable=False)
    plan = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(30), nullable=False)
    payload = db.Column(db.JSON, nullable=False, default=dict)
    read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)


# a ticket's category and the priority it starts with; an admin can change the priority
TICKET_CATEGORIES = dict(safety="urgent", credits="high", teaching="high", lost_teacher="high",
                         account="medium", appeal="medium", bug="low", other="low")
PRIORITIES = ("urgent", "high", "medium", "low")


class Ticket(db.Model):
    """A help ticket: a question, a bug, or a report about someone. It closes with an admin's reply.
    Databases from before it had reports and ticket_details instead: tools/convert_tickets.py."""
    __tablename__ = "tickets"
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reported_id = db.Column(db.Integer, db.ForeignKey("users.id"))  # none for a question or a bug
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="SET NULL"))
    category = db.Column(db.String(20), nullable=False)  # no CHECK: adding one later needs no conversion
    priority = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="open")
    reply = db.Column(db.Text)
    block_advised = db.Column(db.Boolean, nullable=False, default=False)  # the teacher says to block the topic
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    __table_args__ = (one_of("status", ("open", "resolved")), one_of("priority", PRIORITIES))


class TopicDecision(db.Model):
    """An admin's ruling on one learner in one topic: blocked, or the warnings up to `at` cleared."""
    __tablename__ = "topic_decisions"
    learner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_id = db.Column(db.String(50), db.ForeignKey("skills.id"), primary_key=True)
    blocked = db.Column(db.Boolean, nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=utc_now)


class Setting(db.Model):
    """A choice an admin makes for the whole site, such as which model to ask first."""
    __tablename__ = "settings"
    key = db.Column(db.String(30), primary_key=True)
    value = db.Column(db.String(30), nullable=False)


class Block(db.Model):
    __tablename__ = "blocks"
    blocker_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    blocked_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
