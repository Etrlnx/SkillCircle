"""What falls due with time, not with a click: groups too small to run, overdue payments, expired cycle proposals and
reminders. One background thread does it every INTERVAL seconds, so that reading a page never writes.
"""
from threading import Thread
from time import sleep

from .exchange import expire_proposals
from .groups import close_small_groups
from .models import db
from .notifications import add_reminders
from .sessions import settle_overdue

INTERVAL = 60  # seconds
JOBS = (close_small_groups, settle_overdue, expire_proposals, add_reminders)  # a group that is off asks no reminder


def run_due(app):
    """Do everything due now. A job that fails is logged and tried again next time, and doesn't stop the others."""
    with app.app_context():
        for job in JOBS:
            try:
                job()
                db.session.commit()
            except Exception:
                db.session.rollback()
                app.logger.exception("upkeep: %s failed", job.__name__)


def start(app):
    """Run in the background for as long as the server does."""
    # ponytail: one server process, as limits.py also assumes; several would each write the reminders
    def loop():
        while True:
            run_due(app)
            sleep(INTERVAL)

    Thread(target=loop, name="upkeep", daemon=True).start()
