"""A booked session's life (M10): where it meets, exam mode, confirming and reviewing it, settling its credits (M5),
calling it off, and an admin's rulings.

Booking is in booking.py; what sessions add up to is in progress.py.
"""
from datetime import timedelta

from flask import Blueprint, abort, g, jsonify

from core.credits import MASTERY_BONUS
from core.skill_tree import MASTERED

from .api import int_in
from .auth import admin_required, json_body, login_required
from .ledger import (balance, committed_credits, has_quizzes, is_refunded, is_settled, quizzes_overdue, settle,
                     starter_due)
from .models import (CreditEntry, ExchangeCycleMember, GroupSession, LearningSession, Quiz, QuizAttempt,
                     Review, SessionAnswer, SessionPrice, db, locked, utc_now)
from .notifications import notify, notify_session
from .progress import record_after, starting_points
from .safety import blocked, name_of

bp = Blueprint("sessions", __name__, url_prefix="/api")

MAX_LOCATION, MAX_COMMENT = 200, 1000
JOIN_EARLY = timedelta(minutes=30)
# a session starting this soon after the last one is joined first and rated later
BACK_TO_BACK = timedelta(hours=1)
OUTCOMES = ("completed", "no_show_learner", "no_show_teacher", "no_show_both")


def cancel_upcoming(by, *where):
    """Call off the matching sessions that haven't started, and tell everyone in them but `by`, without a
    reason. Reserved credits are freed. The caller commits."""
    for s in LearningSession.query.filter(LearningSession.status == "scheduled", LearningSession.started_at.is_(None),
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
    return (s.status != "scheduled" or s.began_at <= utc_now()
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


def must_rate_first(s):
    """Whether this user is the learner, can join now, and has an earlier session to answer for first.
    Sessions in the same back-to-back run as this one can wait until the run is over."""
    now = utc_now()
    if not (g.user.id == s.learner_id and s.status == "scheduled" and s.starts_at - JOIN_EARLY <= now < s.ends_at):
        return False
    rows = LearningSession.query.filter(LearningSession.learner_id == s.learner_id, LearningSession.id != s.id,
                                        LearningSession.status != "cancelled", LearningSession.starts_at < s.starts_at)
    run_starts = s.starts_at
    for p in sorted((p for p in rows if p.ends_at <= now), key=lambda p: p.ends_at, reverse=True):
        if run_starts - p.ends_at <= BACK_TO_BACK:
            run_starts = min(run_starts, p.starts_at)
        elif answer_of(p, p.learner_id, p.learner_confirmed) is None and not is_settled(p.id):
            return True
    return False


def session_json(s):
    return dict(learner_answer=answer_of(s, s.learner_id, s.learner_confirmed),
                teacher_answer=answer_of(s, s.teacher_id, s.teacher_confirmed),
                id=s.id, learner_id=s.learner_id, teacher_id=s.teacher_id, skill=s.skill_id,
                learner=name_of(s.learner_id), teacher=name_of(s.teacher_id),
                starts_at=s.starts_at.isoformat() + "Z", hours=s.hours, mode=s.mode, location=s.location,
                status=s.status, learner_confirmed=s.learner_confirmed, teacher_confirmed=s.teacher_confirmed,
                swap=s.cycle_id is not None, price=price_json(s), group=s.group_id is not None, quiz_scores=quiz_scores(s) if g.user.id == s.teacher_id else None, settled=is_settled(s.id), refunded=is_refunded(s.id), review=review_json(s),
                exam=s.exam, exam_locked=exam_locked(s),
                began_at=s.began_at.isoformat() + "Z", quiz_opens_at=s.quiz_opens_at.isoformat() + "Z",
                ends_at=s.ends_at.isoformat() + "Z", quiz_minutes=s.quiz_time.total_seconds() / 60,
                learner_joined=s.learner_joined_at is not None, teacher_joined=s.teacher_joined_at is not None,
                end_asked_by=s.end_asked_by,
                rate_first=must_rate_first(s))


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
    if (db.session.get(SessionPrice, s.id) is None or s.mastery_after is None
            or not starting_points(s.learner_id, s.skill_id)[s.id] < MASTERED <= s.mastery_after):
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
    # unquizzed sessions say nothing about mastery
    if s.mastery_after is None and s.status == "completed" and has_quizzes(s):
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


def settle_overdue():
    """Pay for agreed sessions whose quizzes are overdue (upkeep.py). """
    waiting = LearningSession.query.filter(
        LearningSession.status == "completed", LearningSession.learner_confirmed, LearningSession.teacher_confirmed,
        LearningSession.id.not_in(db.select(CreditEntry.session_id).where(CreditEntry.session_id.is_not(None))))
    for session_id in [s.id for s in waiting if has_quizzes(s) or quizzes_overdue(s)]:
        finish(locked_session(session_id))
        db.session.commit()


@bp.get("/credits")
@login_required
def credits():
    entries = CreditEntry.query.filter_by(user_id=g.user.id).order_by(CreditEntry.id)
    return jsonify(balance=balance(g.user.id), committed=committed_credits(g.user.id),
                   starter_due=starter_due(g.user.id),
                   entries=[dict(amount=e.amount, reason=e.reason, session_id=e.session_id,
                                 at=e.created_at.isoformat() + "Z") for e in entries])


@bp.get("/sessions")
@login_required
def list_sessions():
    uid = g.user.id
    mine = LearningSession.query.filter(
        (LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))
    return jsonify([session_json(s) for s in mine.order_by(LearningSession.starts_at)])


def meeting_place(location, mode):
    """The meeting link or place as it is stored, or a 400."""
    if not isinstance(location, str) or len(location.strip()) > MAX_LOCATION:
        abort(400, f"location must be at most {MAX_LOCATION} characters")
    location = location.strip()
    if mode == "in_person" and not location:
        abort(400, "say where you will meet")
    return location


@bp.post("/sessions/<int:session_id>/cancel")
@login_required
def cancel_session(session_id):
    """Either person may call off a session that hasn't started; reserved credits are freed."""
    s = own_session(session_id)
    if s.status != "scheduled" or s.began_at <= utc_now():
        abort(409, "only a session that hasn't started can be cancelled")
    s.status = "cancelled"
    notify_session(s.teacher_id if g.user.id == s.learner_id else s.learner_id, "session_cancelled", s)
    db.session.commit()
    return jsonify(session_json(s))


def start_early(s):
    """A 1-to-1 session starts before its time once both are in and the pre-quiz is done (starting closes it),
    unless either of them is still in another session: only one runs at a time."""
    now = utc_now()
    if (s.group_id or s.started_at or s.status != "scheduled" or now >= s.starts_at
            or not (s.learner_joined_at and s.teacher_joined_at)
            or not QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="pre").first()):
        return
    people = (s.learner_id, s.teacher_id)
    others = LearningSession.query.filter(
        LearningSession.id != s.id, LearningSession.status == "scheduled",
        LearningSession.learner_id.in_(people) | LearningSession.teacher_id.in_(people))
    if not any(o.began_at <= now < o.ends_at for o in others):
        s.started_at = now


@bp.post("/sessions/<int:session_id>/join")
@login_required
def join_session(session_id):
    """Either person, from 30 minutes before the start until the end. A group's host joins every seat at once."""
    from .groups import close_small_groups  # here, as groups imports this module

    close_small_groups()  # before the lock, as it commits
    s = own_session(session_id)
    now = utc_now()
    if s.status != "scheduled" or now >= s.ends_at:
        abort(409, "this session is closed")
    if now < s.starts_at - JOIN_EARLY:
        abort(409, "you can join from 30 minutes before the start")
    if must_rate_first(s):
        abort(409, "rate your last session before joining this one")
    if g.user.id == s.learner_id:
        s.learner_joined_at = s.learner_joined_at or now
    else:
        seats = LearningSession.query.filter_by(group_id=s.group_id, status="scheduled") if s.group_id else [s]
        for seat in seats:
            seat.teacher_joined_at = seat.teacher_joined_at or now
    start_early(s)
    db.session.commit()
    return jsonify(session_json(s))


@bp.post("/sessions/<int:session_id>/end")
@login_required
def end_session(session_id):
    """Finish teaching early, once both ask to. The post-quiz opens then, and the session ends when it is
    submitted or its time is up; with no pre-quiz there is no post-quiz, so it ends at once."""
    s = own_session(session_id)
    now = utc_now()
    if s.group_id:
        abort(409, "a group session runs to its scheduled end")
    if s.status != "scheduled" or not s.began_at <= now < min(s.quiz_opens_at, s.ends_at):
        abort(409, "only a session that is still being taught can be ended")
    if not (s.learner_joined_at and s.teacher_joined_at):
        abort(409, "both people must join before the session can be ended early")
    if s.end_asked_by in (None, g.user.id):
        s.end_asked_by = g.user.id
    elif QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="pre").first():
        s.teaching_ended_at = now
    else:
        s.ended_at = now
    db.session.commit()
    return jsonify(session_json(s))


