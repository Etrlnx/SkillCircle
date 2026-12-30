"""Booking, confirmation and reviews (M10); credits and learning hours (M5); teacher scores (M6).

A session is booked from an accepted match request or an active cycle (M7, M8), in hours both people
marked as free. Those hours are campus time (IST), whatever zone the booking is sent from.
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, g, jsonify

from core.credits import MASTERY_BONUS, SPEND_PER_HOUR, expected_hours, is_stuck, swap_is_free, warning_sessions
from core.matching import online_only, slots_covered
from core.pricing import round_half_up
from core.skill_tree import MASTERED
from core.streak import weekly_streak
from core.teaching import MIN_SESSIONS, learning_gain, teaching_score

from .api import int_in, load_skills, mastery_of
from .auth import admin_required, json_body, login_required
from .ledger import (POST_QUIZ_GRACE, balance, cost_of, has_quizzes, is_refunded, is_settled, paid_sessions, settle,
                     starter_due, starter_left)
from .models import (Availability, CreditEntry, ExchangeCycle, ExchangeCycleMember, GroupSeat, GroupSession,
                     LearningSession, MatchRequest,
                     Quiz, QuizAttempt, Review, SessionAnswer, SessionExam, SessionMastery, SharedStreak, Skill, SkillOffered, account_of, db,
                     SessionPrice, TopicDecision, locked, utc_now)
from .notifications import notify, notify_session
from .pricing import quote
from .safety import blocked, name_of

bp = Blueprint("sessions", __name__, url_prefix="/api")

MAX_SESSION_HOURS = 4
MAX_LOCATION, MAX_COMMENT = 200, 1000
MODES = ("online", "in_person")
CAMPUS_OFFSET = timedelta(hours=5, minutes=30)  # IST
OUTCOMES = ("completed", "no_show_learner", "no_show_teacher", "no_show_both")
MAX_WARNINGS = 3


def confirmed_sessions(**filters):
    """Sessions both people agreed took place: these count as learning hours."""
    return (LearningSession.query
            .filter_by(status="completed", learner_confirmed=True, teacher_confirmed=True, **filters)
            .order_by(LearningSession.starts_at, LearningSession.id))


def clock_hours(sessions):
    """Hours a teacher spent teaching: the seats of one group share a start and count once."""
    return sum({s.starts_at: s.hours for s in sessions}.values())


def streak_of(user_id):
    """(weeks in a row, whether this week is done), from sessions both people confirmed."""
    # ponytail: days are read in the campus time zone; stored per user once there is more than one
    days = [(s.starts_at + CAMPUS_OFFSET).date() for role in ("learner_id", "teacher_id")
            for s in confirmed_sessions(**{role: user_id})]
    return weekly_streak(days, (utc_now() + CAMPUS_OFFSET).date())


def shown_streak(user_id):
    """The streak length others may see: 0 unless the person chose to share it."""
    return streak_of(user_id)[0] if db.session.get(SharedStreak, user_id) else 0


def starting_points(learner_id, skill_id):
    """{session id: the mastery it started from}. `before` is saved at booking, so for sessions booked together it
    is out of date: a session starts no lower than the best result of the ones before it."""
    rows = (db.session.query(SessionMastery, LearningSession.id)
            .join(LearningSession, LearningSession.id == SessionMastery.session_id)
            .filter(LearningSession.learner_id == learner_id, LearningSession.skill_id == skill_id)
            .order_by(LearningSession.starts_at, LearningSession.id))
    best, starts = 0.0, {}
    for m, session_id in rows:
        starts[session_id] = max(m.before, best)
        if m.after is not None:
            best = max(best, m.after)
    return starts


def record_after(s):
    """Note the learner's mastery as this session left it."""
    snapshot = db.session.get(SessionMastery, s.id)
    if snapshot:
        snapshot.after = mastery_of(s.learner_id).get(s.skill_id, 0.0)


