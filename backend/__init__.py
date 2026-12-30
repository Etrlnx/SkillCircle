"""SkillCircle Flask app.

Run the API in development:   flask --app backend run --debug
Seed or refresh skills:       flask --app backend seed-skills
Load starter questions:       flask --app backend import-questions
Make someone an admin:        flask --app backend promote-admin someone@college.ac.in
Let someone reset a password: flask --app backend reset-code someone@college.ac.in   (when no email is set up)
Propose exchange cycles:      flask --app backend form-cycles
Fill a throwaway database:    flask --app backend seed-demo   (DEMO.md)

Configuration comes from environment variables:
  SECRET_KEY              signs session cookies (a random one is used if unset; logins reset on restart)
  DATABASE_URL            default sqlite:///instance/skillcircle.db
  ALLOWED_EMAIL_SUFFIXES  comma-separated email domain endings allowed to sign up (default empty: any domain)
  SHOP_TEST_MODE        1 lets users add credits without paying, for demos
  COLLEGE_EMAIL_DOMAINS   comma-separated college domains a teacher can verify with by emailed code
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM   mail server (STARTTLS, port 587) for those
                          codes, password resets and the email check at sign-up, which is off without it
  SESSION_COOKIE_SECURE   1: send the login cookie over HTTPS only (set it on a public server)
"""
import json
import os
import secrets
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path
from threading import Lock

import click
from flask import Flask, abort, jsonify, request, send_from_directory
from sqlalchemy import event, inspect
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException, NotFound

from core.skill_tree import SkillTree

from .api import SUBTOPICS
from .demo import seed_demo
from .generator import DIFFICULTIES, clean_question
from .limits import Limiter
from .migrations import VERSION
from .models import Question, Skill, SkillPrerequisite, User, db

