"""Recalculate stored mastery by replaying every past quiz through the current formula (core/mastery.py).

    python tools/recalculate_mastery.py [database.db]            show what would change, write nothing
    python tools/recalculate_mastery.py [database.db] --apply    back the database up, then save it

The default database is instance/skillcircle.db. Stop the app before --apply, and start it again on the current
code: a server still running the old formula would grade new quizzes with it. Each session's mastery before and
after is replayed too, as progress warnings compare new results with those. Mastery that no quiz explains (demo
accounts) stays as it is. Teaching tests, listed skills, credits and bonuses are not touched. Safe to run again.
"""
import json
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.mastery import apply_cap, grade, grade_part  # noqa: E402
from core.skill_tree import MASTERED, SkillTree  # noqa: E402

EXAM_STRIKES = 5                     # as in backend/quizzes.py: the attempt was void
SAME_REQUEST = timedelta(minutes=1)  # a quiz's answers are saved in the request that submits it


def graded_quizzes(db):
    """Every scored quiz in the order they were submitted: (time, user, skill, kind, session, answers, covered).

    Answers aren't linked to their quiz: a session has one pre- and one post-quiz, and a placement's answers are
    found by time and question. covered is None unless the quiz was a unified test.
    """
    depth = {skill: {t["id"]: t["depth"] for t in topics} for skill, topics in
             json.loads((ROOT / "synthetic" / "subtopics.json").read_text("utf-8")).items()}
    topic = defaultdict(set)
    for question, name in db.execute("SELECT question_id, subtopic FROM question_subtopics"):
        topic[question].add(name)
    attempts = defaultdict(list)
    for user, skill, kind, session, question, correct, at in db.execute(
            "SELECT user_id, skill_id, kind, session_id, question_id, correct, created_at FROM quiz_attempts ORDER BY id"):
        attempts[user, skill, kind, session].append((datetime.fromisoformat(at), question, bool(correct)))
    quizzes = []
    for user, skill, kind, session, questions, at, unified in db.execute(
            """SELECT q.user_id, q.skill_id, q.kind, q.session_id, q.question_ids, q.submitted_at, u.quiz_id
               FROM quizzes q LEFT JOIN unified_quizzes u ON u.quiz_id = q.id
               WHERE q.submitted_at IS NOT NULL AND q.kind <> 'practice'
                 AND q.id NOT IN (SELECT quiz_id FROM teaching_quizzes)
                 AND q.id NOT IN (SELECT quiz_id FROM quiz_strikes WHERE strikes >= ?)
               ORDER BY q.submitted_at, q.id""", (EXAM_STRIKES,)).fetchall():
        at, asked = datetime.fromisoformat(at), set(json.loads(questions))
        found = [a for a in attempts[user, skill, kind, session]
                 if a[1] in asked and (session or at <= a[0] < at + SAME_REQUEST)]
        if not found:
            continue  # every question was rejected in review, or the quiz only marks a grant
        covered = None
        if unified:
            touched = {name for _, question, _ in found for name in topic[question]}
            covered = sum(d for name, d in depth[skill].items() if name in touched) / sum(depth[skill].values())
        quizzes.append((at, user, skill, kind, session, [correct for *_, correct in found], covered))
    return quizzes


