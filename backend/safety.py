"""Report and block (M10, README "Trust and safety"), and the admin's view of reports and users.

A block works both ways: the two are never matched, proposed to each other or booked together, can't send
each other anything, and what was still open between them ends.
"""
from flask import Blueprint, abort, g, jsonify

from .auth import admin_required, json_body, login_required
from .models import (Block, ExchangeCycle, ExchangeCycleMember, LearningSession, MatchRequest, Report, SkillOffered,
                     StudentProfile, User, db, utc_now)

bp = Blueprint("safety", __name__, url_prefix="/api")

MAX_REASON = 1000


def blocked(user_id, other_id):
    """Whether either of the two has blocked the other."""
    return (db.session.get(Block, (user_id, other_id)) is not None
            or db.session.get(Block, (other_id, user_id)) is not None)


def name_of(user_id):
    return db.session.get(StudentProfile, user_id).name


def can_see(user_id, other_id):
    """Whether this user can have come across the other: a listed teacher, or a request, session or
    cycle partner. Anyone else can't be reported or blocked, so ids can't be tried to read names."""
    def between(model):
        return (((model.learner_id == user_id) & (model.teacher_id == other_id))
                | ((model.learner_id == other_id) & (model.teacher_id == user_id)))

    return bool(SkillOffered.query.filter_by(user_id=other_id).first()
                or MatchRequest.query.filter(between(MatchRequest)).first()
                or LearningSession.query.filter(between(LearningSession)).first()
                or shared_cycles(user_id, other_id))


def shared_cycles(user_id, other_id):
    """Ids of the exchange cycles both people are or were in."""
    mine, theirs = ({m.cycle_id for m in ExchangeCycleMember.query.filter_by(user_id=u)}
                    for u in (user_id, other_id))
    return mine & theirs


def sever(user_id, other_id):
    """End what is still open between two people: requests, cycles and sessions that haven't started. A cycle
    takes its free sessions with it, the third member's too."""
    from .sessions import end_cycle  # here, as sessions imports this module

    def between(model):
        return (((model.learner_id == user_id) & (model.teacher_id == other_id))
                | ((model.learner_id == other_id) & (model.teacher_id == user_id)))

    for r in MatchRequest.query.filter(between(MatchRequest), MatchRequest.status.in_(("pending", "accepted"))):
        r.status = "cancelled"
    for s in LearningSession.query.filter(between(LearningSession), LearningSession.status == "scheduled",
                                          LearningSession.starts_at > utc_now()):
        s.status = "cancelled"
    for cycle_id in shared_cycles(user_id, other_id):
        cycle = db.session.get(ExchangeCycle, cycle_id)
        if cycle.status in ("proposed", "active"):
            end_cycle(cycle, user_id)


def chosen_person(data):
    """The user_id in a report or block request, checked."""
    other = data.get("user_id")
    if not isinstance(other, int) or isinstance(other, bool) or other == g.user.id:
        abort(400, "choose another person")
    if not can_see(g.user.id, other):
        abort(404, "no such person")
    return other


@bp.post("/reports")
@login_required
def report():
    """Tell the admins about someone: {user_id, reason}. The person reported is not told."""
    data = json_body()
    other, reason = chosen_person(data), data.get("reason")
    if not isinstance(reason, str) or not 0 < len(reason.strip()) <= MAX_REASON:
        abort(400, f"say what happened, in at most {MAX_REASON} characters")
    db.session.add(Report(reporter_id=g.user.id, reported_id=other, reason=reason.strip()))
    db.session.commit()
    return jsonify(ok=True), 201


@bp.get("/blocks")
@login_required
def list_blocks():
    """The people this user has blocked (not those who have blocked them)."""
    rows = Block.query.filter_by(blocker_id=g.user.id).order_by(Block.blocked_id)
    return jsonify([dict(user_id=b.blocked_id, name=name_of(b.blocked_id)) for b in rows])


@bp.post("/blocks")
@login_required
def block():
    """Block someone: {user_id}."""
    other = chosen_person(json_body())
    db.session.merge(Block(blocker_id=g.user.id, blocked_id=other))
    sever(g.user.id, other)
    db.session.commit()
    return jsonify(ok=True), 201


@bp.delete("/blocks/<int:user_id>")
@login_required
def unblock(user_id):
    """Lift your own block. What it ended stays ended."""
    Block.query.filter_by(blocker_id=g.user.id, blocked_id=user_id).delete()
    db.session.commit()
    return jsonify(ok=True)


# ---- admin ----------------------------------------------------------------------------------

def report_json(r):
    return dict(id=r.id, reporter_id=r.reporter_id, reporter=name_of(r.reporter_id), reported_id=r.reported_id,
                reported=name_of(r.reported_id), reason=r.reason, status=r.status,
                at=r.created_at.isoformat() + "Z")


@bp.get("/admin/reports")
@admin_required
def list_reports():
    """Open reports first, newest first."""
    rows = Report.query.order_by((Report.status != "open"), Report.id.desc())
    return jsonify([report_json(r) for r in rows])


@bp.post("/admin/reports/<int:report_id>/resolve")
@admin_required
def resolve_report(report_id):
    r = db.session.get(Report, report_id)
    if r is None:
        abort(404, "no such report")
    r.status = "resolved"
    db.session.commit()
    return jsonify(report_json(r))


@bp.get("/admin/users")
@admin_required
def list_users():
    reports = {}
    for r in Report.query.all():
        reports[r.reported_id] = reports.get(r.reported_id, 0) + 1
    return jsonify([dict(id=u.id, email=u.email, name=name_of(u.id), role=u.role,
                         joined=u.created_at.isoformat() + "Z", reports=reports.get(u.id, 0))
                    for u in User.query.order_by(User.id)])
