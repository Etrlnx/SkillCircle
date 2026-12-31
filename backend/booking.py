"""Booking a session (M10): who can be booked, when, and what it costs.

A session is booked from an accepted match request or an active cycle (M7, M8), in hours both people
marked as free. Those hours are campus time (IST), whatever zone the booking is sent from.
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, g, jsonify

from core.credits import SPEND_PER_HOUR, swap_is_free
from core.matching import free_hour, online_only, slots_covered
from core.pricing import round_half_up
from core.skill_tree import MASTERED

from .api import mastery_of
from .auth import json_body, login_required
from .ledger import balance, committed_credits, starter_left
from .models import (Availability, ExchangeCycle, ExchangeCycleMember, GroupSession, LearningSession, MatchRequest,
                     SessionPrice, SkillOffered, db, utc_now)
from .notifications import notify_session
from .pricing import quote
from .progress import CAMPUS_OFFSET, booking_block, confirmed_sessions
from .safety import blocked, name_of
from .sessions import meeting_place, session_json

bp = Blueprint("booking", __name__, url_prefix="/api")

MAX_SESSION_HOURS = 4
MODES = ("online", "in_person")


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


def free_slots(user_ids):
    """{user id: the (day, hour) half-hour slots they marked as free}."""
    slots = {user_id: set() for user_id in user_ids}
    for a in Availability.query.filter(Availability.user_id.in_(slots)):
        slots[a.user_id] |= free_hour(a.day, a.hour)
    return slots


def slots_of(user_id):
    """free_slots for one person."""
    return free_slots([user_id])[user_id]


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
    return (any(s.ends_at > starts_at for s in booked)
            or any(s.starts_at + timedelta(hours=s.hours) > starts_at for s in hosted))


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
    hours, mode = data.get("hours"), data.get("mode", "online")
    # half-hour steps keep credit sums exact
    if (not isinstance(hours, (int, float)) or isinstance(hours, bool)
            or not 0 < hours <= MAX_SESSION_HOURS or hours * 2 % 1):
        abort(400, f"hours must be in half-hour steps, up to {MAX_SESSION_HOURS}")
    if mode not in MODES:
        abort(400, f"mode must be one of {', '.join(MODES)}")
    location = meeting_place(data.get("location", ""), mode)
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
                        hours=float(hours), mode=mode, location=location, cycle_id=swap,
                        mastery_before=mastery_of(uid).get(skill_id, 0.0))
    db.session.add(s)
    db.session.flush()
    if price:  # locked now: later changes to rates, level or mastery leave it alone
        db.session.add(SessionPrice(session_id=s.id, level=price["level"], per_hour=price["per_hour"],
                                    total=total, discount=price["discount"]))
    notify_session(teacher_id, "booked", s)
    db.session.commit()
    return jsonify(session_json(s)), 201
