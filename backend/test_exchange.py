"""M8 API tests: proposing cycles, acceptance, dropout and the gap rule around a 3-person cycle."""
from datetime import datetime

from backend.exchange import form_cycles
from backend.models import ExchangeCycle, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import person
from backend.test_sessions import agree, book, confirm, money, start, take_quizzes

FREE = [(day, hour) for day in range(7) for hour in range(6, 16)]


def ring(app, slots=(FREE, FREE, FREE)):
    """Ann teaches sql and wants pandas, which Bob teaches; Bob wants git from Cat; Cat wants sql from Ann."""
    return [person(app, "ann", slots=slots[0], teaches=["sql"], wants=["pandas"]),
            person(app, "bob", slots=slots[1], teaches=["pandas"], wants=["git"]),
            person(app, "cat", slots=slots[2], teaches=["git"], wants=["sql"])]


def run(app):
    with app.app_context():
        return form_cycles()


def test_three_cycle_is_proposed_and_becomes_active_when_all_accept(app):
    (ann, a), (bob, b), (cat, c) = ring(app)
    assert run(app) == 1
    assert run(app) == 0                                             # everyone is taken
    [cycle] = ann.get("/api/cycles").json
    assert cycle["status"] == "proposed" and not cycle["accepted"]
    assert [(s["teacher_id"], s["learner_id"], s["skill"]) for s in cycle["steps"]] == [
        (a, c, "sql"), (c, b, "git"), (b, a, "pandas")]
    shared = [f"{day}-{hour + half}" for day, hour in FREE for half in (0.0, 0.5)]
    assert [s["times"] for s in cycle["steps"]] == [shared, [], shared]     # only your own pairs' times

    url = f"/api/cycles/{cycle['id']}/accept"
    assert book(ann, b).status_code == 409                           # proposed: nothing agreed yet
    assert ann.post(url).json["status"] == "proposed"
    assert ann.post(url).status_code == 409
    assert bob.post(url).json["status"] == "proposed"
    assert cat.post(url).json["status"] == "active"
    assert book(ann, b).json["swap"] is True


def test_pairs_need_a_shared_free_slot_but_the_cycle_does_not(app):
    ring(app, slots=([(0, 0), (1, 1)], [(1, 1), (2, 2)], [(2, 2), (0, 0)]))  # no slot suits all three
    assert run(app) == 1


def test_no_cycle_without_a_shared_slot_for_every_pair(app):
    ring(app, slots=(FREE, FREE, [(5, 17)]))
    assert run(app) == 0


def active_ring(app):
    people = ring(app)
    run(app)
    [cycle] = people[0][0].get("/api/cycles").json
    for client, _ in people:
        client.post(f"/api/cycles/{cycle['id']}/accept")
    return people, cycle["id"]


def taught(app, learner, teacher, sid):
    start(app, sid)
    take_quizzes(app, sid)
    confirm(learner, sid)
    assert confirm(teacher, sid).json["result"] == "settled"


def test_cycle_sessions_move_no_credits_and_teaching_around_the_cycle_offsets_the_gap(app):
    ((ann, a), (bob, b), (cat, c)), _ = active_ring(app)
    first = book(ann, b, hours=4.0).json                             # more than her 3 credits
    assert first["swap"] is True
    assert book(ann, b, hours=1.0).json["swap"] is False             # 5 ahead: paid

    # Ann teaches Cat, not Bob who teaches her: that still counts as giving back
    r = cat.post("/api/sessions", json=dict(teacher_id=a, skill="sql", hours=2.0, starts_at="2099-01-01T10:00:00"))
    assert r.json["swap"] is True
    assert book(ann, b, hours=1.0).json["swap"] is False             # booked isn't taught yet
    taught(app, cat, ann, r.json["id"])
    assert book(ann, b, hours=2.0).json["swap"] is True              # 4 + 2 - 2 = 4 ahead
    assert [money(x) for x in (ann, bob, cat)] == [3.0, 3.0, 3.0]


def test_leaving_dissolves_the_cycle_and_it_is_not_proposed_again(app):
    ((ann, a), (bob, b), (cat, c)), cycle_id = active_ring(app)
    booked = book(ann, b).json
    outsider, _ = person(app, "oz")
    assert outsider.post(f"/api/cycles/{cycle_id}/leave").status_code == 404
    assert cat.post(f"/api/cycles/{cycle_id}/leave").json["status"] == "dissolved"
    assert ann.get("/api/cycles").json == []
    assert bob.post(f"/api/cycles/{cycle_id}/leave").status_code == 409
    assert booked["swap"] is True and status(ann, booked["id"]) == "cancelled"  # the free session goes too
    assert book(ann, b).status_code == 409                           # one-way again: ask first
    agree(app, a, b)
    assert book(ann, b).json["swap"] is False                        # paid with credits
    assert run(app) == 0


def status(client, session_id):
    return next(s["status"] for s in client.get("/api/sessions").json if s["id"] == session_id)


def news(client):
    """(kind, from) of the notifications about something ending."""
    return sorted((n["kind"], n["name"]) for n in client.get("/api/notifications").json["items"]
                  if n["kind"] in ("cycle_ended", "session_off"))


def from_cat(cat, teacher_id):
    r = cat.post("/api/sessions", json=dict(teacher_id=teacher_id, skill="sql", hours=1.0,
                                            starts_at="2099-02-01T10:00:00"))
    return r.json["id"]


def test_leaving_cancels_every_upcoming_free_session_and_tells_the_others(app):
    ((ann, a), (bob, b), (cat, c)), cycle_id = active_ring(app)
    taken = book(ann, b).json["id"]
    start(app, taken)                                                 # already under way: stays
    between_others = book(ann, b).json["id"]                          # cat is in neither role
    paid = book(ann, b, hours=3.0).json                               # past the gap limit: paid in credits
    free = from_cat(cat, a)
    cat.post(f"/api/cycles/{cycle_id}/leave")
    assert [status(ann, i) for i in (taken, between_others, free)] == ["scheduled", "cancelled", "cancelled"]
    assert paid["swap"] is False and status(ann, paid["id"]) == "scheduled"   # not the cycle's: stays
    assert news(ann) == [("cycle_ended", "cat"), ("session_off", "bob"), ("session_off", "cat")]
    assert news(bob) == [("cycle_ended", "cat"), ("session_off", "ann")]
    assert news(cat) == []                                            # they did it themselves


def test_a_block_cancels_the_third_members_free_sessions_without_saying_why(app):
    ((ann, a), (bob, b), (cat, c)), _ = active_ring(app)
    with_bob = book(ann, b).json["id"]                                # ann and the blocked one's partner
    free = from_cat(cat, a)
    assert cat.post("/api/blocks", json=dict(user_id=a)).status_code == 201
    assert status(ann, with_bob) == "cancelled" and status(ann, free) == "cancelled"
    assert news(ann) == [("cycle_ended", "bob"), ("session_off", "bob")]   # nothing passes the block
    assert news(bob) == [("cycle_ended", "cat"), ("session_off", "ann")]


def test_a_proposal_expires_after_48_hours(app):
    (ann, _), _, _ = ring(app)
    run(app)
    [cycle] = ann.get("/api/cycles").json
    with app.app_context():
        db.session.get(ExchangeCycle, cycle["id"]).expires_at = datetime(2020, 1, 1)
        db.session.commit()
    assert ann.post(f"/api/cycles/{cycle['id']}/accept").status_code == 409
    assert ann.get("/api/cycles").json == []
