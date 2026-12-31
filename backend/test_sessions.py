"""API tests: starter credits, booking, two-sided confirmation, reviews, settlement, graduation and stalls."""
from datetime import datetime, timedelta, timezone
from itertools import count

from backend.ledger import balance
from backend.models import (CreditEntry, LearningSession, Mastery, MatchRequest, Question, QuizAttempt,
                            User, db, grant_teaching_pass, utc_now)
from backend.sessions import finish
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.upkeep import run_due


def master(app, user_id):
    """Mastery of pandas and its prerequisite (without it pandas is capped at 0.15)."""
    with app.app_context():
        db.session.add_all(Mastery(user_id=user_id, skill_id=k, p_known=0.9) for k in ("python_basics", "pandas"))
        grant_teaching_pass(user_id, "pandas")
        db.session.commit()


DAYTIME = [[day, hour] for day in range(7) for hour in range(6, 16)]
_days = count(1)  # every booking gets its own day, so sessions don't clash


def agree(app, learner_id, teacher_id, skill="pandas"):
    """The teacher has accepted the learner's request."""
    with app.app_context():
        db.session.add(MatchRequest(learner_id=learner_id, teacher_id=teacher_id, skill_id=skill, status="accepted"))
        db.session.commit()


def people(app):
    """A learner and a teacher of pandas, free 06:00-16:00 every day, with the request between them accepted."""
    learner, teacher = app.test_client(), app.test_client()
    a = signup(learner, email="learner@x.ac.in").json["id"]
    b = signup(teacher, email="teacher@x.ac.in").json["id"]
    master(app, b)
    teacher.put("/api/profile/skills", json=dict(offered=[dict(skill="pandas", reported_level=5)]))
    for client, name in ((learner, "Lee"), (teacher, "Tia")):
        client.put("/api/profile", json=dict(name=name, languages=[dict(language="english")], availability=DAYTIME))
    agree(app, a, b)
    return learner, teacher, a, b


def book(learner, teacher_id, hours=1.0, **extra):
    day = datetime.now(timezone.utc).date() + timedelta(days=next(_days))
    body = dict(teacher_id=teacher_id, skill="pandas", starts_at=f"{day}T10:00:00+05:30", hours=hours)
    return learner.post("/api/sessions", json=dict(body, **extra))


def start(app, session_id):
    """Move a booked session into the past so it can be confirmed."""
    with app.app_context():
        db.session.get(LearningSession, session_id).starts_at = datetime(2026, 1, 5, 10)
        db.session.commit()


def move(app, session_id, minutes):
    """Put the session's start this many minutes from now (negative: in the past)."""
    with app.app_context():
        db.session.get(LearningSession, session_id).starts_at = utc_now() + timedelta(minutes=minutes)
        db.session.commit()


def pre_quiz(app, session_id):
    """Stand-in for M4: the learner's pre-quiz."""
    with app.app_context():
        s = db.session.get(LearningSession, session_id)
        q = Question(skill_id="pandas", difficulty="easy", prompt="pre?", options=["a", "b"], answer_index=0)
        db.session.add(q)
        db.session.flush()
        db.session.add(QuizAttempt(user_id=s.learner_id, skill_id="pandas", question_id=q.id, session_id=s.id,
                                   kind="pre", correct=True))
        db.session.commit()


def join(client, session_id):
    return client.post(f"/api/sessions/{session_id}/join")


def end(client, session_id):
    return client.post(f"/api/sessions/{session_id}/end")