ROOT = Path(__file__).resolve().parent.parent
SKILLS_FILE = ROOT / "synthetic" / "skills.json"
QUESTIONS_FILE = ROOT / "instance" / "questions.json"  # holds the answers, so it stays out of git
FRONTEND_DIST = ROOT / "frontend" / "dist"
MAX_BODY_BYTES = 1_000_000  # far above any form in the app
SESSION_IDLE_LIMIT = timedelta(minutes=30)  # docs/RULES.md "Trust and safety"; every request restarts it


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record):
    """SQLite leaves foreign keys off by default; WAL lets reads continue during a write."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.close()


def create_app(test_config=None):
    app = Flask(__name__, instance_path=str(ROOT / "instance"))
    Path(app.instance_path).mkdir(exist_ok=True)
    suffixes = os.environ.get("ALLOWED_EMAIL_SUFFIXES", "")
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", f"sqlite:///{ROOT / 'instance' / 'skillcircle.db'}"),
        ALLOWED_EMAIL_SUFFIXES=tuple(s.strip().lower() for s in suffixes.split(",") if s.strip()),
        PERMANENT_SESSION_LIFETIME=SESSION_IDLE_LIMIT,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=MAX_BODY_BYTES,
        COLLEGE_EMAIL_DOMAINS=os.environ.get("COLLEGE_EMAIL_DOMAINS", ""),
        SHOP_TEST_MODE=os.environ.get("SHOP_TEST_MODE") == "1",  # credits can be "bought" without paying
        ID_CARD_DIR=str(ROOT / "instance" / "id_cards"),  # uploaded cards, until an admin decides
    )
    if test_config:
        app.config.update(test_config)
    if not os.environ.get("SECRET_KEY") and not app.testing:
        app.logger.warning("SECRET_KEY not set: using a random key, so logins reset when the server restarts")

    db.init_app(app)
    app.extensions["limiter"] = Limiter()
    with app.app_context():
        check_slots_converted()
        check_tickets_converted()
        check_migrated()
        db.create_all()  # the tables that are missing; changes to the others are in migrations.py
        if Skill.query.count() == 0:
            seed_skills(json.loads(SKILLS_FILE.read_text()))

    from .accounts import bp as accounts_bp
    from .api import bp as api_bp
    from .auth import bp as auth_bp, new_code, save_code
    from .booking import bp as booking_bp
    from .exchange import bp as exchange_bp, form_cycles
    from .groups import bp as groups_bp
    from .matching import bp as matching_bp
    from .notifications import bp as notifications_bp
    from .plans import bp as plans_bp
    from .pricing import bp as pricing_bp
    from .progress import bp as progress_bp
    from .quizzes import bp as quizzes_bp
    from .safety import bp as safety_bp
    from .sessions import bp as sessions_bp
    from .shop import bp as shop_bp
    from .upkeep import start as start_upkeep
    from .verification import bp as verification_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(accounts_bp)
    app.register_blueprint(groups_bp)
    app.register_blueprint(shop_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(sessions_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(progress_bp)
    app.register_blueprint(quizzes_bp)
    app.register_blueprint(matching_bp)
    app.register_blueprint(exchange_bp)
    app.register_blueprint(plans_bp)
    app.register_blueprint(pricing_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(safety_bp)
    app.register_blueprint(verification_bp)

    upkeep_started = Lock()

    @app.before_request
    def upkeep():
        """Start it with the first request, so that flask commands and tests run without it."""
        if not app.testing and upkeep_started.acquire(blocking=False):  # never released
            start_upkeep(app)

    @app.before_request
    def refuse_other_sites():
        """SameSite=Lax still sends the cookie from sibling subdomains, and some writes take no body."""
        # browsers set this header themselves; scripts and old browsers send none and are let through
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("Sec-Fetch-Site") in (
                "same-site", "cross-site"):
            abort(403, "request from another site")

    @app.errorhandler(HTTPException)
    def json_error(e):
        """Every error is JSON so the frontend can show e.error."""
        return jsonify(error=e.description), e.code

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def frontend(path):
        """Serve the built React app (npm run build); unknown paths fall back to index.html for client routing."""
        if path.startswith("api/") or not (FRONTEND_DIST / "index.html").exists():
            raise NotFound()
        try:
            return send_from_directory(FRONTEND_DIST, path or "index.html")
        except NotFound:
            return send_from_directory(FRONTEND_DIST, "index.html")

    @app.cli.command("seed-skills")
    @click.option("--file", "path", type=click.Path(exists=True, path_type=Path), default=SKILLS_FILE)
    def seed_skills_command(path):
        """Load or refresh skills and prerequisites from a JSON file (default synthetic/skills.json)."""
        seed_skills(json.loads(path.read_text()))
        click.echo(f"{Skill.query.count()} skills loaded")

    @app.cli.command("import-questions")
    @click.option("--file", "path", type=click.Path(exists=True, path_type=Path), default=QUESTIONS_FILE)
    @click.option("--approve", is_flag=True, help="Also approve every pending question in the file (testing only).")
    def import_questions_command(path, approve):
        """Add questions from a JSON file (default instance/questions.json) as pending, for review."""
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
            added = import_questions(items)
        except ValueError as e:
            raise click.ClickException(str(e))
        click.echo(f"{added} questions added as pending: approve them on the review page")
        if approve:
            click.echo(f"{approve_questions(items)} pending questions approved without review")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Fill an empty throwaway database with the demo accounts in DEMO.md."""
        if not QUESTIONS_FILE.exists():
            raise click.ClickException(f"no question bank at {QUESTIONS_FILE}")
        items = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
        try:
            if User.query.first() is None:  # seed_demo refuses the rest: leave their question bank alone
                import_questions(items)
                approve_questions(items)
            emails, password = seed_demo()
        except ValueError as e:
            raise click.ClickException(str(e))
        click.echo("\n".join(emails))
        click.echo(f"Password for all: {password}")

    @app.cli.command("form-cycles")
    def form_cycles_command():
        """Propose exchange cycles for everyone who isn't in one (run it e.g. weekly)."""
        click.echo(f"{form_cycles()} cycles proposed")

    @app.cli.command("promote-admin")
    @click.argument("email")
    def promote_admin(email):
        """Give an existing user the admin role."""
        user = User.query.filter_by(email=email.strip().lower()).one_or_none()
        if user is None:
            raise click.ClickException(f"no user with email {email}")
        user.role = "admin"
        db.session.commit()
        click.echo(f"{user.email} is now an admin")

    @app.cli.command("reset-code")
    @click.argument("email")
    def reset_code(email):
        """Print a one-day code with which this person can choose a new password. Check who is asking first."""
        user = User.query.filter_by(email=email.strip().lower()).one_or_none()
        if user is None:
            raise click.ClickException(f"no user with email {email}")
        code = new_code()
        save_code(user.id, "reset", code, timedelta(days=1))
        db.session.commit()
        click.echo(f"{code}: to be entered at /reset within a day")

    return app


