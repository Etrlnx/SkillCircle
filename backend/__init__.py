"""SkillCircle Flask app.

Run the API in development:   flask --app backend run --debug
Seed or refresh skills:       flask --app backend seed-skills
Make someone an admin:        flask --app backend promote-admin someone@college.ac.in

Configuration comes from environment variables:
  SECRET_KEY              signs session cookies (a random one is used if unset; logins reset on restart)
  DATABASE_URL            default sqlite:///instance/skillcircle.db
  ALLOWED_EMAIL_SUFFIXES  comma-separated email domain endings allowed to sign up (default .ac.in,.edu.in,.edu)
"""
import json
import os
import secrets
import sqlite3
from pathlib import Path

import click
from flask import Flask, jsonify, send_from_directory
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException, NotFound

from core.skill_tree import SkillTree

from .ledger import backfill_starter_credits
from .models import Skill, SkillPrerequisite, User, db

ROOT = Path(__file__).resolve().parent.parent
SKILLS_FILE = ROOT / "synthetic" / "skills.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"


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
    suffixes = os.environ.get("ALLOWED_EMAIL_SUFFIXES", ".ac.in,.edu.in,.edu")
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", f"sqlite:///{ROOT / 'instance' / 'skillcircle.db'}"),
        ALLOWED_EMAIL_SUFFIXES=tuple(s.strip().lower() for s in suffixes.split(",") if s.strip()),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    if not os.environ.get("SECRET_KEY") and not app.testing:
        app.logger.warning("SECRET_KEY not set: using a random key, so logins reset when the server restarts")

    db.init_app(app)
    with app.app_context():
        # ponytail: create_all, no migrations yet; add Alembic once a deployed database needs schema changes
        db.create_all()
        if Skill.query.count() == 0:
            seed_skills(json.loads(SKILLS_FILE.read_text()))
        backfill_starter_credits()

    from .api import bp as api_bp
    from .auth import bp as auth_bp
    from .quizzes import bp as quizzes_bp
    from .sessions import bp as sessions_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(sessions_bp)
    app.register_blueprint(quizzes_bp)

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

    return app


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
