"""Stored credit ledger (M5): feeds the database into the rules in core/credits.py."""
from datetime import timedelta

from sqlalchemy import func

from core.credits import SAME_PAIR_WINDOW_DAYS, SPEND_PER_HOUR, STARTER_CREDITS, Ledger, Session

from .models import CreditEntry, LearningSession, QuizAttempt, Review, SessionPrice, User, db, locked, utc_now

POST_QUIZ_GRACE = timedelta(hours=48)  # after this a post-quiz not taken counts as missing


def starter_due(user_id):
    """Whether verifying would still bring this account the starter credits."""
    return not CreditEntry.query.filter_by(user_id=user_id, reason="starter").first()


def give_starter_credits(user_id, amount=STARTER_CREDITS):
    """Once per account, when it is shown to belong to a college (verification.py), so that made-up accounts
    start with nothing to pass on. The caller commits."""
    if starter_due(user_id):
        db.session.add(CreditEntry(user_id=user_id, amount=amount, reason="starter"))


def balance(user_id):
    total = db.session.query(func.sum(CreditEntry.amount)).filter(CreditEntry.user_id == user_id).scalar()
    return total or 0.0


def cost_of(s):
    """Credits the learner pays for this session, swaps aside: the locked price, or 1 an hour for a student."""
    price = db.session.get(SessionPrice, s.id)
    return price.total if price else s.hours * SPEND_PER_HOUR


def starter_left(user_id):
    """Starter credits not yet used on students' sessions. They can't pay a teacher account, or new accounts
    could be made just to hand money to one."""
    used = 0.0
    for s in LearningSession.query.filter_by(learner_id=user_id, cycle_id=None):
        if db.session.get(SessionPrice, s.id):
            continue
        entries = CreditEntry.query.filter_by(session_id=s.id, user_id=user_id).all()
        if entries:
            used -= sum(e.amount for e in entries)
        elif s.status != "cancelled" and not is_settled(s.id):
            used += s.hours * SPEND_PER_HOUR
    given = CreditEntry.query.filter_by(user_id=user_id, reason="starter")
    return max(0.0, sum(e.amount for e in given) - used)


def day_of(moment):
    """Day number for the core rules; day // 7 is then a Monday-to-Sunday week."""
    return moment.toordinal() - 1


def is_settled(session_id):
    return CreditEntry.query.filter_by(session_id=session_id).first() is not None


def is_refunded(session_id):
    return CreditEntry.query.filter_by(session_id=session_id, reason="refund").first() is not None


def committed_credits(user_id):
    """Credits promised to booked sessions that have not been charged yet."""
    open_sessions = LearningSession.query.filter(LearningSession.learner_id == user_id,
                                                 LearningSession.status != "cancelled",
                                                 LearningSession.cycle_id.is_(None))  # swaps cost nothing
    return sum(cost_of(s) for s in open_sessions if not is_settled(s.id))


def refund(s):
    """Nobody pays for this session: give back what it moved, or stop it from ever being charged. The entries
    also mark it settled. The caller locks the session, checks it isn't refunded already, and commits."""
    # ponytail: a refunded teach entry still counts toward that week's earning cap
    moved = {s.learner_id: 0.0}
    for e in CreditEntry.query.filter_by(session_id=s.id):
        moved[e.user_id] = moved.get(e.user_id, 0.0) + e.amount
    db.session.add_all(CreditEntry(user_id=user_id, amount=0.0 - amount, reason="refund", session_id=s.id)
                       for user_id, amount in moved.items())


def has_quizzes(s):
    """The learner took both the pre- and the post-quiz for this session."""
    kinds = {a.kind for a in QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id)}
    return {"pre", "post"} <= kinds


def quizzes_overdue(s):
    """The quizzes can no longer be expected: no pre-quiz by the start, or no post-quiz 48 hours after the
    end. The lesson is then paid for anyway, so skipping a quiz can't make it free."""
    if not QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="pre").first():
        return utc_now() >= s.starts_at
    return utc_now() > s.starts_at + timedelta(hours=s.hours) + POST_QUIZ_GRACE


def paid_sessions(**filters):
    """Sessions whose learner has been charged, i.e. completed and settled."""
    return (LearningSession.query.filter_by(**filters)  # before the join, so it filters sessions
            .join(CreditEntry, CreditEntry.session_id == LearningSession.id)
            .filter(CreditEntry.reason == "learn"))


def settle(s, waive_quizzes=False):
    """Post the credit entries for a session both people agreed on. Safe to call again.

    waive_quizzes: an admin's ruling, which doesn't wait for the quizzes.

    Returns the core outcome, or "already_settled". Call it again once a missing quiz arrives.
    The caller commits.
    """
    if is_settled(s.id):
        return "already_settled"
    # one settlement at a time per teacher: the weekly cap and same-pair limit read their other sessions
    locked(User, s.teacher_id)
    day = day_of(s.starts_at)
    week_start = day - day % 7
    earned = (db.session.query(CreditEntry.amount, LearningSession.starts_at)
              .join(LearningSession, CreditEntry.session_id == LearningSession.id)
              .filter(CreditEntry.user_id == s.teacher_id, CreditEntry.reason == "teach"))
    # swap sessions move no credits, so they don't count toward the same-pair limit
    pair = paid_sessions(teacher_id=s.teacher_id, learner_id=s.learner_id, cycle_id=None)
    ledger = Ledger()
    ledger.restore(
        {s.learner_id: balance(s.learner_id), s.teacher_id: balance(s.teacher_id)},
        {(s.teacher_id, day // 7): sum(a for a, at in earned if week_start <= day_of(at) < week_start + 7)},
        # later sessions count too, or confirming the newest first would dodge the limit
        # ponytail: 30 days either side, a little strict out of order; count true windows if that matters
        {(s.teacher_id, s.learner_id): [day_of(p.starts_at) for p in pair
                                        if abs(day_of(p.starts_at) - day) < SAME_PAIR_WINDOW_DAYS]},
    )
    review = db.session.get(Review, s.id)
    taught_before = paid_sessions(learner_id=s.teacher_id, skill_id=s.skill_id).first() is not None
    price = db.session.get(SessionPrice, s.id)
    outcome = ledger.apply(Session(
        day=day, learner=s.learner_id, teacher=s.teacher_id, hours=s.hours, status=s.status,
        confirmed=s.learner_confirmed and s.teacher_confirmed, has_quizzes=waive_quizzes or has_quizzes(s) or quizzes_overdue(s),
        rating=review.rating if review else None, learned_here=taught_before, swap=s.cycle_id is not None, price=price and price.total))
    for e in ledger.entries:
        db.session.add(CreditEntry(user_id=e["student"], amount=e["amount"], reason=e["reason"],
                                   session_id=s.id))
    db.session.flush()
    return outcome
