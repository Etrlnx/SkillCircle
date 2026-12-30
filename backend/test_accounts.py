"""Account tests: the email check at sign-up, password reset, suspension and deletion."""
from datetime import timedelta

import pytest

from backend import auth, create_app
from backend.accounts import OWN_DATA
from backend.mail import FAILURES
from backend.models import (AccountCode, CreditEntry, LearningSession, Review, StudentProfile, UnconfirmedEmail, User,
                            Verification, db)
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_groups import host, open_group, student
from backend.test_matching import person
from backend.test_pricing import admin
from backend.test_safety import pair, teachers
from backend.test_sessions import book, confirm, just_ended, money, take_quizzes
from backend.test_shop import taught_once, verify_account
from backend.test_teachers import TEACHER

EMAIL, OLD, NEW = "asha@college.ac.in", "longenough", "another-one"


@pytest.fixture
def mail(monkeypatch):
    """A working mail server: the (address, code) of everything sent."""
    sent = []

    def send(address, subject, text):
        sent.append((address, text.split(" is ")[1][:8]))

    monkeypatch.setenv("SMTP_HOST", "mail.invalid")
    monkeypatch.setattr(auth, "send_mail", send)
    monkeypatch.setattr(auth, "send_later", send)
    return sent


def login(client, email=EMAIL, password=OLD, **extra):
    return client.post("/api/auth/login", json=dict(email=email, password=password, **extra))


def reset(client, code, email=EMAIL, password=NEW):
    return client.post("/api/auth/reset", json=dict(email=email, code=code, password=password))


def delete(client, password=OLD):
    return client.post("/api/auth/delete", json=dict(password=password))


# ---- email check ----------------------------------------------------------------------------

def test_a_new_account_can_do_nothing_until_its_email_is_confirmed(app, mail):
    client = app.test_client()
    assert signup(client).json["email_confirmed"] is False
    assert client.get("/api/profile").status_code == 403 and client.get("/api/auth/me").status_code == 200
    [(address, code)] = mail
    assert address == EMAIL and len(code) == 8
    assert client.post("/api/auth/confirm", json=dict(code="x")).status_code == 400
    assert client.post("/api/auth/confirm/resend").status_code == 200
    assert client.post("/api/auth/confirm", json=dict(code=code)).status_code == 400          # replaced
    assert client.post("/api/auth/confirm", json=dict(code=mail[-1][1])).json["email_confirmed"]
    assert client.get("/api/profile").status_code == 200


def test_no_account_is_made_when_the_email_cannot_be_sent(app, mail, monkeypatch):
    def fail(*_):
        raise FAILURES[0]("no server")

    monkeypatch.setattr(auth, "send_mail", fail)
    assert signup(app.test_client()).status_code == 502
    with app.app_context():
        assert User.query.count() == 0


def test_without_a_mail_server_sign_up_stays_open(app):
    client = app.test_client()
    assert signup(client).json["email_confirmed"] is True
    assert client.get("/api/profile").status_code == 200


# ---- password reset -------------------------------------------------------------------------

def test_a_reset_changes_the_password_and_ends_every_login(app, mail):
    phone, laptop = app.test_client(), app.test_client()
    signup(phone)
    phone.post("/api/auth/confirm", json=dict(code=mail[-1][1]))
    assert [login(laptop, password="wrong-pass").status_code for _ in range(5)] == [401] * 5
    assert laptop.post("/api/auth/reset/code", json=dict(email=EMAIL)).json == dict(ok=True)
    code = mail[-1][1]
    assert reset(laptop, code, password="short").status_code == 400                          # doesn't spend the code
    assert reset(laptop, code).json == dict(teacher=False)
    assert phone.get("/api/auth/me").status_code == 401
    assert reset(laptop, code).status_code == 400                                            # works once
    assert login(laptop).status_code == 401 and login(laptop, password=NEW).status_code == 200  # and no lock-out


def test_a_reset_does_not_show_which_accounts_exist(app, mail):
    client = app.test_client()
    signup(client)
    sent = len(mail)
    known, unknown = (client.post("/api/auth/reset/code", json=dict(email=e)) for e in (EMAIL, "no@one.in"))
    assert (known.status_code, known.json) == (unknown.status_code, unknown.json) and len(mail) == sent + 1
    wrong, nobody = reset(client, "00000000x"), reset(client, "00000000x", email="no@one.in")
    assert (wrong.status_code, wrong.json) == (nobody.status_code, nobody.json) == (400, wrong.json)