def progress_made(s, started_from):
    """(hours the session added, mastery gain) for the warning rule; the gain is None while still unknown."""
    if s.status != "completed":
        return 0.0, 0.0  # the learner did not turn up
    taken = QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="post").first()
    if taken:
        m = db.session.get(SessionMastery, s.id)
        return s.hours, None if m is None or m.after is None else m.after - started_from
    voided = Quiz.query.filter(Quiz.session_id == s.id, Quiz.kind == "post", Quiz.submitted_at.is_not(None)).first()
    late = utc_now() > s.starts_at + timedelta(hours=s.hours) + POST_QUIZ_GRACE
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
    snapshots = [db.session.get(SessionMastery, s.id) for s in sessions]
    starts = starting_points(user_id, skill_id)
    history = [(starts[m.session_id], m.after) for m in snapshots if m and m.after is not None]
    graduated = mastery.get(skill_id, 0.0) >= MASTERED
    stuck = not graduated and is_stuck(hours, skill.difficulty, history)
    weak = sorted(tree.missing(skill_id, mastery), key=lambda p: mastery.get(p, 0.0)) if stuck else []
    warnings = len(warnings_of(user_id, skill_id))
    ruled = db.session.get(TopicDecision, (user_id, skill_id))
    return dict(warnings=warnings, blocked=warnings >= MAX_WARNINGS or bool(ruled and ruled.blocked),
                skill=skill_id, hours_learned=hours, expected_hours=expected_hours(skill.difficulty),
                hours_taught=clock_hours(confirmed_sessions(teacher_id=user_id, skill_id=skill_id)),
                graduated=graduated, stuck=stuck, weak_prerequisites=weak)


def session_gain(s):
    """Learning gain in one session, from the learner's pre- and post-quiz."""
    correct = {"pre": [], "post": []}
    for a in QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id):
        correct[a.kind].append(a.correct)
    return learning_gain(correct["pre"], correct["post"])


def teaching_record(teacher_id, skill_id):
    """A teacher's score in one topic, over the sessions that were agreed, quizzed and settled."""
    gains = [session_gain(s) for s in paid_sessions(teacher_id=teacher_id, skill_id=skill_id) if has_quizzes(s)]
    return dict(skill=skill_id, sessions=len(gains), score=teaching_score(gains), scored=len(gains) >= MIN_SESSIONS)


def ratings_of(teacher_id):
    """Learners' ratings of this teacher, over settled sessions only (as in review_json)."""
    reviews = (db.session.get(Review, s.id) for s in paid_sessions(teacher_id=teacher_id))
    return [r.rating for r in reviews if r]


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


def active_swap(teacher_id, learner_id, skill_id):
    """Id of the mutual match under which this teacher teaches this learner the skill, or None."""
    row = (ExchangeCycleMember.query.join(ExchangeCycle, ExchangeCycle.id == ExchangeCycleMember.cycle_id)
           .filter(ExchangeCycle.status == "active", ExchangeCycleMember.user_id == teacher_id,
                   ExchangeCycleMember.teaches_user_id == learner_id, ExchangeCycleMember.skill_id == skill_id)
           .first())
    return row.cycle_id if row else None


def swap_hours(learner_id, teacher_id):
    """Free hours this learner has (received from this teacher, given back), over all their swaps.

    Given back is what the learner taught in the cycles where this teacher teaches them: to the teacher in a
    two-person swap, to the third member in a three-person cycle. Booked sessions count as received, so
    booking many at once can't pass the limit; only sessions both confirmed count as given back.
    """
    taken = LearningSession.query.filter(LearningSession.learner_id == learner_id,
                                         LearningSession.teacher_id == teacher_id,
                                         LearningSession.cycle_id.is_not(None),
                                         LearningSession.status != "cancelled")
    received = sum(s.hours for s in taken
                   if s.status == "completed" or not (s.learner_confirmed and s.teacher_confirmed))  # not no-shows
    cycles = db.session.query(ExchangeCycleMember.cycle_id).filter_by(user_id=teacher_id,
                                                                     teaches_user_id=learner_id)
    given = sum(s.hours for s in confirmed_sessions(teacher_id=learner_id)
                .filter(LearningSession.cycle_id.in_(cycles)))
    return received, given


def committed_credits(user_id):
    """Credits promised to booked sessions that have not been charged yet."""
    open_sessions = LearningSession.query.filter(LearningSession.learner_id == user_id,
                                                 LearningSession.status != "cancelled",
                                                 LearningSession.cycle_id.is_(None))  # swaps cost nothing
    return sum(cost_of(s) for s in open_sessions if not is_settled(s.id))


