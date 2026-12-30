"""M10 API tests: a block holds on every way of pairing two people; reports, admin views and notifications."""
from datetime import datetime, timedelta, timezone

import pytest

from backend import plans
from backend.exchange import form_cycles
from backend.models import LearningSession, User, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_exchange import active_ring, ring, run
from backend.test_matching import accept, person
from backend.test_sessions import DAYTIME, book, confirm, people, start
from backend.upkeep import run_due


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """Study plan text comes from the LLM: tests must never call it."""
    monkeypatch.setattr(plans, "write_activities", lambda goal, steps: {})


def pair(app):
    """Asha and Ben, who can each teach the other, with Asha's request accepted and Ben's still waiting."""
    asha, a = person(app, "asha", slots=DAYTIME, teaches=["sql"], wants=["pandas"])
    ben, b = person(app, "ben", slots=DAYTIME, teaches=["pandas"], wants=["sql"])
    accept(asha, ben, b, "pandas")
    waiting = ben.post("/api/match-requests", json=dict(teacher_id=a, skill="sql")).json["id"]
    return asha, a, ben, b, waiting


def plan_peer(client):
    body = dict(goal="pandas", hours_per_week=5, target_date="2999-01-01")
    steps = client.post("/api/study-plans", json=body).json["steps"]
    return next(s["peer"] for s in steps if s["skill"] == "pandas")


def teachers(client):
    return [t["teacher_id"] for goal in client.get("/api/matches").json for t in goal["teachers"]]


def block(client, user_id):
    return client.post("/api/blocks", json=dict(user_id=user_id))


@pytest.mark.parametrize("who", ["the learner", "the teacher"])
def test_a_block_holds_everywhere_whoever_sets_it(app, who):
    asha, a, ben, b, waiting = pair(app)
    sid = book(asha, b).json["id"]
    assert teachers(asha) == [b] and plan_peer(asha)["teacher_id"] == b

    assert (block(asha, b) if who == "the learner" else block(ben, a)).status_code == 201
    assert teachers(asha) == [] and teachers(ben) == []                                   # matching
    assert plan_peer(asha) is None                                                        # study plan
    assert asha.post("/api/match-requests", json=dict(teacher_id=b, skill="pandas")).status_code == 409
    assert asha.post(f"/api/match-requests/{waiting}/accept").status_code == 409          # requests
    assert {r["status"] for r in asha.get("/api/match-requests").json} == {"cancelled"}
    assert book(asha, b).status_code == 409                                               # booking
    assert asha.get("/api/booking-options").json["options"] == []
    assert next(s for s in asha.get("/api/sessions").json if s["id"] == sid)["status"] == "cancelled"
    assert run(app) == 0                                                                  # exchange

    blocker, other = (asha, b) if who == "the learner" else (ben, a)
    assert [x["user_id"] for x in blocker.get("/api/blocks").json] == [other]
    assert blocker.delete(f"/api/blocks/{other}").status_code == 200
    assert teachers(asha) == [b]
    assert asha.get("/api/booking-options").json["options"] == []                         # what ended stays ended


def test_a_block_ends_the_cycle_both_are_in_and_no_new_one_pairs_them(app):
    ((ann, a), (bob, b), (cat, c)), cycle_id = active_ring(app)
    assert block(cat, a).status_code == 201
    assert bob.get("/api/cycles").json == []
    assert book(ann, b).status_code == 409                          # the whole cycle ended, Ann and Bob's too
    assert run(app) == 0


def test_a_block_between_two_members_stops_a_three_cycle(app):
    (ann, a), (bob, b), (cat, c) = ring(app)
    ann.post("/api/match-requests", json=dict(teacher_id=b, skill="pandas"))
    assert block(ann, b).status_code == 201
    assert run(app) == 0