def test_a_reset_code_ends_after_five_guesses_or_ten_minutes(app, mail):
    client = app.test_client()
    signup(client)
    client.post("/api/auth/reset/code", json=dict(email=EMAIL))
    assert [reset(client, "x").status_code for _ in range(5)] == [400] * 5
    assert reset(client, mail[-1][1]).status_code == 400
    client.post("/api/auth/reset/code", json=dict(email=EMAIL))
    with app.app_context():
        db.session.get(AccountCode, (1, "reset")).expires_at -= timedelta(minutes=11)
        db.session.commit()
    assert reset(client, mail[-1][1]).status_code == 400
    assert client.post("/api/auth/reset/code", json=dict(email=EMAIL)).status_code == 429    # sign-up's code counts too


def test_the_owner_of_an_address_takes_over_a_sign_up_made_with_it(app, mail):
    stranger, owner = app.test_client(), app.test_client()
    signup(stranger)
    owner.post("/api/auth/reset/code", json=dict(email=EMAIL))
    assert reset(owner, mail[-1][1]).status_code == 200
    assert login(owner, password=NEW).json["email_confirmed"]
    assert stranger.get("/api/auth/me").status_code == 401


def test_without_a_mail_server_an_admin_prints_the_reset_code(app):
    client = app.test_client()
    signup(client)
    assert client.post("/api/auth/reset/code", json=dict(email=EMAIL)).status_code == 409
    out = app.test_cli_runner().invoke(args=["reset-code", EMAIL]).output
    assert reset(client, out[:8]).status_code == 200


# ---- suspension -----------------------------------------------------------------------------

def test_suspending_logs_out_ends_what_is_open_and_hides_the_person(app):
    asha, a, ben, b, _ = pair(app)
    book(asha, b)
    boss = admin(app)
    url = f"/api/admin/users/{b}/suspend"
    assert asha.post(url, json=dict(reason="spam")).status_code == 403
    assert boss.post(url, json=dict(reason=" ")).status_code == 400
    assert teachers(asha) == [b]
    assert boss.post(url, json=dict(reason="spam")).status_code == 200
    assert boss.post(url, json=dict(reason="spam")).status_code == 409

    assert ben.get("/api/profile").status_code == 401
    with app.app_context():
        email = db.session.get(User, b).email
    refused = login(app.test_client(), email)
    assert refused.status_code == 403 and "spam" in refused.json["error"]
    assert login(app.test_client(), email, "wrong-pass").status_code == 401                 # only to its owner
    assert teachers(asha) == []
    assert {r["status"] for r in asha.get("/api/match-requests").json} == {"cancelled"}
    assert [s["status"] for s in asha.get("/api/sessions").json] == ["cancelled"]
    assert asha.get("/api/credits").json["committed"] == 0
    assert "session_off" in {n["kind"] for n in asha.get("/api/notifications").json["items"]}
    assert next(u for u in boss.get("/api/admin/users").json if u["id"] == b)["suspended"] == "spam"

    assert boss.post(f"/api/admin/users/{b}/unsuspend").status_code == 200
    assert login(app.test_client(), email).status_code == 200 and teachers(asha) == [b]


def test_an_admin_cannot_be_suspended(app):
    boss = admin(app)
    me = boss.get("/api/auth/me").json["id"]
    assert boss.post(f"/api/admin/users/{me}/suspend", json=dict(reason="x")).status_code == 409
    assert boss.post("/api/admin/users/999/suspend", json=dict(reason="x")).status_code == 404


def test_suspending_a_host_calls_the_group_off(app):
    teacher, t = host(app)
    group = open_group(teacher).json["groups"][0]
    asha = student(app, "asha")
    asha.post(f"/api/groups/{group['id']}/join")
    assert admin(app).post(f"/api/admin/users/{t}/suspend", json=dict(reason="x")).status_code == 200
    assert asha.get("/api/groups").json["groups"] == []
    assert asha.get("/api/credits").json["committed"] == 0


# ---- deletion -------------------------------------------------------------------------------