def cancel_upcoming(by, *where):
    """Call off the matching sessions that haven't started, and tell everyone in them but `by`, without a
    reason. Reserved credits are freed. The caller commits."""
    for s in LearningSession.query.filter(LearningSession.status == "scheduled",
                                          LearningSession.starts_at > utc_now(), *where):
        s.status = "cancelled"
        for user_id in {s.learner_id, s.teacher_id} - {by}:
            notify_session(user_id, "session_off", s)


def end_cycle(cycle, by):
    """Dissolve a swap or cycle: its upcoming free sessions go too, and the members other than `by` are
    told. Sessions paid with credits are not the cycle's, so they stay. The caller commits."""
    cycle.status = "dissolved"
    cancel_upcoming(by, LearningSession.cycle_id == cycle.id)
    members = [m.user_id for m in ExchangeCycleMember.query.filter_by(cycle_id=cycle.id)]
    for user_id in set(members) - {by}:
        # the notification names another member: `by`, unless a block stands between the two
        others = sorted((m for m in members if m != user_id and not blocked(user_id, m)), key=lambda m: m != by)
        if others:
            notify(user_id, "cycle_ended", others[0])


def slots_of(user_id):
    """The (day, hour) slots the user marked as free."""
    return {(a.day, a.hour) for a in Availability.query.filter_by(user_id=user_id)}


def teaches(teacher_id, skill_id):
    """Whether the person lists the skill and has mastered it."""
    return (db.session.get(SkillOffered, (teacher_id, skill_id)) is not None
            and mastery_of(teacher_id).get(skill_id, 0.0) >= MASTERED)


def agreed(teacher_id, learner_id, skill_id):
    """The teacher said yes (an accepted request or an active cycle) and neither has blocked the other."""
    if blocked(teacher_id, learner_id):
        return False
    request = MatchRequest.query.filter_by(learner_id=learner_id, teacher_id=teacher_id, skill_id=skill_id,
                                           status="accepted").first()
    return bool(request or active_swap(teacher_id, learner_id, skill_id))


def clashes(user_id, starts_at, hours):
    """Whether the user already has a session, as learner or teacher, overlapping these hours."""
    booked = LearningSession.query.filter(
        (LearningSession.learner_id == user_id) | (LearningSession.teacher_id == user_id),
        LearningSession.status == "scheduled",
        LearningSession.starts_at < starts_at + timedelta(hours=hours))
    hosted = GroupSession.query.filter(GroupSession.teacher_id == user_id, GroupSession.status != "cancelled",
                                       GroupSession.starts_at < starts_at + timedelta(hours=hours))
    return any(s.starts_at + timedelta(hours=s.hours) > starts_at for s in (*booked, *hosted))


def review_json(s):
    """The learner's review, for the learner; the teacher sees it once the credits are settled, so it
    can't decide whether they confirm."""
    review = db.session.get(Review, s.id)
    if review is None or (g.user.id == s.teacher_id and not is_settled(s.id)):
        return None
    hidden = g.user.id != s.learner_id and blocked(s.learner_id, s.teacher_id)
    return dict(rating=review.rating, comment="" if hidden else review.comment)


def exam_locked(s):
    """The teacher's choice is fixed once the learner has been issued the pre-quiz, or the session is on."""
    return (s.status != "scheduled" or s.starts_at <= utc_now()
            or Quiz.query.filter_by(session_id=s.id, kind="pre").first() is not None)


def quiz_scores(s):
    """{"pre": [right, asked], "post": ...} of the learner's session quizzes, for their teacher."""
    scores = {}
    for a in QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id):
        right, asked = scores.get(a.kind, (0, 0))
        scores[a.kind] = [right + a.correct, asked + 1]
    return scores


def price_json(s):
    price = db.session.get(SessionPrice, s.id)
    return price and dict(per_hour=price.per_hour, total=price.total, discount=price.discount)


