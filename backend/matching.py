"""Matching endpoints (M7): ranked teachers for each learning goal, and match requests.

The rules are in core/matching.py. A request only records that two people agreed: booking it is in
sessions.py. Accepted requests running both ways form a swap (a two-person ExchangeCycle): sessions booked
under it move no credits.
"""
from flask import Blueprint, abort, g, jsonify

from core.credits import SWAP_MAX_GAP_HOURS
from core.matching import (MIN_RATINGS, availability_overlap, eligible, goal_fit, is_beginner, level_fit,
                           match_score, rating_factor, reliability, teaching_factor, top_reasons)

from .api import mastery_of
from .auth import json_body, login_required
from .models import (ExchangeCycle, ExchangeCycleMember, LearningGoal, LearningSession, MatchRequest, Skill,
                     SkillOffered, UserLanguage, account_of, db, locked, now, passed_teaching)
from .notifications import notify
from .pricing import quote
from .safety import blocked, name_of
from .sessions import (OUTCOMES, active_swap, booking_block, cancel_upcoming, confirmed_sessions, end_cycle,
                       ratings_of, shown_streak,
                       slots_of, teaching_record)

bp = Blueprint("matching", __name__, url_prefix="/api")

OPEN = ("pending", "accepted")
ATTENDED = ("completed", "no_show_learner")  # outcomes in which the teacher turned up


def languages_of(user_id):
    return {l.language for l in UserLanguage.query.filter_by(user_id=user_id)}


def fits(teacher_id, learner_id, skill_id):
    """The hard filters for one pair, apart from the learner's own block (booking_block).

    Every way of pairing two people goes through here (matches, requests, cycles, study plan peers),
    so this is where a block keeps them apart.
    """
    return (teacher_id != learner_id and not blocked(teacher_id, learner_id)
            and db.session.get(SkillOffered, (teacher_id, skill_id)) is not None
            and passed_teaching(teacher_id, skill_id)
            # teacher accounts learn only from other teacher accounts; students may learn from either
            and (account_of(learner_id) is None or account_of(teacher_id) is not None)
            and eligible(mastery_of(teacher_id).get(skill_id, 0.0), mastery_of(learner_id).get(skill_id, 0.0),
                         languages_of(teacher_id), languages_of(learner_id)))


def reliability_of(teacher_id):
    """Attendance over the sessions they were booked to teach and both sides agreed on, and how many."""
    agreed = LearningSession.query.filter_by(teacher_id=teacher_id, learner_confirmed=True, teacher_confirmed=True)
    statuses = [s.status for s in agreed if s.status in OUTCOMES]
    return reliability(sum(s in ATTENDED for s in statuses), len(statuses)), len(statuses)


def mutual_skills(user_id, other_id):
    """Skills the other person wants that this user could teach them: a mutual match if not empty."""
    return sorted(x.skill_id for x in LearningGoal.query.filter_by(user_id=other_id)
                  if fits(user_id, other_id, x.skill_id) and not booking_block(other_id, x.skill_id))


def ranked_teachers(learner_id, goal):
    """Teachers passing the hard filters for one goal, best score first."""
    skill_id = goal.skill_id
    hours = sum(s.hours for s in confirmed_sessions(learner_id=learner_id, skill_id=skill_id))
    beginner = is_beginner(hours, db.session.get(Skill, skill_id).difficulty)
    learner_mastery = mastery_of(learner_id).get(skill_id, 0.0)
    learner_slots = slots_of(learner_id)
    teachers = []
    # ponytail: several queries per candidate; load them in one pass if a campus makes this slow
    for offer in SkillOffered.query.filter_by(skill_id=skill_id):
        uid = offer.user_id
        if not fits(uid, learner_id, skill_id):
            continue
        teacher_mastery = mastery_of(uid)[skill_id]
        attendance, taught = reliability_of(uid)
        record = teaching_record(uid, skill_id)
        ratings = ratings_of(uid)
        rated = len(ratings) >= MIN_RATINGS
        factors = dict(teaching=teaching_factor(record["score"], record["scored"]),
                       level_fit=level_fit(teacher_mastery, learner_mastery), reliability=attendance,
                       availability=availability_overlap(learner_slots, slots_of(uid)),
                       goal_fit=goal_fit(teacher_mastery, goal.target_level), rating=rating_factor(ratings))
        # a factor with no history behind it (or learners who didn't improve) still scores, but is no reason
        unproven = {"reliability": not taught, "teaching": not (record["scored"] and record["score"] > 0),
                    "rating": not (rated and sum(ratings) / len(ratings) > 3)}
        shown = {k: v for k, v in factors.items() if not unproven.get(k)}
        # factor values stay on the server: they would reveal the teacher's mastery
        teachers.append(dict(teacher_id=uid, name=name_of(uid), account=account_of(uid),
                             price=quote(uid, learner_id, skill_id), score=round(match_score(factors, beginner)),
                             reasons=top_reasons(shown, beginner), mutual=mutual_skills(learner_id, uid),
                             rating=round(sum(ratings) / len(ratings), 1) if rated else None,
                             rating_count=len(ratings) if rated else 0,
                             streak=shown_streak(uid)))  # 0 unless the teacher shares it
    return sorted(teachers, key=lambda t: (-t["score"], t["teacher_id"]))


