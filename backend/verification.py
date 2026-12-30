"""College verification (docs/RULES.md "College verification"): a code emailed to a college address, or an admin's look
at the college ID card. Either shows membership of a college, not a qualification. It brings the starter credits,
and a teacher account needs it to cash out.

Email needs COLLEGE_EMAIL_DOMAINS and SMTP_HOST (plus SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM). Without
them only the ID card route is offered.
"""
import base64
import binascii
import hashlib
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, abort, current_app, g, jsonify, send_file

from core.credits import STARTER_CREDITS

from .auth import EMAIL_RE, MAX_EMAIL, admin_required, json_body, login_required
from .ledger import give_starter_credits, starter_due
from .limits import CODE_SENDS, limit
from .mail import FAILURES, mail_ready, send_mail
from .models import EmailCode, IdRequest, StudentProfile, Teacher, Verification, db, locked, utc_now

bp = Blueprint("verification", __name__, url_prefix="/api")

CODE_LIFE, CODE_TRIES = timedelta(minutes=10), 5
MAX_IMAGE = 700_000  # bytes; the browser shrinks the photo first, and the request limit is 1 MB
IMAGES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png"}


def domains():
    return tuple(d.strip().lower().lstrip("@") for d in current_app.config["COLLEGE_EMAIL_DOMAINS"].split(",")
                 if d.strip())


def email_ready():
    return bool(domains() and mail_ready())


def send_code(address, code):
    send_mail(address, "Your SkillCircle code",
              f"Your SkillCircle verification code is {code}. It works for 10 minutes.\n"
              "If you did not ask for it, ignore this message.")


def hashed(code):
    return hashlib.sha256(code.encode()).hexdigest()


def spent(proof):
    """What stays of a deleted account's proof: enough to recognise it, not to read it."""
    return "deleted:" + hashed(proof)


def image_path(user_id):
    return Path(current_app.config["ID_CARD_DIR"]) / str(user_id)


def must_be_unverified():
    if db.session.get(Verification, g.user.id):
        abort(409, "this account is already verified")


def verify(user_id, method, proof):
    if Verification.query.filter_by(proof=proof).first():
        abort(409, "that college address or ID number already verifies another account")
    db.session.add(Verification(user_id=user_id, method=method, proof=proof))
    # someone who deleted their account and came back had their starter credits the first time
    returning = Verification.query.filter_by(proof=spent(proof)).first() is not None
    give_starter_credits(user_id, 0 if returning else STARTER_CREDITS)


def drop_request(user_id):
    IdRequest.query.filter_by(user_id=user_id).delete()
    image_path(user_id).unlink(missing_ok=True)


@bp.get("/verification")
@login_required
def status():
    return jsonify(verified=db.session.get(Verification, g.user.id) is not None, starter_due=starter_due(g.user.id),
                   pending=db.session.get(IdRequest, g.user.id) is not None,
                   email_domains=list(domains()) if email_ready() else [])


@bp.post("/verification/email")
@login_required
def request_code():
    """Email a code to {email}, which must be on a college domain."""
    must_be_unverified()
    if not email_ready():
        abort(409, "email verification is not set up: upload your college ID card instead")
    address = str(json_body().get("email", "")).strip().lower()
    match = EMAIL_RE.match(address)
    # the whole domain or a subdomain of it, never a longer name that merely ends the same way
    if (not match or len(address) > MAX_EMAIL
            or not any(match.group(1) == d or match.group(1).endswith("." + d) for d in domains())):
        abort(400, "use your college email address")
    limit(("code", g.user.id), CODE_SENDS, "too many codes sent: try again later")
    limit(("code-to", address), CODE_SENDS, "too many codes sent: try again later")
    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        send_code(address, code)
    except FAILURES as e:
        current_app.logger.warning("verification email failed: %s", type(e).__name__)
        abort(502, "the email could not be sent: try again later")
    db.session.merge(EmailCode(user_id=g.user.id, email=address, code_hash=hashed(code),
                               expires_at=utc_now() + CODE_LIFE, tries=0))
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/verification/code")
@login_required
def enter_code():
    must_be_unverified()
    code = str(json_body().get("code", "")).strip()
    row = locked(EmailCode, g.user.id)  # so guesses sent at once are each counted
    if row is None or row.expires_at < utc_now() or row.tries >= CODE_TRIES:
        abort(409, "that code has expired: ask for a new one")
    if not secrets.compare_digest(hashed(code), row.code_hash):
        row.tries += 1
        db.session.commit()
        abort(400, "wrong code")
    # name+anything@college is the same inbox as name@college, so it counts as the same proof
    local, domain = row.email.split("@")
    verify(g.user.id, "email", f"{local.split('+')[0]}@{domain}")
    db.session.delete(row)
    drop_request(g.user.id)
    db.session.commit()
    return status()


@bp.post("/verification/id-card")
@login_required
def upload_card():
    """{id_number, image: a JPEG or PNG as base64}. Waits for an admin; sending again replaces it."""
    must_be_unverified()
    data = json_body()
    number = "".join(str(data.get("id_number", "")).split()).upper()
    if not 3 <= len(number) <= 50:
        abort(400, "enter the ID number on the card")
    try:
        image = base64.b64decode(str(data.get("image", "")), validate=True)
    except (binascii.Error, ValueError):
        image = b""
    if not image.startswith(tuple(IMAGES)) or len(image) > MAX_IMAGE:
        abort(400, "upload a JPEG or PNG photo of the card")
    path = image_path(g.user.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image)
    db.session.merge(IdRequest(user_id=g.user.id, id_number=number, at=utc_now()))
    db.session.commit()
    return status()


@bp.get("/admin/verifications")
@admin_required
def waiting():
    """Cards to review, oldest first."""
    rows = IdRequest.query.order_by(IdRequest.at, IdRequest.user_id)
    return jsonify([dict(user_id=r.user_id, name=db.session.get(StudentProfile, r.user_id).name,
                         institution=getattr(db.session.get(Teacher, r.user_id), "institution", ""), id_number=r.id_number)
                    for r in rows])


@bp.get("/admin/verifications/<int:user_id>/image")
@admin_required
def card_image(user_id):
    path = image_path(user_id)
    if db.session.get(IdRequest, user_id) is None or not path.exists():
        abort(404, "no such request")
    with path.open("rb") as f:
        head = f.read(8)
    kind = next((mime for magic, mime in IMAGES.items() if head.startswith(magic)), "application/octet-stream")
    response = send_file(path, mimetype=kind, max_age=0)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.post("/admin/verifications/<int:user_id>")
@admin_required
def decide(user_id):
    """{approve: true or false}. The image is deleted either way."""
    approve = json_body().get("approve")
    if not isinstance(approve, bool):
        abort(400, "approve must be true or false")
    row = locked(IdRequest, user_id)
    if row is None:
        abort(404, "no such request")
    if approve and db.session.get(Verification, user_id) is None:
        verify(user_id, "id_card", row.id_number)
    drop_request(user_id)
    db.session.commit()
    return waiting()
