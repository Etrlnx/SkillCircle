"""M17 API tests: teacher accounts, their separate login, and who they are matched with."""
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import person

TEACHER = dict(teacher=True, qualification="M.Tech", institution="Anna University")


def login(app, email, **extra):
    return app.test_client().post("/api/auth/login", json=dict(email=email, password="longenough", **extra))


def test_teacher_signup_and_separate_login(app):
    client = app.test_client()
    assert signup(client, "meena@x.in", teacher=True).status_code == 400  # no qualification
    made = signup(client, "meena@x.in", **TEACHER)
    assert made.status_code == 201 and made.json["teacher"]
    assert client.get("/api/profile").json["teacher"] == dict(qualification="M.Tech", institution="Anna University",
                                                            college_verified=False, college_domain="", level=1, offers_discount=False)
    assert client.get("/api/dashboard").json["teacher"]
    signup(app.test_client(), "ravi@x.in")

    assert login(app, "meena@x.in", teacher=True).status_code == 200
    assert login(app, "meena@x.in").status_code == 403
    assert login(app, "ravi@x.in").status_code == 200
    assert login(app, "ravi@x.in", teacher=True).status_code == 403


def test_student_cannot_become_a_teacher_from_the_profile(app):
    client = app.test_client()
    signup(client, "ravi@x.in")
    body = dict(name="Ravi", languages=[dict(language="english")], teacher=dict(qualification="PhD"))
    assert client.put("/api/profile", json=body).json["teacher"] is None


def test_teachers_are_matched_only_with_teachers(app):
    """One teacher account and one student teach sql; a teacher learner sees only the teacher."""
    _, teacher = person(app, "meena", teaches=["sql"], account=TEACHER)
    _, student = person(app, "ravi", teaches=["sql"])
    learner_teacher, _ = person(app, "kumar", wants=["sql"], account=TEACHER)
    learner_student, _ = person(app, "divya", wants=["sql"])

    def offered(client):
        return {t["teacher_id"]: t["account"] for t in client.get("/api/matches").json[0]["teachers"]}

    assert set(offered(learner_teacher)) == {teacher}
    assert set(offered(learner_student)) == {teacher, student}
    assert offered(learner_student)[teacher]["qualification"] == "M.Tech" and offered(learner_student)[student] is None
    refused = learner_teacher.post("/api/match-requests", json=dict(teacher_id=student, skill="sql"))
    assert refused.status_code == 409
