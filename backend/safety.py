"""Help tickets and blocks (M10, M21, docs/RULES.md "Trust and safety"), and the admin's view of tickets and users.

A ticket is a question, a bug or a report about another person, optionally about one session. It closes with an
admin's reply. On a ticket about a session the admin can also refund it. The URLs still say "reports".

A block works both ways: the two are never matched, proposed to each other or booked together, can't send
each other anything, and what was still open between them ends.
"""
from flask import Blueprint, abort, g, jsonify

from .auth import admin_required, json_body, login_required
from .ledger import is_refunded, refund
from .models import (PRIORITIES, TICKET_CATEGORIES, Block, ExchangeCycle, ExchangeCycleMember, LearningSession,
                     MatchRequest, SkillOffered, StudentProfile, Suspension, Ticket, TopicDecision, User, db, locked, utc_now)

bp = Blueprint("safety", __name__, url_prefix="/api")

MAX_REASON = 1000
# the accounts of demo.py and tools/seed_showcase.py, by name: ordinary people use @college.ac.in too
DEMO_EMAILS = {f"{who}@college.ac.in" for who in (
    "asha", "ben", "chitra", "dev", "esha", "admin",
    "aarav", "meera", "rohan", "sana", "kavya", "arjun", "vikram", "nisha")}


def blocks_among(user_ids):
    """The pairs of these people in which either has blocked the other, as frozensets."""
    return {frozenset((b.blocker_id, b.blocked_id))
            for b in Block.query.filter(Block.blocker_id.in_(user_ids), Block.blocked_id.in_(user_ids))}


def blocked(user_id, other_id):
    """Whether either of the two has blocked the other."""
    return bool(blocks_among((user_id, other_id)))


def names_of(user_ids):
    """{user id: the name others see}. Showcase accounts (tools/seed_showcase.py, demo.py) say so: nobody is behind
    them."""
    rows = db.session.query(User.id, User.email, StudentProfile.name).join(
        StudentProfile, StudentProfile.user_id == User.id).filter(User.id.in_(user_ids))
    return {user_id: f"{name} (demo)" if email in DEMO_EMAILS or email.endswith("@demo.test") else name
            for user_id, email, name in rows}  # @demo.test: showcase accounts from before the change


def name_of(user_id):
    """names_of for one person."""
    return names_of([user_id])[user_id]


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
                                          LearningSession.started_at.is_(None), LearningSession.starts_at > utc_now()):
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
    """Open a ticket: {reason, category?, user_id?, session_id?, block_advised?}. A ticket with user_id, or about
    a session, is about that other person, who is not told. The admins are.

    category: one of TICKET_CATEGORIES, which sets the priority.
    block_advised: the session's teacher recommends blocking the learner from the topic before a third warning.
    """
    data = json_body()
    other = chosen_person(data) if "user_id" in data else None
    reason = data.get("reason")
    if not isinstance(reason, str) or not 0 < len(reason.strip()) <= MAX_REASON:
        abort(400, f"say what happened, in at most {MAX_REASON} characters")
    session_id, advised = data.get("session_id"), data.get("block_advised", False)
    if not isinstance(advised, bool):
        abort(400, "block_advised must be true or false")
    session = None
    if session_id is not None:
        session = db.session.get(LearningSession, session_id) if type(session_id) is int else None
        people = {session.learner_id, session.teacher_id} if session else set()
        if g.user.id not in people or (other is not None and other not in people):
            abort(404, "no such session")
        other = next(iter(people - {g.user.id}))
    if advised and (session is None or session.teacher_id != g.user.id):
        abort(400, "only the session's teacher can recommend a block")
    category = data.get("category", "teaching" if other else "other")
    if not isinstance(category, str) or category not in TICKET_CATEGORIES:
        abort(400, f"category must be one of {', '.join(TICKET_CATEGORIES)}")
    db.session.add(Ticket(reporter_id=g.user.id, reported_id=other, session_id=session_id, category=category,
                          priority=TICKET_CATEGORIES[category], reason=reason.strip(), block_advised=advised))
    from .notifications import notify  # here, as notifications imports this module
    for admin in User.query.filter(User.role == "admin", User.id != g.user.id):
        notify(admin.id, "ticket_new", g.user.id)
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

def refund_state(session_id):
    """"open": the admin can refund the ticket's session. "done": it was. None: there is nothing to refund."""
    s = db.session.get(LearningSession, session_id) if session_id else None
    if s is None:
        return None
    if is_refunded(s.id):
        return "done"
    # a swap session costs nothing, and one that hasn't started is cancelled instead
    return "open" if s.cycle_id is None and s.status != "cancelled" and s.began_at <= utc_now() else None


