"""M9 API tests: building, editing and regenerating study plans. The LLM is never called."""
import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from backend import generator, plans
from backend.generator import GenerationError, write_activities
from backend.models import LearningSession, Mastery, SessionMastery, StudyPlan, User, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import person


@pytest.fixture(autouse=True)
def writer(monkeypatch):
    """Stands in for the LLM: records each request and answers with numbered text."""
    calls = []

    def fake(goal_name, steps):
        calls.append(steps)
        return {s["skill"]: dict(activities=f"draft {len(calls)}", revision="review it") for s in steps}

    monkeypatch.setattr(plans, "write_activities", fake)
    return calls


def in_days(n):
    return (plans.today() + timedelta(days=n)).isoformat()


def make(client, goal="pandas", hours=6, days=60):
    return client.post("/api/study-plans", json=dict(goal=goal, hours_per_week=hours, target_date=in_days(days)))


def edit(client, plan_id, skill, activities="my own", revision=""):
    return client.put(f"/api/study-plans/{plan_id}/steps/{skill}",
                      json=dict(activities=activities, revision=revision))


def master(app, user_id, skill):
    with app.app_context():
        db.session.add(Mastery(user_id=user_id, skill_id=skill, p_known=0.9))
        db.session.commit()


def test_plan_orders_the_steps_dates_them_and_names_a_peer(app, writer):
    learner, _ = person(app, "lee")
    _, tia = person(app, "tia", teaches=["pandas", "python_basics"])
    r = make(learner)
    assert r.status_code == 201, r.json
    plan = r.json
    # python_basics 4 + 16 x 0.2 = 7.2 -> 7.5 h, pandas 10.4 -> 10.5 h; at 6 h a week, 9 and 21 days
    assert [(s["skill"], s["hours"], s["done_by"]) for s in plan["steps"]] == [
        ("python_basics", 7.5, in_days(9)), ("pandas", 10.5, in_days(21))]
    assert plan["total_hours"] == 18 and plan["finish"] == in_days(21) and plan["realistic"]
    assert [s["peer"]["teacher_id"] for s in plan["steps"]] == [tia, tia]
    assert plan["steps"][0]["activities"] == "draft 1" and not plan["ai_failed"]
    assert [s["skill"] for s in writer[0]] == ["python_basics", "pandas"]
    assert learner.get("/api/study-plans").json == [plan] and len(writer) == 1   # reading doesn't rewrite


def test_unrealistic_target_date_is_flagged(app):
    learner, _ = person(app, "lee")
    plan = make(learner, days=7).json
    assert not plan["realistic"] and plan["needed_hours_per_week"] == 18


def test_bad_inputs_and_mastered_goals_are_refused(app):
    learner, uid = person(app, "lee")
    assert make(learner, goal="nope").status_code == 400
    for hours in (0, 81, "6", True):
        assert make(learner, hours=hours).status_code == 400
    assert make(learner, days=0).status_code == 400
    r = learner.post("/api/study-plans", json=dict(goal="pandas", hours_per_week=6, target_date="soon"))
    assert r.status_code == 400
    master(app, uid, "python_basics")
    assert make(learner, goal="python_basics").status_code == 409
    assert [s["skill"] for s in make(learner).json["steps"]] == ["pandas"]   # mastered prerequisite left out


def test_edits_survive_regeneration_and_only_the_owner_can_make_them(app, writer):
    learner, _ = person(app, "lee")
    other, _ = person(app, "oz")
    pid = make(learner).json["id"]
    assert edit(other, pid, "pandas").status_code == 404
    assert edit(learner, pid, "sql").status_code == 404
    assert edit(learner, pid, "pandas", activities="x" * 2001).status_code == 400
    assert edit(learner, pid, "pandas").json["steps"][1]["edited"]

    again = make(learner, hours=9)
    assert again.status_code == 200 and again.json["id"] == pid
    assert [s["activities"] for s in again.json["steps"]] == ["draft 2", "my own"]
    assert [s["skill"] for s in writer[1]] == ["python_basics"]

    edit(learner, pid, "pandas", activities="")      # cleared: the LLM writes it again next time
    assert make(learner).json["steps"][1]["activities"] == "draft 3"
    assert len(learner.get("/api/study-plans").json) == 1


