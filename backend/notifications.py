"""In-app notifications (M10): requests, cycle invitations, bookings and reminders.

There is no email and no scheduler: a reminder is written the first time the user's notifications are read
after it falls due, which the header does on every page.
"""
from datetime import timedelta

from flask import Blueprint, g, jsonify

from .auth import login_required
from .ledger import is_settled
from .models import LearningSession, Notification, User, db, locked, utc_now
from .safety import blocked, name_of

bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")

REMIND_BEFORE_HOURS = 24
SHOWN = 50
REMINDERS = ("reminder", "reminder_confirm", "warning", "topic_blocked")


def notify(user_id, kind, from_id, **payload):
    """Tell user_id about something from_id did or shares with them. Nothing passes a block.

    The caller commits.
    """
    if not blocked(user_id, from_id):
        db.session.add(Notification(user_id=user_id, kind=kind, payload=dict(payload, **{"from": from_id})))


def notify_session(user_id, kind, s):
    """A notification about one session, from the other person in it."""
    other = s.teacher_id if user_id == s.learner_id else s.learner_id
    notify(user_id, kind, other, session_id=s.id, skill=s.skill_id, starts_at=s.starts_at.isoformat() + "Z")


def add_reminders(user_id):
    """Write the reminders now due: a session starting within a day, and a finished one not yet confirmed."""
    locked(User, user_id)  # the header and the page ask at once: write each once
    sent = {(n.kind, n.payload.get("session_id"))
            for n in Notification.query.filter(Notification.user_id == user_id, Notification.kind.in_(REMINDERS))}
    now = utc_now()
    mine = LearningSession.query.filter(
        (LearningSession.learner_id == user_id) | (LearningSession.teacher_id == user_id),
        LearningSession.status != "cancelled",
        LearningSession.starts_at <= now + timedelta(hours=REMIND_BEFORE_HOURS))
    for s in mine:
        confirmed = s.learner_confirmed if user_id == s.learner_id else s.teacher_confirmed
        if s.status == "scheduled" and now < s.starts_at:
            kind = "reminder"
        elif s.starts_at + timedelta(hours=s.hours) <= now and not confirmed and not is_settled(s.id):
            kind = "reminder_confirm"
        else:
            continue
        if (kind, s.id) not in sent:
            notify_session(user_id, kind, s)
    add_warnings(user_id, sent)


def add_warnings(user_id, sent):
    """Tell a learner about each warning once; the third says the topic is blocked."""
    from .sessions import MAX_WARNINGS, warnings_of  # here, as sessions imports this module

    topics = db.session.query(LearningSession.skill_id).filter_by(learner_id=user_id).distinct()
    for (skill_id,) in topics.all():
        for number, s in enumerate(warnings_of(user_id, skill_id), 1):
            kind = "warning" if number < MAX_WARNINGS else "topic_blocked"
            if number <= MAX_WARNINGS and (kind, s.id) not in sent:
                notify_session(user_id, kind, s)


@bp.get("")
@login_required
def list_notifications():
    """The newest notifications and how many are unread, without those from anyone blocked since."""
    from .groups import close_small_groups  # here, as groups imports this module

    uid = g.user.id
    close_small_groups()  # or a group that is off would still ask to be confirmed
    add_reminders(uid)
    db.session.commit()
    newest = Notification.query.filter_by(user_id=uid).order_by(Notification.id.desc()).limit(SHOWN)
    shown = [n for n in newest if not blocked(uid, n.payload["from"])]
    return jsonify(unread=sum(not n.read for n in shown),
                   items=[dict(id=n.id, kind=n.kind, read=n.read, at=n.created_at.isoformat() + "Z",
                               name=name_of(n.payload["from"]), skill=n.payload.get("skill"),
                               starts_at=n.payload.get("starts_at")) for n in shown])


@bp.post("/read")
@login_required
def mark_read():
    Notification.query.filter_by(user_id=g.user.id, read=False).update({"read": True})
    db.session.commit()
    return jsonify(ok=True)
