"""M11 functional tests: the report's "Testing and Evaluation" table as end-to-end flows through the API.

Only what the other test files don't already do: nobody is given mastery, questions or requests behind the
API's back (except in the ranking test, which needs exact levels). Where the report and the app differ, the
app is tested as built: the tutor marketplace and tutor search don't exist (README "Future scope"), there is
no preferred language, and subject and language are hard filters rather than the report's 40% and 15% weights.
"""
from backend.models import Question, QuizAttempt, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import person
from backend.test_sessions import DAYTIME, book, confirm, money, start


def bank(app):
    """The starter questions, approved: what `import-questions --approve` does for a local database."""
    assert app.test_cli_runner().invoke(args=["import-questions", "--approve"]).exit_code == 0


def take(app, client, kind, right=True, **target):
    """Start a quiz through the API and answer every question correctly, or every one wrongly."""
    quiz = client.post("/api/quizzes", json=dict(kind=kind, **target)).json
    with app.app_context():
        banked = [db.session.get(Question, q["id"]) for q in quiz["questions"]]
        # the position of the right option as this quiz shows it
        key = [q["options"].index(b.options[b.answer_index]) for q, b in zip(quiz["questions"], banked)]
    answers = key if right else [(k + 1) % len(q["options"]) for k, q in zip(key, quiz["questions"])]
    if quiz["exam"]:
        client.post(f"/api/quizzes/{quiz['id']}/exam", json=dict(event="start"))
    r = client.post(f"/api/quizzes/{quiz['id']}/answers", json=dict(answers=answers))
    assert r.status_code == 200, r.json
    return r.json


def register(app, name, passes=(), teaches=(), wants=()):
    """Sign up, fill in the profile, pass placement quizzes (prerequisites first) and list skills."""
    client = app.test_client()
    uid = signup(client, email=f"{name}@x.ac.in", name=name).json["id"]
    profile = dict(name=name, languages=[dict(language="english")], availability=DAYTIME)
    assert client.put("/api/profile", json=profile).status_code == 200
    for skill in passes:
        assert take(app, client, "placement", skill=skill)["mastery"] > 0.85
    for skill in teaches:
        assert take(app, client, "teach", skill=skill)["passed"]
    r = client.put("/api/profile/skills", json=dict(
        offered=[dict(skill=k, reported_level=4) for k in teaches],
        goals=[dict(skill=k, target_level=4) for k in wants]))
    assert r.status_code == 200, r.json
    return client, uid


def stored(app, user_id):
    """{(kind, skill, session): answers stored} for one user."""
    with app.app_context():
        found = {}
        for a in QuizAttempt.query.filter_by(user_id=user_id):
            found[a.kind, a.skill_id, a.session_id] = found.get((a.kind, a.skill_id, a.session_id), 0) + 1
        return found


def test_register_match_request_book_and_quiz(app):
    bank(app)
    tia, b = register(app, "tia", passes=["python_basics", "pandas"], teaches=["pandas"])
    lee, a = register(app, "lee", wants=["pandas"])

    # registration and login
    assert signup(app.test_client(), email="a" * 250 + "@x.ac.in").status_code == 400
    lee.post("/api/auth/logout")
    assert lee.get("/api/matches").status_code == 401
    assert lee.post("/api/auth/login", json=dict(email="lee@x.ac.in", password="longenough")).status_code == 200

    # profile management
    update = dict(name="Lee K", education_level="B.Tech year 1", availability=DAYTIME,
                  languages=[dict(language="english"), dict(language="hindi")])
    assert lee.put("/api/profile", json=update).status_code == 200
    profile = lee.get("/api/profile").json
    assert (profile["name"], profile["education_level"], len(profile["languages"])) == ("Lee K", "B.Tech year 1", 2)
    assert profile["goals"] == [dict(skill="pandas", target_level=4)]

    # one-way match: Lee has nothing to teach back
    [goal] = lee.get("/api/matches").json
    [teacher] = goal["teachers"]
    assert (teacher["teacher_id"], teacher["mutual"]) == (b, [])

    # requests are sent and their status updated
    send = dict(teacher_id=b, skill="pandas")
    first = lee.post("/api/match-requests", json=send).json
    assert first["status"] == "pending"
    assert tia.post(f"/api/match-requests/{first['id']}/decline").json["status"] == "declined"
    assert book(lee, b).status_code == 409                              # declined: nothing to book
    second = lee.post("/api/match-requests", json=send).json
    assert tia.post(f"/api/match-requests/{second['id']}/accept").json["status"] == "accepted"
    session = book(lee, b).json
    assert (session["status"], session["settled"]) == ("scheduled", False)

    # quizzes around the session, then both confirm
    assert take(app, lee, "pre", right=False, session_id=session["id"])["score"] == 0
    start(app, session["id"])
    assert take(app, lee, "post", session_id=session["id"])["score"] == 5
    confirm(lee, session["id"], rating=5)
    assert confirm(tia, session["id"]).json["result"] == "settled"
    assert money(lee) == 2.0 and money(tia) == 4.25                     # 3 - 1; 3 + 1 x 1.25
    [done] = lee.get("/api/sessions").json
    assert (done["status"], done["settled"]) == ("completed", True)
    assert lee.get("/api/progress").json[0]["hours_learned"] == 1.0
    assert tia.get("/api/teaching-scores").json["topics"][0]["sessions"] == 1

    # results are stored against the right user and topic
    assert stored(app, a) == {("pre", "pandas", session["id"]): 3, ("post", "pandas", session["id"]): 5}
    assert stored(app, b) == {("placement", "python_basics", None): 10, ("placement", "pandas", None): 10}
    mine = {n["id"]: n["mastery"] for n in lee.get("/api/skill-tree").json["nodes"] if n["mastery"]}
    assert list(mine) == ["pandas"]


