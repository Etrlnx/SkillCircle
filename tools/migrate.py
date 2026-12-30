"""Bring a database up to date with backend/migrations.py. Backs it up first. Stop the app before running.

    python tools/migrate.py [database.db]      (default: instance/skillcircle.db)
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend.migrations import migrate  # noqa: E402

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else ROOT / "instance" / "skillcircle.db"
    try:
        saved = migrate(target)
    except (ValueError, sqlite3.Error) as error:
        sys.exit(f"not migrated: {error}")
    print(f"migrated {target}\nthe old database is saved as {saved}" if saved else f"{target} is already up to date")
