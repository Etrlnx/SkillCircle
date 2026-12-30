"""Matching endpoints (M7): ranked teachers for each learning goal, and match requests.

The rules are in core/matching.py. A request only records that two people agreed: booking it is in
booking.py. Accepted requests running both ways form a swap (a two-person ExchangeCycle): sessions booked
under it move no credits.
"""
from flask import Blueprint, abort, g, jsonify

from core.credits import SWAP_MAX_GAP_HOURS
from core.matching import (MIN_RATINGS, availability_overlap, eligible, goal_fit, is_beginner, level_fit,
                           match_score, rating_factor, reliability, teaching_factor, top_reasons)

from .api import masteries_of, mastery_of
from .auth import json_body, login_required
from .booking import active_swap, free_slots
from .models import (ExchangeCycle, ExchangeCycleMember, LearningGoal, LearningSession, MatchRequest, Skill,
                     SkillOffered, Suspension, Teacher, UserLanguage, account_of, accounts_of, db, locked, now,
                     teaching_passes)
from .notifications import notify
from .pricing import quotes
from .progress import (booking_block, confirmed_sessions, ratings_of, shown_streaks, teaching_records, topics_begun)
from .safety import blocks_among, name_of, names_of
from .sessions import OUTCOMES, cancel_upcoming, end_cycle

bp = Blueprint("matching", __name__, url_prefix="/api")

OPEN = ("pending", "accepted")
ATTENDED = ("completed", "no_show_learner")  # outcomes in which the teacher turned up


def languages_of(user_ids):
    """{user id: the languages they speak}."""
    spoken = {user_id: set() for user_id in user_ids}
    for row in UserLanguage.query.filter(UserLanguage.user_id.in_(spoken)):
        spoken[row.user_id].add(row.language)
    return spoken


def fitting(triples):
    """The (teacher, learner, skill) triples that pass the hard filters, apart from the learner's own block
    (booking_block). As many queries for a thousand triples as for one.

    Every way of pairing two people goes through here (matches, requests, cycles, study plan peers),
    so this is where a block keeps them apart and a suspended account is left out.
    """
    triples = set(triples)
    if not triples:
        return triples
    people = {user_id for teacher_id, learner_id, _ in triples for user_id in (teacher_id, learner_id)}
    apart = blocks_among(people)
    out = {s.user_id for s in Suspension.query.filter(Suspension.user_id.in_(people))}
    offered = {(o.user_id, o.skill_id) for o in SkillOffered.query.filter(SkillOffered.user_id.in_(people))}
    passed = teaching_passes(people)
    accounts = {t.user_id for t in Teacher.query.filter(Teacher.user_id.in_(people))}
    mastery, languages = masteries_of(people), languages_of(people)
    return {(t, l, k) for t, l, k in triples
            if t != l and frozenset((t, l)) not in apart and not {t, l} & out
            and (t, k) in offered and (t, k) in passed
            # teacher accounts learn only from other teacher accounts; students may learn from either
            and (l not in accounts or t in accounts)
            and eligible(mastery[t].get(k, 0.0), mastery[l].get(k, 0.0), languages[t], languages[l])}


def fits(teacher_id, learner_id, skill_id):
    """fitting for one pair and skill."""
    return bool(fitting([(teacher_id, learner_id, skill_id)]))


def attendance_of(teacher_ids):
    """{teacher id: (share attended, how many)} over the sessions they were booked to teach and both agreed on."""
    statuses = {t: [] for t in teacher_ids}
    rows = db.session.query(LearningSession.teacher_id, LearningSession.status).filter(
        LearningSession.teacher_id.in_(statuses), LearningSession.learner_confirmed,
        LearningSession.teacher_confirmed, LearningSession.status.in_(OUTCOMES))
    for teacher_id, status in rows:
        statuses[teacher_id].append(status)
    return {t: (reliability(sum(s in ATTENDED for s in seen), len(seen)), len(seen)) for t, seen in statuses.items()}


def mutual_skills(user_id, other_ids):
    """{other id: the skills they want that this user could teach them}: a mutual match if not empty."""
    wanted = [(user_id, x.user_id, x.skill_id) for x in LearningGoal.query.filter(LearningGoal.user_id.in_(other_ids))]
    found, begun = {other: [] for other in other_ids}, topics_begun(other_ids)
    # ponytail: booking_block costs several queries for each person already learning the skill; batch topic_state
    # if one teacher's matches ever hold hundreds of those
    for _, other, skill_id in sorted(fitting(wanted)):
        if (other, skill_id) not in begun or not booking_block(other, skill_id):
            found[other].append(skill_id)
    return found


def ranked_teachers(learner_id, goal):
    """Teachers passing the hard filters for one goal, best score first."""
    skill_id = goal.skill_id
    hours = sum(s.hours for s in confirmed_sessions(learner_id=learner_id, skill_id=skill_id))
    beginner = is_beginner(hours, db.session.get(Skill, skill_id).difficulty)
    learner_mastery = mastery_of(learner_id).get(skill_id, 0.0)
    offers = SkillOffered.query.filter_by(skill_id=skill_id)
    ids = [t for t, _, _ in fitting((offer.user_id, learner_id, skill_id) for offer in offers)]
    # everything about all of them at once: one query each per teacher would grow with the campus
    mastery, attendances, records = masteries_of(ids), attendance_of(ids), teaching_records(ids, skill_id)
    all_ratings, slots, names = ratings_of(ids), free_slots([learner_id, *ids]), names_of(ids)
    accounts, prices = accounts_of(ids), quotes(ids, learner_id, skill_id)
    mutual, streaks = mutual_skills(learner_id, ids), shown_streaks(ids)
    teachers = []
    for uid in ids:
        teacher_mastery, record, ratings = mastery[uid][skill_id], records[uid], all_ratings[uid]
        attendance, taught = attendances[uid]
        rated = len(ratings) >= MIN_RATINGS
        factors = dict(teaching=teaching_factor(record["score"], record["scored"]),
                       level_fit=level_fit(teacher_mastery, learner_mastery), reliability=attendance,
                       availability=availability_overlap(slots[learner_id], slots[uid]),
                       goal_fit=goal_fit(teacher_mastery, goal.target_level), rating=rating_factor(ratings))
        # a factor with no history behind it (or learners who didn't improve) still scores, but is no reason
        unproven = {"reliability": not taught, "teaching": not (record["scored"] and record["score"] > 0),
                    "rating": not (rated and sum(ratings) / len(ratings) > 3)}
        shown = {k: v for k, v in factors.items() if not unproven.get(k)}
        # factor values stay on the server: they would reveal the teacher's mastery
        teachers.append(dict(teacher_id=uid, name=names[uid], account=accounts.get(uid),
                             price=prices.get(uid), score=round(match_score(factors, beginner)),
                             reasons=top_reasons(shown, beginner), mutual=mutual[uid],
                             rating=round(sum(ratings) / len(ratings), 1) if rated else None,
                             rating_count=len(ratings) if rated else 0,
                             streak=streaks.get(uid, 0)))  # 0 unless the teacher shares it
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
                mutual=mutual_skills(r.learner_id, [r.teacher_id])[r.teacher_id] if r.status in OPEN else [])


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