def test_a_blocked_persons_words_are_hidden(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    start(app, sid)
    confirm(learner, sid, rating=2, comment="Unkind words")
    with app.app_context():
        User.query.filter_by(id=b).one().role = "admin"
        db.session.commit()
    teacher.post(f"/api/admin/sessions/{sid}/resolve", json=dict(outcome="no_show_learner"))  # settles it
    assert teacher.get("/api/sessions").json[0]["review"]["comment"] == "Unkind words"
    block(teacher, a)
    assert teacher.get("/api/sessions").json[0]["review"] == dict(rating=2, comment="")


def test_you_can_only_report_or_block_people_you_can_see(app):
    learner, teacher, a, b = people(app)
    stranger = app.test_client()
    s = signup(stranger, email="stranger@x.ac.in").json["id"]       # teaches nothing, no contact
    for bad, status in ((a, 400), ("2", 400), (True, 400), (s, 404), (999, 404)):
        assert block(learner, bad).status_code == status
        assert learner.post("/api/reports", json=dict(user_id=bad, reason="x")).status_code == status
    assert block(stranger, a).status_code == 404
    assert block(stranger, b).status_code == 201                    # a listed teacher shows up in matches
    assert block(teacher, a).status_code == 201                     # a session partner or requester


def test_reports_reach_admins_only(app):
    learner, teacher, a, b = people(app)
    for bad in ("", "   ", "x" * 1001, None):
        assert learner.post("/api/reports", json=dict(user_id=b, reason=bad)).status_code == 400
    assert learner.post("/api/reports", json=dict(user_id=b, reason=" Rude ")).status_code == 201
    for url in ("/api/admin/reports", "/api/admin/users"):
        assert teacher.get(url).status_code == 403
    assert teacher.post("/api/admin/reports/1/resolve").status_code == 403
    assert teacher.get("/api/notifications").json["items"] == []    # the person reported is not told
    with app.app_context():
        db.session.get(User, a).role = "admin"
        db.session.commit()
    [r] = learner.get("/api/admin/reports").json
    assert (r["reporter"], r["reported"], r["reason"], r["status"]) == ("Lee", "Tia", "Rude", "open")
    url = f"/api/admin/reports/{r['id']}/resolve"
    assert learner.post(url, json=dict(reply=" ")).status_code == 400          # a reply is required
    assert learner.post(url, json=dict(reply="Spoken to them.")).json["status"] == "resolved"
    assert learner.post(url, json=dict(reply="Again")).status_code == 409
    assert [(u["name"], u["reports"]) for u in learner.get("/api/admin/users").json] == [("Lee", 0), ("Tia", 1)]


def kinds(client):
    return [n["kind"] for n in client.get("/api/notifications").json["items"]]


def test_a_ticket_can_name_a_session_and_its_sender_reads_the_reply(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    body = dict(user_id=a, reason="Did not come", session_id=sid)
    assert teacher.post("/api/reports", json=dict(body, session_id=999)).status_code == 404
    assert teacher.post("/api/reports", json=body).status_code == 201
    assert learner.get("/api/reports").json == []                      # only your own
    with app.app_context():
        db.session.get(User, a).role = "admin"
        db.session.commit()
    [ticket] = learner.get("/api/admin/reports").json
    learner.post(f"/api/admin/reports/{ticket['id']}/resolve", json=dict(reply="Sorted."))
    [mine] = teacher.get("/api/reports").json
    assert (mine["status"], mine["reply"], mine["session_id"]) == ("resolved", "Sorted.", sid)
    assert teacher.get("/api/notifications").json["items"][0]["kind"] == "ticket_reply"


def test_requests_and_bookings_are_notified(app):
    asha, a, ben, b, waiting = pair(app)
    assert kinds(ben) == ["request"] and kinds(asha) == ["request", "request_accepted"]
    sid = book(asha, b).json["id"]
    assert kinds(ben)[0] == "booked"
    ben.post(f"/api/sessions/{sid}/cancel")
    ben.post(f"/api/match-requests/{waiting}/cancel")
    assert kinds(asha)[:2] == ["request_cancelled", "session_cancelled"]

    inbox = asha.get("/api/notifications").json
    assert inbox["unread"] == 4 and inbox["items"][0]["name"] == "ben"
    assert asha.post("/api/notifications/read").status_code == 200
    assert asha.get("/api/notifications").json["unread"] == 0
    assert ben.get("/api/notifications").json["unread"] > 0          # only your own are marked


def test_cycle_members_are_invited(app):
    people_ = ring(app)
    run(app)
    for client, _ in people_:
        assert kinds(client) == ["cycle_invite"]


def test_reminders_are_written_once_when_due(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    later = book(learner, b).json["id"]
    with app.app_context():
        soon = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=23)
        db.session.get(LearningSession, sid).starts_at = soon
        db.session.get(LearningSession, later).starts_at = soon + timedelta(hours=2)  # 25 h: not yet
        db.session.commit()
    assert kinds(learner) == []                                      # upkeep writes them, not reading
    run_due(app)
    run_due(app)
    assert kinds(learner) == ["reminder"]
    assert kinds(teacher).count("reminder") == 1
    start(app, sid)
    run_due(app)
    assert kinds(learner) == ["reminder_confirm", "reminder"]
    confirm(learner, sid)
    run_due(app)
    assert kinds(learner) == ["reminder_confirm", "reminder"]        # nothing new once confirmed
    assert kinds(teacher)[0] in ("confirm", "reminder_confirm")


def test_nothing_is_notified_across_a_block(app):
    asha, a, ben, b, waiting = pair(app)
    block(asha, b)
    run_due(app)
    assert kinds(asha) == [] and kinds(ben) == []                    # old ones are hidden, none are added


def test_another_persons_session_and_quiz_stay_private(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b, mode="in_person", location="Hostel B").json["id"]
    other = app.test_client()
    signup(other, email="other@x.ac.in")
    assert other.get("/api/sessions").json == [] and other.get("/api/progress").json == []
    assert other.post("/api/quizzes", json=dict(kind="pre", session_id=sid)).status_code == 404
    assert teacher.post("/api/quizzes", json=dict(kind="pre", session_id=sid)).status_code == 404
    assert other.get("/api/notifications").json["items"] == []
    anonymous = app.test_client()
    for url in ("/api/sessions", "/api/booking-options", "/api/notifications", "/api/blocks", "/api/matches"):
        assert anonymous.get(url).status_code == 401
