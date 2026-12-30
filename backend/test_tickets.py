"""Help tickets: categories and priorities, the admin's refund, the rating notice, and converting old databases."""
import sqlite3
from contextlib import closing

import pytest
from werkzeug.security import generate_password_hash

from backend import create_app
from backend.models import User, db
from backend.migrations import migrate
from backend.test_api import app  # noqa: F401  (app is a fixture)
from backend.test_migrations import AT, old_database
from backend.test_sessions import book, confirm, just_ended, money, people, start, take_quizzes
from tools.convert_tickets import convert


def make_admin(app, user_id):
    with app.app_context():
        db.session.get(User, user_id).role = "admin"
        db.session.commit()


def admin_of(app):
    """A third account, so neither person in the session is the admin."""
    client = app.test_client()
    body = dict(email="admin@x.ac.in", password="correct-horse", consent=True, name="Ada")
    user_id = client.post("/api/auth/signup", json=body).json["id"]
    make_admin(app, user_id)
    return client


def kinds(client):
    return [n["kind"] for n in client.get("/api/notifications").json["items"]]


def test_the_category_sets_the_priority_and_the_queue_follows_it(app):
    learner, teacher, a, b = people(app)
    admin = admin_of(app)
    for category in ("bug", "credits", "safety"):
        assert learner.post("/api/reports", json=dict(category=category, reason=category)).status_code == 201
    assert learner.post("/api/reports", json=dict(category="nonsense", reason="x")).status_code == 400
    queue = admin.get("/api/admin/reports").json
    assert [(t["category"], t["priority"], t["reported"]) for t in queue] == [
        ("safety", "urgent", None), ("credits", "high", None), ("bug", "low", None)]
    assert kinds(admin) == ["ticket_new"] * 3 and kinds(teacher) == []
    url = f"/api/admin/reports/{queue[-1]['id']}/priority"
    assert learner.post(url, json=dict(priority="urgent")).status_code == 403
    assert admin.post(url, json=dict(priority="urgent")).status_code == 200
    assert [t["category"] for t in admin.get("/api/admin/reports").json] == ["bug", "safety", "credits"]


def test_a_ticket_about_a_session_names_the_other_person_and_only_your_own_session(app):
    learner, teacher, a, b = people(app)
    admin = admin_of(app)
    sid = book(learner, b).json["id"]
    assert admin.post("/api/reports", json=dict(reason="x", session_id=sid)).status_code == 404
    assert learner.post("/api/reports", json=dict(reason="Left early", session_id=sid)).status_code == 201
    [ticket] = learner.get("/api/reports").json
    assert (ticket["reported"], ticket["category"], ticket["refund"]) == ("Tia", "teaching", None)


@pytest.mark.parametrize("settled", [True, False])
def test_a_refund_leaves_the_learner_having_paid_nothing(app, settled):
    learner, teacher, a, b = people(app)
    admin = admin_of(app)
    sid = book(learner, b, hours=2.0).json["id"]
    just_ended(app, sid)
    confirm(learner, sid, rating=1)
    if settled:
        take_quizzes(app, sid)
    confirm(teacher, sid)
    assert money(learner) == (1.0 if settled else 3.0)
    learner.post("/api/reports", json=dict(category="teaching", reason="Did not teach", session_id=sid))
    [ticket] = admin.get("/api/admin/reports").json
    assert ticket["refund"] == "open"
    url = f"/api/admin/reports/{ticket['id']}/refund"
    assert learner.post(url).status_code == 403
    assert admin.post(url).json["refund"] == "done"
    assert admin.post(url).status_code == 409
    if not settled:  # the quizzes arriving later must not charge it after all
        take_quizzes(app, sid)
    assert money(learner) == 3.0 and money(teacher) == 3.0
    [s] = learner.get("/api/sessions").json
    assert s["refunded"] and s["settled"]
    assert "refunded" in kinds(learner) and "refunded" in kinds(teacher)


def test_the_teacher_hears_of_a_rating_once_the_session_settles(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    just_ended(app, sid)
    confirm(learner, sid, rating=5)
    confirm(teacher, sid)
    assert "rated" not in kinds(teacher)
    take_quizzes(app, sid)
    teacher.get("/api/sessions")
    with app.app_context():
        from backend.models import LearningSession
        from backend.sessions import finish
        finish(db.session.get(LearningSession, sid))
        finish(db.session.get(LearningSession, sid))
        db.session.commit()
    assert kinds(teacher).count("rated") == 1


def test_converting_an_old_database_keeps_its_reports_and_credits(tmp_path):
    path = tmp_path / "old.db"
    config = dict(TESTING=True, SECRET_KEY="t", SQLALCHEMY_DATABASE_URI=f"sqlite:///{path.as_posix()}")
    old_database(path, f"""
        INSERT INTO users VALUES (1, 'a@x.ac.in', '{generate_password_hash("correct-horse")}', 'student', {AT}, {AT});
        INSERT INTO student_profiles VALUES (1, 'Asha', '');
        INSERT INTO credit_ledger VALUES (1, 1, 3.0, 'starter', NULL, {AT});
    """)
    with closing(sqlite3.connect(path)) as old:  # as the tables were before tickets
        old.executescript("""
            DROP TABLE tickets;
            CREATE TABLE reports (id INTEGER PRIMARY KEY, reporter_id INTEGER, reported_id INTEGER, reason TEXT,
                                  status TEXT, created_at DATETIME);
            CREATE TABLE ticket_details (report_id INTEGER PRIMARY KEY, session_id INTEGER, reply TEXT,
                                         block_advised BOOLEAN);
            INSERT INTO reports VALUES (7, 1, 1, 'Rude', 'resolved', '2026-12-01 10:00:00.000000');
            INSERT INTO ticket_details VALUES (7, NULL, 'Spoken to.', 0);
            ALTER TABLE credit_ledger RENAME TO x;
            CREATE TABLE credit_ledger (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, amount FLOAT NOT NULL,
                reason VARCHAR(10) NOT NULL CHECK (reason IN ('starter', 'learn', 'teach', 'no_show')),
                session_id INTEGER, created_at DATETIME NOT NULL);
            INSERT INTO credit_ledger SELECT * FROM x;
            DROP TABLE x;
        """)
    with pytest.raises(RuntimeError, match="convert_tickets"):
        create_app(config)
    assert convert(path).is_file()
    assert convert(path) is None
    assert migrate(path)
    converted = create_app(config)
    client = converted.test_client()
    client.post("/api/auth/login", json=dict(email="a@x.ac.in", password="correct-horse"))
    [ticket] = client.get("/api/reports").json
    assert (ticket["reason"], ticket["reply"], ticket["priority"]) == ("Rude", "Spoken to.", "high")
    assert client.get("/api/credits").json["balance"] == 3.0
    with converted.app_context():
        db.session.execute(db.text("INSERT INTO credit_ledger (user_id, amount_32nds, reason, created_at)"
                                   " VALUES (1, 0, 'refund', '2026-12-30')"))
        db.session.rollback()
        db.engine.dispose()
