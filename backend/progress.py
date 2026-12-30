"""What confirmed sessions add up to: learning hours and the stuck and warning rules (M5), teacher scores (M6),
ratings and streaks, and the pages that show them. Reads only, apart from record_after.
"""
from collections import defaultdict
from datetime import timedelta

from flask import Blueprint, g, jsonify

from core.credits import expected_hours, is_stuck, warning_sessions
from core.skill_tree import MASTERED
from core.streak import weekly_streak
from core.teaching import MIN_SESSIONS, learning_gain, teaching_score

from .api import load_skills, mastery_of
from .auth import login_required
from .ledger import SUBMIT_GRACE, is_refunded, paid_sessions
from .models import (Availability, CreditEntry, ExchangeCycleMember, LearningSession, Mastery, MatchRequest, Quiz,
                     QuizAttempt, Review, Skill, SkillOffered, TopicDecision, User, Verification, account_of, db,
                     utc_now)

bp = Blueprint("progress", __name__, url_prefix="/api")

CAMPUS_OFFSET = timedelta(hours=5, minutes=30)  # IST
MAX_WARNINGS = 3
CHARGED = db.select(CreditEntry.session_id).where(CreditEntry.reason == "learn")  # sessions in ledger.paid_sessions


def confirmed_sessions(**filters):
    """Sessions both people agreed took place: these count as learning hours."""
    return (LearningSession.query
            .filter_by(status="completed", learner_confirmed=True, teacher_confirmed=True, **filters)
            .order_by(LearningSession.starts_at, LearningSession.id))


def clock_hours(sessions):
    """Hours a teacher spent teaching: the seats of one group share a start and count once."""
    return sum({s.starts_at: s.hours for s in sessions}.values())


def streaks_of(user_ids):
    """{user id: (weeks in a row, whether this week is done)}, from sessions both people confirmed."""
    # ponytail: days are read in the campus time zone; stored per user once there is more than one
    days = {user_id: [] for user_id in user_ids}
    for s in confirmed_sessions().filter(LearningSession.learner_id.in_(days) | LearningSession.teacher_id.in_(days)):
        for user_id in {s.learner_id, s.teacher_id} & days.keys():
            days[user_id].append((s.starts_at + CAMPUS_OFFSET).date())
    today = (utc_now() + CAMPUS_OFFSET).date()
    return {user_id: weekly_streak(dates, today) for user_id, dates in days.items()}


def shown_streaks(user_ids):
    """{user id: streak length} of those who chose to let others see it."""
    sharing = [u.id for u in User.query.filter(User.id.in_(user_ids), User.show_streak)]
    return {user_id: weeks for user_id, (weeks, _) in streaks_of(sharing).items()}


def starting_points(learner_id, skill_id):
    """{session id: the mastery it started from}. `before` is saved at booking, so for sessions booked together it
    is out of date: a session starts no lower than the best result of the ones before it."""
    rows = (LearningSession.query.filter_by(learner_id=learner_id, skill_id=skill_id)
            .filter(LearningSession.mastery_before.is_not(None))
            .order_by(LearningSession.starts_at, LearningSession.id))
    best, starts = 0.0, {}
    for s in rows:
        starts[s.id] = max(s.mastery_before, best)
        if s.mastery_after is not None:
            best = max(best, s.mastery_after)
    return starts


def record_after(s):
    """Note the learner's mastery as this session left it."""
    if s.mastery_before is not None:
        s.mastery_after = mastery_of(s.learner_id).get(s.skill_id, 0.0)


def progress_made(s, started_from):
    """(hours the session added, mastery gain) for the warning rule; the gain is None while still unknown."""
    if s.status != "completed":
        return 0.0, 0.0  # the learner did not turn up
    taken = QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="post").first()
    if taken:
        return s.hours, None if s.mastery_after is None else s.mastery_after - started_from
    voided = Quiz.query.filter(Quiz.session_id == s.id, Quiz.kind == "post", Quiz.submitted_at.is_not(None)).first()
    late = utc_now() > s.quiz_closes_at + SUBMIT_GRACE
    return s.hours, 0.0 if voided or late else None