def test_both_sides_see_a_mutual_match(app):
    bank(app)
    asha, a = register(app, "asha", passes=["sql"], teaches=["sql"], wants=["pandas"])
    ben, b = register(app, "ben", passes=["python_basics", "pandas"], teaches=["pandas"], wants=["sql"])
    for client, other, skill in ((asha, b, "sql"), (ben, a, "pandas")):
        [goal] = client.get("/api/matches").json
        assert [(t["teacher_id"], t["mutual"]) for t in goal["teachers"]] == [(other, [skill])]


def test_three_person_cycle_from_the_command_line_to_active(app):
    bank(app)
    people = [register(app, "ann", passes=["sql"], teaches=["sql"], wants=["pandas"]),
              register(app, "bob", passes=["python_basics", "pandas"], teaches=["pandas"], wants=["git"]),
              register(app, "cat", passes=["git"], teaches=["git"], wants=["sql"])]
    assert "1 cycles proposed" in app.test_cli_runner().invoke(args=["form-cycles"]).output
    for client, _ in people:
        [cycle] = client.get("/api/cycles").json
        assert len(cycle["steps"]) == 3 and cycle["status"] == "proposed"
        assert client.get("/api/notifications").json["items"][0]["kind"] == "cycle_invite"
        assert client.post(f"/api/cycles/{cycle['id']}/accept").status_code == 200
    for client, _ in people:
        assert client.get("/api/cycles").json[0]["status"] == "active"
        assert len(client.get("/api/booking-options").json["options"]) == 1


def test_ranking_follows_level_and_goal(app):
    from backend.models import Mastery
    lee, a = person(app, "lee", slots=DAYTIME, wants=["pandas"])
    lee.put("/api/profile/skills", json=dict(goals=[dict(skill="pandas", target_level=5)]))  # mastery 0.9
    _, near = person(app, "near", slots=DAYTIME, teaches=["pandas"])
    _, far = person(app, "far", slots=DAYTIME, teaches=["pandas"])
    with app.app_context():
        for uid, p in ((near, 0.86), (far, 0.92)):
            db.session.get(Mastery, (uid, "pandas")).p_known = p
        db.session.add(Mastery(user_id=a, skill_id="pandas", p_known=0.55))
        db.session.add(Mastery(user_id=a, skill_id="python_basics", p_known=0.95))
        db.session.commit()
    [goal] = lee.get("/api/matches").json
    # beginner: (15 teaching + 20 x fit + 15 + 15 + 10 x goal) / 90, gaps 0.37 and 0.31 from 0.3
    # far: 15 + 15.3 + 30 + 10 = 70.3 -> 78;  near: 15 + 19.3 + 30 + 0 = 64.3 -> 71
    assert [(t["teacher_id"], t["score"]) for t in goal["teachers"]] == [(far, 75), (near, 69)]