@bp.get("/matches")
@login_required
def matches():
    """For each of the user's learning goals: why they can't book it, or the ranked teachers."""
    result = []
    for goal in LearningGoal.query.filter_by(user_id=g.user.id).order_by(LearningGoal.skill_id):
        blocked = booking_block(g.user.id, goal.skill_id)
        result.append(dict(skill=goal.skill_id, blocked=blocked,
                           teachers=[] if blocked else ranked_teachers(g.user.id, goal)))
    return jsonify(result)


def still_matches(teacher_id, learner_id, skill_id):
    return bool(db.session.get(LearningGoal, (learner_id, skill_id)) and fits(teacher_id, learner_id, skill_id)
                and not booking_block(learner_id, skill_id))


def check_still_matches(teacher_id, learner_id, skill_id):
    if not still_matches(teacher_id, learner_id, skill_id):
        abort(409, "this is no longer a match")


def swap_partner(r):
    """An accepted request running the other way that still matches: with r, the two make a swap."""
    back = MatchRequest.query.filter_by(learner_id=r.teacher_id, teacher_id=r.learner_id, status="accepted")
    return next((x for x in back if still_matches(x.teacher_id, x.learner_id, x.skill_id)), None)


def form_swap(r):
    """Record a swap if accepting r made the two requests run both ways."""
    back = swap_partner(r)
    if back is None:
        return
    # ponytail: two people accepting each other in the same instant could miss this; re-accepting fixes it
    cycle = ExchangeCycle(status="active", expires_at=now())
    db.session.add(cycle)
    db.session.flush()
    db.session.add_all(ExchangeCycleMember(cycle_id=cycle.id, user_id=x.teacher_id, teaches_user_id=x.learner_id,
                                           skill_id=x.skill_id, accepted=True) for x in (r, back))


def dissolve_swaps(r):
    """End the swaps a cancelled request belonged to, with the free sessions still to come under them."""
    while cycle_id := active_swap(r.teacher_id, r.learner_id, r.skill_id):
        end_cycle(db.session.get(ExchangeCycle, cycle_id), g.user.id)


def swap_state(r):
    """"active": sessions cost no credits. "on_accept": accepting this request would make it so."""
    if r.status == "accepted" and active_swap(r.teacher_id, r.learner_id, r.skill_id):
        return "active"
    return "on_accept" if r.status == "pending" and swap_partner(r) else None


def request_json(r):
    other = r.teacher_id if r.learner_id == g.user.id else r.learner_id
    # mutual: what the teacher wants that the learner could teach back, whoever is looking
    return dict(id=r.id, learner_id=r.learner_id, teacher_id=r.teacher_id, skill=r.skill_id, status=r.status,
                name=name_of(other), account=account_of(other), swap=swap_state(r), swap_gap=SWAP_MAX_GAP_HOURS,
                mutual=mutual_skills(r.learner_id, r.teacher_id) if r.status in OPEN else [])


@bp.get("/match-requests")
@login_required
def list_requests():
    """Requests the user sent or received, newest first."""
    uid = g.user.id
    mine = MatchRequest.query.filter((MatchRequest.learner_id == uid) | (MatchRequest.teacher_id == uid))
    return jsonify([request_json(r) for r in mine.order_by(MatchRequest.id.desc())])


@bp.post("/match-requests")
@login_required
def send_request():
    """A learner asks a matching teacher for one of their goal skills."""
    data = json_body()
    teacher_id, skill_id = data.get("teacher_id"), data.get("skill")
    if not isinstance(teacher_id, int) or not isinstance(skill_id, str):
        abort(400, "choose a teacher and a skill")
    check_still_matches(teacher_id, g.user.id, skill_id)  # also rejects yourself
    same = MatchRequest.query.filter_by(learner_id=g.user.id, teacher_id=teacher_id, skill_id=skill_id)
    # ponytail: two simultaneous sends could both get in; a partial unique index would stop that
    if same.filter(MatchRequest.status.in_(OPEN)).first():
        abort(409, "you already have an open request with this teacher")
    r = MatchRequest(learner_id=g.user.id, teacher_id=teacher_id, skill_id=skill_id)
    db.session.add(r)
    notify(teacher_id, "request", g.user.id, skill=skill_id)
    db.session.commit()
    return jsonify(request_json(r)), 201


@bp.post("/match-requests/<int:request_id>/<any(accept, decline, cancel):action>")
@login_required
def answer_request(request_id, action):
    """The teacher accepts or declines a pending request. The learner may cancel it while pending;
    either person may cancel once it is accepted."""
    uid = g.user.id
    r = locked(MatchRequest, request_id)
    if r is None or uid not in (r.learner_id, r.teacher_id):
        abort(404, "no such request")
    if action == "cancel":
        allowed = r.status == "accepted" or (r.status == "pending" and uid == r.learner_id)
    else:
        allowed = r.status == "pending" and uid == r.teacher_id
    if not allowed:
        abort(409, f"you can't {action} this request")
    if action == "accept":
        check_still_matches(r.teacher_id, r.learner_id, r.skill_id)
    was_accepted = r.status == "accepted"
    r.status = dict(accept="accepted", decline="declined", cancel="cancelled")[action]
    if action == "accept":
        form_swap(r)
    elif was_accepted:
        dissolve_swaps(r)
        cancel_upcoming(uid, LearningSession.learner_id == r.learner_id,
                        LearningSession.teacher_id == r.teacher_id, LearningSession.skill_id == r.skill_id)
    notify(r.teacher_id if uid == r.learner_id else r.learner_id, f"request_{r.status}", uid, skill=r.skill_id)
    db.session.commit()
    return jsonify(request_json(r))
