"""API tests on a fresh SQLite file seeded with synthetic/skills.json."""
import time

import pytest
from itsdangerous import TimestampSigner

from backend import create_app
from backend.ledger import give_starter_credits
from backend.models import grant_teaching_pass, Mastery, User, db


@pytest.fixture
def app(tmp_path):
    # a file, not :memory:, so that simultaneous requests get their own connections, as in the real app
    url = f"sqlite:///{tmp_path / 'test.db'}"
    return create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url, "SECRET_KEY": "test"})


@pytest.fixture
def client(app):
    return app.test_client()


def signup(client, email="asha@college.ac.in", password="longenough", name="Asha", **account):
    r = client.post("/api/auth/signup", json=dict(email=email, password=password, name=name, consent=True, **account))
    if r.status_code == 201:  # most tests want the starter credits, which really come with college verification
        with client.application.app_context():
            give_starter_credits(r.json["id"])
            db.session.commit()
    return r


def test_signup_login_logout(client):
    r = signup(client)
    assert r.status_code == 201 and r.json["role"] == "student"
    assert client.get("/api/auth/me").json["email"] == "asha@college.ac.in"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json=dict(email="ASHA@college.ac.in", password="wrong-pass")).status_code == 401
    assert client.post("/api/auth/login", json=dict(email="ASHA@college.ac.in", password="longenough")).status_code == 200


def test_login_ends_after_thirty_idle_minutes(client, monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: int(clock[0]))
    assert "Expires=" in signup(client).headers["Set-Cookie"]  # kept when the browser closes
    for _ in range(2):  # each request restarts the 30 minutes
        clock[0] += 29 * 60
        assert client.get("/api/auth/me").status_code == 200
    clock[0] += 31 * 60
    assert client.get("/api/auth/me").status_code == 401


def test_signup_rules(app, client):
    assert signup(client, email="not-an-email").status_code == 400
    app.config["ALLOWED_EMAIL_SUFFIXES"] = (".ac.in",)
    assert signup(client, email="someone@gmail.com").status_code == 400          # limited when configured
    app.config["ALLOWED_EMAIL_SUFFIXES"] = ()
    assert signup(client, email="someone@gmail.com").status_code == 201          # any domain by default
    assert signup(client, password="short").status_code == 400
    r = client.post("/api/auth/signup", json=dict(email="a@x.ac.in", password="longenough", name="A"))
    assert r.status_code == 400 and "consent" in r.json["error"]                # consent missing
    assert signup(client).status_code == 201
    assert signup(client).status_code == 409                                     # duplicate
    assert client.post("/api/auth/signup", data="not json").status_code == 400  # JSON only


def test_profile_round_trip_and_validation(client):
    signup(client)
    body = dict(name="Asha R", education_level="B.Tech year 2",
                languages=[dict(language="tamil"), dict(language="english")],
                availability=[[0, 2], [5, 0], [5, 0]])
    r = client.put("/api/profile", json=body)
    assert r.status_code == 200
    assert r.json["availability"] == [[0, 2], [5, 0]]                            # duplicates collapsed
    assert {l["language"] for l in r.json["languages"]} == {"tamil", "english"}
    assert set(client.get("/api/auth/me").json["languages"]) == {"tamil", "english"}  # drives the header selector

    bad = [dict(body, languages=[dict(language="french")]),                     # unsupported language
           dict(body, languages=[]),                                             # no language
           dict(body, availability=[[7, 0]]),                                    # no day 7
           dict(body, name="")]
    for b in bad:
        assert client.put("/api/profile", json=b).status_code == 400


def test_skills_teach_and_learn(app, client):
    uid = signup(client).json["id"]
    with app.app_context():
        db.session.add(Mastery(user_id=uid, skill_id="python_basics", p_known=0.9))
        grant_teaching_pass(uid, "python_basics")
        db.session.commit()
    ok = dict(offered=[dict(skill="python_basics", reported_level=4)], goals=[dict(skill="pandas", target_level=4)])
    r = client.put("/api/profile/skills", json=ok)
    assert r.status_code == 200 and r.json["goals"] == [dict(skill="pandas", target_level=4)]
    for bad in (dict(offered=[dict(skill="ghost", reported_level=3)]),
                dict(goals=[dict(skill="pandas", target_level=2)]),
                dict(offered=[dict(skill="pandas", reported_level=3)], goals=[dict(skill="pandas", target_level=4)]),
                dict(offered=[dict(skill=["x"], reported_level=3)])):
        assert client.put("/api/profile/skills", json=bad).status_code == 400


def test_skill_tree_uses_mastery(app, client):
    signup(client)
    with app.app_context():
        uid = User.query.one().id
        db.session.add_all([Mastery(user_id=uid, skill_id="python_basics", p_known=0.9),
                            Mastery(user_id=uid, skill_id="statistics", p_known=0.3)])
        db.session.commit()
    nodes = {n["id"]: n for n in client.get("/api/skill-tree").json["nodes"]}
    assert len(nodes) == 35
    assert nodes["python_basics"]["mastered"] is True
    assert nodes["pandas"]["readiness"] == 0.9 and nodes["pandas"]["missing"] == []
    ml = nodes["machine_learning"]
    assert ml["readiness"] == 0.0                                    # pandas and linear algebra unknown
    assert set(ml["missing"]) == {"pandas", "statistics", "linear_algebra"}
    assert "python_basics" not in ml["path"] and ml["path"][-1] == "machine_learning"


def test_admin_adds_skills_and_unknown_prereqs_are_rejected(app, client):
    signup(client)
    new = dict(id="mlops", name="MLOps", domain="data_ml", difficulty=0.7, prereqs=["machine_learning", "git"])
    assert client.post("/api/admin/skills", json=new).status_code == 403      # students can't
    with app.app_context():
        User.query.one().role = "admin"
        db.session.commit()
    assert client.post("/api/admin/skills", json=new).status_code == 201
    assert client.post("/api/admin/skills", json=new).status_code == 409
    assert client.post("/api/admin/skills", json=dict(new, id="y" * 51, name="Y")).status_code == 400
    bad = dict(new, id="x", name="X", prereqs=["nonexistent"])
    assert "unknown" in client.post("/api/admin/skills", json=bad).json["error"]


def test_errors_are_json(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and "error" in r.json


def test_writes_from_another_site_are_refused(client):
    for site, status in (("same-site", 403), ("cross-site", 403), ("same-origin", 200), ("none", 200)):
        assert client.post("/api/auth/logout", headers={"Sec-Fetch-Site": site}).status_code == status
    assert client.get("/api/auth/me", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 401  # reads pass


def test_oversized_bodies_are_refused(client):
    assert client.post("/api/auth/login", json=dict(email="a" * 1_000_000)).status_code == 413


def test_login_cookie_is_https_only_when_asked(monkeypatch):
    for value, secure in (("", False), ("1", True)):
        monkeypatch.setenv("SESSION_COOKIE_SECURE", value)
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test"})
        assert app.config["SESSION_COOKIE_SECURE"] is secure