def replay(db):
    """New values: ({(user, skill): mastery}, {session: (before, after)}). Reads only."""
    prereqs = {skill: [] for skill, in db.execute("SELECT id FROM skills")}
    for skill, prereq in db.execute("SELECT skill_id, prereq_id FROM skill_prerequisites"):
        prereqs[skill].append(prereq)
    tree, quizzes = SkillTree(prereqs), graded_quizzes(db)
    quizzed = {(user, skill) for _, user, skill, *_ in quizzes}
    raw = defaultdict(dict)
    for user, skill, p in db.execute("SELECT user_id, skill_id, p_known FROM mastery"):
        if (user, skill) not in quizzed:
            raw[user][skill] = p
    sessions = {row[0]: row[1:] for row in db.execute(
        """SELECT s.id, s.learner_id, s.skill_id, s.starts_at, m.before, m.after
           FROM session_mastery m JOIN sessions s ON s.id = m.session_id""")}
    before, after = {}, {}
    waiting = sorted((datetime.fromisoformat(starts), sid) for sid, (_, _, starts, *_) in sessions.items())

    def effective(sid):
        learner, skill = sessions[sid][:2]
        return apply_cap(raw[learner], tree).get(skill, 0.0)

    # ponytail: `before` was saved at booking, but the booking time is not stored: this takes it just before the
    # pre-quiz (or the start), which differs only if another quiz in the skill came in between
    for at, user, skill, kind, session, answers, covered in quizzes:
        while waiting and waiting[0][0] <= at:
            sid = waiting.pop(0)[1]
            before.setdefault(sid, effective(sid))
        if kind == "pre" and session in sessions:
            before.setdefault(session, effective(session))
        old = raw[user].get(skill)
        raw[user][skill] = grade(old, kind, answers) if covered is None else grade_part(old, answers, covered)
        if kind == "post" and session in sessions:
            after[session] = effective(session)
    for sid in sessions:
        before.setdefault(sid, effective(sid))  # still to come
    snapshots = {sid: (before[sid], None if row[4] is None else after.get(sid, row[4])) for sid, row in sessions.items()}
    return {(user, skill): p for user, skills in raw.items() for skill, p in skills.items()}, snapshots


def report(db, mastery):
    """Lines describing every changed estimate; crossing the mastery line is marked. Users by number, not name."""
    old = {(user, skill): p for user, skill, p in db.execute("SELECT user_id, skill_id, p_known FROM mastery")}
    offered = set(db.execute("SELECT user_id, skill_id FROM skills_offered").fetchall())
    changed = sorted(k for k in mastery if abs(mastery[k] - old.get(k, 0.0)) > 1e-9)
    lines, lost, gained = [], 0, 0
    for key in changed:
        was, now = old.get(key, 0.0), mastery[key]
        lost, gained = lost + (was >= MASTERED > now), gained + (now >= MASTERED > was)
        note = " LOSES MASTERY" if was >= MASTERED > now else " gains mastery" if now >= MASTERED > was else ""
        if note and key in offered:
            note += ", lists it to teach"
        lines.append(f"  user {key[0]:<4} {key[1]:<22} {was:6.1%} -> {now:6.1%}{note}")
    return lines + [f"{len(changed)} of {len(mastery)} estimates change; {lost} lose mastery, {gained} gain it "
                    "(before the prerequisite cap)"]


def recalculate(path, apply=False):
    """Returns (report lines, the backup's path or None)."""
    path = Path(path)
    if not path.is_file():  # sqlite3 would create an empty one
        raise ValueError(f"no database at {path}")
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        if not apply:
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")  # one consistent view, even if the app is running
            mastery, _ = replay(db)
            return report(db, mastery), None
        backup = path.with_name(f"{path.stem}.before-mastery-{datetime.now():%Y%m%d-%H%M%S-%f}.db")
        with closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)
        db.execute("BEGIN IMMEDIATE")  # all or nothing: closing without COMMIT rolls back
        mastery, snapshots = replay(db)
        lines = report(db, mastery)
        db.executemany("UPDATE mastery SET p_known = ? WHERE user_id = ? AND skill_id = ?",
                       [(p, *key) for key, p in mastery.items()])
        db.executemany("UPDATE session_mastery SET before = ?, after = ? WHERE session_id = ?",
                       [(*values, sid) for sid, values in snapshots.items()])
        db.execute("COMMIT")
    return lines, backup


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--apply"]
    try:
        lines, saved = recalculate(args[0] if args else ROOT / "instance" / "skillcircle.db", "--apply" in sys.argv)
    except (ValueError, sqlite3.Error) as error:
        sys.exit(f"nothing changed: {error}")
    print("\n".join(lines))
    print(f"saved; the old database is {saved}" if saved else "nothing written: add --apply to save this")