def at(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def test_join_opens_half_an_hour_early_and_starts_early_with_both_in(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    move(app, sid, 45)
    assert join(learner, sid).status_code == 409
    move(app, sid, 20)
    assert join(learner, sid).json["learner_joined"] is True
    waiting = join(teacher, sid).json                               # no pre-quiz yet, so it can't start
    assert waiting["began_at"] == waiting["starts_at"]
    pre_quiz(app, sid)
    s = join(learner, sid).json
    assert at(s["began_at"]) < at(s["starts_at"])
    assert at(s["ends_at"]) - at(s["began_at"]) == timedelta(hours=1)
    assert learner.post(f"/api/sessions/{sid}/cancel").status_code == 409


def test_no_early_start_while_another_session_is_running(app):
    learner, teacher, a, b = people(app)
    running, next_one = book(learner, b).json["id"], book(learner, b).json["id"]
    move(app, running, -40)
    move(app, next_one, 20)
    pre_quiz(app, next_one)
    join(learner, next_one)                                         # joining is fine: it is the grace period
    s = join(teacher, next_one).json
    assert s["began_at"] == s["starts_at"]


def test_both_must_ask_to_end_and_then_the_quiz_is_all_that_is_left(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    move(app, sid, -15)
    pre_quiz(app, sid)
    join(learner, sid)
    assert end(learner, sid).status_code == 409                     # the teacher has not joined
    join(teacher, sid)
    assert end(learner, sid).json["end_asked_by"] == a
    again = end(learner, sid).json                                  # one person can't end it alone
    assert at(again["ends_at"]) - at(again["starts_at"]) == timedelta(hours=1)
    s = end(teacher, sid).json
    assert at(s["ends_at"]) - at(s["quiz_opens_at"]) == timedelta(minutes=10)
    assert at(s["quiz_opens_at"]) <= datetime.now(timezone.utc)
    assert end(teacher, sid).status_code == 409                     # the teaching is already over
    assert confirm(learner, sid).status_code == 409                 # not over until the quiz is


def test_without_a_pre_quiz_ending_ends_the_session_at_once(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    move(app, sid, -15)
    join(learner, sid)
    join(teacher, sid)
    end(learner, sid)
    assert at(end(teacher, sid).json["ends_at"]) <= datetime.now(timezone.utc)
    assert confirm(learner, sid, rating=4).status_code == 200


def quiz_time(app, session_id, hours=1.0):
    """Five minutes before the session's time is up, so the post-quiz is open."""
    move(app, session_id, 5 - hours * 60)


def just_ended(app, session_id):
    """A session whose time ran out a second ago, with the pre-quiz taken: still within the grace in which the
    post-quiz's answers are accepted, so it isn't counted as missing yet."""
    with app.app_context():
        s = db.session.get(LearningSession, session_id)
        s.starts_at = utc_now() - timedelta(hours=s.hours, seconds=1)
        q = Question(skill_id="pandas", difficulty="easy", prompt="pre?", options=["a", "b"], answer_index=0)
        db.session.add(q)
        db.session.flush()
        db.session.add(QuizAttempt(user_id=s.learner_id, skill_id="pandas", question_id=q.id, session_id=s.id,
                                   kind="pre", correct=True))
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
    """Answer for a session. A learner's "completed" gets the rating and feedback it needs unless the test gives them."""
    row = next((s for s in client.get("/api/sessions").json if s["id"] == session_id), None)
    if outcome == "completed" and row and row["quiz_scores"] is None:  # only the teacher is sent quiz scores
        extra = {"rating": 3, "comment": "Clear", **extra}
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
    just_ended(app, sid)
    assert confirm(learner, sid, rating=5).json["result"] == "waiting"
    assert confirm(teacher, sid).json["result"] == "not_eligible"   # no quizzes yet
    assert money(learner) == 3.0
    with app.app_context():
        s = db.session.get(LearningSession, sid)
        QuizAttempt.query.filter_by(session_id=s.id).delete()
        db.session.commit()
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
            s.mastery_before, s.mastery_after = 0.18 + 0.02 * day, 0.20 + 0.02 * day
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


def test_booking_needs_agreement_a_shared_slot_and_no_clash(app):
    learner, teacher, a, b = people(app)
    day = datetime.now(timezone.utc).date() + timedelta(days=400)
    at = lambda time, **extra: book(learner, b, starts_at=f"{day}T{time}", **extra)
    assert at("17:00:00+05:30").status_code == 409                   # evening: neither is free
    assert at("10:00:00+05:30", mode="in_person").status_code == 400  # where?
    assert at("10:00:00+05:30", mode="phone").status_code == 400
    r = at("10:00:00+05:30", mode="in_person", location="  Library  ")
    assert r.status_code == 201 and (r.json["mode"], r.json["location"]) == ("in_person", "Library")
    assert r.json["starts_at"] == f"{day}T04:30:00Z"                 # 10:00 is read where it was booked
    assert at("10:30:00+05:30").status_code == 409                   # overlaps the first
    assert at("11:00:00+05:30").status_code == 201                   # starts as it ends

    with app.app_context():
        MatchRequest.query.one().status = "cancelled"
        db.session.commit()
    r = at("09:00:00+05:30")
    assert r.status_code == 409 and "request" in r.json["error"]


def test_booking_options_list_agreed_teachers_and_shared_slots(app):
    learner, teacher, a, b = people(app)
    teacher.put("/api/profile", json=dict(name="Tia", languages=[dict(language="english")],
                                          availability=[[2, 10], [3, 22]]))
    [option] = learner.get("/api/booking-options").json["options"]
    assert (option["teacher_id"], option["name"], option["skill"], option["slots"]) == (b, "Tia", "pandas", [[2, 10], [2, 10.5]])
    assert teacher.get("/api/booking-options").json["options"] == []


def test_either_person_can_cancel_before_the_start_and_credits_are_freed(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b, hours=3.0).json["id"]
    assert book(learner, b).status_code == 409                       # all 3 credits are reserved
    other = app.test_client()
    signup(other, email="other@x.ac.in")
    assert other.post(f"/api/sessions/{sid}/cancel").status_code == 404
    assert teacher.post(f"/api/sessions/{sid}/cancel").json["status"] == "cancelled"
    assert teacher.post(f"/api/sessions/{sid}/cancel").status_code == 409
    again = book(learner, b).json["id"]
    start(app, again)
    assert learner.post(f"/api/sessions/{again}/cancel").status_code == 409


def test_the_rating_reaches_the_multiplier_whoever_confirms_first(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b, hours=2.0).json["id"]
    start(app, sid)
    take_quizzes(app, sid)
    assert confirm(teacher, sid, rating=5).status_code == 400        # the teacher can't rate
    assert confirm(learner, sid, "no_show_teacher", rating=1).status_code == 400  # nothing to rate
    confirm(teacher, sid)
    assert confirm(learner, sid, rating=1, comment="Rushed").json["result"] == "settled"
    assert money(teacher) == 4.5                                     # 3 + 2 x 0.75

    [seen] = teacher.get("/api/sessions").json
    assert seen["review"] == dict(rating=1, comment="Rushed")


def test_the_teacher_sees_the_review_only_after_the_credits_settle(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    just_ended(app, sid)
    assert confirm(learner, sid, rating=5, comment="Clear").json["review"] == dict(rating=5, comment="Clear")
    assert teacher.get("/api/sessions").json[0]["review"] is None
    assert confirm(teacher, sid).json["review"] is None              # agreed, but no quizzes yet


def test_admin_sees_disputed_sessions(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    start(app, sid)
    confirm(learner, sid, "no_show_teacher")
    assert learner.get("/api/admin/sessions").status_code == 403
    with app.app_context():
        db.session.get(User, a).role = "admin"
        db.session.commit()
    [row] = learner.get("/api/admin/sessions").json
    assert row["id"] == sid and row["learner_confirmed"] and not row["teacher_confirmed"]
    confirm(teacher, sid, "no_show_teacher")
    assert learner.get("/api/admin/sessions").json == []             # agreed and penalised: settled

    stuck = book(learner, b).json["id"]                              # agreed, post-quiz still to come
    just_ended(app, stuck)
    confirm(learner, stuck)
    confirm(teacher, stuck)
    assert [row["id"] for row in learner.get("/api/admin/sessions").json] == [stuck]
    learner.post(f"/api/admin/sessions/{stuck}/resolve", json=dict(outcome="cancelled"))
    assert learner.get("/api/credits").json["committed"] == 0


def test_three_sessions_without_progress_block_the_topic_until_an_admin_clears_it(app):
    learner, teacher, a, b = people(app)
    with app.app_context():
        for day in range(1, 8):  # pandas expects 10 to 11 hours: two 6-hour sessions use them up, then three warn
            s = LearningSession(learner_id=a, teacher_id=b, skill_id="pandas", hours=6.0 if day <= 2 else 1.0,
                                starts_at=datetime(2026, 1, day, 10), status="completed", learner_confirmed=True,
                                teacher_confirmed=True)
            db.session.add(s)
        db.session.commit()
        last = s.id
    # no post-quiz was ever taken, so every session past the expected hours warns
    body = dict(teacher_id=b, skill="pandas", hours=1, starts_at="2999-01-01T10:00:00Z")
    r = learner.post("/api/sessions", json=body)
    assert r.status_code == 409 and "blocked" in r.json["error"]
    run_due(app)
    kinds = [n["kind"] for n in learner.get("/api/notifications").json["items"]]
    assert (kinds.count("warning"), kinds.count("topic_blocked")) == (2, 1)
    run_due(app)
    assert learner.get("/api/notifications").json["items"].__len__() == len(kinds)  # told once

    assert learner.post("/api/reports", json=dict(user_id=b, reason="x", session_id=last,
                                                  block_advised=True)).status_code == 400
    assert learner.post("/api/reports", json=dict(user_id=b, reason="Appeal", session_id=last)).status_code == 201
    with app.app_context():
        db.session.get(User, b).role = "admin"
        db.session.commit()
    [ticket] = teacher.get("/api/admin/reports").json
    url = f"/api/admin/reports/{ticket['id']}/resolve"
    assert teacher.post(url, json=dict(reply="Fair.", decision="clear")).status_code == 200
    assert "blocked" not in learner.post("/api/sessions", json=body).json.get("error", "")


def paid(client, sid):
    [s] = [s for s in client.get("/api/sessions").json if s["id"] == sid]
    return s["settled"]


def test_skipping_a_quiz_does_not_make_the_lesson_free(app):
    learner, teacher, a, b = people(app)
    skipped_pre = book(learner, b).json["id"]
    start(app, skipped_pre)
    confirm(learner, skipped_pre)
    assert confirm(teacher, skipped_pre).json["result"] == "settled"
    assert money(learner) == 2.0 and money(teacher) == 4.0

    skipped_post = book(learner, b).json["id"]
    just_ended(app, skipped_post)
    confirm(learner, skipped_post)
    assert confirm(teacher, skipped_post).json["result"] == "not_eligible" and not paid(teacher, skipped_post)
    with app.app_context():
        db.session.get(LearningSession, skipped_post).starts_at = datetime(2026, 1, 12, 10)  # the quiz's time is long over
        db.session.commit()
    run_due(app)
    assert paid(teacher, skipped_post) and money(learner) == 1.0
    scores = teacher.get("/api/teaching-scores")                       # unquizzed sessions say nothing
    assert scores.status_code == 200 and scores.json["topics"][0]["sessions"] == 0


def test_an_admin_ruling_does_not_wait_for_the_quizzes(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    just_ended(app, sid)
    with app.app_context():
        db.session.get(User, a).role = "admin"
        db.session.commit()
    r = learner.post(f"/api/admin/sessions/{sid}/resolve", json=dict(outcome="completed"))
    assert r.json["result"] == "settled" and money(learner) == 2.0


def test_a_dispute_keeps_both_answers(app):
    learner, teacher, a, b = people(app)
    sid = book(learner, b).json["id"]
    start(app, sid)
    confirm(teacher, sid, "no_show_learner")
    r = confirm(learner, sid, "completed", rating=4, comment="We met")
    assert r.status_code == 409
    [row] = learner.get("/api/sessions").json
    assert (row["teacher_answer"], row["learner_answer"]) == ("no_show_learner", "completed")
    assert row["status"] == "no_show_learner" and not row["settled"]
    assert row["review"] == dict(rating=4, comment="We met")
    r = confirm(teacher, sid, "completed")                            # the teacher comes round
    assert r.json["result"] == "settled" and r.json["learner_confirmed"] and money(learner) == 2.0


def test_booking_reads_free_hours_in_campus_time(app):
    learner, teacher, a, b = people(app)                                # both free 06:00-16:00 IST
    day = datetime.now(timezone.utc).date() + timedelta(days=500)
    at = lambda time: book(learner, b, starts_at=f"{day}T{time}")
    assert at("10:00:00-12:00").status_code == 409                     # 10:00 there is 03:30 IST
    r = at("04:30:00+00:00")                                           # 10:00 IST sent in UTC
    assert r.status_code == 201 and r.json["starts_at"] == f"{day}T04:30:00Z"


def test_either_person_can_add_a_meeting_link_until_the_session_ends(app):
    learner, teacher, a, b = people(app)
    stranger = app.test_client()
    signup(stranger, email="other@x.ac.in")
    sid = book(learner, b).json["id"]
    url = f"/api/sessions/{sid}/location"
    assert stranger.put(url, json=dict(location="x")).status_code == 404
    assert teacher.put(url, json=dict(location="y" * 201)).status_code == 400
    assert teacher.put(url, json={}).status_code == 400
    assert teacher.put(url, json=dict(location=" https://meet.example/a ")).json["location"] == "https://meet.example/a"
    assert [n["kind"] for n in learner.get("/api/notifications").json["items"]].count("location") == 1
    assert learner.put(url, json=dict(location="")).status_code == 200
    room = book(learner, b, mode="in_person", location="Library").json["id"]
    assert learner.put(f"/api/sessions/{room}/location", json=dict(location=" ")).status_code == 400
    start(app, sid)
    assert teacher.put(url, json=dict(location="late")).status_code == 409


def test_showcase_accounts_are_labelled(app):
    learner, teacher, a, b = people(app)
    with app.app_context():
        db.session.get(User, b).email = "aarav@college.ac.in"
        db.session.get(User, a).email = "lee@college.ac.in"  # an ordinary account at the same domain
        db.session.commit()
    s = book(learner, b).json
    assert (s["teacher"], s["learner"]) == ("Tia (demo)", "Lee")
