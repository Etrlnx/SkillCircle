"""M7 API tests: hard filters, ranking, mutual matches and match requests."""
from datetime import datetime

from backend.models import grant_teaching_pass, CreditEntry, LearningSession, Mastery, Question, Quiz, QuizAttempt, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_sessions import DAYTIME, agree, book, confirm, money, start, take_quizzes


def person(app, name, languages=("english",), slots=(), teaches=(), wants=(), account={}):
    """A signed-up user with a profile; teaching a skill gives 0.95 mastery in it and Python basics."""
    client = app.test_client()
    uid = signup(client, email=f"{name}@x.ac.in", name=name, **account).json["id"]
    client.put("/api/profile", json=dict(name=name, languages=[dict(language=l) for l in languages],
                                         availability=[list(s) for s in slots]))
    if teaches:
        with app.app_context():
            db.session.add_all(Mastery(user_id=uid, skill_id=k, p_known=0.95)
                               for k in {"python_basics", *teaches})
            for k in teaches:
                grant_teaching_pass(uid, k)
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
    # beginner, no history (10 x .5 + 30 x .5), gap 0.95 (20 x .07): 20 + 1.4 + 15 + 15 + 10 = 61; no shared slot: 46
    assert (first["score"], second["score"]) == (61, 46)
    assert first["reasons"] == ["availability", "goal_fit"]   # no sessions yet: attendance isn't a reason
    assert set(first) == {"teacher_id", "name", "account", "price", "score", "reasons", "mutual", "streak", "rating",
                          "rating_count"}


def taught(app, teacher_id, learner_id, sessions=3):
    """Settled past sessions in which the learner went from 0/2 to 2/2 (gain 1)."""
    with app.app_context():
        q = Question(skill_id="pandas", difficulty="easy", prompt="?", options=["a", "b"], answer_index=0)
        db.session.add(q)
        for day in range(1, sessions + 1):
            s = LearningSession(learner_id=learner_id, teacher_id=teacher_id, skill_id="pandas", hours=1,
                                status="completed", starts_at=datetime(2026, 1, day),
                                learner_confirmed=True, teacher_confirmed=True)
            db.session.add(s)
            db.session.flush()
            db.session.add_all(QuizAttempt(user_id=learner_id, skill_id="pandas", question_id=q.id, session_id=s.id,
                                           kind=kind, correct=kind == "post") for kind in ("pre", "post") * 2)
            db.session.add(CreditEntry(user_id=learner_id, amount=-1, reason="learn", session_id=s.id))
        db.session.commit()


def test_teaching_score_counts_once_there_are_enough_sessions(app):
    learner, _ = person(app, "lee", wants=["pandas"])
    _, new = person(app, "new", teaches=["pandas"])
    _, proven = person(app, "proven", teaches=["pandas"])
    _, someone = person(app, "sam")
    taught(app, proven, someone)
    [goal] = learner.get("/api/matches").json
    first, second = goal["teachers"]
    # proven: 10 x 1 + 1.4 fit + 15 + 0 + 10 + 15 unrated = 51; new: 10 x .5 instead = 46
    assert (first["teacher_id"], first["score"], second["score"]) == (proven, 51, 46)
    assert first["reasons"] == ["reliability", "teaching"] and "teaching" not in second["reasons"]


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


def accept(learner, teacher, teacher_id, skill):
    r = learner.post("/api/match-requests", json=dict(teacher_id=teacher_id, skill=skill))
    assert r.status_code == 201, r.json
    return teacher.post(f"/api/match-requests/{r.json['id']}/accept").json


def test_requests_both_ways_make_a_swap_that_moves_no_credits(app):
    asha, a = person(app, "asha", slots=DAYTIME, teaches=["sql"], wants=["pandas"])
    ben, b = person(app, "ben", slots=DAYTIME, teaches=["pandas"], wants=["sql"])
    first = accept(asha, ben, b, "pandas")
    assert first["swap"] is None and first["mutual"] == ["sql"]
    r = ben.post("/api/match-requests", json=dict(teacher_id=a, skill="sql"))
    assert r.json["swap"] == "on_accept"
    assert asha.post(f"/api/match-requests/{r.json['id']}/accept").json["swap"] == "active"

    sid = book(asha, b, hours=4.0).json["id"]                       # more than her 3 credits
    start(app, sid)
    take_quizzes(app, sid)
    confirm(asha, sid)
    assert confirm(ben, sid).json["result"] == "settled"
    assert money(asha) == 3.0 and money(ben) == 3.0
    assert ben.get("/api/teaching-scores").json["topics"][0]["sessions"] == 1   # still counts for the score
    assert asha.get("/api/credits").json["committed"] == 0

    assert asha.post(f"/api/match-requests/{first['id']}/cancel").status_code == 200
    agree(app, a, b)
    r = book(asha, b, hours=4.0)                                    # no swap any more: needs credits
    assert r.status_code == 409 and "credits" in r.json["error"]