def test_an_edit_saved_while_the_llm_is_writing_is_kept(app, monkeypatch):
    learner, _ = person(app, "lee")
    make(learner)

    def slow(goal_name, steps):
        with Session(db.engine) as elsewhere:       # another request saves an edit meanwhile
            row = elsewhere.query(StudyPlan).one()
            steps_now = [dict(s, activities="typed meanwhile", edited=True) for s in row.plan["steps"]]
            row.plan = dict(row.plan, steps=steps_now)
            elsewhere.commit()
        return {s["skill"]: dict(activities="from the LLM", revision="") for s in steps}

    monkeypatch.setattr(plans, "write_activities", slow)
    assert [s["activities"] for s in make(learner).json["steps"]] == ["typed meanwhile"] * 2


def test_plan_works_without_the_llm_and_keeps_old_text(app, monkeypatch):
    learner, _ = person(app, "lee")

    def down(goal_name, steps):
        raise GenerationError("Ollama is not running")

    monkeypatch.setattr(plans, "write_activities", down)
    plan = make(learner).json
    assert plan["ai_failed"] and plan["total_hours"] == 18
    assert [s["activities"] for s in plan["steps"]] == ["", ""]


def stuck_in_pandas(app, learner_id, teacher_id):
    """12 h of pandas (expected 10.4) over 3 sessions with this teacher; mastery only rose 0.20 -> 0.26."""
    with app.app_context():
        for day in (1, 2, 3):
            s = LearningSession(learner_id=learner_id, teacher_id=teacher_id, skill_id="pandas", hours=4,
                                status="completed", starts_at=datetime(2026, 1, day),
                                learner_confirmed=True, teacher_confirmed=True)
            db.session.add(s)
            db.session.flush()
            db.session.add(SessionMastery(session_id=s.id, before=0.18 + 0.02 * day, after=0.20 + 0.02 * day))
        db.session.commit()


def test_getting_stuck_regenerates_the_plan_and_offers_another_teacher(app, writer):
    learner, lee = person(app, "lee")
    _, first = person(app, "first", teaches=["pandas"])
    _, second = person(app, "second", teaches=["pandas"])
    plan = make(learner).json
    assert plan["steps"][1]["peer"]["teacher_id"] == first
    edit(learner, plan["id"], "python_basics")

    stuck_in_pandas(app, lee, first)
    [stale] = learner.get("/api/study-plans").json
    assert stale["outdated"] and len(writer) == 1          # reading says so, and leaves it at that
    [plan] = learner.post("/api/study-plans/refresh").json
    assert not plan["outdated"]
    basics, pandas = plan["steps"]
    assert pandas["stuck"] and pandas["weak_prerequisites"] == ["python_basics"]
    assert pandas["peer"]["teacher_id"] == second          # not the one they were stuck with
    assert pandas["activities"] == "draft 2" and basics["activities"] == "my own"
    [asked] = writer[1]
    assert asked["skill"] == "pandas" and asked["stuck"] and asked["weak"] == ["Python Basics"]

    learner.post("/api/study-plans/refresh")
    assert len(writer) == 2                                # once per time they get stuck


def test_a_mastered_step_is_marked_done(app):
    learner, uid = person(app, "lee")
    person(app, "tia", teaches=["python_basics"])
    make(learner)
    master(app, uid, "python_basics")
    basics = learner.get("/api/study-plans").json[0]["steps"][0]
    assert basics["done"] and basics["peer"] is None


