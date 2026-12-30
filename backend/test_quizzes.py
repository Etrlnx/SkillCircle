"""M4 API tests: question review, placement / pre / post / practice quizzes, mastery and teaching."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend import quizzes
from backend.api import SUBTOPICS
from backend.generator import GenerationError, generate_questions
from backend.models import (Mastery, Question, Quiz, QuizAttempt, LearningSession, Skill, SkillOffered, User, db,
                            now)
from backend.progress import progress_made, starting_points
from backend.test_api import app, client, signup  # noqa: F401  (app, client are fixtures)
from backend.test_sessions import book, confirm, money, move, people, quiz_time, start

RIGHT, WRONG = 1, 0  # every banked question below has its answer at index 1


def bank(app, skill, count, status="approved"):
    with app.app_context():
        db.session.add_all(Question(skill_id=skill, difficulty=("easy", "medium", "hard")[i % 3],
                                    prompt=f"{skill} {i}?", options=["no", "yes"], answer_index=RIGHT,
                                    explanation="because", status=status) for i in range(count))
        db.session.commit()


def ask(client, kind, **target):
    return client.post("/api/quizzes", json=dict(kind=kind, **target))


def answer(client, quiz, choices):
    if quiz["exam"] and not quiz["started"]:
        exam(client, quiz, "start")
    return client.post(f"/api/quizzes/{quiz['id']}/answers", json=dict(answers=choices))


def picks(quiz, choices):
    """The positions to send for RIGHT / WRONG choices: each quiz shows the options in its own order."""
    return [q["options"].index("yes" if c == RIGHT else "no") for q, c in zip(quiz["questions"], choices)]


def take(client, kind, choice=RIGHT, **target):
    """Start a quiz and give the same answer to every question."""
    quiz = ask(client, kind, **target).json
    return answer(client, quiz, picks(quiz, [choice] * len(quiz["questions"])))


def ids(quiz):
    return {q["id"] for q in quiz["questions"]}


def make_admin(app, user_id):
    with app.app_context():
        db.session.get(User, user_id).role = "admin"
        db.session.commit()


def age_quizzes(app):
    """Move finished quizzes out of the retake window."""
    with app.app_context():
        Quiz.query.update({"submitted_at": now() - quizzes.PLACEMENT_WINDOW})
        db.session.commit()


def teach(client, skill):
    return client.put("/api/profile/skills", json=dict(offered=[dict(skill=skill, reported_level=5)]))


def test_placement_quiz_unlocks_teaching(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    r = teach(client, "python_basics")
    assert r.status_code == 409 and "quiz" in r.json["error"]        # self-report alone isn't enough

    r = ask(client, "placement", skill="python_basics")
    quiz = r.json
    assert r.status_code == 201 and len(quiz["questions"]) == 10
    assert "answer_index" not in quiz["questions"][0] and "explanation" not in quiz["questions"][0]
    assert ask(client, "placement", skill="python_basics").json["id"] == quiz["id"]   # no re-rolling
    assert answer(client, quiz, [RIGHT] * 9).status_code == 400
    assert answer(client, quiz, [RIGHT] * 9 + [2]).status_code == 400

    result = answer(client, quiz, picks(quiz, [RIGHT] * 10)).json
    assert result["score"] == 10 and result["mastery"] > 0.85 and "review" not in result
    assert answer(client, quiz, [RIGHT] * 10).status_code == 409      # counted once
    r = teach(client, "python_basics")
    assert r.status_code == 409 and "teaching test" in r.json["error"]


@pytest.mark.parametrize("right, passed", [(8, True), (7, False)])
def test_the_teaching_test_needs_eight_of_ten_and_leaves_mastery_alone(app, client, right, passed):
    signup(client)
    bank(app, "python_basics", 30)
    assert ask(client, "teach", skill="python_basics").status_code == 409        # not mastered yet
    mastery = take(client, "placement", skill="python_basics").json["mastery"]
    quiz = ask(client, "teach", skill="python_basics").json
    assert quiz["kind"] == "teach" and quiz["exam"] and len(quiz["questions"]) == 10
    assert "easy" not in {q["difficulty"] for q in quiz["questions"]}
    result = answer(client, quiz, picks(quiz, [RIGHT] * right + [WRONG] * (10 - right))).json
    assert result["passed"] is passed and result["mastery"] == mastery and "review" not in result
    assert teach(client, "python_basics").status_code == (200 if passed else 409)
    # its tries are counted apart from the placement's
    for _ in range(2):
        take(client, "teach", skill="python_basics")
    assert ask(client, "teach", skill="python_basics").status_code == 429
    assert ask(client, "placement", skill="python_basics").status_code == 201


def test_first_answers_by_hand_and_a_low_score_repeats_what_was_missed(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    # ten wrong from the 0.3 prior: each multiplies the odds by 1/8, with no learning step in between
    first = ask(client, "placement", skill="python_basics").json
    assert answer(client, first, picks(first, [WRONG] * 10)).json["mastery"] < 0.05
    again = ask(client, "placement", skill="python_basics").json   # ten in the bank are still enough
    assert ids(again) == ids(first)


@pytest.mark.parametrize("right, repeated", [(4, 6), (5, 5), (6, 0)])
def test_a_retake_repeats_the_missed_questions_until_more_than_half_are_right(app, client, right, repeated):
    signup(client)
    bank(app, "python_basics", 40)
    first = ask(client, "placement", skill="python_basics").json
    missed = {q["id"] for q in first["questions"][right:]}
    answer(client, first, picks(first, [RIGHT] * right + [WRONG] * (10 - right)))
    again = ask(client, "placement", skill="python_basics").json
    assert len(ids(again) & missed) == repeated and len(ids(again) & ids(first)) == repeated


def test_practice_is_the_same_five_questions_and_placement_keeps_off_them(app, client):
    signup(client)
    bank(app, "python_basics", 30)
    seen = []
    for _ in range(3):
        quiz = ask(client, "practice", skill="python_basics").json
        seen.append(ids(quiz))
        answer(client, quiz, picks(quiz, [RIGHT] * 5))
    assert seen[0] == seen[1] == seen[2] and len(seen[0]) == 5
    assert not ids(ask(client, "placement", skill="python_basics").json) & seen[0]


def test_options_are_jumbled_and_graded_by_what_was_shown(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    orders = set()
    for _ in range(4):
        quiz = ask(client, "practice", skill="python_basics").json
        orders |= {(q["id"], tuple(q["options"])) for q in quiz["questions"]}
        result = answer(client, quiz, picks(quiz, [RIGHT] * 5)).json
        assert result["score"] == 5
        assert [r["answer_index"] for r in result["review"]] == picks(quiz, [RIGHT] * 5)
    assert len(orders) > 5  # at least one question was shown both ways round


@pytest.mark.parametrize("skill, size", [("spanish", 5), ("python_basics", 10), ("machine_learning", 20),
                                         ("nlp", 20), ("flask", 10)])
def test_placement_length_depends_on_the_skill(app, client, skill, size):
    signup(client)
    bank(app, skill, 45)
    quiz = ask(client, "placement", skill=skill).json
    assert len(quiz["questions"]) == size
    if size == 20:
        assert sum(q["difficulty"] == "hard" for q in quiz["questions"]) == 8


def test_a_long_quiz_opens_with_ten_approved_questions(app, client):
    signup(client)
    bank(app, "machine_learning", 9)
    assert ask(client, "placement", skill="machine_learning").status_code == 409
    bank(app, "machine_learning", 1)
    assert len(ask(client, "placement", skill="machine_learning").json["questions"]) == 10


def test_prerequisites_cap_a_quiz_result(app, client):
    signup(client)
    bank(app, "pandas", 10)
    assert take(client, "placement", skill="pandas").json["mastery"] == pytest.approx(0.15)
    assert teach(client, "pandas").status_code == 409
    bank(app, "python_basics", 10)
    take(client, "placement", skill="python_basics")
    r = teach(client, "pandas")                                      # the full estimate comes back
    assert r.status_code == 409 and "teaching test" in r.json["error"]


def test_practice_is_not_scored_and_cannot_reveal_an_open_quiz(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    practice = ask(client, "practice", skill="python_basics").json
    result = answer(client, practice, picks(practice, [RIGHT] * 5)).json
    assert result["mastery"] == 0 and result["score"] == 5
    ask(client, "placement", skill="python_basics")                # ten banked: it needs the practice five
    r = ask(client, "practice", skill="python_basics")
    assert r.status_code == 409 and "finish your open quiz" in r.json["error"]


def test_session_quizzes_release_the_credits(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b, hours=2.0).json["id"]
    assert ask(teacher, "pre", session_id=sid).status_code == 404    # only the learner takes them
    assert ask(learner, "post", session_id=sid).status_code == 409   # not over yet
    pre = ask(learner, "pre", session_id=sid).json
    assert len(pre["questions"]) == 3 and answer(teacher, pre, [RIGHT] * 3).status_code == 404
    assert answer(learner, pre, picks(pre, [WRONG] * 3)).status_code == 200
    assert ask(learner, "pre", session_id=sid).status_code == 409    # once per session

    quiz_time(app, sid, hours=2.0)
    assert confirm(learner, sid, rating=3).status_code == 409        # the post-quiz comes first
    post = ask(learner, "post", session_id=sid).json
    assert len(post["questions"]) == 5 and not ids(post) & ids(pre)  # unseen questions first
    assert 0 < post["seconds_left"] <= 5 * 60
    assert answer(learner, post, picks(post, [RIGHT] * 5)).status_code == 200
    confirm(learner, sid, rating=3)                                  # submitting it ended the session
    assert confirm(teacher, sid).json["result"] == "settled"
    assert money(learner) == 1.0 and money(teacher) == 5.0           # 3 - 2; 3 + 2 x 1.0
    with app.app_context():
        assert db.session.get(LearningSession, sid).mastery_after == pytest.approx(0.15)


def test_pre_quiz_closes_when_the_session_starts(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b).json["id"]
    pre = ask(learner, "pre", session_id=sid).json
    start(app, sid)
    assert answer(learner, pre, [RIGHT] * 3).status_code == 409
    assert ask(learner, "post", session_id=sid).status_code == 409   # no pre-quiz was taken


def test_the_post_quiz_is_timed_and_takes_unanswered_questions_as_wrong(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b).json["id"]
    take(learner, "pre", session_id=sid)
    move(app, sid, -30)
    assert ask(learner, "post", session_id=sid).status_code == 409   # still being taught
    quiz_time(app, sid)
    post = ask(learner, "post", session_id=sid).json
    move(app, sid, -61)
    assert answer(learner, post, [None] * 5).status_code == 409      # too late
    quiz_time(app, sid)
    r = answer(learner, post, [None] * 5)
    assert r.status_code == 200 and r.json["score"] == 0


def test_an_unproven_listing_cannot_be_booked(app):
    learner, teacher, a, b = people(app)
    with app.app_context():  # listed before quizzes existed
        db.session.add(SkillOffered(user_id=b, skill_id="git", reported_level=5))
        db.session.commit()
    r = learner.post("/api/sessions", json=dict(teacher_id=b, skill="git", hours=1,
                                                starts_at="2999-01-01T10:00:00Z"))
    assert r.status_code == 400
    assert teacher.get("/api/profile").json["placement_needed"] == ["git"]


def test_admin_reviews_the_question_bank(app, client, monkeypatch):
    uid = signup(client).json["id"]
    bank(app, "python_basics", 5, status="pending")
    assert client.get("/api/admin/questions").status_code == 403
    assert ask(client, "placement", skill="python_basics").status_code == 409     # pending don't count
    make_admin(app, uid)

    pending = client.get("/api/admin/questions?status=pending&skill=python_basics").json
    url = f"/api/admin/questions/{pending[0]['id']}"
    r = client.put(url, json=dict(prompt="Edited?", difficulty="hard", status="approved"))
    assert (r.json["prompt"], r.json["difficulty"], r.json["status"]) == ("Edited?", "hard", "approved")
    for bad in (dict(answer_index=2), dict(options=["a", "a"]), dict(status="done"), dict(prompt=" ")):
        assert client.put(url, json=bad).status_code == 400
    assert client.put(url, json=dict(status="rejected")).json["status"] == "rejected"

    monkeypatch.setattr(quizzes, "generate_questions", lambda *args, **kwargs: [
        dict(prompt="New?", options=["a", "b"], answer_index=0, explanation="")])
    r = client.post("/api/admin/questions/generate", json=dict(skill="git", difficulty="easy", count=1))
    assert r.status_code == 201 and r.json[0]["status"] == "pending"
    for bad in (dict(skill="ghost", difficulty="easy"), dict(skill="git", difficulty="x"),
                dict(skill="git", difficulty="easy", count=50)):
        assert client.post("/api/admin/questions/generate", json=bad).status_code == 400


def exam(client, quiz, event):
    return client.post(f"/api/quizzes/{quiz['id']}/exam", json=dict(event=event))


def strike_out(client, quiz):
    """Start the exam and leave until the attempt is void."""
    exam(client, quiz, "start")
    for _ in range(4):
        exam(client, quiz, "leave")
        exam(client, quiz, "return")
    return exam(client, quiz, "leave")


def stored(app):
    """Everything a graded quiz would change."""
    with app.app_context():
        return QuizAttempt.query.count(), [(m.skill_id, m.p_known) for m in Mastery.query.order_by(Mastery.skill_id)]


def test_strikes_count_one_per_exit_and_a_restart_adds_one(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    quiz = ask(client, "placement", skill="python_basics").json
    assert (quiz["exam"], quiz["started"], quiz["strikes"]) == (True, False, 0)
    assert exam(client, quiz, "leave").status_code == 409                # not started
    assert exam(client, quiz, "start").json == dict(strikes=0, void=False)
    assert exam(client, quiz, "leave").json["strikes"] == 1
    assert exam(client, quiz, "leave").json["strikes"] == 1              # still the same exit
    assert exam(client, quiz, "start").json["strikes"] == 1              # ... also if it was a reload
    assert exam(client, quiz, "leave").json["strikes"] == 2
    assert exam(client, quiz, "return").json["strikes"] == 2
    assert exam(client, quiz, "start").json["strikes"] == 3              # reopened with no strike pending
    again = ask(client, "placement", skill="python_basics").json
    assert (again["id"], again["started"], again["strikes"]) == (quiz["id"], True, 3)
    assert exam(client, quiz, "cheat").status_code == 400


@pytest.mark.parametrize("last", ["leave", "start"])
def test_the_fifth_strike_voids_a_placement(app, client, last):
    signup(client)
    bank(app, "python_basics", 10)
    take(client, "placement", skill="python_basics")
    before = stored(app)
    quiz = ask(client, "placement", skill="python_basics").json
    exam(client, quiz, "start")
    for n in range(1, 5):
        assert exam(client, quiz, "leave").json == dict(strikes=n, void=False)
        exam(client, quiz, "return")
    assert exam(client, quiz, last).json == dict(strikes=5, void=True)
    r = answer(client, quiz, picks(quiz, [WRONG] * 10))
    assert r.status_code == 409 and "void" in r.json["error"]
    assert exam(client, quiz, "return").status_code == 409
    assert stored(app) == before
    assert ask(client, "placement", skill="python_basics").json["id"] != quiz["id"]


def test_a_voided_attempt_does_not_change_what_the_next_placement_repeats(app, client):
    signup(client)
    bank(app, "python_basics", 40)
    first = ask(client, "placement", skill="python_basics").json
    strike_out(client, first)
    second = ask(client, "placement", skill="python_basics").json
    assert not ids(second) & ids(first)                                  # nothing forced, unseen first
    missed = {q["id"] for q in second["questions"][4:]}
    answer(client, second, picks(second, [RIGHT] * 4 + [WRONG] * 6))
    third = ask(client, "placement", skill="python_basics").json
    strike_out(client, third)
    age_quizzes(app)                                                     # the three tries are used up
    assert missed <= ids(ask(client, "placement", skill="python_basics").json)   # real misses still are


def test_practice_has_no_server_strikes_and_no_mastery(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    quiz = ask(client, "practice", skill="python_basics").json
    assert quiz["exam"] is False
    assert exam(client, quiz, "start").status_code == 400
    assert answer(client, quiz, picks(quiz, [WRONG] * 5)).status_code == 200
    assert stored(app)[1] == []


def test_the_teacher_turns_exam_mode_on_for_session_quizzes(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    booked = book(learner, b).json
    sid, url = booked["id"], f"/api/sessions/{booked['id']}/exam"
    assert (booked["exam"], booked["exam_locked"]) == (False, False)
    assert learner.put(url, json=dict(on=True)).status_code == 403
    assert teacher.put(url, json=dict(on="yes")).status_code == 400
    assert teacher.put(url, json=dict(on=True)).json["exam"] is True
    assert teacher.put(url, json=dict(on=False)).json["exam"] is False
    teacher.put(url, json=dict(on=True))

    pre = ask(learner, "pre", session_id=sid).json
    assert pre["exam"] is True
    assert teacher.put(url, json=dict(on=False)).status_code == 409      # locked once issued
    assert strike_out(learner, pre).json["void"] is True
    again = ask(learner, "pre", session_id=sid).json                     # still open: take it again
    assert again["id"] != pre["id"] and again["exam"] is True
    assert answer(learner, again, picks(again, [RIGHT] * 3)).status_code == 200

    quiz_time(app, sid)
    assert ask(learner, "post", session_id=sid).json["exam"] is True


def test_session_quizzes_have_no_exam_mode_by_default(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b).json["id"]
    pre = ask(learner, "pre", session_id=sid).json
    assert pre["exam"] is False and exam(learner, pre, "start").status_code == 400


def test_placement_tries_are_rationed(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    strike_out(client, ask(client, "placement", skill="python_basics").json)   # a voided attempt counts
    for _ in range(2):
        assert take(client, "placement", WRONG, skill="python_basics").status_code == 200
    r = ask(client, "placement", skill="python_basics")
    assert r.status_code == 429 and "3 placement tries" in r.json["error"]
    age_quizzes(app)
    assert ask(client, "placement", skill="python_basics").status_code == 201


def test_answers_are_refused_until_the_exam_is_started(app, client):
    signup(client)
    bank(app, "python_basics", 10)
    quiz = ask(client, "placement", skill="python_basics").json
    r = client.post(f"/api/quizzes/{quiz['id']}/answers", json=dict(answers=picks(quiz, [RIGHT] * 10)))
    assert r.status_code == 409 and "not been started" in r.json["error"]
    assert stored(app) == (0, [])
    assert answer(client, quiz, picks(quiz, [RIGHT] * 10)).status_code == 200


def fake_llm(questions, done_reason="stop"):
    reply = dict(done_reason=done_reason, message=dict(content=json.dumps(dict(questions=questions))))
    return lambda body: reply


def test_generator_keeps_only_usable_questions():
    good = dict(prompt="2+2?", options=["3", "4"], answer_index=1, explanation="sum")
    bad = dict(good, answer_index=5)
    assert generate_questions("Git", "easy", 2, client=fake_llm([bad, good])) == [good]
    with pytest.raises(GenerationError):
        generate_questions("Git", "easy", 1, client=fake_llm([bad]))
    with pytest.raises(GenerationError, match="length"):
        generate_questions("Git", "easy", 1, client=fake_llm([good], done_reason="length"))


def test_import_questions_command(app, tmp_path):
    run = app.test_cli_runner().invoke
    assert "350 questions added" in run(args=["import-questions"]).output
    assert "0 questions added" in run(args=["import-questions"]).output          # re-running is safe
    with app.app_context():
        assert Question.query.filter_by(status="pending").count() == 350          # a person approves them
        for skill in db.session.scalars(db.select(Skill.id)):
            assert Question.query.filter_by(skill_id=skill).count() >= 10      # one placement's worth
    good = dict(skill="git", difficulty="easy", prompt="New?", options=["a", "b"], answer_index=0)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([good, dict(good, prompt="Other?", answer_index=7)]))
    result = run(args=["import-questions", "--file", str(bad)])
    assert result.exit_code == 1 and "question 2" in result.output
    with app.app_context():
        assert Question.query.count() == 350                                    # nothing half-written
        db.session.get(Question, 1).status = "rejected"
        db.session.commit()
    assert "349 pending questions approved" in run(args=["import-questions", "--approve"]).output
    with app.app_context():
        assert db.session.get(Question, 1).status == "rejected"                  # a reviewer's no stands


def test_a_unified_test_grows_with_its_topics_and_proves_only_what_it_covers(app, client):
    signup(client)
    topics = {t["id"]: t["depth"] for t in SUBTOPICS["python_basics"]}
    with app.app_context():
        for name in topics:
            for n in range(6):
                q = Question(skill_id="python_basics", difficulty="medium", prompt=f"{name} {n}?",
                             options=["no", "yes"], answer_index=RIGHT, status="approved", subtopic=name)
                db.session.add(q)
        db.session.commit()
    for bad in ([], ["ghost"], "types"):
        assert ask(client, "unified", skill="python_basics", subtopics=bad).status_code == 400

    part = take(client, "unified", skill="python_basics", subtopics=["types", "objects"]).json
    assert part["total"] == (topics["types"] + 1) + (topics["objects"] + 1)
    assert part["mastery"] == pytest.approx((topics["types"] + topics["objects"]) / sum(topics.values()))

    quiz = ask(client, "unified", skill="python_basics", subtopics=list(topics)).json
    assert quiz["kind"] == "unified" and quiz["exam"] and len(quiz["questions"]) == sum(d + 1 for d in topics.values())
    assert answer(client, quiz, picks(quiz, [RIGHT] * len(quiz["questions"]))).json["mastery"] > 0.85
    assert take(client, "unified", skill="python_basics", subtopics=["types"]).json["mastery"] > 0.85  # not lowered
    assert ask(client, "placement", skill="python_basics").status_code == 429                  # the same 3 tries


def test_sessions_booked_together_are_each_judged_on_their_own_progress(app):
    """Only the first of three teaches anything; booking all three first must not credit the others with it."""
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    with app.app_context():
        db.session.add_all([Mastery(user_id=a, skill_id="python_basics", p_known=0.95),
                            Mastery(user_id=a, skill_id="pandas", p_known=0.3)])
        db.session.commit()
    booked = [book(learner, b).json["id"] for _ in range(3)]
    for sid in booked:
        pre = ask(learner, "pre", session_id=sid).json
        answer(learner, pre, picks(pre, [WRONG] * 3))
    for sid, choice in zip(booked, (RIGHT, WRONG, RIGHT)):  # learned, slipped back, recovered
        quiz_time(app, sid)
        post = ask(learner, "post", session_id=sid).json
        assert answer(learner, post, picks(post, [choice] * 5)).status_code == 200
    for sid in booked:  # confirmed only at the end
        confirm(learner, sid)
        confirm(teacher, sid)

    with app.app_context():
        starts = starting_points(a, "pandas")
        first, second, third = (progress_made(db.session.get(LearningSession, sid), starts[sid])[1]
                                for sid in booked)
    assert first > 0.1 and second < 0 and third < 0.1