def answer_of(s, user_id, confirmed):
    """What this person said happened, or None. Sessions answered before answers were stored have only the status."""
    row = db.session.get(SessionAnswer, (s.id, user_id))
    return row.outcome if row else s.status if confirmed else None


def session_json(s):
    return dict(learner_answer=answer_of(s, s.learner_id, s.learner_confirmed),
                teacher_answer=answer_of(s, s.teacher_id, s.teacher_confirmed),
                id=s.id, learner_id=s.learner_id, teacher_id=s.teacher_id, skill=s.skill_id,
                learner=name_of(s.learner_id), teacher=name_of(s.teacher_id),
                starts_at=s.starts_at.isoformat() + "Z", hours=s.hours, mode=s.mode, location=s.location,
                status=s.status, learner_confirmed=s.learner_confirmed, teacher_confirmed=s.teacher_confirmed,
                swap=s.cycle_id is not None, price=price_json(s), group=db.session.get(GroupSeat, s.id) is not None, quiz_scores=quiz_scores(s) if g.user.id == s.teacher_id else None, settled=is_settled(s.id), refunded=is_refunded(s.id), review=review_json(s),
                exam=db.session.get(SessionExam, s.id) is not None, exam_locked=exam_locked(s))


def locked_session(session_id):
    """The session, locked until commit, so two requests can't both settle it."""
    return locked(LearningSession, session_id)


def own_session(session_id):
    s = locked_session(session_id)
    if s is None or g.user.id not in (s.learner_id, s.teacher_id):
        abort(404, "no such session")
    return s


def give_mastery_bonus(s):
    """A bonus to a teacher account whose session took the learner to mastery, once per learner and topic.
    A refund of the session takes it back with the rest."""
    snapshot = db.session.get(SessionMastery, s.id)
    if (db.session.get(SessionPrice, s.id) is None or snapshot is None or snapshot.after is None
            or not starting_points(s.learner_id, s.skill_id)[s.id] < MASTERED <= snapshot.after):
        return
    given = (CreditEntry.query.filter_by(reason="bonus")
             .join(LearningSession, CreditEntry.session_id == LearningSession.id)
             .filter(LearningSession.learner_id == s.learner_id, LearningSession.skill_id == s.skill_id))
    if given.first() is None:
        db.session.add(CreditEntry(user_id=s.teacher_id, amount=MASTERY_BONUS, reason="bonus", session_id=s.id))


def finish(s, waive_quizzes=False):
    """Settle an agreed session, noting the learner's mastery after it if the post-quiz didn't.

    M4 calls this again when a post-quiz arrives after both people confirmed.
    """
    snapshot = db.session.get(SessionMastery, s.id)
    # unquizzed sessions say nothing about mastery
    if snapshot and snapshot.after is None and s.status == "completed" and has_quizzes(s):
        record_after(s)
    was_settled = is_settled(s.id)
    result = settle(s, waive_quizzes)
    # the teacher hears of a rating only now, so it can't decide whether they confirm (review_json)
    if not was_settled and is_settled(s.id) and s.status == "completed":
        give_mastery_bonus(s)
        if db.session.get(Review, s.id):
            notify(s.teacher_id, "rated", s.learner_id, session_id=s.id, skill=s.skill_id,
                   starts_at=s.starts_at.isoformat() + "Z")
    return result


def settle_overdue(*where):
    """Pay for agreed sessions whose quizzes are overdue. There is no scheduler, so reading them does it."""
    from .groups import close_small_groups  # here, as groups imports this module

    close_small_groups()
    agreed_on = LearningSession.query.filter_by(status="completed", learner_confirmed=True, teacher_confirmed=True)
    for session_id in [s.id for s in agreed_on.filter(*where) if not is_settled(s.id)]:
        finish(locked_session(session_id))
        db.session.commit()


@bp.get("/credits")
@login_required
def credits():
    settle_overdue((LearningSession.learner_id == g.user.id) | (LearningSession.teacher_id == g.user.id))
    entries = CreditEntry.query.filter_by(user_id=g.user.id).order_by(CreditEntry.id)
    return jsonify(balance=balance(g.user.id), committed=committed_credits(g.user.id),
                   starter_due=starter_due(g.user.id),
                   entries=[dict(amount=e.amount, reason=e.reason, session_id=e.session_id,
                                 at=e.created_at.isoformat() + "Z") for e in entries])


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