def test_write_activities_keeps_only_the_steps_asked_for():
    reply = ('{"steps": [{"skill": "pandas", "activities": " clean a CSV ", "revision": "%s"},'
             ' {"skill": "other", "activities": "a", "revision": "b"}]}') % ("x" * 3000)
    sent = {}

    def client(body):
        sent.update(body)
        return dict(done_reason="stop", message=dict(content=reply))

    steps = [dict(skill="pandas", name="Pandas", hours=10.5, stuck=True, weak=["Python Basics"])]
    texts = write_activities("Pandas", steps, client)
    assert list(texts) == ["pandas"] and texts["pandas"]["activities"] == "clean a CSV"
    assert len(texts["pandas"]["revision"]) == 2000
    assert "Python Basics" in sent["messages"][0]["content"]
    with pytest.raises(GenerationError):
        write_activities("Pandas", [dict(skill="sql", name="SQL", hours=1)], client)


def test_ollama_not_running_is_a_generation_error(monkeypatch):
    def refused(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", refused)
    with pytest.raises(GenerationError):
        write_activities("Pandas", [dict(skill="sql", name="SQL", hours=1)])


def test_ollama_then_groq_then_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "q")
    reply = json.dumps(dict(steps=[dict(skill="sql", activities="join two tables", revision="")]))
    replies = {
        generator.URL: dict(done_reason="stop", message=dict(content=reply)),
        generator.GROQ_URL: dict(choices=[dict(finish_reason="stop", message=dict(content=reply))]),
        generator.GEMINI_URL: dict(candidates=[dict(finishReason="STOP", content=dict(parts=[dict(text=reply)]))]),
    }
    down, asked, sent = set(), [], []

    def post(body, url=generator.URL, headers=None, timeout=None):
        asked.append(url)
        sent.append(json.dumps(body))
        if url in down:
            raise OSError("429")
        return replies[url]

    monkeypatch.setattr(generator, "_post", post)
    steps = [dict(skill="sql", name="SQL", hours=1, email="a@b.edu")]
    for url in replies:
        asked.clear()
        assert write_activities("SQL", steps)["sql"]["activities"] == "join two tables"
        assert asked[-1] == url and set(asked[:-1]) == down
        down.add(url)
    with pytest.raises(GenerationError, match="Ollama.*Groq.*Gemini"):
        write_activities("SQL", steps)
    assert not any("a@b.edu" in body for body in sent)


def test_the_admin_puts_gemini_first_and_unknown_names_are_never_sent(app, monkeypatch):
    client = app.test_client()
    uid = signup(client).json["id"]
    with app.app_context():
        db.session.get(User, uid).role = "admin"
        db.session.commit()
    url = "/api/admin/ai-provider"
    assert client.get(url).json == dict(provider="ollama")
    assert client.put(url, json=dict(provider="gemini")).status_code == 409   # no key on the server
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert client.put(url, json=dict(provider="gemini")).status_code == 200

    asked = []

    def post(body, url=generator.URL, headers=None, timeout=0):
        asked.append(url)
        raise OSError("down")

    monkeypatch.setattr(generator, "_post", post)
    with app.app_context():
        with pytest.raises(GenerationError):
            write_activities("SQL", [dict(skill="sql", name="SQL", hours=1)])
        assert asked == [generator.GEMINI_URL, generator.URL]
        asked.clear()
        for goal, step in (("lee@x.ac.in", "SQL"), ("SQL", "lee@x.ac.in")):
            with pytest.raises(GenerationError, match="not sent"):
                write_activities(goal, [dict(skill="sql", name=step, hours=1)])
        assert asked == []


def test_plan_text_is_given_up_before_the_tunnel_drops_the_request(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "q")
    clock, waits = [1000.0], []
    monkeypatch.setattr(generator.time, "monotonic", lambda: clock[0])

    def hang(body, url=generator.URL, headers=None, timeout=None):
        waits.append(timeout)
        clock[0] += timeout
        raise TimeoutError

    monkeypatch.setattr(generator, "_post", hang)
    with pytest.raises(GenerationError):
        write_activities("SQL", [dict(skill="sql", name="SQL", hours=1)])
    assert len(waits) == 3 and sum(waits) <= generator.PLAN_WAIT + 0.01
