"""Credits, learning hours, session confirmation (M5) and teacher scores (M6).

Booking here is the minimum the M5 rules need. Availability, mode and location belong to M10,
and choosing a teacher through matching belongs to M7.
"""
from datetime import datetime, timezone

from flask import Blueprint, abort, g, jsonify

from core.credits import SPEND_PER_HOUR, expected_hours, is_stuck, swap_is_free
from core.skill_tree import MASTERED
from core.teaching import MIN_SESSIONS, learning_gain, teaching_score

from .api import int_in, load_skills, mastery_of
from .auth import admin_required, json_body, login_required
from .ledger import balance, has_quizzes, is_settled, paid_sessions, settle
from .models import (CreditEntry, ExchangeCycle, ExchangeCycleMember, LearningSession, QuizAttempt, Review,
                     SessionMastery, Skill, SkillOffered, db)

bp = Blueprint("sessions", __name__, url_prefix="/api")

MAX_SESSION_HOURS = 4
OUTCOMES = ("completed", "no_show_learner", "no_show_teacher", "no_show_both")


def utc_now():
    """Naive UTC, which is what the database hands back."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def confirmed_sessions(**filters):
    """Sessions both people agreed took place: these count as learning hours."""
    return (LearningSession.query
            .filter_by(status="completed", learner_confirmed=True, teacher_confirmed=True, **filters)
            .order_by(LearningSession.starts_at, LearningSession.id))


def topic_state(user_id, skill_id, tree, mastery):
    """Hours and the graduation / stuck rules for one learner in one topic."""
    skill = db.session.get(Skill, skill_id)
    sessions = confirmed_sessions(learner_id=user_id, skill_id=skill_id).all()
    hours = sum(s.hours for s in sessions)
    snapshots = [db.session.get(SessionMastery, s.id) for s in sessions]
    history = [(m.before, m.after) for m in snapshots if m and m.after is not None]
    graduated = mastery.get(skill_id, 0.0) >= MASTERED
    stuck = not graduated and is_stuck(hours, skill.difficulty, history)
    weak = sorted(tree.missing(skill_id, mastery), key=lambda p: mastery.get(p, 0.0)) if stuck else []
    return dict(skill=skill_id, hours_learned=hours, expected_hours=expected_hours(skill.difficulty),
                hours_taught=sum(s.hours for s in confirmed_sessions(teacher_id=user_id, skill_id=skill_id)),
                graduated=graduated, stuck=stuck, weak_prerequisites=weak)


def session_gain(s):
    """Learning gain in one session, from the learner's pre- and post-quiz."""
    correct = {"pre": [], "post": []}
    for a in QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id):
        correct[a.kind].append(a.correct)
    return learning_gain(correct["pre"], correct["post"])


def teaching_record(teacher_id, skill_id):
    """A teacher's score in one topic, over the sessions that were agreed, quizzed and settled."""
    gains = [session_gain(s) for s in paid_sessions(teacher_id=teacher_id, skill_id=skill_id)]
    return dict(skill=skill_id, sessions=len(gains), score=teaching_score(gains), scored=len(gains) >= MIN_SESSIONS)


def booking_block(learner_id, skill_id):
    """Why this learner may not book the topic, or None. Stuck learners unlock by passing the weakest
    prerequisite; with no weak prerequisite there is nothing to pass, so they are not locked."""
    state = topic_state(learner_id, skill_id, load_skills()[1], mastery_of(learner_id))
    if state["graduated"]:
        return "you've mastered this topic: teach it to earn credits"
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
    return sum(s.hours * SPEND_PER_HOUR for s in open_sessions if not is_settled(s.id))


def session_json(s):
    return dict(id=s.id, learner_id=s.learner_id, teacher_id=s.teacher_id, skill=s.skill_id,
                starts_at=s.starts_at.isoformat() + "Z", hours=s.hours, status=s.status,
                learner_confirmed=s.learner_confirmed, teacher_confirmed=s.teacher_confirmed,
                swap=s.cycle_id is not None, settled=is_settled(s.id))


def locked_session(session_id):
    """The session, its row locked until commit, so two requests can't both settle it.

    SQLite ignores the lock: there, writing already blocks every other writer.
    """
    return db.session.get(LearningSession, session_id, with_for_update=True)


def own_session(session_id):
    s = locked_session(session_id)
    if s is None or g.user.id not in (s.learner_id, s.teacher_id):
        abort(404, "no such session")
    return s