def ticket_json(r):
    return dict(id=r.id, reporter_id=r.reporter_id, reporter=name_of(r.reporter_id), reported_id=r.reported_id,
                reported=r.reported_id and name_of(r.reported_id), category=r.category, priority=r.priority,
                reason=r.reason, status=r.status, at=r.created_at.isoformat() + "Z", session_id=r.session_id,
                reply=r.reply, block_advised=r.block_advised, refund=refund_state(r.session_id))


def ticket_of(ticket_id):
    ticket = db.session.get(Ticket, ticket_id)
    if ticket is None:
        abort(404, "no such report")
    return ticket


@bp.get("/reports")
@login_required
def my_tickets():
    """The tickets this user opened, newest first, with each one's status and reply."""
    rows = Ticket.query.filter_by(reporter_id=g.user.id).order_by(Ticket.id.desc())
    return jsonify([ticket_json(r) for r in rows])


@bp.get("/admin/reports")
@admin_required
def list_reports():
    """Open tickets first, the most urgent and then the longest waiting at the top; then resolved, newest first."""
    def order(r):
        return (0, PRIORITIES.index(r.priority), r.id) if r.status == "open" else (1, 0, -r.id)

    return jsonify([ticket_json(r) for r in sorted(Ticket.query.all(), key=order)])


@bp.post("/admin/reports/<int:report_id>/resolve")
@admin_required
def resolve_report(report_id):
    """Close a ticket with {reply, decision?}; its sender reads the reply under Help.

    decision, for a ticket about a session, rules on that learner in that topic: "block" blocks it, "clear"
    wipes the warnings so far.
    """
    from .notifications import notify  # here, as notifications imports this module

    data = json_body()
    reply, decision = data.get("reply"), data.get("decision")
    if decision not in (None, "block", "clear"):
        abort(400, "decision must be block or clear")
    r = ticket_of(report_id)
    if not isinstance(reply, str) or not 0 < len(reply.strip()) <= MAX_REASON:
        abort(400, f"write a reply of at most {MAX_REASON} characters")
    if r.status != "open":
        abort(409, "this ticket is already resolved")
    if decision:
        session = db.session.get(LearningSession, r.session_id) if r.session_id else None
        if session is None:
            abort(400, "this ticket is not about a session")
        db.session.merge(TopicDecision(learner_id=session.learner_id, skill_id=session.skill_id,
                                       blocked=decision == "block", at=utc_now()))
    r.reply, r.status = reply.strip(), "resolved"
    notify(r.reporter_id, "ticket_reply", g.user.id)
    db.session.commit()
    return jsonify(ticket_json(r))


@bp.post("/admin/reports/<int:report_id>/priority")
@admin_required
def set_priority(report_id):
    """{priority}: move a ticket up or down the queue."""
    priority = json_body().get("priority")
    if priority not in PRIORITIES:
        abort(400, f"priority must be one of {', '.join(PRIORITIES)}")
    r = ticket_of(report_id)
    r.priority = priority
    db.session.commit()
    return jsonify(ticket_json(r))


@bp.post("/admin/reports/<int:report_id>/refund")
@admin_required
def refund_session(report_id):
    """Refund the ticket's session: the learner gets the credits back and the teacher's earnings are taken back.
    One not yet charged never will be. Both are told. The ticket stays as it is, to be replied to."""
    from .notifications import notify  # here, as notifications imports this module

    r = ticket_of(report_id)
    s = locked(LearningSession, r.session_id) if r.session_id else None
    if refund_state(r.session_id) != "open":
        abort(409, "there is nothing to refund on this ticket")
    refund(s)
    for user_id in (s.learner_id, s.teacher_id):
        notify(user_id, "refunded", g.user.id, session_id=s.id, skill=s.skill_id,
               starts_at=s.starts_at.isoformat() + "Z")
    db.session.commit()
    return jsonify(ticket_json(r))


@bp.get("/admin/users")
@admin_required
def list_users():
    reports = {}
    for r in Ticket.query.filter(Ticket.reported_id.is_not(None)):
        reports[r.reported_id] = reports.get(r.reported_id, 0) + 1
    suspended = {s.user_id: s.reason for s in Suspension.query}
    return jsonify([dict(id=u.id, email=u.email, name=name_of(u.id), role=u.role,
                         joined=u.created_at.isoformat() + "Z", reports=reports.get(u.id, 0),
                         suspended=suspended.get(u.id))
                    for u in User.query.filter(User.email.contains("@")).order_by(User.id)])  # not deleted ones
