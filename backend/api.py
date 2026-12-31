"""Profile, skills and skill-tree endpoints (M3); mastery and the teaching requirement (M4)."""
import json
from pathlib import Path

from flask import Blueprint, abort, g, jsonify

from core.mastery import apply_cap
from core.skill_tree import MASTERED, SkillTree

from .auth import admin_required, json_body, login_required, teacher_details
from .models import (LANGUAGES, Availability, LearningGoal, Mastery, Skill, SkillOffered,
                     SkillPrerequisite, StudentProfile, Teacher, UserLanguage, Verification, account_of, db,
                     teaching_passes)

bp = Blueprint("api", __name__, url_prefix="/api")

# {skill id: [{id, name, depth}]}; a skill without an entry has no unified test
SUBTOPICS = json.loads((Path(__file__).resolve().parent.parent / "synthetic" / "subtopics.json").read_text("utf-8"))


def load_skills():
    """All skills as dicts with their prerequisite ids, plus the SkillTree built from them. Read once per request."""
    if "skills" not in g:
        rows = Skill.query.all()  # the tree keeps this order among equals, so study plans do too
        prereqs = {s.id: [] for s in rows}
        for row in SkillPrerequisite.query.all():
            prereqs[row.skill_id].append(row.prereq_id)
        g.skills = ([dict(id=s.id, name=s.name, domain=s.domain, difficulty=s.difficulty,
                          prereqs=sorted(prereqs[s.id])) for s in sorted(rows, key=lambda s: (s.domain, s.name))],
                    SkillTree(prereqs))
    return g.skills


def masteries_of(user_ids):
    """{user id: effective mastery}: the stored estimates, each capped by its prerequisites."""
    raw, tree = {user_id: {} for user_id in user_ids}, load_skills()[1]
    for m in Mastery.query.filter(Mastery.user_id.in_(raw)):
        raw[m.user_id][m.skill_id] = m.p_known
    return {user_id: apply_cap(estimates, tree) for user_id, estimates in raw.items()}


def mastery_of(user_id):
    """masteries_of for one person."""
    return masteries_of([user_id])[user_id]


def int_in(value, low, high, what):
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        abort(400, f"{what} must be a whole number from {low} to {high}")
    return value


@bp.get("/skills")
@login_required
def list_skills():
    return jsonify(load_skills()[0])


@bp.post("/admin/skills")
@admin_required
def add_skill():
    """Add a skill with prerequisites; rejected if it would create a prerequisite loop."""
    data = json_body()
    skill_id, name, domain = (str(data.get(k, "")).strip() for k in ("id", "name", "domain"))
    difficulty, prereqs = data.get("difficulty"), data.get("prereqs", [])
    if not (skill_id and name and domain):
        abort(400, "id, name and domain are required")
    if len(skill_id) > 50 or len(name) > 100 or len(domain) > 50:  # the column sizes (SQLite doesn't enforce them)
        abort(400, "id and domain are at most 50 characters, name at most 100")
    if not isinstance(difficulty, (int, float)) or not 0 <= difficulty <= 1:
        abort(400, "difficulty must be between 0 and 1")
    if not isinstance(prereqs, list) or not all(isinstance(p, str) for p in prereqs):
        abort(400, "prereqs must be a list of skill ids")
    if db.session.get(Skill, skill_id) or Skill.query.filter_by(name=name).first():
        abort(409, "a skill with that id or name already exists")

    existing = load_skills()[1].prereqs
    try:
        SkillTree({**existing, skill_id: prereqs})
    except ValueError as e:
        abort(400, str(e))
    db.session.add(Skill(id=skill_id, name=name, domain=domain, difficulty=float(difficulty)))
    db.session.add_all(SkillPrerequisite(skill_id=skill_id, prereq_id=p) for p in set(prereqs))
    db.session.commit()
    g.pop("skills")  # read before the change
    return jsonify(id=skill_id), 201


def own_account(uid):
    """A teacher account as its owner sees it, or None: with the price level and the discount choice."""
    account = account_of(uid)
    if account is None:
        return None
    teacher = db.session.get(Teacher, uid)
    return dict(account, level=teacher.level, offers_discount=teacher.offers_discount)


@bp.get("/profile")
@login_required
def get_profile():
    uid = g.user.id
    profile = db.session.get(StudentProfile, uid)
    listed = {x.skill_id for model in (SkillOffered, LearningGoal) for x in model.query.filter_by(user_id=uid)}
    assessed = {m.skill_id for m in Mastery.query.filter_by(user_id=uid)}
    return jsonify(
        placement_needed=sorted(listed - assessed),
        teaching_passed=sorted(skill_id for _, skill_id in teaching_passes([uid])),
        teacher=own_account(uid),
        name=profile.name,
        education_level=profile.education_level,
        show_streak=g.user.show_streak,
        languages=[dict(language=l.language) for l in UserLanguage.query.filter_by(user_id=uid)],
        availability=sorted([a.day, a.hour] for a in Availability.query.filter_by(user_id=uid)),
        offered=[dict(skill=o.skill_id, reported_level=o.reported_level) for o in SkillOffered.query.filter_by(user_id=uid)],
        goals=[dict(skill=l.skill_id, target_level=l.target_level) for l in LearningGoal.query.filter_by(user_id=uid)],
    )


def free_hour_start(hour):
    """When a free hour starts: 0 to 23.5 in half hours, or a 400. 3.5 (03:30) would run past the day's end at 04:00."""
    if type(hour) not in (int, float) or not 0 <= hour <= 23.5 or hour * 2 % 1 or hour == 3.5:
        abort(400, "a free hour must start on the hour or at half past, and end by 4:00 AM")
    return hour


