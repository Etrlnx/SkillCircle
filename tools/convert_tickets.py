"""Move a database's reports into help tickets, and get its credits ready for the shop. Backs it up first.
Stop the app before running.

    python tools/convert_tickets.py [database.db]      (default: instance/skillcircle.db)

Old reports become tickets in the "teaching" category, at high priority. reports and ticket_details are dropped.
The credit ledger learns the new kinds of entry. Rates and session prices saved in rupees are deleted: nothing
was ever charged, and they would be read as credits.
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
from backend.models import TICKET_CATEGORIES, Ticket  # noqa: E402

# as it was then: backend/migrations.py takes it from there
LEDGER = """CREATE TABLE credit_ledger (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    amount FLOAT NOT NULL,
    reason VARCHAR(10) NOT NULL,
    session_id INTEGER,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (reason IN ('starter', 'learn', 'teach', 'no_show', 'refund', 'purchase', 'redeem', 'bonus')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(session_id) REFERENCES sessions (id)
)"""


def ddl(model):
    return str(CreateTable(model.__table__, if_not_exists=True).compile(dialect=sqlite.dialect()))


def convert(path):
    """Returns the backup's path, or None if the database is already converted."""
    path = Path(path)
    if not path.is_file():  # sqlite3 would create an empty one
        raise ValueError(f"no database at {path}")
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        tables = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
        if "credit_ledger" not in tables:
            raise ValueError(f"{path} is not a SkillCircle database")
        old_reports, old_ledger = "reports" in tables, "'bonus'" not in tables["credit_ledger"]
        if not (old_reports or old_ledger):
            return None
        backup = path.with_name(f"{path.stem}.before-tickets-{datetime.now():%Y%m%d-%H%M%S-%f}.db")
        with closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)  # unlike copying the file, this includes what is still in the write-ahead log

        db.execute("BEGIN IMMEDIATE")  # all or nothing: closing without COMMIT rolls back
        if old_reports:
            db.execute(ddl(Ticket))  # the new app may have made it already
            db.execute(
                "INSERT INTO tickets (reporter_id, reported_id, session_id, category, priority, reason, status,"
                " reply, block_advised, created_at) SELECT r.reporter_id, r.reported_id, d.session_id, 'teaching',"
                " ?, r.reason, r.status, d.reply, COALESCE(d.block_advised, 0), r.created_at"
                " FROM reports r LEFT JOIN ticket_details d ON d.report_id = r.id ORDER BY r.id",
                (TICKET_CATEGORIES["teaching"],))
            db.execute("DROP TABLE IF EXISTS ticket_details")
            db.execute("DROP TABLE reports")
        if old_ledger:  # SQLite can't change a CHECK constraint, so the table is rebuilt
            columns = "id, user_id, amount, reason, session_id, created_at"
            db.execute("ALTER TABLE credit_ledger RENAME TO credit_ledger_old")
            db.execute(LEDGER)
            db.execute(f"INSERT INTO credit_ledger ({columns}) SELECT {columns} FROM credit_ledger_old")
            db.execute("DROP TABLE credit_ledger_old")
            for table in {"price_changes", "session_prices"} & set(tables):
                db.execute(f"DELETE FROM {table}")
        db.execute("COMMIT")
    return backup


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else ROOT / "instance" / "skillcircle.db"
    try:
        saved = convert(target)
    except (ValueError, sqlite3.Error) as error:
        sys.exit(f"not converted: {error}")
    print(f"converted {target}\nthe old database is saved as {saved}" if saved else f"{target} is already converted")
