"""Sign-up, login, logout and the login/admin guards.

Sessions are signed HttpOnly cookies (SameSite=Lax). Write endpoints only accept JSON bodies,
which a cross-site HTML form cannot send, and writes a browser marks as coming from another site are
refused (backend/__init__.py), so together with SameSite this blocks CSRF without tokens.

With a mail server set up (mail.py), a new account must enter a code sent to its address before it can do anything,
and a forgotten password is reset the same way. Without one, sign-up is open and `flask reset-code` makes the code.
"""
import hashlib
import re
import secrets
from datetime import timedelta
from functools import wraps

from flask import Blueprint, abort, current_app, g, jsonify, request, session
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .limits import CODE_SENDS, FAILED_LOGINS, SIGNUPS, forget, give_back, limit
from .mail import FAILURES, mail_ready, send_later, send_mail
from .models import (AccountCode, StudentProfile, Suspension, Teacher, UnconfirmedEmail, User, UserLanguage, account_of,
                     db, locked, now, utc_now)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@([^@\s]+\.[^@\s]+)$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128
MAX_EMAIL = 254  # the column size: SQLite doesn't enforce it
CODE_LIFE, CODE_TRIES = timedelta(minutes=10), 5
MAIL = dict(confirm="confirm your email address", reset="choose a new password")


def json_body():
    """The request's JSON object, or 400."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "expected a JSON object")
    return data


def password_mark(user):
    """Kept in the login cookie, so that a new password ends every login made with the old one."""
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def current_user():
    """The logged-in user, or None: also once the password has changed or the account is suspended or deleted."""
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id is not None else None
    if user is None or session.get("mark") != password_mark(user) or db.session.get(Suspension, user.id):
        return None
    return user


def account_required(view):
    """401 unless logged in; the user is available as g.user. For the few things an account may do before its email
    is confirmed: everything else uses login_required."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.user = current_user()
        if g.user is None:
            abort(401, "please log in")
        return view(*args, **kwargs)
    return wrapper


def login_required(view):
    """401 unless logged in, 403 until the email is confirmed; the user is available as g.user."""
    @wraps(view)
    @account_required
    def wrapper(*args, **kwargs):
        if db.session.get(UnconfirmedEmail, g.user.id):
            abort(403, "confirm your email address first")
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


def check_password_rules(password):
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        abort(400, f"password must be {MIN_PASSWORD}-{MAX_PASSWORD} characters")


def login_key(email):
    return "login", email[:MAX_EMAIL], request.remote_addr


def check_own_password(password):
    """403 unless it is the signed-in user's password. Guesses count as failed logins."""
    key = login_key(g.user.email)
    limit(key, FAILED_LOGINS, "too many failed logins: try again in 15 minutes")
    if not isinstance(password, str) or not check_password_hash(g.user.password_hash, password):
        abort(403, "wrong password")
    give_back(key)


# ---- emailed codes --------------------------------------------------------------------------

def new_code():
    return f"{secrets.randbelow(100_000_000):08d}"


def hashed(code):
    return hashlib.sha256(code.encode()).hexdigest()


def code_mail(address, purpose, code):
    """The arguments for send_mail and send_later."""
    return (address, "Your SkillCircle code", f"Your SkillCircle code to {MAIL[purpose]} is {code}. "
            "It works for 10 minutes.\nIf you did not ask for it, ignore this message and don't share the code.")


def send_code(address, purpose, code):
    """Email the code while the person waits, or 502."""
    try:
        send_mail(*code_mail(address, purpose, code))
    except FAILURES as e:
        current_app.logger.warning("email failed: %s", type(e).__name__)
        abort(502, "the email could not be sent: try again later")


def save_code(user_id, purpose, code, life=CODE_LIFE):
    """Replaces the one before it. The caller commits."""
    db.session.merge(AccountCode(user_id=user_id, purpose=purpose, code_hash=hashed(code),
                                 expires_at=utc_now() + life, tries=0))


def use_code(user_id, purpose, code):
    """Spend the code, or 400. The same answer whatever is wrong, and for an account that doesn't exist (user_id
    None). The caller commits."""
    # locked, so guesses sent at once are each counted
    row = locked(AccountCode, (user_id, purpose)) if user_id is not None else None
    good = row is not None and row.expires_at >= utc_now() and row.tries < CODE_TRIES
    if not good or not secrets.compare_digest(hashed(str(code).strip()), row.code_hash):
        if row is not None:
            row.tries += 1
            db.session.commit()
        abort(400, "wrong or expired code: check it, or ask for a new one")
    db.session.delete(row)


def user_json(user):
    profile = db.session.get(StudentProfile, user.id)
    return dict(id=user.id, email=user.email, role=user.role, name=profile.name if profile else "",
                email_confirmed=db.session.get(UnconfirmedEmail, user.id) is None,
                teacher=account_of(user.id) is not None,
                languages=[l.language for l in UserLanguage.query.filter_by(user_id=user.id)])


