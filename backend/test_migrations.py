"""backend/migrations.py: an old database ends up with the tables models.py describes, and keeps what it held."""
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend import create_app
from backend.migrations import MIGRATIONS, migrate
from backend.models import CreditEntry, LearningSession, Question, Quiz, Teacher, User, db

SCHEMA_V0 = Path(__file__).with_name("schema_v0.sql")
AT = "'2026-12-01 10:00:00.000000'"
ROWS = f"""
INSERT INTO users VALUES (1, 'a@x.in', 'x', 'student', {AT}, {AT}), (2, 'b@x.in', 'x', 'student', {AT}, {AT});
INSERT INTO unconfirmed_emails VALUES (1);
INSERT INTO shared_streaks VALUES (2);
INSERT INTO teachers VALUES (1, 'BSc', ''), (2, 'PhD', '');
INSERT INTO teacher_levels VALUES (2, 3);
INSERT INTO discount_offers VALUES (2);
INSERT INTO user_languages VALUES (1, 'tamil', 1);
INSERT INTO skills VALUES ('sql', 'SQL', 'data', 0.2);
INSERT INTO question_bank VALUES (1, 'sql', 'easy', 'p', '[]', 0, '', 'approved', {AT}),
                                 (2, 'sql', 'easy', 'q', '[]', 0, '', 'approved', {AT});
INSERT INTO question_subtopics VALUES (2, 'joins');
INSERT INTO group_sessions VALUES (5, 2, 'sql', {AT}, 1.5, 'online', '', 3, 1, 2, 'open');
INSERT INTO sessions VALUES (1, NULL, NULL, 1, 2, 'sql', {AT}, 1.5, 'online', '', 'completed', 1, 1),
                            (2, NULL, NULL, 1, 2, 'sql', {AT}, 1.5, 'online', '', 'scheduled', 0, 0);
INSERT INTO group_seats VALUES (1, 5);
INSERT INTO session_exams VALUES (1);
INSERT INTO session_mastery VALUES (1, 0.25, 0.5), (2, 0.5, NULL);
INSERT INTO quizzes VALUES (1, 1, 'sql', NULL, 'placement', '[]', {AT}, {AT}),
                           (2, 1, 'sql', NULL, 'placement', '[]', {AT}, NULL),
                           (3, 1, 'sql', NULL, 'practice', '[]', {AT}, NULL);
INSERT INTO teaching_quizzes VALUES (1, 1);
INSERT INTO unified_quizzes VALUES (2, '["joins"]');
INSERT INTO quiz_strikes VALUES (1, 0, 0), (2, 4, 1);
INSERT INTO credit_ledger VALUES (1, 1, 3.0, 'starter', NULL, {AT}), (2, 1, -1.5, 'learn', 1, {AT}),
                                 (3, 2, 0.84375, 'teach', 1, {AT});
"""


def old_database(path, *more):
    """A database as the app made it before there were migrations."""
    with closing(sqlite3.connect(path)) as old:
        old.executescript(SCHEMA_V0.read_text("utf-8") + "".join(more))


def config(path):
    return dict(TESTING=True, SECRET_KEY="t", SQLALCHEMY_DATABASE_URI=f"sqlite:///{path.as_posix()}")


def shape(path):
    """Every table's columns, foreign keys and indexes, in no particular order."""
    with closing(sqlite3.connect(path)) as c:
        tables = [n for n, in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {t: ({(name, kind, required, key) for _, name, kind, required, _, key in c.execute(f"PRAGMA table_info({t})")},
                    {row[2:7] for row in c.execute(f"PRAGMA foreign_key_list({t})")},
                    {(row[1], tuple(i[2] for i in c.execute(f"PRAGMA index_info({row[1]})")))
                     for row in c.execute(f"PRAGMA index_list({t})")}) for t in tables}


def test_an_old_database_is_refused_then_migrated_with_everything_in_it(tmp_path):
    old, new = tmp_path / "old.db", tmp_path / "new.db"
    old_database(old, ROWS)
    with pytest.raises(RuntimeError, match="migrate.py"):
        create_app(config(old))
    backup = migrate(old)
    assert migrate(old) is None
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute("SELECT strikes FROM quiz_strikes WHERE quiz_id = 2").fetchone() == (4,)

    app = create_app(config(old))
    with app.app_context():
        a, b = User.query.order_by(User.id)
        assert (a.email_unconfirmed, a.show_streak, b.email_unconfirmed, b.show_streak) == (True, False, False, True)
        assert [(t.level, t.offers_discount) for t in Teacher.query.order_by(Teacher.user_id)] == [(1, False), (3, True)]
        assert [q.subtopic for q in Question.query.order_by(Question.id)] == [None, "joins"]
        assert [(s.group_id, s.exam, s.mastery_before, s.mastery_after)
                for s in LearningSession.query.order_by(LearningSession.id)] == [(5, True, 0.25, 0.5), (None, False, 0.5, None)]
        assert [(q.teaching, q.passed, q.subtopics, q.strikes, q.away) for q in Quiz.query.order_by(Quiz.id)] == [
            (True, True, None, 0, False), (False, None, ["joins"], 4, True), (False, None, None, None, False)]
        assert [e.amount for e in CreditEntry.query.order_by(CreditEntry.id)] == [3.0, -1.5, 0.84375]
        assert db.session.query(db.func.sum(CreditEntry.amount)).filter_by(user_id=1).scalar() == 1.5
        assert db.session.execute(db.text("SELECT amount_32nds, typeof(amount_32nds) FROM credit_ledger")).all() == [
            (96, "integer"), (-48, "integer"), (27, "integer")]
        db.engine.dispose()
    create_app(config(new))
    assert shape(old) == shape(new)  # so models.py and the steps agree


def test_a_step_that_fails_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old_database(path)
    before = shape(path)
    monkeypatch.setattr("backend.migrations.MIGRATIONS", [MIGRATIONS[0] + ";DROP TABLE no_such_table"])
    with pytest.raises(sqlite3.Error):
        migrate(path)
    assert shape(path) == before


def test_the_common_lookups_use_an_index(tmp_path):
    path = tmp_path / "new.db"
    create_app(config(path))
    with closing(sqlite3.connect(path)) as c:
        for table, where in (("credit_ledger", "user_id = 1"), ("credit_ledger", "session_id = 1"),
                             ("sessions", "learner_id = 1 OR teacher_id = 1"), ("sessions", "group_id = 1"),
                             ("quizzes", "user_id = 1 AND skill_id = 'sql'"), ("quizzes", "session_id = 1"),
                             ("quiz_attempts", "user_id = 1 AND skill_id = 'sql'"), ("quiz_attempts", "session_id = 1"),
                             ("match_requests", "learner_id = 1"), ("notifications", "user_id = 1 ORDER BY id DESC"),
                             ("question_bank", "skill_id = 'sql'")):
            plan = [row[3] for row in c.execute(f"EXPLAIN QUERY PLAN SELECT * FROM {table} WHERE {where}")]
            assert not any(step.startswith("SCAN") for step in plan), (table, where, plan)