@bp.put("/profile")
@login_required
def update_profile():
    """Replace name, education level, languages and free hours; show_streak and teacher details only if sent."""
    data = json_body()
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 100:
        abort(400, "name must be 1-100 characters")
    education = str(data.get("education_level", "")).strip()
    if len(education) > 100:
        abort(400, "education level must be at most 100 characters")

    languages = data.get("languages")
    if not isinstance(languages, list) or not languages:
        abort(400, "choose at least one language")
    codes = [l.get("language") if isinstance(l, dict) else None for l in languages]
    if any(c not in LANGUAGES for c in codes) or len(set(codes)) != len(codes):
        abort(400, f"languages must be distinct values from {', '.join(LANGUAGES)}")

    slots = data.get("availability", [])
    if not isinstance(slots, list) or not all(isinstance(s, list) and len(s) == 2 for s in slots):
        abort(400, "availability must be a list of [day, hour] pairs")
    slots = {(int_in(d, 0, 6, "day"), free_hour_start(h)) for d, h in slots}

    show_streak = data.get("show_streak")
    if show_streak is not None and not isinstance(show_streak, bool):
        abort(400, "show_streak must be true or false")

    uid = g.user.id
    account, sent = db.session.get(Teacher, uid), data.get("teacher")
    if account and sent is not None:  # a student sending it stays a student
        if not isinstance(sent, dict):
            abort(400, "teacher details must be an object")
        qualification, institution = teacher_details(sent)
        if institution != account.institution:  # an admin approved the card against the old one
            Verification.query.filter_by(user_id=uid, method="id_card").delete()
        account.qualification, account.institution = qualification, institution
        offers = sent.get("offers_discount")  # left as it was when not sent
        if offers is not None:
            if not isinstance(offers, bool):
                abort(400, "offers_discount must be true or false")
            account.offers_discount = offers
    profile = db.session.get(StudentProfile, uid)
    profile.name, profile.education_level = name, education
    if show_streak is not None:
        g.user.show_streak = show_streak
    UserLanguage.query.filter_by(user_id=uid).delete()
    db.session.add_all(UserLanguage(user_id=uid, language=code) for code in codes)
    Availability.query.filter_by(user_id=uid).delete()
    db.session.add_all(Availability(user_id=uid, day=d, hour=h) for d, h in slots)
    db.session.commit()
    return get_profile()


@bp.put("/profile/skills")
@login_required
def update_skills():
    """Replace the skills a user teaches (level 1-5) and wants to learn (target 3-5).

    Teaching a skill needs quiz mastery and, when newly listed, a passed teaching test (docs/RULES.md "Assessment"); the
    reported level is only displayed. Skills listed before the test existed can stay, but get no new requests.
    """
    data = json_body()
    offered, goals = data.get("offered", []), data.get("goals", [])
    if not isinstance(offered, list) or not isinstance(goals, list):
        abort(400, "offered and goals must be lists")
    if not all(isinstance(x, dict) and isinstance(x.get("skill"), str) for x in offered + goals):
        abort(400, "each entry must be an object with a skill id")
    known = {s.id for s in Skill.query.all()}
    teach = {o.get("skill"): int_in(o.get("reported_level"), 1, 5, "reported level") for o in offered}
    learn = {l.get("skill"): int_in(l.get("target_level"), 3, 5, "target level") for l in goals}
    if len(teach) != len(offered) or len(learn) != len(goals):
        abort(400, "a skill is listed twice")
    unknown = (teach.keys() | learn.keys()) - known
    if unknown:
        abort(400, f"unknown skills: {', '.join(sorted(map(str, unknown)))}")
    if teach.keys() & learn.keys():
        abort(400, "a skill can't be both taught and learned")

    uid = g.user.id
    mastery = mastery_of(uid)
    unproven = sorted(k for k in teach if mastery.get(k, 0.0) < MASTERED)
    if unproven:
        abort(409, f"pass the quiz before teaching (prerequisites first): {', '.join(unproven)}")
    listed = {o.skill_id for o in SkillOffered.query.filter_by(user_id=uid)}
    passes = teaching_passes([uid])
    untested = sorted(k for k in teach.keys() - listed if (uid, k) not in passes)
    if untested:
        abort(409, f"pass the teaching test before teaching: {', '.join(untested)}")
    SkillOffered.query.filter_by(user_id=uid).delete()
    LearningGoal.query.filter_by(user_id=uid).delete()
    db.session.add_all(SkillOffered(user_id=uid, skill_id=k, reported_level=v) for k, v in teach.items())
    db.session.add_all(LearningGoal(user_id=uid, skill_id=k, target_level=v) for k, v in learn.items())
    db.session.commit()
    return get_profile()


@bp.get("/skill-tree")
@login_required
def skill_tree():
    """Every skill with the user's mastery, readiness, missing prerequisites and the path to learn it."""
    skills, tree = load_skills()
    mastery = mastery_of(g.user.id)
    depth = tree.depth()
    goals = {l.skill_id for l in LearningGoal.query.filter_by(user_id=g.user.id)}
    offered = {o.skill_id for o in SkillOffered.query.filter_by(user_id=g.user.id)}
    nodes = [dict(**s, subtopics=SUBTOPICS.get(s["id"], []), depth=depth[s["id"]], mastery=mastery.get(s["id"], 0.0),
                  readiness=tree.readiness(s["id"], mastery), mastered=mastery.get(s["id"], 0.0) >= MASTERED,
                  missing=tree.missing(s["id"], mastery), path=tree.learning_path(s["id"], mastery),
                  goal=s["id"] in goals, offered=s["id"] in offered)
             for s in skills]
    return jsonify(nodes=nodes, mastered_threshold=MASTERED)
