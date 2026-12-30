"""The credit shop: test-mode buying, and cash-out for verified teachers."""
from datetime import timedelta

from backend.models import CreditEntry, Mastery, Verification, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_pricing import admin, pandas_pair, top_up
from backend.test_sessions import book, confirm, money, start, take_quizzes


def test_buying_is_off_unless_test_mode_and_adds_credits_when_on(app):
    client = app.test_client()
    signup(client)
    assert client.post("/api/shop/buy", json=dict(credits=10)).status_code == 403
    app.config["SHOP_TEST_MODE"] = True
    for bad in (0, -5, 1.5, "10", True, 1001):
        assert client.post("/api/shop/buy", json=dict(credits=bad)).status_code == 400
    r = client.post("/api/shop/buy", json=dict(credits=10)).json
    assert (r["balance"], r["free"], r["buy_rupees"], r["redeem_rupees"]) == (13, 13, 30, 15)


def taught_once(app):
    """A teacher account that has been paid 15 credits for one hour of pandas (level 1, intermediate, rounded up
    from 12.5 to 13)."""
    learner, teacher, a, t = pandas_pair(app)
    top_up(app, a, 20)
    sid = book(learner, t).json["id"]
    start(app, sid)
    take_quizzes(app, sid)
    confirm(learner, sid)
    assert confirm(teacher, sid).json["result"] == "settled"
    past_the_hold(app)
    return learner, teacher, a, t, sid


def past_the_hold(app):
    """Make every credit entry old enough to cash out."""
    with app.app_context():
        for e in CreditEntry.query:
            e.created_at -= timedelta(days=15)
        db.session.commit()


def verify_account(app, user_id):
    with app.app_context():
        db.session.add(Verification(user_id=user_id, method="email", proof=f"{user_id}@college.ac.in"))
        db.session.commit()


def test_only_a_verified_teacher_cashes_out_and_only_what_teaching_earned(app):
    learner, teacher, _, t, _ = taught_once(app)
    assert money(teacher) == 16                                             # 3 starter + 13 earned
    assert teacher.post("/api/shop/redeem", json=dict(credits=1)).status_code == 403
    assert learner.post("/api/shop/redeem", json=dict(credits=1)).status_code == 403
    verify_account(app, t)
    assert teacher.get("/api/shop").json["redeemable"] == 13                # the 3 starter credits stay
    assert teacher.post("/api/shop/redeem", json=dict(credits=14)).status_code == 400
    r = teacher.post("/api/shop/redeem", json=dict(credits=10)).json
    assert (r["redeemable"], r["balance"], r["payouts"][0]["rupees"]) == (3, 6, 150)


def test_a_rejected_payout_returns_the_credits_and_a_decision_is_final(app):
    _, teacher, _, t, _ = taught_once(app)
    verify_account(app, t)
    boss = admin(app)
    teacher.post("/api/shop/redeem", json=dict(credits=13))
    assert teacher.get("/api/shop/payouts").status_code == 403
    [waiting] = boss.get("/api/shop/payouts").json
    url = f"/api/shop/payouts/{waiting['id']}"
    assert boss.post(url, json=dict(paid=False)).json == []
    assert boss.post(url, json=dict(paid=True)).status_code == 409
    assert (money(teacher), teacher.get("/api/shop").json["redeemable"]) == (16, 13)


def test_refunded_and_disputed_earnings_cannot_be_cashed_out(app):
    learner, teacher, _, t, sid = taught_once(app)
    verify_account(app, t)
    boss = admin(app)
    learner.post("/api/reports", json=dict(user_id=t, session_id=sid, reason="Bad session."))
    assert teacher.get("/api/shop").json["redeemable"] == 0                 # held while the ticket is open
    [ticket] = boss.get("/api/admin/reports").json
    assert boss.post(f"/api/admin/reports/{ticket['id']}/refund").status_code == 200
    boss.post(f"/api/admin/reports/{ticket['id']}/resolve", json=dict(reply="Refunded."))
    assert (money(teacher), teacher.get("/api/shop").json["redeemable"]) == (3, 0)


def mastered_in(app, learner, teacher, a, t):
    """One settled session after which the learner has mastered pandas. Returns its id."""
    with app.app_context():
        Mastery.query.filter_by(user_id=a).delete()
        db.session.commit()
    sid = book(learner, t).json["id"]
    with app.app_context():
        db.session.add_all(Mastery(user_id=a, skill_id=k, p_known=0.95) for k in ("python_basics", "pandas"))
        db.session.commit()
    start(app, sid)
    take_quizzes(app, sid)
    confirm(learner, sid)
    assert confirm(teacher, sid).json["result"] == "settled"
    return sid


def test_mastery_earns_the_teacher_one_bonus_credit_per_learner_and_topic(app):
    learner, teacher, a, t = pandas_pair(app)
    top_up(app, a, 40)
    first = mastered_in(app, learner, teacher, a, t)
    assert money(teacher) == 3 + 13 + 1
    verify_account(app, t)
    past_the_hold(app)
    assert teacher.get("/api/shop").json["redeemable"] == 14
    mastered_in(app, learner, teacher, a, t)
    assert money(teacher) == 3 + 13 + 1 + 13                                # no second bonus
    boss = admin(app)
    learner.post("/api/reports", json=dict(user_id=t, session_id=first, reason="Refund please."))
    [ticket] = boss.get("/api/admin/reports").json
    boss.post(f"/api/admin/reports/{ticket['id']}/refund")
    assert money(teacher) == 3 + 13                                         # the bonus went back too


def test_new_earnings_wait_two_weeks_before_they_can_be_cashed_out(app):
    learner, teacher, a, t = pandas_pair(app)
    top_up(app, a, 20)
    sid = book(learner, t).json["id"]
    start(app, sid)
    take_quizzes(app, sid)
    confirm(learner, sid)
    confirm(teacher, sid)
    verify_account(app, t)
    shop = teacher.get("/api/shop").json
    assert (shop["redeemable"], shop["on_hold"], shop["hold_days"]) == (0, 13, 14)
    assert teacher.post("/api/shop/redeem", json=dict(credits=1)).status_code == 409
    past_the_hold(app)
    shop = teacher.get("/api/shop").json
    assert (shop["redeemable"], shop["on_hold"]) == (13, 0)


def test_the_admin_sees_who_paid_for_a_cash_out_and_how_much_could_have_been_bought(app):
    learner, teacher, a, t, _ = taught_once(app)
    verify_account(app, t)
    teacher.post("/api/shop/redeem", json=dict(credits=13))
    [row] = admin(app).get("/api/shop/payouts").json
    [payer] = row["payers"]
    assert (payer["user_id"], payer["paid"], payer["bought"], payer["verified"]) == (a, 13, 20, False)
    assert (row["earned"], row["from_bought"]) == (13, 13)
