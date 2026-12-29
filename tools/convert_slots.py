"""Convert a database from three slots a day to one-hour slots. Backs it up first. Stop the app before running.

    python tools/convert_slots.py [database.db]      (default: instance/skillcircle.db)

An old morning becomes the hours 06:00-12:00, an afternoon 12:00-16:00 and an evening 16:00-22:00. Only the
availability table changes.
"""
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateTable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend.models import Availability  # noqa: E402

HOURS = {0: range(6, 12), 1: range(12, 16), 2: range(16, 22)}  # old slot -> the hours it becomes


def convert(path):
    """Returns the backup's path, or None if the database is already converted."""
    path = Path(path)
    if not path.is_file():  # sqlite3 would create an empty one
        raise ValueError(f"no database at {path}")
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(availability)")]
        if "hour" in columns:
            return None
        if "slot" not in columns:
            raise ValueError(f"{path} is not a SkillCircle database")
        backup = path.with_name(f"{path.stem}.before-hourly-slots-{datetime.now():%Y%m%d-%H%M%S-%f}.db")
        with closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)  # unlike copying the file, this includes what is still in the write-ahead log

        db.execute("BEGIN IMMEDIATE")  # all or nothing: closing without COMMIT rolls back
        rows = [(user, day, hour) for user, day, slot in db.execute("SELECT user_id, day, slot FROM availability")
                for hour in HOURS[slot]]
        db.execute("DROP TABLE availability")
        db.execute(str(CreateTable(Availability.__table__).compile(dialect=sqlite.dialect())))
        db.executemany("INSERT INTO availability (user_id, day, hour) VALUES (?, ?, ?)", rows)
        db.execute("COMMIT")
    return backup


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else ROOT / "instance" / "skillcircle.db"
    try:
        saved = convert(target)
    except (ValueError, sqlite3.Error) as error:
        sys.exit(f"not converted: {error}")
    print(f"converted {target}\nthe old database is saved as {saved}" if saved else f"{target} is already converted")
