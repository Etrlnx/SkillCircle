"""Group sessions (docs/RULES.md "Group sessions"): a teacher account opens a class and students take seats in it.

Each seat is an ordinary session between that student and the teacher, so quizzes, confirming, credits, refunds
and help tickets work as for one-to-one. A group that has fewer than MIN_SEATS students at its start is off and
nobody is charged: upkeep.py decides that.
"""
from flask import Blueprint, abort, g, jsonify

from core.credits import SPEND_PER_HOUR
from core.matching import online_only, slots_covered
from core.pricing import round_half_up

from .api import mastery_of
from .auth import json_body, login_required
from .booking import clashes, slots_of, teaches, when_and_where
from .ledger import balance, committed_credits, starter_left
from .matching import languages_of
from .models import (GroupSeat, GroupSession, LearningSession, SessionMastery, SessionPrice, SkillOffered, Teacher,
                     db, locked, utc_now)
from .notifications import notify, notify_session
from .pricing import seat_quote
from .progress import CAMPUS_OFFSET, booking_block
from .safety import blocked, name_of
from .sessions import meeting_place

bp = Blueprint("groups", __name__, url_prefix="/api/groups")

MIN_SEATS, MAX_SEATS = 3, 8


def seats_of(group_id):
    """The group's sessions that are still on, one per student."""
    return (LearningSession.query.join(GroupSeat, GroupSeat.session_id == LearningSession.id)
            .filter(GroupSeat.group_id == group_id, LearningSession.status != "cancelled").all())


def call_off(group, kind):
    """Cancel the group and every seat in it, freeing the students' reserved credits. The caller commits."""
    group.status = "cancelled"
    for s in seats_of(group.id):
        s.status = "cancelled"
        notify(s.learner_id, kind, group.teacher_id, session_id=s.id, skill=s.skill_id,
               starts_at=s.starts_at.isoformat() + "Z")


def close_small_groups():
    """Decide every group that has reached its start: it runs, or too few joined and it is off."""
    due = db.session.query(GroupSession.id).filter(GroupSession.status == "open", GroupSession.starts_at <= utc_now())
    for (group_id,) in due.all():
        group = locked(GroupSession, group_id)
        if group.status != "open":
            continue
        if len(seats_of(group.id)) >= MIN_SEATS:
            group.status = "running"
        else:
            call_off(group, "group_off")
            notify(group.teacher_id, "group_off", group.teacher_id, skill=group.skill_id,
                   starts_at=group.starts_at.isoformat() + "Z")
        db.session.commit()


def move_group(group, location):
    """Change where the group meets, for every seat, and tell the students. The caller commits."""
    if location == group.location:
        return
    group.location = location
    for s in seats_of(group.id):
        s.location = location
        notify_session(s.learner_id, "location", s)


def share_language(user_id, other_id):
    spoken = languages_of([user_id, other_id])
    return bool(spoken[user_id] & spoken[other_id])


def group_json(group):
    seats = seats_of(group.id)
    mine = next((s for s in seats if s.learner_id == g.user.id), None)
    hosting = group.teacher_id == g.user.id
    return dict(id=group.id, teacher_id=group.teacher_id, teacher=name_of(group.teacher_id), skill=group.skill_id,
                starts_at=group.starts_at.isoformat() + "Z", hours=group.hours, mode=group.mode,
                # the meeting link or place is for those in the group
                location=group.location if hosting or mine else "",
                seats=group.seats, taken=len(seats), per_hour=group.per_hour,
                total=round_half_up(group.per_hour * group.hours), joined=mine is not None, hosting=hosting)


def groups_json():
    uid = g.user.id
    rows = (GroupSession.query.filter(GroupSession.status == "open", GroupSession.starts_at > utc_now())
            .order_by(GroupSession.starts_at, GroupSession.id))
    shown = [group_json(x) for x in rows if x.teacher_id == uid or not blocked(uid, x.teacher_id)]
    # as in matching, only teachers with a common language; a seat already taken stays in sight
    shown = [x for x in shown if x["hosting"] or x["joined"] or share_language(uid, x["teacher_id"])]
    hosts = db.session.get(Teacher, uid) is not None
    offered = [o.skill_id for o in SkillOffered.query.filter_by(user_id=uid)] if hosts else []
    skills = [dict(skill=k, per_hour=seat_quote(uid, k)["per_hour"]) for k in sorted(offered) if teaches(uid, k)]
    return jsonify(groups=shown, host_skills=skills, min_seats=MIN_SEATS, max_seats=MAX_SEATS)


@bp.get("")
@login_required
def list_groups():
    """The groups still to start, and what the user may host."""
    return groups_json()


