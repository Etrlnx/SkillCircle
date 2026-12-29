"""Sign-up, login, logout and the login/admin guards.

Sessions are signed HttpOnly cookies (SameSite=Lax). Write endpoints only accept JSON bodies,
which a cross-site HTML form cannot send, and writes a browser marks as coming from another site are
refused (backend/__init__.py), so together with SameSite this blocks CSRF without tokens.
"""
import re
from functools import wraps

from flask import Blueprint, abort, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .ledger import give_starter_credits
from .limits import FAILED_LOGINS, SIGNUPS, give_back, limit
from .models import StudentProfile, Teacher, User, UserLanguage, account_of, db, now

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@([^@\s]+\.[^@\s]+)$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128
MAX_EMAIL = 254  # the column size: SQLite doesn't enforce it


def json_body():
    """The request's JSON object, or 400."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "expected a JSON object")
    return data


def current_user():
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id is not None else None


def login_required(view):
    """401 unless logged in; the user is available as g.user."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.user = current_user()
        if g.user is None:
            abort(401, "please log in")
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    """403 unless the logged-in user is an admin."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if g.user.role != "admin":
            abort(403, "admins only")
        return view(*args, **kwargs)
    return wrapper


def teacher_details(data):
    """(qualification, institution) of a teacher account, or 400."""
    qualification, institution = (str(data.get(k, "")).strip() for k in ("qualification", "institution"))
    if not qualification or len(qualification) > 100:
        abort(400, "enter your qualification (up to 100 characters)")
    if len(institution) > 100:
        abort(400, "institution must be at most 100 characters")
    return qualification, institution


def user_json(user):
    profile = db.session.get(StudentProfile, user.id)
    return dict(id=user.id, email=user.email, role=user.role, name=profile.name if profile else "",
                teacher=account_of(user.id) is not None,
                languages=[l.language for l in UserLanguage.query.filter_by(user_id=user.id)])


def _log_in(user):
    session.clear()  # new session id on login: prevents session fixation
    session["user_id"] = user.id
    session.permanent = True  # outlives a closed tab or browser, up to PERMANENT_SESSION_LIFETIME of idling


@bp.post("/signup")
def signup():
    """Create a student account, or a teacher account with `teacher`. Data-use consent is required."""
    data = json_body()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password")
    name = str(data.get("name", "")).strip()[:100]

    match = EMAIL_RE.match(email)
    if not match or len(email) > MAX_EMAIL:
        abort(400, "enter a valid email address")
    suffixes = current_app.config["ALLOWED_EMAIL_SUFFIXES"]  # empty: any domain
    if suffixes and not ("." + match.group(1)).endswith(suffixes):
        abort(400, "sign-up is limited to approved email domains")
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        abort(400, f"password must be {MIN_PASSWORD}-{MAX_PASSWORD} characters")
    if not name:
        abort(400, "enter your name")
    if data.get("consent") is not True:
        abort(400, "consent is required to use SkillCircle")
    details = teacher_details(data) if data.get("teacher") is True else None
    # before the duplicate check, so it also slows probing for which emails are registered
    limit(("signup", request.remote_addr), SIGNUPS, "too many sign-ups from this network: try again in an hour")
    if User.query.filter_by(email=email).first():
        abort(409, "that email is already registered")

    user = User(email=email, password_hash=generate_password_hash(password), consented_at=now())
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, name=name))
    if details:
        db.session.add(Teacher(user_id=user.id, qualification=details[0], institution=details[1]))
    give_starter_credits(user.id)
    db.session.commit()
    _log_in(user)
    return jsonify(user_json(user)), 201


@bp.post("/login")
def login():
    data = json_body()
    email = str(data.get("email", "")).strip().lower()
    # counted before the password check, so guesses sent at once can't slip past; a success is given back
    key = ("login", email[:MAX_EMAIL], request.remote_addr)
    limit(key, FAILED_LOGINS, "too many failed logins: try again in 15 minutes")
    user = User.query.filter_by(email=email).first()
    password = data.get("password")
    if user is None or not isinstance(password, str) or not check_password_hash(user.password_hash, password):
        abort(401, "wrong email or password")  # same message either way: don't reveal which accounts exist
    give_back(key)
    # each kind of account has its own login page; checked after the password, so it gives nothing away
    if (account_of(user.id) is not None) != (data.get("teacher") is True):
        abort(403, "this is a student account: use the student log in page" if data.get("teacher") is True
              else "this is a teacher account: use the teacher log in page")
    _log_in(user)
    return jsonify(user_json(user))


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
@login_required
def me():
    return jsonify(user_json(g.user))
