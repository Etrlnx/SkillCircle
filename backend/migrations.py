"""Changes to tables that already exist, run by tools/migrate.py.

To change a table: edit models.py and append the SQL to MIGRATIONS. Never edit a step that has been run anywhere.
SQLite's user_version counts the steps a database has had, and the app refuses to start on one that is behind.
A new table needs no step: the app creates it. SQLite can add and drop columns, but changing a type or a CHECK
means rebuilding the table, as step 1 does with credit_ledger.
"""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

# Statements are split at semicolons, so none may contain one.
MIGRATIONS = ["""
CREATE TABLE IF NOT EXISTS teachers (
    user_id INTEGER NOT NULL,
    qualification VARCHAR(100) NOT NULL,
    institution VARCHAR(100) NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS unconfirmed_emails (user_id INTEGER);
CREATE TABLE IF NOT EXISTS shared_streaks (user_id INTEGER);
CREATE TABLE IF NOT EXISTS teacher_levels (user_id INTEGER, level INTEGER);
CREATE TABLE IF NOT EXISTS discount_offers (user_id INTEGER);
CREATE TABLE IF NOT EXISTS question_subtopics (question_id INTEGER, subtopic VARCHAR(30));
CREATE TABLE IF NOT EXISTS teaching_quizzes (quiz_id INTEGER, passed BOOLEAN);
CREATE TABLE IF NOT EXISTS unified_quizzes (quiz_id INTEGER, subtopics JSON);
CREATE TABLE IF NOT EXISTS quiz_strikes (quiz_id INTEGER, strikes INTEGER, away BOOLEAN);
CREATE TABLE IF NOT EXISTS session_exams (session_id INTEGER);
CREATE TABLE IF NOT EXISTS session_mastery (session_id INTEGER, before FLOAT, after FLOAT);
CREATE TABLE IF NOT EXISTS group_seats (session_id INTEGER, group_id INTEGER);

ALTER TABLE users ADD COLUMN email_unconfirmed BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN show_streak BOOLEAN NOT NULL DEFAULT 0;
UPDATE users SET email_unconfirmed = id IN (SELECT user_id FROM unconfirmed_emails),
    show_streak = id IN (SELECT user_id FROM shared_streaks);

ALTER TABLE teachers ADD COLUMN level INTEGER NOT NULL DEFAULT 1;
ALTER TABLE teachers ADD COLUMN offers_discount BOOLEAN NOT NULL DEFAULT 0;
UPDATE teachers SET level = COALESCE((SELECT l.level FROM teacher_levels l WHERE l.user_id = teachers.user_id), 1),
    offers_discount = user_id IN (SELECT user_id FROM discount_offers);

ALTER TABLE question_bank ADD COLUMN subtopic VARCHAR(30);
UPDATE question_bank SET subtopic = (SELECT t.subtopic FROM question_subtopics t WHERE t.question_id = question_bank.id);

ALTER TABLE quizzes ADD COLUMN teaching BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE quizzes ADD COLUMN passed BOOLEAN;
ALTER TABLE quizzes ADD COLUMN subtopics JSON;
ALTER TABLE quizzes ADD COLUMN strikes INTEGER;
ALTER TABLE quizzes ADD COLUMN away BOOLEAN NOT NULL DEFAULT 0;
UPDATE quizzes SET teaching = id IN (SELECT quiz_id FROM teaching_quizzes),
    passed = (SELECT t.passed FROM teaching_quizzes t WHERE t.quiz_id = quizzes.id),
    subtopics = (SELECT u.subtopics FROM unified_quizzes u WHERE u.quiz_id = quizzes.id),
    strikes = (SELECT x.strikes FROM quiz_strikes x WHERE x.quiz_id = quizzes.id),
    away = COALESCE((SELECT x.away FROM quiz_strikes x WHERE x.quiz_id = quizzes.id), 0);

ALTER TABLE sessions ADD COLUMN group_id INTEGER REFERENCES group_sessions (id);
ALTER TABLE sessions ADD COLUMN exam BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE sessions ADD COLUMN mastery_before FLOAT;
ALTER TABLE sessions ADD COLUMN mastery_after FLOAT;
UPDATE sessions SET group_id = (SELECT g.group_id FROM group_seats g WHERE g.session_id = sessions.id),
    exam = id IN (SELECT session_id FROM session_exams),
    mastery_before = (SELECT m.before FROM session_mastery m WHERE m.session_id = sessions.id),
    mastery_after = (SELECT m.after FROM session_mastery m WHERE m.session_id = sessions.id);

DROP TABLE unconfirmed_emails;
DROP TABLE shared_streaks;
DROP TABLE teacher_levels;
DROP TABLE discount_offers;
DROP TABLE question_subtopics;
DROP TABLE teaching_quizzes;
DROP TABLE unified_quizzes;
DROP TABLE quiz_strikes;
DROP TABLE session_exams;
DROP TABLE session_mastery;
DROP TABLE group_seats;
ALTER TABLE user_languages DROP COLUMN preferred;

CREATE TABLE new_ledger (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    amount_32nds INTEGER NOT NULL,
    reason VARCHAR(10) NOT NULL,
    session_id INTEGER,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (reason IN ('starter', 'learn', 'teach', 'no_show', 'refund', 'purchase', 'redeem', 'bonus')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(session_id) REFERENCES sessions (id)
);
INSERT INTO new_ledger SELECT id, user_id, CAST(ROUND(amount * 32) AS INTEGER), reason, session_id, created_at
    FROM credit_ledger;
DROP TABLE credit_ledger;
ALTER TABLE new_ledger RENAME TO credit_ledger;

CREATE INDEX ix_credit_ledger_user_id ON credit_ledger (user_id);
CREATE INDEX ix_credit_ledger_session_id ON credit_ledger (session_id);
CREATE INDEX ix_sessions_learner_id ON sessions (learner_id);
CREATE INDEX ix_sessions_teacher_id ON sessions (teacher_id);
CREATE INDEX ix_sessions_match_request_id ON sessions (match_request_id);
CREATE INDEX ix_sessions_cycle_id ON sessions (cycle_id);
CREATE INDEX ix_sessions_group_id ON sessions (group_id);
CREATE INDEX ix_question_bank_skill_id ON question_bank (skill_id);
CREATE INDEX ix_quizzes_user_id_skill_id ON quizzes (user_id, skill_id);
CREATE INDEX ix_quizzes_session_id ON quizzes (session_id);
CREATE INDEX ix_quiz_attempts_user_id_skill_id ON quiz_attempts (user_id, skill_id);
CREATE INDEX ix_quiz_attempts_session_id ON quiz_attempts (session_id);
CREATE INDEX ix_match_requests_learner_id ON match_requests (learner_id);
CREATE INDEX ix_match_requests_teacher_id ON match_requests (teacher_id);
CREATE INDEX ix_exchange_cycle_members_user_id ON exchange_cycle_members (user_id);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);
CREATE INDEX ix_study_plans_user_id ON study_plans (user_id);
CREATE INDEX ix_blocks_blocked_id ON blocks (blocked_id)
""", """
ALTER TABLE sessions ADD COLUMN learner_joined_at DATETIME;
ALTER TABLE sessions ADD COLUMN teacher_joined_at DATETIME;
ALTER TABLE sessions ADD COLUMN started_at DATETIME;
ALTER TABLE sessions ADD COLUMN end_asked_by INTEGER;
ALTER TABLE sessions ADD COLUMN teaching_ended_at DATETIME;
ALTER TABLE sessions ADD COLUMN ended_at DATETIME
""", """
CREATE TABLE new_availability (
    user_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    hour FLOAT NOT NULL,
    PRIMARY KEY (user_id, day, hour),
    CHECK (day BETWEEN 0 AND 6),
    CHECK (hour BETWEEN 0 AND 23.5),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
INSERT INTO new_availability SELECT user_id, day, hour FROM availability;
DROP TABLE availability;
ALTER TABLE new_availability RENAME TO availability
"""]
VERSION = len(MIGRATIONS)


def migrate(path):
    """Run the steps this database has not had, all or none. Returns the backup's path, or None if it had them all."""
    path = Path(path)
    if not path.is_file():  # sqlite3 would create an empty one
        raise ValueError(f"no database at {path}")
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        [version] = db.execute("PRAGMA user_version").fetchone()
        if version >= VERSION:
            return None
        backup = path.with_name(f"{path.stem}.before-version-{VERSION}-{datetime.now():%Y%m%d-%H%M%S-%f}.db")
        db.execute("BEGIN IMMEDIATE")  # closing without COMMIT rolls back
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(backup)) as copy:
            source.backup(copy)  # unlike copying the file, this includes what is still in the write-ahead log
        broken = set(db.execute("PRAGMA foreign_key_check"))
        for step in MIGRATIONS[version:]:
            for statement in step.split(";"):
                db.execute(statement)
        if set(db.execute("PRAGMA foreign_key_check")) - broken:
            raise ValueError("a step left rows pointing at nothing")
        db.execute(f"PRAGMA user_version = {VERSION}")
        db.execute("COMMIT")
    return backup