@bp.post("")
@login_required
def open_group():
    """{skill, starts_at, hours, mode?, location?, seats}: a teacher account opens a class."""
    data = json_body()
    uid = g.user.id
    if db.session.get(Teacher, uid) is None:
        abort(403, "only teacher accounts can open a group session")
    skill_id, seats = data.get("skill"), data.get("seats")
    if not isinstance(skill_id, str) or not teaches(uid, skill_id):
        abort(400, "choose a skill you teach")
    if type(seats) is not int or not MIN_SEATS <= seats <= MAX_SEATS:
        abort(400, f"seats must be a whole number from {MIN_SEATS} to {MAX_SEATS}")
    hours, mode, location, starts_at = when_and_where(data)
    wanted = slots_covered(starts_at + CAMPUS_OFFSET, hours)
    if not wanted <= slots_of(uid):
        abort(409, "pick a time you marked as free")
    if mode == "in_person" and online_only(wanted):
        abort(400, "sessions from 20:00 to 06:00 are online only")
    locked(Teacher, uid)  # so two requests can't both take this time
    if clashes(uid, starts_at, hours):
        abort(409, "you already have a session then")
    price = seat_quote(uid, skill_id)  # locked now, the same for every seat
    db.session.add(GroupSession(teacher_id=uid, skill_id=skill_id, starts_at=starts_at, hours=float(hours),
                                mode=mode, location=location, seats=seats, level=price["level"],
                                per_hour=price["per_hour"]))
    db.session.commit()
    return groups_json(), 201


@bp.post("/<int:group_id>/join")
@login_required
def join_group(group_id):
    """Take a seat. The credits are reserved until the session settles, as for any booking."""
    uid = g.user.id
    group = locked(GroupSession, group_id)  # one at a time, so the last seat and the credits aren't taken twice
    if group is None or blocked(uid, group.teacher_id):
        abort(404, "no such group session")
    if group.status != "open" or group.starts_at <= utc_now():
        abort(409, "this group session is closed")
    if group.teacher_id == uid:
        abort(400, "you are hosting this group")
    if not teaches(group.teacher_id, group.skill_id):
        abort(409, "this group session is closed")
    if not share_language(uid, group.teacher_id):
        abort(409, "you and this teacher have no language in common")
    seats = seats_of(group.id)
    if any(s.learner_id == uid for s in seats):
        abort(409, "you already have a seat")
    if len(seats) >= group.seats:
        abort(409, "this group is full")
    reason = booking_block(uid, group.skill_id)
    if reason:
        abort(409, reason)
    if clashes(uid, group.starts_at, group.hours):
        abort(409, "you already have a session then")
    total = round_half_up(group.per_hour * group.hours)
    if balance(uid) - committed_credits(uid) < total + starter_left(uid) * SPEND_PER_HOUR:
        abort(409, "not enough credits: starter credits can't pay a teacher account")

    s = LearningSession(learner_id=uid, teacher_id=group.teacher_id, skill_id=group.skill_id,
                        starts_at=group.starts_at, hours=group.hours, mode=group.mode, location=group.location)
    db.session.add(s)
    db.session.flush()
    db.session.add_all([GroupSeat(session_id=s.id, group_id=group.id),
                        SessionMastery(session_id=s.id, before=mastery_of(uid).get(group.skill_id, 0.0)),
                        SessionPrice(session_id=s.id, level=group.level, per_hour=group.per_hour, total=total)])
    notify_session(group.teacher_id, "booked", s)
    db.session.commit()
    return groups_json(), 201


@bp.put("/<int:group_id>/location")
@login_required
def set_group_location(group_id):
    """{location}: the host adds or changes the meeting link or place before the start. Once it has started, they
    do it from any student's session."""
    group = locked(GroupSession, group_id)
    if group is None or group.teacher_id != g.user.id:
        abort(404, "no such group session")
    if group.status != "open" or group.starts_at <= utc_now():
        abort(409, "this group session is closed")
    move_group(group, meeting_place(json_body().get("location"), group.mode))
    db.session.commit()
    return groups_json()


@bp.post("/<int:group_id>/cancel")
@login_required
def cancel_group(group_id):
    """The host calls the whole group off before it starts. A student leaves by cancelling their session."""
    group = locked(GroupSession, group_id)
    if group is None or group.teacher_id != g.user.id:
        abort(404, "no such group session")
    if group.status != "open" or group.starts_at <= utc_now():
        abort(409, "only a session that hasn't started can be cancelled")
    call_off(group, "session_cancelled")
    db.session.commit()
    return groups_json()