def test_cancelling_a_request_cancels_its_upcoming_sessions_and_the_swaps_free_ones(app):
    asha, a = person(app, "asha", slots=DAYTIME, teaches=["sql"], wants=["pandas"])
    ben, b = person(app, "ben", slots=DAYTIME, teaches=["pandas"], wants=["sql"])
    first = accept(asha, ben, b, "pandas")
    paid = book(asha, b).json["id"]                                 # booked before the swap
    accept(ben, asha, a, "sql")
    free = book(asha, b).json["id"]
    back = ben.post("/api/sessions", json=dict(teacher_id=a, skill="sql", hours=1.0,
                                               starts_at="2099-01-01T10:00:00")).json["id"]
    under_way = book(asha, b).json["id"]
    start(app, under_way)

    assert asha.post(f"/api/match-requests/{first['id']}/cancel").status_code == 200
    status = {s["id"]: s["status"] for s in asha.get("/api/sessions").json}
    assert [status[i] for i in (paid, free, back, under_way)] == ["cancelled"] * 3 + ["scheduled"]
    assert asha.get("/api/credits").json["committed"] == 0          # the paid one's credit is freed
    told = [n["kind"] for n in ben.get("/api/notifications").json["items"]]
    assert told.count("session_off") == 3 and told.count("cycle_ended") == 1


def test_swap_sessions_are_paid_once_one_side_is_four_hours_ahead(app):
    asha, a = person(app, "asha", slots=DAYTIME, teaches=["sql"], wants=["pandas"])
    ben, b = person(app, "ben", slots=DAYTIME, teaches=["pandas"], wants=["sql"])
    accept(asha, ben, b, "pandas")
    assert accept(ben, asha, a, "sql")["swap"] == "active"

    assert book(asha, b, hours=4.0).json["swap"] is True            # 4 ahead: free
    assert book(asha, b, hours=1.0).json["swap"] is False           # 5 ahead: paid from her 3 credits

    r = ben.post("/api/sessions", json=dict(teacher_id=a, skill="sql", hours=2.0, starts_at="2099-01-01T10:00:00"))
    assert r.json["swap"] is True                                   # his own side has its own room
    assert book(asha, b, hours=1.0).json["swap"] is False           # booked isn't taught: nothing given back yet
    start(app, r.json["id"])
    confirm(asha, r.json["id"])
    confirm(ben, r.json["id"])
    assert book(asha, b, hours=2.0).json["swap"] is True            # 4 + 2 - 2 = 4 ahead


def test_teacher_sees_no_mutual_label_when_the_learner_teaches_nothing(app):
    learner, _ = person(app, "lee", wants=["pandas"])
    teacher, b = person(app, "tia", teaches=["pandas"])
    learner.post("/api/match-requests", json=dict(teacher_id=b, skill="pandas"))
    [seen] = teacher.get("/api/match-requests").json
    assert seen["mutual"] == [] and seen["swap"] is None


def test_streak_is_shared_only_on_request_and_the_dashboard_counts_sessions(app):
    learner, lee = person(app, "lee", wants=["pandas"])
    teacher, tee = person(app, "tee", teaches=["pandas"])
    taught(app, tee, lee)
    with app.app_context():
        for s in LearningSession.query:  # all this week
            s.starts_at = datetime.now()
        db.session.commit()
    mine = teacher.get("/api/dashboard").json
    assert (mine["streak"], mine["sessions_taught"], mine["students"], mine["teacher"]) == (1, 3, 1, True)
    assert learner.get("/api/dashboard").json["sessions_learned"] == 3

    seen = lambda: learner.get("/api/matches").json[0]["teachers"][0]["streak"]
    assert seen() == 0  # hidden until shared
    body = dict(name="tee", languages=[dict(language="english")])
    assert teacher.put("/api/profile", json=dict(body, show_streak=True)).json["show_streak"] is True
    assert seen() == 1
    assert teacher.put("/api/profile", json=body).json["show_streak"] is True  # left alone when not sent
    teacher.put("/api/profile", json=dict(body, show_streak=False))
    assert seen() == 0


def test_activity_shows_a_session_on_both_calendars_and_counts_a_group_once(app):
    learner, lee = person(app, "lee")
    teacher, tee = person(app, "tee")
    other, sam = person(app, "sam")
    taught(app, tee, lee, sessions=1)
    taught(app, tee, sam, sessions=1)  # the same start: two seats in one group
    with app.app_context():
        for s in LearningSession.query:
            s.starts_at = datetime(2026, 1, 1, 19)  # 00:30 the next day in India
        db.session.add(Quiz(user_id=lee, skill_id="pandas", kind="practice", question_ids=[1],
                            submitted_at=datetime(2026, 1, 3, 6)))
        db.session.add(Quiz(user_id=lee, skill_id="pandas", kind="practice", question_ids=[1]))  # never finished
        db.session.commit()
    assert learner.get("/api/activity").json == {"2026-01-02": dict(learned=1, taught=0, quizzes=0),
                                                 "2026-01-03": dict(learned=0, taught=0, quizzes=1)}
    assert teacher.get("/api/activity").json == {"2026-01-02": dict(learned=0, taught=1, quizzes=0)}
    assert app.test_client().get("/api/activity").status_code == 401


def test_the_dashboard_says_which_first_steps_are_done(app):
    from backend.test_api import signup

    new = app.test_client()
    signup(new, "new@x.in")
    assert new.get("/api/dashboard").json["setup"] == dict(verified=False, free_times=False, quiz=False, match=False)

    learner, lee = person(app, "lee", slots=[(0, 10)], wants=["pandas"])
    teacher, tee = person(app, "tee", teaches=["pandas"])
    setup = lambda: learner.get("/api/dashboard").json["setup"]
    assert setup()["free_times"] and not setup()["match"]
    rid = learner.post("/api/match-requests", json=dict(teacher_id=tee, skill="pandas")).json["id"]
    assert setup()["match"] and teacher.get("/api/dashboard").json["setup"]["quiz"]
    teacher.post(f"/api/match-requests/{rid}/decline")
    assert not setup()["match"]