@bp.put("/sessions/<int:session_id>/location")
@login_required
def set_location(session_id):
    """{location}: either person adds or changes the meeting link or place until the session ends, and the other is
    told. In a group only the host can, and it changes for every seat."""
    from .groups import move_group  # here, as groups imports this module

    s = own_session(session_id)
    if s.status != "scheduled" or s.ends_at <= utc_now():
        abort(409, "this session is closed")
    location = meeting_place(json_body().get("location"), s.mode)
    if s.group_id:
        if g.user.id != s.teacher_id:
            abort(403, "only the host can change where a group meets")
        move_group(db.session.get(GroupSession, s.group_id), location)
    elif location != s.location:
        s.location = location
        notify_session(s.teacher_id if g.user.id == s.learner_id else s.learner_id, "location", s)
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
    s.exam = on
    db.session.commit()
    return jsonify(session_json(s))


@bp.post("/sessions/<int:session_id>/confirm")
@login_required
def confirm_session(session_id):
    """Each person says what happened; credits move only when both say the same.

    With "completed" the learner must review: a 1-5 rating, which sets the teacher's credit multiplier, and
    written feedback. It must arrive before the session settles, so it travels with the confirmation.
    Disagreements stay open for an admin, with both answers kept.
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
    if s.ends_at > utc_now():
        abort(409, "this session hasn't ended yet")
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
        if not comment.strip():
            abort(400, "give a rating and a few words of feedback")
        db.session.merge(Review(session_id=s.id, rating=int_in(rating, 1, 5, "rating"), comment=comment.strip()))
    elif is_learner and outcome == "completed":
        abort(400, "give a rating and a few words of feedback")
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
