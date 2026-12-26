"""M4 API tests: question review, placement / pre / post / practice quizzes, mastery and teaching."""
import json
from types import SimpleNamespace

import pytest

from backend import quizzes
from backend.generator import GenerationError, generate_questions
from backend.models import Question, SessionMastery, Skill, SkillOffered, User, db
from backend.test_api import app, client, signup  # noqa: F401  (app, client are fixtures)
from backend.test_sessions import book, confirm, money, people, start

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
    return client.post(f"/api/quizzes/{quiz['id']}/answers", json=dict(answers=choices))


def take(client, kind, choice=RIGHT, **target):
    """Start a quiz and give the same answer to every question."""
    quiz = ask(client, kind, **target).json
    return answer(client, quiz, [choice] * len(quiz["questions"]))


def ids(quiz):
    return {q["id"] for q in quiz["questions"]}


def make_admin(app, user_id):
    with app.app_context():
        db.session.get(User, user_id).role = "admin"
        db.session.commit()


def teach(client, skill):
    return client.put("/api/profile/skills", json=dict(offered=[dict(skill=skill, reported_level=5)]))


def test_placement_quiz_unlocks_teaching(app, client):
    signup(client)
    bank(app, "python_basics", 5)
    r = teach(client, "python_basics")
    assert r.status_code == 409 and "quiz" in r.json["error"]        # self-report alone isn't enough

    r = ask(client, "placement", skill="python_basics")
    quiz = r.json
    assert r.status_code == 201 and len(quiz["questions"]) == 5
    assert "answer_index" not in quiz["questions"][0] and "explanation" not in quiz["questions"][0]
    assert ask(client, "placement", skill="python_basics").json["id"] == quiz["id"]   # no re-rolling
    assert answer(client, quiz, [RIGHT] * 4).status_code == 400
    assert answer(client, quiz, [RIGHT] * 4 + [2]).status_code == 400

    result = answer(client, quiz, [RIGHT] * 5).json
    assert result["score"] == 5 and result["mastery"] > 0.85 and "review" not in result
    assert answer(client, quiz, [RIGHT] * 5).status_code == 409      # counted once
    assert teach(client, "python_basics").status_code == 200


def test_first_answers_by_hand_and_retakes_need_new_questions(app, client):
    signup(client)
    bank(app, "python_basics", 5)
    # five wrong from the 0.3 prior: 0.19322 -> 0.17... settles near 0.17, far from mastered
    first = ask(client, "placement", skill="python_basics").json
    assert 0.16 < answer(client, first, [WRONG] * 5).json["mastery"] < 0.19
    assert ask(client, "placement", skill="python_basics").status_code == 409
    bank(app, "python_basics", 5)
    again = ask(client, "placement", skill="python_basics").json
    assert not ids(first) & ids(again)


def test_prerequisites_cap_a_quiz_result(app, client):
    signup(client)
    bank(app, "pandas", 5)
    assert take(client, "placement", skill="pandas").json["mastery"] == pytest.approx(0.15)
    assert teach(client, "pandas").status_code == 409
    bank(app, "python_basics", 5)
    take(client, "placement", skill="python_basics")
    assert teach(client, "pandas").status_code == 200                # the full estimate comes back


def test_practice_is_not_scored_and_cannot_reveal_an_open_quiz(app, client):
    signup(client)
    bank(app, "python_basics", 8)
    placement = ask(client, "placement", skill="python_basics").json
    practice = ask(client, "practice", skill="python_basics").json
    assert len(practice["questions"]) == 3 and not ids(practice) & ids(placement)
    result = answer(client, practice, [RIGHT] * 3).json
    assert result["mastery"] == 0 and result["review"][0]["answer_index"] == RIGHT


