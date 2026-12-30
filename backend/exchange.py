"""Exchange cycle endpoints (M8): propose 2- and 3-person cycles, accept them, drop out.

The selection rules are in core/exchange.py. `flask --app backend form-cycles` runs them over everyone who
isn't already in a cycle. A swap formed from match requests (matching.py) is the same kind of cycle, already
active. Sessions booked under an active cycle move no credits, within the gap limit (booking.py).
"""
from datetime import timedelta

from flask import Blueprint, abort, g, jsonify

from core.credits import SWAP_MAX_GAP_HOURS
from core.exchange import ACCEPT_HOURS, select_cycles

from .auth import login_required
from .booking import slots_of
from .matching import ranked_teachers, still_matches
from .models import ExchangeCycle, ExchangeCycleMember, LearningGoal, db, locked, utc_now
from .notifications import notify
from .progress import booking_block
from .safety import name_of
from .sessions import end_cycle

bp = Blueprint("exchange", __name__, url_prefix="/api")

OPEN = ("proposed", "active")


def members_of(cycle_id):
    return ExchangeCycleMember.query.filter_by(cycle_id=cycle_id).all()


def open_memberships():
    """Places in active cycles and in proposals that can still be accepted, whether or not upkeep.py has closed the
    expired ones yet."""
    return (ExchangeCycleMember.query.join(ExchangeCycle, ExchangeCycle.id == ExchangeCycleMember.cycle_id)
            .filter(ExchangeCycle.status.in_(OPEN),
                    (ExchangeCycle.status == "active") | (ExchangeCycle.expires_at >= utc_now())))


def expire_proposals():
    """Dissolve proposals that not everyone accepted in time."""
    ExchangeCycle.query.filter(ExchangeCycle.status == "proposed",
                               ExchangeCycle.expires_at < utc_now()).update({"status": "dissolved"})


def candidate_edges():
    """(teacher, learner) -> (match score, skill), for people in no open cycle.

    The teacher passes the matching hard filters for a skill the learner wants and they share a free slot:
    each teaching pair schedules on its own, so no slot has to suit the whole cycle.
    """
    # ponytail: reuses the per-learner search, many queries per pair; load in one pass if form-cycles gets slow
    taken = {m.user_id for m in open_memberships()}
    edges = {}
    for goal in LearningGoal.query.order_by(LearningGoal.user_id, LearningGoal.skill_id):
        learner = goal.user_id
        if learner in taken or booking_block(learner, goal.skill_id):
            continue
        free = slots_of(learner)
        for t in ranked_teachers(learner, goal):
            pair = (t["teacher_id"], learner)
            if pair[0] not in taken and free & slots_of(pair[0]) and t["score"] > edges.get(pair, (-1,))[0]:
                edges[pair] = t["score"], goal.skill_id
    return edges


def form_cycles():
    """Propose cycles by greedy selection. Returns how many."""
    expire_proposals()
    edges = candidate_edges()
    # ponytail: a declined, expired or ended cycle is never proposed again; add a cool-off if pools run dry
    rejected = {frozenset((m.user_id, m.teaches_user_id) for m in members_of(c.id))
                for c in ExchangeCycle.query.filter_by(status="dissolved")}
    chosen = select_cycles({pair: score for pair, (score, _) in edges.items()}, rejected)
    for members in chosen:
        cycle = ExchangeCycle(expires_at=utc_now() + timedelta(hours=ACCEPT_HOURS))
        db.session.add(cycle)
        db.session.flush()
        db.session.add_all(
            ExchangeCycleMember(cycle_id=cycle.id, user_id=teacher, teaches_user_id=learner,
                                skill_id=edges[teacher, learner][1])
            for teacher, learner in zip(members, members[1:] + members[:1]))
        for teacher, learner in zip(members, members[1:] + members[:1]):
            notify(teacher, "cycle_invite", learner, skill=edges[teacher, learner][1])
    db.session.commit()
    return len(chosen)


def cycle_json(cycle):
    """The cycle as the signed-in member sees it, their own teaching first."""
    uid = g.user.id
    by_teacher = {m.user_id: m for m in members_of(cycle.id)}
    ordered = [by_teacher[uid]]
    while len(ordered) < len(by_teacher):
        ordered.append(by_teacher[ordered[-1].teaches_user_id])
    steps = []
    for m in ordered:
        mine = uid in (m.user_id, m.teaches_user_id)
        # shared free times are shown only to the two people who have to meet
        times = sorted(slots_of(m.user_id) & slots_of(m.teaches_user_id)) if mine else []
        steps.append(dict(teacher_id=m.user_id, teacher=name_of(m.user_id), learner_id=m.teaches_user_id,
                          learner=name_of(m.teaches_user_id), skill=m.skill_id, accepted=m.accepted,
                          times=[f"{day}-{hour}" for day, hour in times]))
    return dict(id=cycle.id, status=cycle.status, expires_at=cycle.expires_at.isoformat() + "Z",
                swap_gap=SWAP_MAX_GAP_HOURS, accepted=by_teacher[uid].accepted, steps=steps)


@bp.get("/cycles")
@login_required
def list_cycles():
    """The user's proposed and active cycles, newest first."""
    ids = [m.cycle_id for m in open_memberships().filter(ExchangeCycleMember.user_id == g.user.id)]
    cycles = ExchangeCycle.query.filter(ExchangeCycle.id.in_(ids)).order_by(ExchangeCycle.id.desc())
    return jsonify([cycle_json(c) for c in cycles])


@bp.post("/cycles/<int:cycle_id>/<any(accept, leave):action>")
@login_required
def answer_cycle(cycle_id, action):
    """Accept a proposal, or leave: declining and dropping out both dissolve the whole cycle. The others
    are back to one-way matches paid with credits, and the free sessions still to come are cancelled."""
    expire_proposals()
    db.session.commit()
    cycle = locked(ExchangeCycle, cycle_id)  # one answer at a time
    members = members_of(cycle_id)
    mine = next((m for m in members if m.user_id == g.user.id), None)
    if cycle is None or mine is None:
        abort(404, "no such swap")
    if cycle.status not in OPEN:
        abort(409, "this swap has ended")
    if action == "leave":
        end_cycle(cycle, g.user.id)
    elif cycle.status != "proposed" or mine.accepted:
        abort(409, "you have already accepted")
    elif not all(still_matches(m.user_id, m.teaches_user_id, m.skill_id) for m in members):
        end_cycle(cycle, g.user.id)
        db.session.commit()
        abort(409, "this is no longer a match")
    else:
        mine.accepted = True
        if all(m.accepted for m in members):
            cycle.status = "active"
    db.session.commit()
    return jsonify(cycle_json(cycle))