def converter(script):
    """The command that converts this database, with the Python running the app: a plain `python` may not have its
    packages."""
    call = "& " if os.name == "nt" else ""  # PowerShell needs it to run a quoted path
    return f'{call}"{sys.executable}" tools/{script} "{db.engine.url.database}"'


def check_slots_converted():
    """Refuse a database from before hourly slots: create_all would leave its old table in place."""
    inspector = inspect(db.engine)
    if inspector.has_table("availability") and any(c["name"] == "slot" for c in inspector.get_columns("availability")):
        raise RuntimeError("this database still has three slots a day: stop the app and run "
                           f"`{converter('convert_slots.py')}`")


def check_tickets_converted():
    """Refuse a database from before help tickets or the credit shop: reports would drop out of sight, refunds and
    purchases would fail, and prices saved in rupees would be read as credits."""
    inspector = inspect(db.engine)
    old_ledger = inspector.has_table("credit_ledger") and not any(
        "'bonus'" in c["sqltext"] for c in inspector.get_check_constraints("credit_ledger"))
    if inspector.has_table("reports") or old_ledger:
        raise RuntimeError("this database is from before help tickets or the credit shop: stop the app and run "
                           f"`{converter('convert_tickets.py')}`")


def check_migrated():
    """Refuse a database whose tables are not the ones in models.py; mark a new, empty one as up to date."""
    if not inspect(db.engine).get_table_names():
        db.session.execute(db.text(f"PRAGMA user_version = {VERSION}"))
        db.session.commit()
    version = db.session.execute(db.text("PRAGMA user_version")).scalar()
    if version > VERSION:
        raise RuntimeError("this database is from a newer version of the app: update the code")
    if version < VERSION:
        raise RuntimeError("this database is from an older version of the app: stop the app and run "
                           f"`{converter('migrate.py')}`")


def import_questions(items):
    """Add new questions as pending; returns how many. A question already banked (same skill and prompt)
    is skipped, so re-running is safe. One bad entry raises ValueError and nothing is written."""
    skills = {s.id for s in Skill.query.all()}
    banked = {(q.skill_id, q.prompt): q for q in Question.query.all()}
    new, tags = [], []
    for number, item in enumerate(items, 1):
        if not isinstance(item, dict) or item.get("skill") not in skills or item.get("difficulty") not in DIFFICULTIES:
            raise ValueError(f"question {number}: needs a known skill and a difficulty of {', '.join(DIFFICULTIES)}")
        try:
            fields = clean_question(item)
        except ValueError as e:
            raise ValueError(f"question {number}: {e}")
        key = (item["skill"], fields["prompt"])
        if key not in banked:
            banked[key] = Question(skill_id=item["skill"], difficulty=item["difficulty"], **fields)
            new.append(banked[key])
        if "subtopic" in item:  # also tags a question banked before it had one
            if item["subtopic"] not in {t["id"] for t in SUBTOPICS.get(item["skill"], [])}:
                raise ValueError(f"question {number}: unknown subtopic")
            tags.append((banked[key], item["subtopic"]))
    db.session.add_all(new)
    for question, subtopic in tags:
        question.subtopic = subtopic
    db.session.commit()
    return len(new)


def approve_questions(items):
    """Approve the listed questions that are still pending; a reviewer's rejection stands."""
    wanted = {(item["skill"], item["prompt"].strip()) for item in items}
    found = [q for q in Question.query.filter_by(status="pending") if (q.skill_id, q.prompt) in wanted]
    for q in found:
        q.status = "approved"
    db.session.commit()
    return len(found)


def seed_skills(skills):
    """Insert or update skills and replace their prerequisites. Rejects loops before writing anything."""
    SkillTree({s["id"]: s["prereqs"] for s in skills})  # raises ValueError on loops or unknown ids
    for s in skills:
        db.session.merge(Skill(id=s["id"], name=s["name"], domain=s["domain"], difficulty=s["difficulty"]))
    db.session.flush()
    ids = [s["id"] for s in skills]
    SkillPrerequisite.query.filter(SkillPrerequisite.skill_id.in_(ids)).delete()
    for s in skills:
        db.session.add_all(SkillPrerequisite(skill_id=s["id"], prereq_id=p) for p in s["prereqs"])
    db.session.commit()