@bp.get("/dashboard")
@login_required
def dashboard():
    """The user's own totals: streak, sessions learned and taught, and how learners rated them."""
    uid = g.user.id
    learned = confirmed_sessions(learner_id=uid).all()
    taught = confirmed_sessions(teacher_id=uid).all()
    ratings = ratings_of(uid)
    upcoming = LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid),
        LearningSession.status == "scheduled", LearningSession.starts_at > utc_now()).count()
    streak, this_week = streak_of(uid)
    return jsonify(
        streak=streak, active_this_week=this_week, upcoming=upcoming,
        sessions_learned=len(learned), hours_learned=sum(s.hours for s in learned),
        sessions_taught=len(taught), hours_taught=clock_hours(taught),
        students=len({s.learner_id for s in taught}),
        rating=sum(ratings) / len(ratings) if ratings else None, rating_count=len(ratings),
        teacher=bool(account_of(uid) or taught or SkillOffered.query.filter_by(user_id=uid).first()))


@bp.get("/teaching-scores")
@login_required
def teaching_scores():
    """The user's own score in each topic they offer to teach or have taught."""
    uid = g.user.id
    topics = {o.skill_id for o in SkillOffered.query.filter_by(user_id=uid)}
    topics |= {s.skill_id for s in paid_sessions(teacher_id=uid)}
    return jsonify(min_sessions=MIN_SESSIONS, topics=[teaching_record(uid, t) for t in sorted(topics)])


@bp.get("/sessions")
@login_required
def list_sessions():
    uid = g.user.id
    settle_overdue((LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))
    mine = LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))
    return jsonify([session_json(s) for s in mine.order_by(LearningSession.starts_at)])


@bp.get("/booking-options")
@login_required
def booking_options():
    """Who the user can book, for which skill, and the free slots they share."""
    uid = g.user.id
    pairs = {(r.teacher_id, r.skill_id) for r in MatchRequest.query.filter_by(learner_id=uid, status="accepted")}
    cycles = (ExchangeCycleMember.query.join(ExchangeCycle, ExchangeCycle.id == ExchangeCycleMember.cycle_id)
              .filter(ExchangeCycle.status == "active", ExchangeCycleMember.teaches_user_id == uid))
    pairs |= {(m.user_id, m.skill_id) for m in cycles}
    free = slots_of(uid)
    options = [dict(teacher_id=t, name=name_of(t), skill=k, slots=sorted(free & slots_of(t)),
                    blocked=booking_block(uid, k), price=quote(t, uid, k), swap=active_swap(t, uid, k) is not None)
               for t, k in sorted(pairs) if not blocked(t, uid) and teaches(t, k)]
    return jsonify(options=options, max_hours=MAX_SESSION_HOURS)


def when_and_where(data):
    """(hours, mode, location, start as naive UTC) from a booking's body, or a 400."""
    hours, mode, location = data.get("hours"), data.get("mode", "online"), data.get("location", "")
    # half-hour steps keep credit sums exact
    if (not isinstance(hours, (int, float)) or isinstance(hours, bool)
            or not 0 < hours <= MAX_SESSION_HOURS or hours * 2 % 1):
        abort(400, f"hours must be in half-hour steps, up to {MAX_SESSION_HOURS}")
    if mode not in MODES:
        abort(400, f"mode must be one of {', '.join(MODES)}")
    if not isinstance(location, str) or len(location.strip()) > MAX_LOCATION:
        abort(400, f"location must be at most {MAX_LOCATION} characters")
    location = location.strip()
    if mode == "in_person" and not location:
        abort(400, "say where you will meet")
    try:
        sent = datetime.fromisoformat(str(data.get("starts_at")).replace("Z", "+00:00"))
    except ValueError:
        abort(400, "starts_at must be an ISO 8601 date and time")
    if sent.tzinfo is None:
        sent = sent.replace(tzinfo=timezone(CAMPUS_OFFSET))
    starts_at = sent.astimezone(timezone.utc).replace(tzinfo=None)
    if starts_at <= utc_now():
        abort(400, "starts_at must be in the future")
    return hours, mode, location, starts_at


