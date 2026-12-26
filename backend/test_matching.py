"""M7 API tests: hard filters, ranking, mutual matches and match requests."""
from backend.models import Mastery, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)


def person(app, name, languages=("english",), slots=(), teaches=(), wants=()):
    """A signed-up user with a profile; teaching a skill gives 0.95 mastery in it and Python basics."""
    client = app.test_client()
    uid = signup(client, email=f"{name}@x.ac.in", name=name).json["id"]
    client.put("/api/profile", json=dict(name=name, languages=[dict(language=l) for l in languages],
                                         availability=[list(s) for s in slots]))
    if teaches:
        with app.app_context():
            db.session.add_all(Mastery(user_id=uid, skill_id=k, p_known=0.95)
                               for k in {"python_basics", *teaches})
            db.session.commit()
    r = client.put("/api/profile/skills", json=dict(
        offered=[dict(skill=k, reported_level=5) for k in teaches],
        goals=[dict(skill=k, target_level=4) for k in wants]))
    assert r.status_code == 200, r.json
    return client, uid


def test_matches_are_filtered_and_ranked(app):
    free = [(0, 0), (1, 1)]
    learner, _ = person(app, "lee", slots=free, wants=["pandas"])
    _, busy = person(app, "busy", teaches=["pandas"])
    _, free_too = person(app, "free", slots=free, teaches=["pandas"])
    person(app, "tamil_only", languages=("tamil",), slots=free, teaches=["pandas"])
    [goal] = learner.get("/api/matches").json
    assert goal["skill"] == "pandas" and goal["blocked"] is None
    assert [t["teacher_id"] for t in goal["teachers"]] == [free_too, busy]   # tamil_only filtered out
    first, second = goal["teachers"]
    # beginner, level fit 0 (gap 0.95): (15 x 1 + 15 x 1 + 10 x 1) / 60 = 67; no shared slot: 25 / 60 = 42
    assert (first["score"], second["score"]) == (67, 42)
    assert first["reasons"] == ["availability", "goal_fit"]   # no sessions yet: attendance isn't a reason
    assert set(first) == {"teacher_id", "name", "score", "reasons", "mutual"}


def test_mutual_match(app):
    asha, _ = person(app, "asha", teaches=["sql"], wants=["pandas"])
    person(app, "ben", teaches=["pandas"], wants=["sql"])
    [goal] = asha.get("/api/matches").json
    assert goal["teachers"][0]["mutual"] == ["sql"]


def test_request_lifecycle(app):
    learner, a = person(app, "lee", wants=["pandas"])
    teacher, b = person(app, "tia", teaches=["pandas"])
    other, _ = person(app, "oz")
    send = dict(teacher_id=b, skill="pandas")

    assert learner.post("/api/match-requests", json=dict(teacher_id=a, skill="pandas")).status_code == 409
    assert learner.post("/api/match-requests", json=dict(teacher_id=b, skill="sql")).status_code == 409
    rid = learner.post("/api/match-requests", json=send).json["id"]
    assert learner.post("/api/match-requests", json=send).status_code == 409        # already open

    url = f"/api/match-requests/{rid}/"
    assert other.post(url + "accept").status_code == 404
    assert learner.post(url + "accept").status_code == 409                          # only the teacher
    assert teacher.post(url + "cancel").status_code == 409                          # pending: decline instead
    assert teacher.post(url + "accept").json["status"] == "accepted"
    assert teacher.post(url + "decline").status_code == 409
    assert teacher.post(url + "cancel").json["status"] == "cancelled"
    [seen] = teacher.get("/api/match-requests").json
    assert seen["name"] == "lee" and seen["status"] == "cancelled"
    assert other.get("/api/match-requests").json == []
    assert learner.post("/api/match-requests", json=send).status_code == 201       # can ask again