def warnings_of(learner_id, skill_id):
    """The sessions that earned this learner a warning in this topic, oldest first. Worked out from what
    happened each time, so there is nothing to keep in step."""
    sessions = (LearningSession.query
                .filter_by(learner_id=learner_id, skill_id=skill_id, learner_confirmed=True, teacher_confirmed=True)
                .filter(LearningSession.status.in_(("completed", "no_show_learner", "no_show_both")))
                .order_by(LearningSession.starts_at, LearningSession.id).all())
    starts = starting_points(learner_id, skill_id)
    ids = warning_sessions([(s.id, *progress_made(s, starts.get(s.id))) for s in sessions],
                           expected_hours(db.session.get(Skill, skill_id).difficulty))
    ruled = db.session.get(TopicDecision, (learner_id, skill_id))
    cleared = ruled.at if ruled and not ruled.blocked else None
    return [s for s in sessions if s.id in ids and not is_refunded(s.id)
            and (cleared is None or s.starts_at > cleared)]


def topic_state(user_id, skill_id, tree, mastery):
    """Hours and the graduation / stuck rules for one learner in one topic."""
    skill = db.session.get(Skill, skill_id)
    sessions = confirmed_sessions(learner_id=user_id, skill_id=skill_id).all()
    hours = sum(s.hours for s in sessions)
    starts = starting_points(user_id, skill_id)
    history = [(starts[s.id], s.mastery_after) for s in sessions if s.mastery_after is not None]
    graduated = mastery.get(skill_id, 0.0) >= MASTERED
    stuck = not graduated and is_stuck(hours, skill.difficulty, history)
    weak = sorted(tree.missing(skill_id, mastery), key=lambda p: mastery.get(p, 0.0)) if stuck else []
    warnings = len(warnings_of(user_id, skill_id))
    ruled = db.session.get(TopicDecision, (user_id, skill_id))
    return dict(warnings=warnings, blocked=warnings >= MAX_WARNINGS or bool(ruled and ruled.blocked),
                skill=skill_id, hours_learned=hours, expected_hours=expected_hours(skill.difficulty),
                hours_taught=clock_hours(confirmed_sessions(teacher_id=user_id, skill_id=skill_id)),
                graduated=graduated, stuck=stuck, weak_prerequisites=weak)


def teaching_records(teacher_ids, skill_id):
    """{teacher id: their score in one topic}, over the sessions that were agreed, quizzed and settled."""
    answers = {t: defaultdict(lambda: dict(pre=[], post=[])) for t in teacher_ids}
    rows = (db.session.query(LearningSession.teacher_id, LearningSession.id, QuizAttempt.kind, QuizAttempt.correct)
            .join(QuizAttempt, (QuizAttempt.session_id == LearningSession.id)
                  & (QuizAttempt.user_id == LearningSession.learner_id))
            .filter(LearningSession.teacher_id.in_(answers), LearningSession.skill_id == skill_id,
                    LearningSession.id.in_(CHARGED)))
    for teacher_id, session_id, kind, correct in rows:
        answers[teacher_id][session_id][kind].append(correct)
    records = {}
    for teacher_id, sessions in answers.items():
        gains = [learning_gain(a["pre"], a["post"]) for a in sessions.values() if a["pre"] and a["post"]]
        records[teacher_id] = dict(skill=skill_id, sessions=len(gains), score=teaching_score(gains),
                                   scored=len(gains) >= MIN_SESSIONS)
    return records


def ratings_of(teacher_ids):
    """{teacher id: learners' ratings of them}, over settled sessions only (as in sessions.review_json)."""
    ratings = {t: [] for t in teacher_ids}
    rows = (db.session.query(LearningSession.teacher_id, Review.rating)
            .join(Review, Review.session_id == LearningSession.id)
            .filter(LearningSession.teacher_id.in_(ratings), LearningSession.id.in_(CHARGED)))
    for teacher_id, rating in rows:
        ratings[teacher_id].append(rating)
    return ratings


def topics_begun(learner_ids):
    """The (learner, skill) pairs with any session or ruling. In every other topic there is nothing that could block
    a learner who hasn't mastered it."""
    return {(row.learner_id, row.skill_id) for model in (LearningSession, TopicDecision)
            for row in db.session.query(model.learner_id, model.skill_id).filter(model.learner_id.in_(learner_ids))}