def test_session_quizzes_release_the_credits(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b, hours=2.0).json["id"]
    assert ask(teacher, "pre", session_id=sid).status_code == 404    # only the learner takes them
    assert ask(learner, "post", session_id=sid).status_code == 409   # not over yet
    pre = ask(learner, "pre", session_id=sid).json
    assert len(pre["questions"]) == 3 and answer(teacher, pre, [RIGHT] * 3).status_code == 404
    assert answer(learner, pre, [WRONG] * 3).status_code == 200
    assert ask(learner, "pre", session_id=sid).status_code == 409    # once per session

    start(app, sid)
    confirm(learner, sid, rating=3)
    assert confirm(teacher, sid).json["result"] == "not_eligible"
    post = ask(learner, "post", session_id=sid).json
    assert len(post["questions"]) == 5 and not ids(post) & ids(pre)  # unseen questions first
    assert answer(learner, post, [RIGHT] * 5).status_code == 200
    assert money(learner) == 1.0 and money(teacher) == 5.0           # 3 - 2; 3 + 2 x 1.0
    with app.app_context():
        assert db.session.get(SessionMastery, sid).after == pytest.approx(0.15)


def test_pre_quiz_closes_when_the_session_starts(app):
    learner, teacher, a, b = people(app)
    bank(app, "pandas", 8)
    sid = book(learner, b).json["id"]
    pre = ask(learner, "pre", session_id=sid).json
    start(app, sid)
    assert answer(learner, pre, [RIGHT] * 3).status_code == 409
    assert ask(learner, "post", session_id=sid).status_code == 409   # no pre-quiz was taken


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

    monkeypatch.setattr(quizzes, "generate_questions", lambda *args: [
        dict(prompt="New?", options=["a", "b"], answer_index=0, explanation="")])
    r = client.post("/api/admin/questions/generate", json=dict(skill="git", difficulty="easy", count=1))
    assert r.status_code == 201 and r.json[0]["status"] == "pending"
    for bad in (dict(skill="ghost", difficulty="easy"), dict(skill="git", difficulty="x"),
                dict(skill="git", difficulty="easy", count=50)):
        assert client.post("/api/admin/questions/generate", json=bad).status_code == 400


def fake_llm(questions, stop_reason="end_turn"):
    block = SimpleNamespace(type="text", text=json.dumps(dict(questions=questions)))
    response = SimpleNamespace(stop_reason=stop_reason, content=[block])
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: response)))


def test_generator_keeps_only_usable_questions():
    good = dict(prompt="2+2?", options=["3", "4"], answer_index=1, explanation="sum")
    bad = dict(good, answer_index=5)
    assert generate_questions("Git", "easy", 2, client=fake_llm([bad, good])) == [good]
    with pytest.raises(GenerationError):
        generate_questions("Git", "easy", 1, client=fake_llm([bad]))
    with pytest.raises(GenerationError, match="refusal"):
        generate_questions("Git", "easy", 1, client=fake_llm([good], stop_reason="refusal"))


def test_import_questions_command(app, tmp_path):
    run = app.test_cli_runner().invoke
    assert "190 questions added" in run(args=["import-questions"]).output
    assert "0 questions added" in run(args=["import-questions"]).output          # re-running is safe
    with app.app_context():
        assert Question.query.filter_by(status="pending").count() == 190          # a person approves them
        for skill in ("python_basics", "pandas", "git"):
            assert Question.query.filter_by(skill_id=skill).count() == 10       # enough for one retake
        for skill in db.session.scalars(db.select(Skill.id)):
            assert Question.query.filter_by(skill_id=skill).count() >= 5       # every skill can be placed
    good = dict(skill="git", difficulty="easy", prompt="New?", options=["a", "b"], answer_index=0)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([good, dict(good, prompt="Other?", answer_index=7)]))
    result = run(args=["import-questions", "--file", str(bad)])
    assert result.exit_code == 1 and "question 2" in result.output
    with app.app_context():
        assert Question.query.count() == 190                                    # nothing half-written
        db.session.get(Question, 1).status = "rejected"
        db.session.commit()
    assert "189 pending questions approved" in run(args=["import-questions", "--approve"]).output
    with app.app_context():
        assert db.session.get(Question, 1).status == "rejected"                  # a reviewer's no stands
