"""Group sessions: seats, the price of a seat, the three-student minimum and settlement."""
from datetime import datetime, timedelta, timezone
from itertools import count

from backend.models import GroupSession, LearningSession, db
from backend.test_api import app  # noqa: F401  (app is a fixture)
from backend.test_matching import person
from backend.test_pricing import top_up
from backend.test_sessions import DAYTIME, confirm, money, take_quizzes
from backend.test_teachers import TEACHER
from backend.upkeep import run_due

_days = count(40)  # away from the days other tests book


def host(app):
    return person(app, "meena", slots=DAYTIME, teaches=["pandas"], account=TEACHER)


def student(app, name, credits=20):
    client, uid = person(app, name, wants=["pandas"])
    if credits:
        top_up(app, uid, credits)
    return client


def open_group(teacher, seats=4):
    day = datetime.now(timezone.utc).date() + timedelta(days=next(_days))
    return teacher.post("/api/groups", json=dict(skill="pandas", starts_at=f"{day}T10:00:00+05:30", hours=1.0,
                                                 seats=seats, location="meet.example/abc"))


def begin(app, group_id):
    with app.app_context():
        then = datetime(2026, 1, 5, 10)
        db.session.get(GroupSession, group_id).starts_at = then
        for s in LearningSession.query:
            s.starts_at = then
        db.session.commit()


def test_only_teacher_accounts_host_and_a_seat_is_cheap_and_needs_earned_or_bought_credits(app):
    teacher, _ = host(app)
    asha = student(app, "asha", credits=0)
    assert open_group(asha).status_code == 403
    assert open_group(teacher, seats=2).status_code == 400
    assert open_group(teacher, seats=9).status_code == 400
    assert asha.get("/api/groups").json["host_skills"] == []
    group = open_group(teacher).json["groups"][0]
    assert (group["per_hour"], group["hosting"]) == (3, True)            # 2 x 1.25 for intermediate, rounded up
    assert asha.get("/api/groups").json["groups"][0]["location"] == ""   # not until they join
    r = asha.post(f"/api/groups/{group['id']}/join")
    assert r.status_code == 409 and "starter" in r.json["error"]


def test_seats_fill_up_and_each_student_is_charged_their_own(app):
    teacher, _ = host(app)
    group = open_group(teacher, seats=3).json["groups"][0]
    url = f"/api/groups/{group['id']}/join"
    students = [student(app, name) for name in ("asha", "bala", "chitra", "dev")]
    for client in students[:3]:
        assert client.post(url).status_code == 201
    assert students[0].post(url).status_code == 409                      # already in
    assert students[3].post(url).status_code == 409                      # full
    assert students[0].get("/api/credits").json["committed"] == 3
    assert students[0].get("/api/groups").json["groups"][0]["location"] == "meet.example/abc"

    begin(app, group["id"])
    for client in students[:3]:
        [s] = client.get("/api/sessions").json
        take_quizzes(app, s["id"])
        confirm(client, s["id"])
        assert confirm(teacher, s["id"]).json["result"] == "settled"
    assert money(teacher) == 3 + 3 * 3
    assert money(students[0]) == 23 - 3
    assert teacher.get("/api/dashboard").json["hours_taught"] == 1.0     # one hour, however many sat in it


def test_a_group_with_fewer_than_three_is_off_and_charges_nobody(app):
    teacher, _ = host(app)
    group = open_group(teacher).json["groups"][0]
    asha, bala = student(app, "asha"), student(app, "bala")
    for client in (asha, bala):
        client.post(f"/api/groups/{group['id']}/join")
    begin(app, group["id"])
    run_due(app)
    [s] = asha.get("/api/sessions").json
    assert s["status"] == "cancelled" and s["group"]
    assert confirm(asha, s["id"]).status_code == 409
    assert (money(asha), asha.get("/api/credits").json["committed"]) == (23, 0)
    assert "group_off" in [n["kind"] for n in teacher.get("/api/notifications").json["items"]]


def test_the_host_can_call_a_group_off_and_its_time_is_taken_meanwhile(app):
    teacher, _ = host(app)
    group = open_group(teacher).json["groups"][0]
    asha = student(app, "asha")
    asha.post(f"/api/groups/{group['id']}/join")
    again = teacher.post("/api/groups", json=dict(skill="pandas", starts_at=group["starts_at"], hours=1.0, seats=3))
    assert again.status_code == 409
    assert asha.post(f"/api/groups/{group['id']}/cancel").status_code == 404
    assert teacher.post(f"/api/groups/{group['id']}/cancel").json["groups"] == []
    assert asha.get("/api/credits").json["committed"] == 0


def test_a_group_needs_a_language_in_common(app):
    teacher, _ = host(app)
    group = open_group(teacher).json["groups"][0]
    tara, uid = person(app, "tara", languages=("tamil",), wants=["pandas"])
    top_up(app, uid, 20)
    assert tara.get("/api/groups").json["groups"] == []
    r = tara.post(f"/api/groups/{group['id']}/join")
    assert r.status_code == 409 and "language" in r.json["error"]


def test_the_host_changes_the_link_for_every_seat(app):
    teacher, _ = host(app)
    group = open_group(teacher).json["groups"][0]
    asha, bala = student(app, "asha"), student(app, "bala")
    for client in (asha, bala):
        client.post(f"/api/groups/{group['id']}/join")
    url = f"/api/groups/{group['id']}/location"
    assert asha.put(url, json=dict(location="x")).status_code == 404
    assert teacher.put(url, json=dict(location="meet.example/new")).json["groups"][0]["location"] == "meet.example/new"
    [a], [b] = asha.get("/api/sessions").json, bala.get("/api/sessions").json
    assert a["location"] == b["location"] == "meet.example/new"
    assert "location" in [n["kind"] for n in asha.get("/api/notifications").json["items"]]
    url = f"/api/sessions/{a['id']}/location"
    assert asha.put(url, json=dict(location="x")).status_code == 403
    assert teacher.put(url, json=dict(location="meet.example/2")).status_code == 200
    assert bala.get("/api/sessions").json[0]["location"] == "meet.example/2"
