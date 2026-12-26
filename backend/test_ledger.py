"""M11 ledger tests: what must stay true of the credits over whole flows, with hand-worked numbers.

books() checks the invariants after each flow: a balance is the sum of its entries, a session is charged or
penalised once, and swaps move nothing but no-show penalties (README "Credits and learning hours").
"""
import os
import threading
import time
from collections import Counter
from datetime import datetime

import pytest

from backend.models import CreditEntry, LearningSession, Question, QuizAttempt, User, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_exchange import active_ring
from backend.test_sessions import agree, book, confirm, money, people, take_quizzes
from core.credits import Ledger


def books(app, *clients):
    """Assert the ledger's invariants over everything stored."""
    with app.app_context():
        entries = CreditEntry.query.all()
        starters = Counter(e.user_id for e in entries if e.reason == "starter")
        assert starters == {u.id: 1 for u in User.query}
        for s in LearningSession.query:
            mine = [e for e in entries if e.session_id == s.id]
            reasons = Counter(e.reason for e in mine)
            assert reasons["learn"] <= 1 and reasons["teach"] <= reasons["learn"]
            assert not (reasons["learn"] and reasons["no_show"])
            assert len({e.user_id for e in mine if e.reason == "no_show"}) == reasons["no_show"]
            for e in mine:
                if e.reason == "learn":
                    assert e.user_id == s.learner_id and e.amount == (0 if s.cycle_id else -s.hours)
                elif e.reason == "teach":
                    assert e.user_id == s.teacher_id and s.cycle_id is None and 0 < e.amount <= 1.5 * s.hours
                else:
                    assert e.user_id in (s.learner_id, s.teacher_id) and e.amount == -1
    for client in clients:
        mine = client.get("/api/credits").json
        assert mine["balance"] == sum(e["amount"] for e in mine["entries"])


def happened(app, session_id, day=5):
    """Move a booked session to a day in January 2026 (the 5th is a Monday), with both quizzes taken."""
    with app.app_context():
        db.session.get(LearningSession, session_id).starts_at = datetime(2026, 1, day, 10)
        db.session.commit()
    take_quizzes(app, session_id)


def both(learner, teacher, session_id, outcome="completed", **review):
    confirm(learner, session_id, outcome, **review)
    r = confirm(teacher, session_id, outcome)
    assert r.status_code == 200, r.json
    return r.json["result"]


def another_learner(app, teacher_id, name):
    client = app.test_client()
    uid = signup(client, email=f"{name}@x.ac.in", name=name).json["id"]
    client.put("/api/profile", json=dict(name=name, languages=[dict(language="english")],
                                         availability=[[day, 0] for day in range(7)]))
    agree(app, uid, teacher_id)
    return client


def make_admin(app, email="learner@x.ac.in"):
    with app.app_context():
        User.query.filter_by(email=email).one().role = "admin"
        db.session.commit()


def test_a_week_of_teaching_stops_at_the_earning_cap(app):
    first, teacher, _, b = people(app)
    learners = [first] + [another_learner(app, b, name) for name in ("two", "three", "four")]
    for learner in learners:
        sid = book(learner, b, hours=3.0).json["id"]
        happened(app, sid)
        assert both(learner, teacher, sid, rating=5) == "settled"
    # 3 h x 1.25 = 3.75 each: 3.75 + 3.75 + 2.5 reaches the cap of 10, the fourth earns the teacher nothing
    assert money(teacher) == 13.0
    assert [money(x) for x in learners] == [0.0] * 4
    books(app, teacher, *learners)


@pytest.mark.parametrize("days", [[5, 6, 7, 8, 9, 10], [10, 9, 8, 7, 6, 5]], ids=["oldest first", "newest first"])
def test_the_same_pair_limit_holds_in_any_confirmation_order(app, days):
    learner, teacher, _, b = people(app)
    booked = [book(learner, b, hours=0.5).json["id"] for _ in days]
    for sid, day in zip(booked, days):
        happened(app, sid, day)
        assert both(learner, teacher, sid) == "settled"
    # three sessions at 0.5 x 1.0, then three at half: 3 + 1.5 + 0.75
    assert money(teacher) == 5.25 and money(learner) == 0.0
    books(app, learner, teacher)


def test_no_shows_cost_only_the_absent_and_nothing_settles_twice(app):
    learner, teacher, _, b = people(app)
    make_admin(app)
    results = []
    for outcome in ("completed", "no_show_learner", "no_show_teacher", "no_show_both"):
        sid = book(learner, b, hours=0.5).json["id"]
        happened(app, sid)
        results.append(both(learner, teacher, sid, outcome))
        for client in (learner, teacher):
            assert confirm(client, sid, outcome).status_code == 409
        url = f"/api/admin/sessions/{sid}/resolve"
        for again in ("completed", "cancelled"):
            assert learner.post(url, json=dict(outcome=again)).status_code == 409
    assert results == ["settled", "penalised", "penalised", "penalised"]
    assert money(learner) == 0.5 and money(teacher) == 1.5   # 3 - .5 - 1 - 1;  3 + .5 - 1 - 1
    assert learner.get("/api/credits").json["committed"] == 0
    books(app, learner, teacher)


