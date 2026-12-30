"""In-app notifications (M10): requests, cycle invitations, bookings and reminders.

There is no email. Reminders are written by upkeep.py once they fall due.
"""
from datetime import timedelta

from flask import Blueprint, g, jsonify

from core.credits import expected_hours

from .auth import login_required
from .ledger import is_settled
from .models import LearningSession, Notification, Skill, db, utc_now
from .progress import MAX_WARNINGS, warnings_of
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


def add_reminders():
    """Write the reminders now due, for everyone and each once: a session starting within a day, a finished one not
    yet confirmed, and each warning a learner earned. The caller commits (upkeep.py)."""
    now = utc_now()
    due = []  # (user id, kind, session)
    for s in LearningSession.query.filter(
            LearningSession.status != "cancelled",
            LearningSession.starts_at <= now + timedelta(hours=REMIND_BEFORE_HOURS),
            ~(LearningSession.learner_confirmed & LearningSession.teacher_confirmed)):
        if s.status == "scheduled" and now < s.starts_at:
            due += [(s.learner_id, "reminder", s), (s.teacher_id, "reminder", s)]
        elif s.starts_at + timedelta(hours=s.hours) <= now and not is_settled(s.id):
            due += [(user_id, "reminder_confirm", s) for user_id, confirmed in
                    ((s.learner_id, s.learner_confirmed), (s.teacher_id, s.teacher_confirmed)) if not confirmed]
    due += warnings_due()
    sent = {(n.user_id, n.kind, n.payload.get("session_id")) for n in Notification.query.filter(
        Notification.user_id.in_({user_id for user_id, _, _ in due}), Notification.kind.in_(REMINDERS))}
    for user_id, kind, s in due:
        if (user_id, kind, s.id) not in sent:
            notify_session(user_id, kind, s)


def warnings_due():
    """(learner, kind, session) for every warning in force; the third says the topic is blocked."""
    # a warning needs the topic's expected hours used up, which few learners have
    topics = (db.session.query(LearningSession.learner_id, LearningSession.skill_id)
              .join(Skill, Skill.id == LearningSession.skill_id)
              .filter(LearningSession.status == "completed", LearningSession.learner_confirmed,
                      LearningSession.teacher_confirmed)
              .group_by(LearningSession.learner_id, LearningSession.skill_id, Skill.difficulty)
              .having(db.func.sum(LearningSession.hours) >= expected_hours(Skill.difficulty)))
    return [(learner_id, "warning" if number < MAX_WARNINGS else "topic_blocked", s)
            for learner_id, skill_id in topics.all()
            for number, s in enumerate(warnings_of(learner_id, skill_id)[:MAX_WARNINGS], 1)]


@bp.get("")
@login_required
def list_notifications():
    """The newest notifications and how many are unread, without those from anyone blocked since."""
    uid = g.user.id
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
