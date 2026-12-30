"""What reading pages costs: queries that don't grow with the number of people, and no writes."""
from contextlib import contextmanager
from datetime import datetime, timedelta

from sqlalchemy import event

import backend
from backend import upkeep
from backend.models import (CreditEntry, ExchangeCycle, ExchangeCycleMember, GroupSession, LearningGoal, LearningSession, Mastery,
                            SharedStreak, SkillOffered, StudentProfile, StudyPlan, Teacher, User, UserLanguage, db,
                            grant_teaching_pass, now, utc_now)
from backend.test_api import app  # noqa: F401  (a fixture)
from backend.test_matching import person
from backend.test_plans import make, stuck_in_pandas, writer  # noqa: F401  (writer stands in for the LLM)

GOALS = ("pandas", "sql", "statistics")


@contextmanager
def statements(app):
    """The SQL run inside the block."""
    seen = []
    with app.app_context():
        engine = db.engine
    listen = lambda conn, cursor, statement, *rest: seen.append(statement)
    event.listen(engine, "before_cursor_execute", listen)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", listen)


def add_teachers(app, count, start):
    """Teachers of every goal, half with an account, who want what the learner teaches and share their streak."""
    with app.app_context():
        for n in range(start, start + count):
            user = User(email=f"t{n}@x.ac.in", password_hash="x", consented_at=now())
            db.session.add(user)
            db.session.flush()
            db.session.add_all([StudentProfile(user_id=user.id, name=f"T{n}"), SharedStreak(user_id=user.id),
                                UserLanguage(user_id=user.id, language="english"),
                                LearningGoal(user_id=user.id, skill_id="git", target_level=4)])
            if n % 2:
                db.session.add(Teacher(user_id=user.id, qualification="PhD"))
            db.session.add_all(Mastery(user_id=user.id, skill_id=k, p_known=0.95) for k in ("python_basics", *GOALS))
            for k in GOALS:
                db.session.add(SkillOffered(user_id=user.id, skill_id=k, reported_level=5))
                grant_teaching_pass(user.id, k)
        db.session.commit()


def test_the_matches_page_asks_as_many_queries_for_30_teachers_as_for_3(app):
    learner, lee = person(app, "lee", teaches=["git"], wants=GOALS)
    counts = []
    for more in (3, 27):
        add_teachers(app, more, start=len(counts) * 3)
        with statements(app) as seen:
            matches = learner.get("/api/matches").json
        counts.append(len(seen))
    assert [len(goal["teachers"]) for goal in matches] == [30] * 3
    assert all(t["mutual"] == (["git"] if t["account"] is None else []) for goal in matches for t in goal["teachers"])
    assert counts[0] == counts[1] < 160, counts


def test_opening_every_page_writes_nothing_and_upkeep_does_what_is_due(app):
    learner, lee = person(app, "lee", wants=["pandas"])
    _, tia = person(app, "tia", teaches=["pandas"])
    make(learner)
    stuck_in_pandas(app, lee, tia)  # three unpaid sessions from January, and a plan that is now outdated
    with app.app_context():
        soon = utc_now() + timedelta(hours=5)
        db.session.get(User, lee).role = "admin"  # who can open the admin pages too
        group = GroupSession(teacher_id=tia, skill_id="pandas", starts_at=datetime(2026, 1, 1), hours=1, mode="online",
                             seats=3, level=1, per_hour=1)
        cycle = ExchangeCycle(expires_at=datetime(2026, 1, 1))
        db.session.add(CreditEntry(user_id=lee, amount=20, reason="purchase"))  # the lessons cost 12
        db.session.add_all([group, cycle, LearningSession(learner_id=lee, teacher_id=tia, skill_id="pandas",
                                                          starts_at=soon, hours=1)])
        db.session.flush()
        db.session.add_all(ExchangeCycleMember(cycle_id=cycle.id, user_id=a, teaches_user_id=b, skill_id="pandas")
                           for a, b in ((lee, tia), (tia, lee)))
        db.session.commit()

    pages = [r.rule for r in app.url_map.iter_rules()
             if r.rule.startswith("/api/") and "GET" in r.methods and not r.arguments]
    assert len(pages) > 25
    with statements(app) as seen:
        for page in pages:
            assert learner.get(page).status_code == 200, page
    assert [s for s in seen if not s.lstrip().upper().startswith(("SELECT", "PRAGMA"))] == []
    assert learner.get("/api/cycles").json == []  # expired, though not closed yet
    kinds = lambda: [n["kind"] for n in learner.get("/api/notifications").json["items"]]
    assert kinds() == []

    upkeep.run_due(app)
    assert "reminder" in kinds()
    assert any(e["reason"] == "learn" for e in learner.get("/api/credits").json["entries"])
    with app.app_context():
        assert (GroupSession.query.one().status, ExchangeCycle.query.one().status) == ("cancelled", "dissolved")
        assert StudyPlan.query.one().plan["stuck"] == []  # only its owner's page asks for a rewrite


def test_one_failing_job_does_not_stop_the_others(app, monkeypatch):
    done = []
    monkeypatch.setattr(upkeep, "JOBS", (lambda: 1 / 0, lambda: done.append(1)))
    upkeep.run_due(app)
    assert done == [1]


def test_upkeep_starts_once_with_the_first_request_of_a_real_server(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(upkeep, "start", started.append)
    app = backend.create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'x.db'}", "SECRET_KEY": "x"})
    assert started == []
    for _ in range(2):
        app.test_client().get("/api/skills")
    assert started == [app]