def _log_in(user):
    session.clear()  # new session id on login: prevents session fixation
    session["user_id"], session["mark"] = user.id, password_mark(user)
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
    check_password_rules(password)
    if not name:
        abort(400, "enter your name")
    if data.get("consent") is not True:
        abort(400, "consent is required to use SkillCircle")
    details = teacher_details(data) if data.get("teacher") is True else None
    # before the duplicate check, so it also slows probing for which emails are registered
    limit(("signup", request.remote_addr), SIGNUPS, "too many sign-ups from this network: try again in an hour")
    if User.query.filter_by(email=email).first():
        abort(409, "that email is already registered")

    code = new_code() if mail_ready() else None
    if code:  # before anything is written: a slow mail server must not hold the database's write lock
        limit(("code-to", email), CODE_SENDS, "too many codes sent: try again later")
        send_code(email, "confirm", code)

    user = User(email=email, password_hash=generate_password_hash(password), consented_at=now())
    db.session.add(user)
    try:
        db.session.flush()
    except IntegrityError:  # the same sign-up sent twice, both waiting for the email
        abort(409, "that email is already registered")
    if code:
        db.session.add(UnconfirmedEmail(user_id=user.id))
        save_code(user.id, "confirm", code)
    db.session.add(StudentProfile(user_id=user.id, name=name))
    if details:
        db.session.add(Teacher(user_id=user.id, qualification=details[0], institution=details[1]))
    db.session.commit()
    _log_in(user)
    return jsonify(user_json(user)), 201


@bp.post("/login")
def login():
    data = json_body()
    email = str(data.get("email", "")).strip().lower()
    # counted before the password check, so guesses sent at once can't slip past; a success is given back
    key = login_key(email)
    limit(key, FAILED_LOGINS, "too many failed logins: try again in 15 minutes")
    user = User.query.filter_by(email=email).first()
    password = data.get("password")
    if user is None or not isinstance(password, str) or not check_password_hash(user.password_hash, password):
        abort(401, "wrong email or password")  # same message either way: don't reveal which accounts exist
    give_back(key)
    suspended = db.session.get(Suspension, user.id)
    if suspended:
        abort(403, f"this account is suspended: {suspended.reason}")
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
@account_required
def me():
    return jsonify(user_json(g.user))


@bp.post("/confirm")
@account_required
def confirm_email():
    """{code}: the one emailed at sign-up."""
    if db.session.get(UnconfirmedEmail, g.user.id):
        use_code(g.user.id, "confirm", json_body().get("code", ""))
        UnconfirmedEmail.query.filter_by(user_id=g.user.id).delete()
        db.session.commit()
    return jsonify(user_json(g.user))


@bp.post("/confirm/resend")
@account_required
def resend_code():
    if db.session.get(UnconfirmedEmail, g.user.id) is None:
        abort(409, "this email address is already confirmed")
    if not mail_ready():
        abort(409, "email is not set up on this site: ask an admin")
    limit(("code-to", g.user.email), CODE_SENDS, "too many codes sent: try again later")
    code = new_code()
    send_code(g.user.email, "confirm", code)
    save_code(g.user.id, "confirm", code)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/reset/code")
def request_reset():
    """{email}: send it a code to choose a new password with. The answer never shows whether an account exists."""
    email = str(json_body().get("email", "")).strip().lower()
    if not EMAIL_RE.match(email) or len(email) > MAX_EMAIL:
        abort(400, "enter a valid email address")
    if not mail_ready():
        abort(409, "email is not set up on this site: ask an admin for a reset code")
    limit(("reset", request.remote_addr), SIGNUPS, "too many codes sent: try again later")
    limit(("code-to", email), CODE_SENDS, "too many codes sent: try again later")
    user = User.query.filter_by(email=email).first()
    if user:
        code = new_code()
        save_code(user.id, "reset", code)
        db.session.commit()
        send_later(*code_mail(email, "reset", code))
    return jsonify(ok=True)


@bp.post("/reset")
def reset_password():
    """{email, code, password}: set a new password. Every login made with the old one ends."""
    data = json_body()
    email, password = str(data.get("email", "")).strip().lower(), data.get("password")
    check_password_rules(password)
    user = User.query.filter_by(email=email).first()
    use_code(user and user.id, "reset", data.get("code", ""))
    user.password_hash = generate_password_hash(password)
    # reading the code proves the address too, so someone else's unconfirmed sign-up can't keep the owner out
    for model in (UnconfirmedEmail, AccountCode):
        model.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    forget(login_key(email))  # the wrong passwords that led here
    session.clear()
    return jsonify(teacher=account_of(user.id) is not None)