def finish(s):
    """Settle an agreed session and record the learner's mastery after it.

    M4 calls this again when a post-quiz arrives after both people confirmed.
    """
    snapshot = db.session.get(SessionMastery, s.id)
    if snapshot and s.status == "completed" and has_quizzes(s):  # unquizzed sessions say nothing about mastery
        snapshot.after = mastery_of(s.learner_id).get(s.skill_id, 0.0)
    return settle(s)


@bp.get("/credits")
@login_required
def credits():
    entries = CreditEntry.query.filter_by(user_id=g.user.id).order_by(CreditEntry.id)
    return jsonify(balance=balance(g.user.id), committed=committed_credits(g.user.id),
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
    mine = LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))
    return jsonify([session_json(s) for s in mine.order_by(LearningSession.starts_at)])


@bp.post("/sessions")
@login_required
def book_session():
    """The learner books a teacher who lists the skill. starts_at is ISO 8601 (UTC if no offset)."""
    data = json_body()
    uid = g.user.id
    teacher_id, skill_id, hours = data.get("teacher_id"), data.get("skill"), data.get("hours")
    if not isinstance(teacher_id, int) or not isinstance(skill_id, str) or teacher_id == uid:
        abort(400, "choose another person as teacher, and a skill")
    if (not db.session.get(SkillOffered, (teacher_id, skill_id))
            or mastery_of(teacher_id).get(skill_id, 0.0) < MASTERED):
        abort(400, "that person doesn't teach this skill")
    # half-hour steps keep credit sums exact
    if (not isinstance(hours, (int, float)) or isinstance(hours, bool)
            or not 0 < hours <= MAX_SESSION_HOURS or hours * 2 % 1):
        abort(400, f"hours must be in half-hour steps, up to {MAX_SESSION_HOURS}")
    try:
        starts_at = datetime.fromisoformat(str(data.get("starts_at")).replace("Z", "+00:00"))
    except ValueError:
        abort(400, "starts_at must be an ISO 8601 date and time")
    if starts_at.tzinfo:
        starts_at = starts_at.astimezone(timezone.utc).replace(tzinfo=None)
    if starts_at <= utc_now():
        abort(400, "starts_at must be in the future")
    reason = booking_block(uid, skill_id)
    if reason:
        abort(409, reason)
    swap = active_swap(teacher_id, uid, skill_id)  # fixed at booking, so cancelling later changes nothing
    # ponytail: like the credit check, two simultaneous bookings could both pass; lock the learner if it matters
    if swap and not swap_is_free(*swap_hours(uid, teacher_id), hours):
        swap = None  # too far ahead: paid like any other session
    if swap is None and balance(uid) - committed_credits(uid) < hours * SPEND_PER_HOUR:
        abort(409, "not enough credits")

    s = LearningSession(learner_id=uid, teacher_id=teacher_id, skill_id=skill_id,
                        starts_at=starts_at, hours=float(hours), cycle_id=swap)
    db.session.add(s)
    db.session.flush()
    db.session.add(SessionMastery(session_id=s.id, before=mastery_of(uid).get(skill_id, 0.0)))
    db.session.commit()
    return jsonify(session_json(s)), 201


@bp.post("/sessions/<int:session_id>/confirm")
@login_required
def confirm_session(session_id):
    """Each person says what happened; credits move only when both say the same.

    The learner may add a 1-5 rating. Disagreements stay open for an admin.
    """
    data = json_body()
    s = own_session(session_id)
    outcome = data.get("outcome")
    if outcome not in OUTCOMES:
        abort(400, f"outcome must be one of {', '.join(OUTCOMES)}")
    if s.status == "cancelled" or is_settled(s.id):
        abort(409, "this session is closed")
    if s.starts_at > utc_now():
        abort(409, "this session hasn't started yet")
    is_learner = g.user.id == s.learner_id
    other_confirmed = s.teacher_confirmed if is_learner else s.learner_confirmed
    if other_confirmed and s.status != outcome:
        abort(409, "the other person reported something different: ask an admin to resolve it")

    if data.get("rating") is not None:
        if not is_learner:
            abort(400, "only the learner can rate a session")
        db.session.merge(Review(session_id=s.id, rating=int_in(data["rating"], 1, 5, "rating")))
    s.status = outcome
    if is_learner:
        s.learner_confirmed = True
    else:
        s.teacher_confirmed = True
    db.session.flush()
    db.session.refresh(s)
    result = finish(s) if s.learner_confirmed and s.teacher_confirmed else "waiting"
    db.session.commit()
    return jsonify(dict(session_json(s), result=result))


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
    result = finish(s) if outcome != "cancelled" else "cancelled"
    db.session.commit()
    return jsonify(dict(session_json(s), result=result))