@bp.post("/sessions")
@login_required
def book_session():
    """The learner books a teacher who agreed to teach the skill.

    starts_at is ISO 8601 (campus time if it has no offset); both people must be free in every hour the session
    runs into, in campus time. mode is "online" (default) or "in_person", which
    needs a location and is refused from 20:00 to 06:00.
    """
    data = json_body()
    uid = g.user.id
    teacher_id, skill_id = data.get("teacher_id"), data.get("skill")
    if not isinstance(teacher_id, int) or not isinstance(skill_id, str) or teacher_id == uid:
        abort(400, "choose another person as teacher, and a skill")
    if not teaches(teacher_id, skill_id):
        abort(400, "that person doesn't teach this skill")
    hours, mode, location, starts_at = when_and_where(data)
    if not agreed(teacher_id, uid, skill_id):
        abort(409, "send a request and wait for it to be accepted before booking")
    reason = booking_block(uid, skill_id)
    if reason:
        abort(409, reason)
    # ponytail: one time zone per campus; store a zone on each profile once people are in different ones
    wanted = slots_covered(starts_at + CAMPUS_OFFSET, hours)
    if not wanted <= slots_of(uid) & slots_of(teacher_id):
        abort(409, "pick a time when you are both free")
    if mode == "in_person" and online_only(wanted):
        abort(400, "sessions from 20:00 to 06:00 are online only")
    if clashes(uid, starts_at, hours) or clashes(teacher_id, starts_at, hours):
        abort(409, "one of you already has a session then")
    swap = active_swap(teacher_id, uid, skill_id)  # fixed at booking, so cancelling later changes nothing
    # ponytail: like the credit check, two simultaneous bookings could both pass; lock the learner if it matters
    if swap and not swap_is_free(*swap_hours(uid, teacher_id), hours):
        swap = None  # too far ahead: paid like any other session
    price = None if swap else quote(teacher_id, uid, skill_id)  # a swap session is free
    total = round_half_up(price["per_hour"] * hours) if price else None
    if swap is None:
        need = total + starter_left(uid) if price else hours * SPEND_PER_HOUR
        if balance(uid) - committed_credits(uid) < need:
            abort(409, "not enough credits: starter credits can't pay a teacher account" if price
                  else "not enough credits")

    s = LearningSession(learner_id=uid, teacher_id=teacher_id, skill_id=skill_id, starts_at=starts_at,
                        hours=float(hours), mode=mode, location=location, cycle_id=swap)
    db.session.add(s)
    db.session.flush()
    db.session.add(SessionMastery(session_id=s.id, before=mastery_of(uid).get(skill_id, 0.0)))
    if price:  # locked now: later changes to rates, level or mastery leave it alone
        db.session.add(SessionPrice(session_id=s.id, level=price["level"], per_hour=price["per_hour"],
                                    total=total, discount=price["discount"]))
    notify_session(teacher_id, "booked", s)
    db.session.commit()
    return jsonify(session_json(s)), 201


@bp.post("/sessions/<int:session_id>/cancel")
@login_required
def cancel_session(session_id):
    """Either person may call off a session that hasn't started; reserved credits are freed."""
    s = own_session(session_id)
    if s.status != "scheduled" or s.starts_at <= utc_now():
        abort(409, "only a session that hasn't started can be cancelled")
    s.status = "cancelled"
    notify_session(s.teacher_id if g.user.id == s.learner_id else s.learner_id, "session_cancelled", s)
    db.session.commit()
    return jsonify(session_json(s))


@bp.put("/sessions/<int:session_id>/exam")
@login_required
def set_exam_mode(session_id):
    """The teacher turns exam mode for this session's quizzes on or off: {on: true}."""
    on = json_body().get("on")
    s = own_session(session_id)
    if g.user.id != s.teacher_id:
        abort(403, "only the teacher can change exam mode")
    if not isinstance(on, bool):
        abort(400, "on must be true or false")
    if exam_locked(s):
        abort(409, "exam mode can't change once the pre-quiz is opened or the session has started")
    row = db.session.get(SessionExam, s.id)
    if on and row is None:
        db.session.add(SessionExam(session_id=s.id))
    elif not on and row is not None:
        db.session.delete(row)
    db.session.commit()
    return jsonify(session_json(s))