def test_a_dispute_moves_nothing_until_an_admin_settles_it_once(app):
    learner, teacher, _, b = people(app)
    make_admin(app)
    sid = book(learner, b, hours=2.0).json["id"]
    happened(app, sid)
    confirm(learner, sid, "no_show_teacher")
    assert confirm(teacher, sid, "completed").status_code == 409
    assert money(learner) == money(teacher) == 3.0
    assert learner.get("/api/credits").json["committed"] == 2.0          # still reserved
    url = f"/api/admin/sessions/{sid}/resolve"
    assert learner.post(url, json=dict(outcome="completed")).json["result"] == "settled"
    assert learner.post(url, json=dict(outcome="completed")).status_code == 409
    assert money(learner) == 1.0 and money(teacher) == 5.0               # 3 - 2; 3 + 2 x 1.0
    books(app, learner, teacher)


def test_a_full_round_of_a_three_person_cycle_moves_no_credits(app):
    ((ann, a), (bob, b), (cat, c)), _ = active_ring(app)
    for learner, teacher, teacher_id, skill in ((ann, bob, b, "pandas"), (bob, cat, c, "git"),
                                                (cat, ann, a, "sql")):
        r = learner.post("/api/sessions", json=dict(teacher_id=teacher_id, skill=skill, hours=2.0,
                                                    starts_at=f"2099-01-0{teacher_id}T10:00:00"))
        assert r.json["swap"] is True, r.json
        with app.app_context():
            q = Question(skill_id=skill, difficulty="easy", prompt="?", options=["a", "b"], answer_index=0)
            db.session.add(q)
            db.session.flush()
            s = db.session.get(LearningSession, r.json["id"])
            s.starts_at = datetime(2026, 1, 5, 6 + 2 * teacher_id)
            db.session.add_all(QuizAttempt(user_id=s.learner_id, skill_id=skill, question_id=q.id, session_id=s.id,
                                           kind=kind, correct=True) for kind in ("pre", "post"))
            db.session.commit()
        assert both(learner, teacher, r.json["id"], rating=5) == "settled"
    assert [money(x) for x in (ann, bob, cat)] == [3.0, 3.0, 3.0]
    books(app, ann, bob, cat)

    # a swap session nobody turns up for still costs the absent one credit
    sid = book(ann, b).json["id"]
    happened(app, sid)
    assert both(ann, bob, sid, "no_show_teacher") == "penalised"
    assert [money(x) for x in (ann, bob, cat)] == [3.0, 2.0, 3.0]
    books(app, ann, bob, cat)


def test_a_penalty_can_leave_a_reserved_session_unpayable(app):
    """Open product decision: a no-show penalty can eat credits already reserved for a booked session.
    The session then can't be charged; nothing is half-posted, and an admin can cancel it."""
    learner, teacher, a, b = people(app)
    held = book(learner, b, hours=3.0).json["id"]
    with app.app_context():
        db.session.add(CreditEntry(user_id=a, amount=-1, reason="no_show"))   # missed one they were teaching
        db.session.commit()
    happened(app, held)
    assert both(learner, teacher, held) == "blocked"
    assert money(learner) == 2.0 and money(teacher) == 3.0
    assert learner.get("/api/credits").json["committed"] == 3.0
    books(app, learner, teacher)


# ---- two requests at once: needs MySQL's row locks --------------------------------------------

mysql_only = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("mysql"),
                                reason="needs MySQL row locks (set TEST_DATABASE_URL)")


def at_once(monkeypatch, *calls):
    """Run the requests together, with settling slowed so that they overlap; returns their responses."""
    real = Ledger.apply

    def slow(ledger, session):
        time.sleep(0.5)
        return real(ledger, session)

    monkeypatch.setattr(Ledger, "apply", slow)
    results = [None] * len(calls)
    threads = [threading.Thread(target=lambda i=i, call=call: results.__setitem__(i, call()))
               for i, call in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


@mysql_only
def test_two_sessions_settling_at_once_cannot_beat_the_weekly_cap(app, monkeypatch):
    first, teacher, _, b = people(app)
    learners = [first] + [another_learner(app, b, name) for name in ("two", "three", "four")]
    booked = [book(learner, b, hours=3.0).json["id"] for learner in learners]
    for sid in booked:
        happened(app, sid)
        confirm(teacher, sid)
    for learner, sid in zip(learners[:2], booked):
        confirm(learner, sid, rating=5)                                   # 7.5 of the 10 earned
    at_once(monkeypatch, *(lambda x=x, sid=sid: confirm(x, sid, rating=5)
                           for x, sid in zip(learners[2:], booked[2:])))
    assert money(teacher) == 13.0
    books(app, teacher, *learners)


@mysql_only
def test_two_admins_resolving_at_once_settle_a_session_once(app, monkeypatch):
    learner, teacher, _, b = people(app)
    make_admin(app)
    second = app.test_client()
    second.post("/api/auth/login", json=dict(email="learner@x.ac.in", password="longenough"))
    sid = book(learner, b).json["id"]
    happened(app, sid)
    url = f"/api/admin/sessions/{sid}/resolve"
    replies = at_once(monkeypatch, *(lambda x=x: x.post(url, json=dict(outcome="completed"))
                                     for x in (learner, second)))
    assert sorted(r.status_code for r in replies) == [200, 409]
    books(app, learner, teacher)
