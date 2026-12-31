"""Hourly slots (M15): booking across hours and midnight, online-only nights, and converting old databases."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from backend import create_app
from backend.migrations import migrate
from backend.models import db
from backend.test_api import app  # noqa: F401  (app is a fixture)
from backend.test_migrations import old_database
from backend.test_sessions import book, people
from tools.convert_slots import convert


def free(client, slots):
    r = client.put("/api/profile", json=dict(name="P", languages=[dict(language="english")], availability=slots))
    assert r.status_code == 200
    return r


def test_booking_needs_every_hour_free_and_nights_are_online_only(app):
    learner, teacher, a, b = people(app)
    monday = datetime.now(timezone.utc).date() + timedelta(days=400)
    monday -= timedelta(days=monday.weekday())
    tuesday = monday + timedelta(days=1)
    for client in (learner, teacher):
        free(client, [[0, 19], [0, 20], [0, 23], [0, 1]])
    at = lambda day, time, **extra: book(learner, b, starts_at=f"{day}T{time}:00+05:30", **extra)

    assert at(monday, "20:00", hours=1.5).status_code == 409                    # 21:00 isn't free
    assert at(monday, "01:00").status_code == 409                               # early Monday is Sunday evening
    for time, hours in (("20:00", 0.5), ("19:30", 1.0)):                        # at night, or running into it
        r = at(monday, time, hours=hours, mode="in_person", location="Library")
        assert r.status_code == 400 and "online only" in r.json["error"]
    assert at(monday, "19:00", mode="in_person", location="Library").status_code == 201   # ends at 20:00
    assert at(monday, "20:00").status_code == 201
    assert at(tuesday, "01:00").status_code == 201                              # Monday's evening, next date


def test_profile_takes_all_24_hours_and_no_more(app):
    learner, *_ = people(app)
    assert len(free(learner, [[6, hour] for hour in range(24)]).json["availability"]) == 24
    for slot in ([0, 24], [0, -1], [7, 4]):
        r = learner.put("/api/profile", json=dict(name="P", languages=[dict(language="english")], availability=[slot]))
        assert r.status_code == 400


def test_half_past_nine_to_half_past_ten(app):
    learner, teacher, a, b = people(app)
    monday = datetime.now(timezone.utc).date() + timedelta(days=400)
    monday -= timedelta(days=monday.weekday())
    at = lambda time, **extra: book(learner, b, starts_at=f"{monday}T{time}:00+05:30", **extra)
    free(teacher, [[0, 9], [0, 9.5], [0, 10]])                                  # 9:00 to 11:00, overlaps joined
    assert free(learner, [[0, 9.5], [0, 9.5]]).json["availability"] == [[0, 9.5]]
    assert at("09:00").status_code == 409
    assert at("10:00").status_code == 409                                       # would end at 11:00
    assert at("09:30").status_code == 201
    for start in (3.5, 9.25, 24, -0.5, "9", True, None):
        r = learner.put("/api/profile", json=dict(name="P", languages=[dict(language="english")], availability=[[0, start]]))
        assert r.status_code == 400


OLD_DATABASE = """
CREATE TABLE availability (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    day INTEGER NOT NULL, slot INTEGER NOT NULL,
    PRIMARY KEY (user_id, day, slot), CHECK (day BETWEEN 0 AND 6), CHECK (slot BETWEEN 0 AND 2));
INSERT INTO availability VALUES (1, 0, 0), (1, 6, 2), (2, 3, 1);
"""


def rows(path):
    with closing(sqlite3.connect(path)) as old:
        return set(old.execute("SELECT * FROM availability"))


def test_conversion_backs_up_keeps_every_free_time_and_runs_once(tmp_path):
    path = tmp_path / "old.db"
    old_database(path, "DROP TABLE availability;", OLD_DATABASE)
    config = dict(TESTING=True, SQLALCHEMY_DATABASE_URI=f"sqlite:///{path}")
    with pytest.raises(RuntimeError, match="convert_slots"):  # the app won't read old slots as hours
        create_app(config)

    backup = convert(path)
    assert rows(backup) == {(1, 0, 0), (1, 6, 2), (2, 3, 1)}
    assert rows(path) == ({(1, 0, h) for h in range(6, 12)} | {(1, 6, h) for h in range(16, 22)}
                          | {(2, 3, h) for h in range(12, 16)})
    assert convert(path) is None
    assert migrate(path)
    converted = create_app(config)
    with converted.app_context():
        db.engine.dispose()


def test_conversion_changes_nothing_it_cannot_finish(tmp_path):
    with pytest.raises(ValueError, match="no database"):
        convert(tmp_path / "missing.db")
    path = tmp_path / "odd.db"
    with closing(sqlite3.connect(path)) as old:
        old.executescript(OLD_DATABASE.replace(", CHECK (slot BETWEEN 0 AND 2)", "")
                          + "INSERT INTO availability VALUES (2, 4, 9);")
    with pytest.raises(KeyError):
        convert(path)
    assert (2, 4, 9) in rows(path)