@bp.post("/sessions/<int:session_id>/confirm")
@login_required
def confirm_session(session_id):
    """Each person says what happened; credits move only when both say the same.

    With "completed" the learner reviews: a 1-5 rating, which sets the teacher's credit multiplier, and an
    optional comment. It must arrive before the session settles, so it travels with the confirmation
    (a neutral 3 without one). Disagreements stay open for an admin, with both answers kept.
    """
    from .groups import close_small_groups  # here, as groups imports this module

    close_small_groups()  # before the lock, as it commits
    data = json_body()
    s = own_session(session_id)
    outcome, rating, comment = data.get("outcome"), data.get("rating"), data.get("comment", "")
    if outcome not in OUTCOMES:
        abort(400, f"outcome must be one of {', '.join(OUTCOMES)}")
    if s.status == "cancelled" or is_settled(s.id):
        abort(409, "this session is closed")
    if s.starts_at > utc_now():
        abort(409, "this session hasn't started yet")
    is_learner = g.user.id == s.learner_id
    other_confirmed = s.teacher_confirmed if is_learner else s.learner_confirmed
    theirs = answer_of(s, s.teacher_id if is_learner else s.learner_id, other_confirmed)
    first = not (s.learner_confirmed if is_learner else s.teacher_confirmed)

    if rating is not None or comment != "":
        if not is_learner:
            abort(400, "only the learner can rate a session")
        if outcome != "completed" or rating is None:
            abort(400, "a review is a rating for a completed session")
        if not isinstance(comment, str) or len(comment.strip()) > MAX_COMMENT:
            abort(400, f"a comment can be at most {MAX_COMMENT} characters")
        db.session.merge(Review(session_id=s.id, rating=int_in(rating, 1, 5, "rating"), comment=comment.strip()))
    db.session.merge(SessionAnswer(session_id=s.id, user_id=g.user.id, outcome=outcome))
    if other_confirmed and outcome != theirs:  # the status stays as the first answer; an admin decides
        db.session.commit()
        abort(409, "the other person reported something different: ask an admin to resolve it")
    s.status = outcome
    if theirs == outcome:  # including someone coming round to an answer that was disputed
        s.learner_confirmed = s.teacher_confirmed = True
    elif is_learner:
        s.learner_confirmed = True
    else:
        s.teacher_confirmed = True
    db.session.flush()
    db.session.refresh(s)
    both = s.learner_confirmed and s.teacher_confirmed
    result = finish(s) if both else "waiting"
    if first and not both:
        notify_session(s.teacher_id if is_learner else s.learner_id, "confirm", s)
    db.session.commit()
    return jsonify(dict(session_json(s), result=result))


@bp.get("/admin/sessions")
@admin_required
def unsettled_sessions():
    """Past sessions whose credits haven't settled: disputed, unanswered, or agreed but missing a quiz.

    Their credits stay reserved until they settle or an admin cancels them.
    """
    settle_overdue()
    rows = (LearningSession.query
            .filter(LearningSession.status != "cancelled", LearningSession.starts_at <= utc_now())
            .order_by(LearningSession.starts_at))
    return jsonify([session_json(s) for s in rows if not is_settled(s.id)])


@bp.post("/admin/sessions/<int:session_id>/resolve")
@admin_required
def resolve_session(session_id):
    """Settle a disputed or abandoned session, or cancel it."""
    outcome = json_body().get("outcome")
    s = locked_session(session_id)
    if s is None:
        abort(404, "no such session")
    if outcome not in (*OUTCOMES, "cancelled"):
        abort(400, f"outcome must be one of {', '.join(OUTCOMES)}, cancelled")
    if is_settled(s.id):
        abort(409, "this session is already settled")
    s.status = outcome
    if outcome != "cancelled":
        s.learner_confirmed = s.teacher_confirmed = True
    db.session.flush()
    result = finish(s, waive_quizzes=True) if outcome != "cancelled" else "cancelled"
    db.session.commit()
    return jsonify(dict(session_json(s), result=result))
