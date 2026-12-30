"""Rating after a session: it is required, and due before the next session unless the two run back to back."""
from datetime import timedelta

from backend.models import LearningSession, db, utc_now
from backend.test_api import app  # noqa: F401  (app is a fixture)
from backend.test_sessions import book, people


def place(app, session_id, minutes):
    """Start the session this many minutes from now (negative: ago)."""
    with app.app_context():
        db.session.get(LearningSession, session_id).starts_at = utc_now() + timedelta(minutes=minutes)
        db.session.commit()


def three(app):
    learner, teacher, _, b = people(app)
    return learner, teacher, [book(learner, b).json["id"] for _ in range(3)]


def answer(client, session_id, **body):
    return client.post(f"/api/sessions/{session_id}/confirm", json=dict(outcome="completed", **body))


def rate_first(client, session_id):
    return next(s["rate_first"] for s in client.get("/api/sessions").json if s["id"] == session_id)


def test_the_learner_must_give_a_rating_and_feedback(app):
    learner, teacher, (first, *_) = three(app)
    place(app, first, -90)
    for body in ({}, dict(rating=4), dict(rating=4, comment="   "), dict(comment="Clear"), dict(rating=6, comment="Clear")):
        assert answer(learner, first, **body).status_code == 400
    assert answer(teacher, first).status_code == 200                 # the teacher only confirms
    assert answer(learner, first, rating=4, comment="Clear").status_code == 200


def test_an_unrated_session_blocks_the_next_one(app):
    learner, teacher, (first, second, _) = three(app)
    place(app, first, -240)                                          # ended 3 hours ago
    place(app, second, 10)
    assert rate_first(learner, second) and not rate_first(teacher, second)
    r = learner.post(f"/api/sessions/{second}/join")
    assert r.status_code == 409 and "rate" in r.json["error"]
    assert teacher.post(f"/api/sessions/{second}/join").status_code == 200
    assert answer(learner, first, rating=4, comment="Clear").status_code == 200
    assert not rate_first(learner, second)
    assert learner.post(f"/api/sessions/{second}/join").status_code == 200


def test_back_to_back_sessions_are_rated_after_the_run(app):
    learner, _, (first, second, third) = three(app)
    place(app, first, -145)                                          # ended 85 minutes ago
    place(app, second, -65)                                          # 20 minutes after it, ended 5 minutes ago
    place(app, third, 10)
    assert learner.post(f"/api/sessions/{third}/join").status_code == 200
    place(app, first, -300)                                          # now 3 hours before the run: due first
    assert rate_first(learner, third)
