"""M5 API tests: starter credits, booking, two-sided confirmation, settlement, graduation and stalls."""
from datetime import datetime, timedelta, timezone

from backend.ledger import balance
from backend.models import CreditEntry, LearningSession, Mastery, Question, QuizAttempt, SessionMastery, User, db
from backend.sessions import finish
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)


def master(app, user_id):
    """Mastery of pandas and its prerequisite (without it pandas is capped at 0.15)."""
    with app.app_context():
        db.session.add_all(Mastery(user_id=user_id, skill_id=k, p_known=0.9) for k in ("python_basics", "pandas"))
        db.session.commit()


def people(app):
    """A learner and a teacher of pandas, each with their own logged-in client."""
    learner, teacher = app.test_client(), app.test_client()
    a = signup(learner, email="learner@x.ac.in").json["id"]
    b = signup(teacher, email="teacher@x.ac.in").json["id"]
    master(app, b)
    teacher.put("/api/profile/skills", json=dict(offered=[dict(skill="pandas", reported_level=5)]))
    return learner, teacher, a, b


def book(learner, teacher_id, hours=1.0):
    when = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    return learner.post("/api/sessions", json=dict(teacher_id=teacher_id, skill="pandas",
                                                   starts_at=when, hours=hours))


def start(app, session_id):
    """Move a booked session into the past so it can be confirmed."""
    with app.app_context():
        db.session.get(LearningSession, session_id).starts_at = datetime(2026, 1, 5, 10)
        db.session.commit()


def take_quizzes(app, session_id):
    """Stand-in for M4: the learner's pre- and post-quiz."""
    with app.app_context():
        s = db.session.get(LearningSession, session_id)
        q = Question(skill_id="pandas", difficulty="easy", prompt="?", options=["a", "b"], answer_index=0)
        db.session.add(q)
        db.session.flush()
        db.session.add_all(QuizAttempt(user_id=s.learner_id, skill_id="pandas", question_id=q.id,
                                       session_id=s.id, kind=k, correct=True) for k in ("pre", "post"))
        db.session.commit()


def confirm(client, session_id, outcome="completed", **extra):
    return client.post(f"/api/sessions/{session_id}/confirm", json=dict(outcome=outcome, **extra))


def money(client):
    return client.get("/api/credits").json["balance"]


def test_starter_credits_and_booking_rules(app):
    learner, teacher, a, b = people(app)
    assert money(learner) == 3.0
    assert book(learner, a).status_code == 400                      # yourself
    assert book(learner, b, hours=1.3).status_code == 400           # not a half-hour step
    assert book(learner, b, hours=2.0).status_code == 201
    r = book(learner, b, hours=1.5)                                 # 2 of 3 credits already promised
    assert r.status_code == 409 and "credits" in r.json["error"]


def test_credits_move_only_after_both_confirm_and_quizzes(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b, hours=2.0).json["id"]
    assert confirm(learner, sid).status_code == 409                 # hasn't started
    start(app, sid)
    assert confirm(learner, sid, rating=5).json["result"] == "waiting"
    assert confirm(teacher, sid).json["result"] == "not_eligible"   # no quizzes yet
    assert money(learner) == 3.0
    take_quizzes(app, sid)
    assert confirm(teacher, sid).json["result"] == "settled"
    assert money(learner) == 1.0 and money(teacher) == 5.5          # 3 - 2; 3 + 2 x 1.25
    assert confirm(teacher, sid).status_code == 409                 # can't settle twice
    with app.app_context():
        assert finish(db.session.get(LearningSession, sid)) == "already_settled"
        assert balance(a) == 1.0
    topic = learner.get("/api/progress").json[0]
    assert topic["hours_learned"] == 2.0 and topic["expected_hours"] == 4 + 16 * 0.4


def test_no_show_needs_agreement_and_disputes_go_to_an_admin(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    start(app, sid)
    confirm(learner, sid, "no_show_teacher")
    assert confirm(teacher, sid, "completed").status_code == 409    # disagreement, nothing moves
    assert money(teacher) == 3.0
    url = f"/api/admin/sessions/{sid}/resolve"
    assert teacher.post(url, json=dict(outcome="completed")).status_code == 403
    with app.app_context():
        db.session.get(User, b).role = "admin"
        db.session.commit()
    assert teacher.post(url, json=dict(outcome="no_show_teacher")).json["result"] == "penalised"
    assert money(teacher) == 2.0 and money(learner) == 3.0


def test_outsiders_cannot_touch_a_session(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    other = app.test_client()
    signup(other, email="other@x.ac.in")
    assert confirm(other, sid).status_code == 404
    assert other.get("/api/sessions").json == []


def test_graduated_learner_cannot_book(app):
    learner, teacher, a, b = people(app)
    master(app, a)
    r = book(learner, b)
    assert r.status_code == 409 and "mastered" in r.json["error"]


def test_stuck_learner_is_locked_until_the_weak_prerequisite_is_passed(app):
    learner, teacher, a, b = people(app)
    with app.app_context():
        for day in (1, 2, 3):   # 3 x 4 h = 12 h, past pandas' 10.4 expected; mastery 0.20 -> 0.26
            s = LearningSession(learner_id=a, teacher_id=b, skill_id="pandas", hours=4, status="completed",
                                starts_at=datetime(2026, 1, day), learner_confirmed=True, teacher_confirmed=True)
            db.session.add(s)
            db.session.flush()
            db.session.add(SessionMastery(session_id=s.id, before=0.18 + 0.02 * day, after=0.20 + 0.02 * day))
            db.session.add(CreditEntry(user_id=a, amount=0, reason="learn", session_id=s.id))
        db.session.commit()
    topic = learner.get("/api/progress").json[0]
    assert topic["stuck"] and topic["weak_prerequisites"] == ["python_basics"]
    r = book(learner, b)
    assert r.status_code == 409 and "python_basics" in r.json["error"]
    with app.app_context():
        db.session.add(Mastery(user_id=a, skill_id="python_basics", p_known=0.9))
        db.session.commit()
    assert book(learner, b).status_code == 201


def test_teaching_score_is_the_average_gain_after_three_sessions(app):
    learner, teacher, a, b = people(app)
    for n, (pre_right, post_right) in enumerate([(1, 3), (0, 2), (2, 2), (4, 4)]):   # gains of 4 questions
        sid = book(learner, b, hours=0.5).json["id"]
        start(app, sid)
        with app.app_context():
            q = Question(skill_id="pandas", difficulty="easy", prompt=f"{n}?", options=["a", "b"], answer_index=0)
            db.session.add(q)
            db.session.flush()
            db.session.add_all(QuizAttempt(user_id=a, skill_id="pandas", question_id=q.id, session_id=sid,
                                           kind=kind, correct=i < right)
                               for kind, right in (("pre", pre_right), ("post", post_right)) for i in range(4))
            db.session.commit()
        confirm(learner, sid)
        assert confirm(teacher, sid).json["result"] == "settled"
        topic = teacher.get("/api/teaching-scores").json["topics"][0]
        assert topic["sessions"] == n + 1 and topic["scored"] == (n >= 2)
        assert topic["score"] == [0.5, 0.5, 1 / 3, 0.25][n]                          # 0.5, 0.5, 0, 0
    assert learner.get("/api/teaching-scores").json["topics"] == []                  # only your own teaching
