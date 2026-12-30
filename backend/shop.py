"""The credit shop (README "Credit shop"): buying credits, and cashing them out for verified teachers.

No money moves through the app. Buying works only with SHOP_TEST_MODE=1, where credits are added free of charge.
A cash-out is a request an admin marks as paid or rejects; the credits are held from the moment it is made.
"""
from collections import Counter
from datetime import timedelta

from flask import Blueprint, abort, current_app, g, jsonify

from core.credits import BUY_RUPEES, PAYOUT_HOLD_DAYS, REDEEM_RUPEES

from .auth import admin_required, json_body, login_required
from .ledger import balance, is_refunded, starter_due
from .models import CreditEntry, LearningSession, Payout, SessionPrice, Teacher, Ticket, User, Verification, db, locked, utc_now
from .notifications import notify
from .safety import name_of
from .sessions import committed_credits

bp = Blueprint("shop", __name__, url_prefix="/api/shop")

MAX_PURCHASE = 1000


def whole_credits(data, most):
    credits = data.get("credits")
    if type(credits) is not int or not 1 <= credits <= most:
        abort(400, f"credits must be a whole number from 1 to {most}")
    return credits


def can_cash_out(user_id):
    return db.session.get(Teacher, user_id) is not None and db.session.get(Verification, user_id) is not None


def earnings(user_id):
    """Entries that can be cashed out sooner or later: earned by teaching at a locked price (and bonuses), and not
    refunded since. Bought and starter credits never are."""
    rows = CreditEntry.query.filter(CreditEntry.user_id == user_id, CreditEntry.reason.in_(("teach", "bonus")))
    return [e for e in rows if db.session.get(SessionPrice, e.session_id) and not is_refunded(e.session_id)]


def cash_out_state(user_id):
    """(redeemable, on_hold) in whole credits. Redeemable: earnings at least PAYOUT_HOLD_DAYS old, under no open
    help ticket and not cashed out already, never more than the free balance. On hold: the younger earnings."""
    disputed = {t.session_id for t in Ticket.query.filter_by(status="open")}
    old_enough = utc_now() - timedelta(days=PAYOUT_HOLD_DAYS)
    rows = [e for e in earnings(user_id) if e.session_id not in disputed]
    ready = sum(e.amount for e in rows if e.created_at <= old_enough)
    on_hold = sum(e.amount for e in rows if e.created_at > old_enough)
    cashed = -sum(e.amount for e in CreditEntry.query.filter_by(user_id=user_id, reason="redeem"))
    return max(0, int(min(ready - cashed, balance(user_id) - committed_credits(user_id)))), int(on_hold)


def payers(user_id):
    """Who paid the teaching credits behind a teacher's cash-outs, most first, for the admin to spot accounts made to
    feed one teacher. `bought` is all that learner ever bought: credits are interchangeable, so which of them
    reached this teacher can't be told."""
    paid = Counter()
    for e in earnings(user_id):
        if e.reason == "teach":
            paid[db.session.get(LearningSession, e.session_id).learner_id] += e.amount
    return [dict(user_id=u, name=name_of(u), paid=n, joined=db.session.get(User, u).created_at.date().isoformat(),
                 verified=db.session.get(Verification, u) is not None,
                 bought=sum(e.amount for e in CreditEntry.query.filter_by(user_id=u, reason="purchase")))
            for u, n in paid.most_common()]


def payout_json(p):
    return dict(id=p.id, credits=p.credits, rupees=p.rupees, status=p.status, at=p.created_at.isoformat() + "Z")


def shop_json():
    uid = g.user.id
    verified = can_cash_out(uid)
    mine = Payout.query.filter_by(user_id=uid).order_by(Payout.id.desc())
    redeemable, on_hold = cash_out_state(uid) if verified else (0, 0)
    return jsonify(teacher=db.session.get(Teacher, uid) is not None, can_redeem=verified,
                   starter_due=starter_due(uid),
                   redeemable=redeemable, on_hold=on_hold, hold_days=PAYOUT_HOLD_DAYS,
                   payouts=[payout_json(p) for p in mine], buy_rupees=BUY_RUPEES, redeem_rupees=REDEEM_RUPEES,
                   test_mode=current_app.config["SHOP_TEST_MODE"], balance=balance(uid),
                   free=balance(uid) - committed_credits(uid))


@bp.get("")
@login_required
def shop():
    return shop_json()


@bp.post("/buy")
@login_required
def buy():
    if not current_app.config["SHOP_TEST_MODE"]:
        abort(403, "buying credits isn't open yet")
    credits = whole_credits(json_body(), MAX_PURCHASE)
    db.session.add(CreditEntry(user_id=g.user.id, amount=credits, reason="purchase"))
    db.session.commit()
    return shop_json()


@bp.post("/redeem")
@login_required
def redeem():
    """{credits}: ask for them to be paid out."""
    data = json_body()
    uid = g.user.id
    locked(User, uid)  # so two requests can't both spend the same credits
    if not can_cash_out(uid):
        abort(403, "only verified teacher accounts can cash out credits")
    most = cash_out_state(uid)[0]
    if not most:
        abort(409, "you have no credits to cash out yet")
    credits = whole_credits(data, most)
    db.session.add(Payout(user_id=uid, credits=credits, rupees=credits * REDEEM_RUPEES))
    db.session.add(CreditEntry(user_id=uid, amount=-credits, reason="redeem"))
    for admin in User.query.filter(User.role == "admin", User.id != uid):
        notify(admin.id, "payout_asked", uid)
    db.session.commit()
    return shop_json()


# ---- admin ----------------------------------------------------------------------------------

def waiting_json():
    """Pending requests, oldest first, with what should make the admin look twice before paying."""
    rows = Payout.query.filter_by(status="pending").order_by(Payout.id)
    out = []
    for p in rows:
        who = payers(p.user_id)
        out.append(dict(payout_json(p), user_id=p.user_id, name=name_of(p.user_id), balance=balance(p.user_id),
                        open_tickets=Ticket.query.filter_by(reported_id=p.user_id, status="open").count(),
                        payers=who, earned=sum(x["paid"] for x in who),
                        from_bought=sum(min(x["paid"], x["bought"]) for x in who)))  # at most this much was bought
    return jsonify(out)


@bp.get("/payouts")
@admin_required
def payouts():
    return waiting_json()


@bp.post("/payouts/<int:payout_id>")
@admin_required
def decide_payout(payout_id):
    """{paid}: true once the money has been sent, false to reject and give the credits back."""
    paid = json_body().get("paid")
    if not isinstance(paid, bool):
        abort(400, "paid must be true or false")
    p = locked(Payout, payout_id)
    if p is None:
        abort(404, "no such payout")
    if p.status != "pending":
        abort(409, "this payout is already decided")
    p.status = "paid" if paid else "rejected"
    if not paid:
        db.session.add(CreditEntry(user_id=p.user_id, amount=p.credits, reason="redeem"))
    notify(p.user_id, "payout_paid" if paid else "payout_rejected", g.user.id)
    db.session.commit()
    return waiting_json()
