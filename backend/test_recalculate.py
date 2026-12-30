"""tools/recalculate_mastery.py: replaying the quizzes gives what the app itself worked out, whatever was stored."""
import sqlite3

import pytest

from backend import create_app
from backend.models import LearningSession, Mastery, db
from backend.test_quizzes import RIGHT, WRONG, answer, ask, bank, people, picks, strike_out, take
from backend.test_sessions import book, quiz_time
from tools.recalculate_mastery import recalculate


def test_replaying_restores_what_the_app_worked_out(tmp_path):
    path = tmp_path / "app.db"
    app = create_app(dict(TESTING=True, SQLALCHEMY_DATABASE_URI=f"sqlite:///{path}"))
    learner, teacher, a, b = people(app)
    bank(app, "python_basics", 30)
    bank(app, "pandas", 20)
    take(learner, "placement", skill="python_basics")
    quiz = ask(learner, "placement", skill="python_basics").json          # a retake replaces the first
    answer(learner, quiz, picks(quiz, [RIGHT] * 9 + [WRONG]))
    strike_out(learner, ask(learner, "placement", skill="python_basics").json)  # void: must not count
    first, second = (book(learner, b).json["id"] for _ in range(2))
    pre = ask(learner, "pre", session_id=first).json
    answer(learner, pre, picks(pre, [WRONG] * 3))
    quiz_time(app, first)
    post = ask(learner, "post", session_id=first).json
    answer(learner, post, picks(post, [RIGHT] * 4 + [WRONG]))

    def stored():
        with app.app_context():
            return ({(m.user_id, m.skill_id): m.p_known for m in Mastery.query},
                    {s.id: (s.mastery_before, s.mastery_after) for s in LearningSession.query})

    masteries, snapshots = stored()
    assert snapshots[first][1] > 0 and snapshots[second][1] is None
    with app.app_context():  # as an older formula might have left it
        db.session.get(Mastery, (a, "python_basics")).p_known = 0.2
        db.session.get(Mastery, (a, "pandas")).p_known = 0.999
        db.session.get(LearningSession, first).mastery_after = 0.999
        db.session.commit()
    spoilt = stored()

    lines, backup = recalculate(path)
    assert backup is None and stored() == spoilt                          # only a report
    assert any("LOSES MASTERY" in line for line in lines) and any("gains mastery" in line for line in lines)

    _, backup = recalculate(path, apply=True)
    now, sessions = stored()
    assert now == pytest.approx(masteries)                                # the teacher's granted mastery too
    assert sessions[first] == pytest.approx(snapshots[first]) and sessions[second][1] is None
    with sqlite3.connect(backup) as old:
        assert old.execute("SELECT p_known FROM mastery WHERE user_id = ? AND skill_id = 'pandas'", (a,)).fetchone() == (0.999,)
    assert recalculate(path)[0][-1].startswith("0 of")                    # running it again changes nothing