def test_deleting_keeps_the_other_persons_history_without_the_name(app):
    asha, a, ben, b, _ = pair(app)
    done = book(asha, b, location="12 Asha Street").json["id"]
    just_ended(app, done)
    take_quizzes(app, done)
    confirm(asha, done, rating=5, comment="I am Asha")
    confirm(ben, done)
    book(asha, b)
    credits = money(ben)
    boss = admin(app)
    asha.post("/api/reports", json=dict(reason="how do I start?"))
    asha.post("/api/reports", json=dict(reason="was rude", user_id=b))

    assert delete(asha, "wrong-pass").status_code == 403 and asha.get("/api/auth/me").status_code == 200
    assert delete(asha).status_code == 200
    assert asha.get("/api/auth/me").status_code == 401
    rows = {s["id"]: s for s in ben.get("/api/sessions").json}
    assert {(s["learner"], s["location"]) for s in rows.values()} == {("Deleted user", "")}
    assert rows.pop(done)["review"] == dict(rating=5, comment="")
    assert [s["status"] for s in rows.values()] == ["cancelled"]
    assert money(ben) == credits
    assert [r["reason"] for r in boss.get("/api/admin/reports").json] == ["was rude"]
    assert a not in {u["id"] for u in boss.get("/api/admin/users").json}
    assert boss.post(f"/api/admin/users/{a}/suspend", json=dict(reason="x")).status_code == 404
    assert ben.get("/api/match-requests").status_code == ben.get("/api/notifications").status_code == 200

    for password in ("", OLD):
        assert login(app.test_client(), f"deleted-{a}", password).status_code == 401
    with app.app_context():
        user = db.session.get(User, a)
        assert "asha" not in user.email and db.session.get(StudentProfile, a).name == "Deleted user"
        for model in OWN_DATA:
            assert model.query.filter_by(user_id=a).count() == 0, model
        assert db.session.execute(db.text("PRAGMA foreign_key_check")).all() == []
    assert signup(app.test_client(), email="asha@x.ac.in").status_code == 201                # the address is free again


def test_every_table_about_a_user_is_either_erased_or_kept_on_purpose():
    """A new table fails this until someone decides what deleting an account does to it."""
    handled = {m.__tablename__ for m in OWN_DATA} | {
        "id_requests", "topic_decisions", "blocks", "tickets", "quizzes", "quiz_attempts", "sessions",
        "group_sessions", "verifications", "student_profiles"}                               # in erase()
    kept = {"credit_ledger", "payouts", "match_requests", "exchange_cycle_members", "session_answers",
            "suspensions", "price_changes"}
    about = {t.name for t in db.metadata.tables.values() for f in t.foreign_keys if f.column.table.name == "users"}
    assert about == handled | kept


def test_coming_back_does_not_bring_the_starter_credits_twice(app):
    from backend.verification import verify

    def join_and_verify():
        client = app.test_client()
        r = client.post("/api/auth/signup", json=dict(email=EMAIL, password=OLD, name="Asha", consent=True))
        with app.app_context():
            verify(r.json["id"], "id_card", "CARD1")
            db.session.commit()
        return client

    for credits in (3, 0, 0):
        client = join_and_verify()
        assert money(client) == credits and client.get("/api/verification").json["starter_due"] is False
        assert delete(client).status_code == 200
    with app.app_context():
        assert not any("CARD1" in v.proof for v in Verification.query)


def test_a_waiting_cash_out_or_being_the_last_admin_stops_deletion(app):
    _, teacher, _, t, _ = taught_once(app)
    verify_account(app, t)
    boss = admin(app)
    teacher.post("/api/shop/redeem", json=dict(credits=10))
    assert delete(teacher).status_code == 409
    [payout] = boss.get("/api/shop/payouts").json
    boss.post(f"/api/shop/payouts/{payout['id']}", json=dict(paid=True))
    assert delete(teacher).status_code == 200
    assert delete(boss).status_code == 409


# ---- the database ---------------------------------------------------------------------------

def test_a_database_from_before_gains_the_tables_and_keeps_its_accounts(app, monkeypatch):
    signup(app.test_client())
    with app.app_context():
        for table in ("suspensions", "unconfirmed_emails", "account_codes"):
            db.session.execute(db.text(f"DROP TABLE {table}"))
        db.session.commit()
    monkeypatch.setenv("SMTP_HOST", "mail.invalid")
    upgraded = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": app.config["SQLALCHEMY_DATABASE_URI"],
                           "SECRET_KEY": "test"})
    client = upgraded.test_client()
    assert login(client).json["email_confirmed"] is True and client.get("/api/profile").status_code == 200