def booking_block(learner_id, skill_id):
    """Why this learner may not book the topic, or None. Stuck learners unlock by passing the weakest
    prerequisite; with no weak prerequisite there is nothing to pass, so they are not locked."""
    state = topic_state(learner_id, skill_id, load_skills()[1], mastery_of(learner_id))
    if state["graduated"]:
        return "you've mastered this topic: teach it to earn credits"
    if state["blocked"]:
        return "this topic is blocked for you after repeated warnings: open a help ticket to appeal"
    if state["weak_prerequisites"]:
        return f"pass the quiz for {state['weak_prerequisites'][0]} to unlock more sessions"
    return None


@bp.get("/progress")
@login_required
def progress():
    """Hours per topic, with graduation and stall flags."""
    uid = g.user.id
    topics = {s.skill_id for s in LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))}
    mastery, tree = mastery_of(uid), load_skills()[1]
    topics |= {k for k, p in mastery.items() if p >= MASTERED}
    return jsonify([topic_state(uid, t, tree, mastery) for t in sorted(topics)])


def setup_of(uid):
    """Which first steps the user has done, for the dashboard's checklist. A request that was declined or
    cancelled is no match, unless it led to a session."""
    def has(query):
        return query.first() is not None

    return dict(
        verified=db.session.get(Verification, uid) is not None,
        free_times=has(Availability.query.filter_by(user_id=uid)),
        quiz=has(Mastery.query.filter_by(user_id=uid)),
        match=has(MatchRequest.query.filter((MatchRequest.learner_id == uid) | (MatchRequest.teacher_id == uid),
                                            MatchRequest.status.in_(("pending", "accepted"))))
        or has(ExchangeCycleMember.query.filter_by(user_id=uid, accepted=True))
        or has(LearningSession.query.filter((LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))))


@bp.get("/dashboard")
@login_required
def dashboard():
    """The user's own totals: streak, sessions learned and taught, and how learners rated them."""
    uid = g.user.id
    learned = confirmed_sessions(learner_id=uid).all()
    taught = confirmed_sessions(teacher_id=uid).all()
    ratings = ratings_of([uid])[uid]
    upcoming = LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid),
        LearningSession.status == "scheduled", LearningSession.starts_at > utc_now()).count()
    streak, this_week = streaks_of([uid])[uid]
    return jsonify(
        setup=setup_of(uid), streak=streak, active_this_week=this_week, upcoming=upcoming,
        sessions_learned=len(learned), hours_learned=sum(s.hours for s in learned),
        sessions_taught=len(taught), hours_taught=clock_hours(taught),
        students=len({s.learner_id for s in taught}),
        rating=sum(ratings) / len(ratings) if ratings else None, rating_count=len(ratings),
        teacher=bool(account_of(uid) or taught or SkillOffered.query.filter_by(user_id=uid).first()))


@bp.get("/activity")
@login_required
def activity():
    """{campus date: {learned, taught, quizzes}} for every day the user had a confirmed session or finished a quiz."""
    uid = g.user.id
    events = [("learned", s.starts_at) for s in confirmed_sessions(learner_id=uid)]
    events += [("taught", at) for at in {s.starts_at for s in confirmed_sessions(teacher_id=uid)}]  # a group is one
    events += [("quizzes", q.submitted_at) for q in Quiz.query.filter(Quiz.user_id == uid,
                                                                      Quiz.submitted_at.is_not(None))]
    days = {}
    for kind, at in events:
        day = days.setdefault((at + CAMPUS_OFFSET).date().isoformat(), dict(learned=0, taught=0, quizzes=0))
        day[kind] += 1
    return jsonify(days)


@bp.get("/teaching-scores")
@login_required
def teaching_scores():
    """The user's own score in each topic they offer to teach or have taught."""
    uid = g.user.id
    topics = {o.skill_id for o in SkillOffered.query.filter_by(user_id=uid)}
    topics |= {s.skill_id for s in paid_sessions(teacher_id=uid)}
    return jsonify(min_sessions=MIN_SESSIONS, topics=[teaching_records([uid], t)[uid] for t in sorted(topics)])
