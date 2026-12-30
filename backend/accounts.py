"""Deleting your own account, and an admin suspending someone's (docs/RULES.md "Trust and safety").

Both end what the person still has open with others. Suspending keeps the data and can be lifted. Deleting can't be
undone: the users row stays, emptied, because other people's sessions, credits and tickets point at it.
"""
from flask import Blueprint, abort, g, jsonify, session

from .auth import account_required, admin_required, check_own_password, json_body
from .groups import call_off, close_small_groups
from .models import (AccountCode, Availability, Block, DiscountOffer, EmailCode, ExchangeCycle, ExchangeCycleMember,
                     GroupSession, LearningGoal, LearningSession, Mastery, MatchRequest, Notification, Payout, Quiz,
                     QuizAttempt, Review, SharedStreak, SkillOffered, StudentProfile, StudyPlan, Suspension, Teacher,
                     TeacherLevel, Ticket, TopicDecision, UnconfirmedEmail, User, UserLanguage, Verification, db,
                     locked, utc_now)
from .sessions import cancel_upcoming, end_cycle
from .verification import drop_request, spent

bp = Blueprint("accounts", __name__, url_prefix="/api")

MAX_SUSPEND_REASON = 500
# tables that are only about their user_id, emptied when the account goes
OWN_DATA = (AccountCode, Availability, DiscountOffer, EmailCode, LearningGoal, Mastery, Notification, SharedStreak,
            SkillOffered, StudyPlan, Teacher, TeacherLevel, UnconfirmedEmail, UserLanguage)


def leave_everything(user_id):
    """End everything still open between this person and anyone else, and tell the others. Reserved credits are
    freed. A session that has already started stays, for the other person or an admin to settle. The caller commits."""
    now = utc_now()
    for group in GroupSession.query.filter(GroupSession.teacher_id == user_id, GroupSession.status == "open",
                                           GroupSession.starts_at > now).all():
        call_off(group, "session_cancelled")
    cycles = (ExchangeCycle.query.join(ExchangeCycleMember, ExchangeCycleMember.cycle_id == ExchangeCycle.id)
              .filter(ExchangeCycleMember.user_id == user_id, ExchangeCycle.status.in_(("proposed", "active"))))
    for cycle in cycles.all():
        end_cycle(cycle, user_id)
    cancel_upcoming(user_id, (LearningSession.learner_id == user_id) | (LearningSession.teacher_id == user_id))
    MatchRequest.query.filter((MatchRequest.learner_id == user_id) | (MatchRequest.teacher_id == user_id),
                              MatchRequest.status.in_(("pending", "accepted"))).update({"status": "cancelled"})


def erase(user):
    """Remove what identifies the person or is only theirs. Kept, under the name "Deleted user": sessions with their
    quiz results and ratings, credits, cash-outs, and tickets about other people. The caller commits."""
    uid = user.id
    for model in OWN_DATA:
        model.query.filter_by(user_id=uid).delete()
    drop_request(uid)  # with the ID card photo
    TopicDecision.query.filter_by(learner_id=uid).delete()
    Block.query.filter((Block.blocker_id == uid) | (Block.blocked_id == uid)).delete()
    Ticket.query.filter_by(reporter_id=uid, reported_id=None).delete()
    for model in (QuizAttempt, Quiz):  # those of a session are part of its teacher's record
        model.query.filter_by(user_id=uid, session_id=None).delete()

    mine = LearningSession.query.filter((LearningSession.learner_id == uid) | (LearningSession.teacher_id == uid))
    mine.update({"location": ""})
    GroupSession.query.filter_by(teacher_id=uid).update({"location": ""})
    learned = db.session.query(LearningSession.id).filter_by(learner_id=uid)
    Review.query.filter(Review.session_id.in_(learned)).update({"comment": ""}, synchronize_session=False)

    proof = db.session.get(Verification, uid)
    if proof:  # only a hash stays, so that coming back doesn't bring the starter credits again
        if Verification.query.filter_by(proof=spent(proof.proof)).first():
            db.session.delete(proof)
        else:
            proof.proof = spent(proof.proof)
    profile = db.session.get(StudentProfile, uid)
    profile.name, profile.education_level = "Deleted user", ""
    # without an @, nobody can sign up with this address, and no password matches an empty hash
    user.email, user.password_hash, user.role = f"deleted-{uid}", "", "student"


@bp.post("/auth/delete")
@account_required
def delete_account():
    """Delete the signed-in account for good: {password}."""
    check_own_password(json_body().get("password"))
    close_small_groups()  # before the lock, as it commits
    user = locked(User, g.user.id)
    if Payout.query.filter_by(user_id=user.id, status="pending").first():
        abort(409, "a cash-out is still waiting: delete the account once it is decided")
    if user.role == "admin" and User.query.filter_by(role="admin").count() == 1:
        abort(409, "you are the only admin: make someone else an admin first")
    leave_everything(user.id)
    erase(user)
    db.session.commit()
    session.clear()
    return jsonify(ok=True)


# ---- admin ----------------------------------------------------------------------------------

def person(user_id):
    """The account an admin acts on, locked, or 404."""
    user = locked(User, user_id)
    if user is None or "@" not in user.email:  # deleted
        abort(404, "no such person")
    return user


@bp.post("/admin/users/<int:user_id>/suspend")
@admin_required
def suspend(user_id):
    """{reason}: log the person out and keep them out until it is lifted. They read the reason when they log in."""
    reason = json_body().get("reason")
    if not isinstance(reason, str) or not 0 < len(reason.strip()) <= MAX_SUSPEND_REASON:
        abort(400, f"give a reason of at most {MAX_SUSPEND_REASON} characters")
    close_small_groups()  # before the lock, as it commits
    user = person(user_id)
    if user.role == "admin":
        abort(409, "an admin can't be suspended")
    if db.session.get(Suspension, user_id):
        abort(409, "this account is already suspended")
    db.session.add(Suspension(user_id=user_id, reason=reason.strip(), admin_id=g.user.id))
    leave_everything(user_id)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/admin/users/<int:user_id>/unsuspend")
@admin_required
def unsuspend(user_id):
    """Let the person back in. What the suspension ended stays ended."""
    person(user_id)
    Suspension.query.filter_by(user_id=user_id).delete()
    db.session.commit()
    return jsonify(ok=True)
