"""Profile, skills and skill-tree endpoints (M3); mastery and the teaching requirement (M4)."""
from flask import Blueprint, abort, g, jsonify, request

from core.bkt import apply_cap
from core.skill_tree import MASTERED, SkillTree

from .auth import admin_required, json_body, login_required
from .models import (
    LANGUAGES, Availability, LearningGoal, Mastery, Skill,
    SkillOffered, SkillPrerequisite, StudentProfile,
    UserLanguage, MatchRequest, db
)

bp = Blueprint("api", __name__, url_prefix="/api")


def load_skills():
    """All skills as dicts with their prerequisite ids, plus the SkillTree built from them."""
    prereqs = {s.id: [] for s in Skill.query.all()}
    for row in SkillPrerequisite.query.all():
        prereqs[row.skill_id].append(row.prereq_id)
    skills = [dict(id=s.id, name=s.name, domain=s.domain, difficulty=s.difficulty, prereqs=sorted(prereqs[s.id]))
              for s in Skill.query.order_by(Skill.domain, Skill.name)]
    return skills, SkillTree(prereqs)


def mastery_of(user_id):
    """Effective mastery: the stored BKT estimates, each capped by its prerequisites."""
    raw = {m.skill_id: m.p_known for m in Mastery.query.filter_by(user_id=user_id)}
    return apply_cap(raw, load_skills()[1])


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
    return jsonify(id=skill_id), 201


@bp.get("/profile")
@login_required
def get_profile():
    uid = g.user.id
    profile = db.session.get(StudentProfile, uid)
    listed = {x.skill_id for model in (SkillOffered, LearningGoal) for x in model.query.filter_by(user_id=uid)}
    assessed = {m.skill_id for m in Mastery.query.filter_by(user_id=uid)}
    return jsonify(
        placement_needed=sorted(listed - assessed),
        name=profile.name,
        education_level=profile.education_level,
        languages=[dict(language=l.language, preferred=l.preferred) for l in UserLanguage.query.filter_by(user_id=uid)],
        availability=sorted([a.day, a.slot] for a in Availability.query.filter_by(user_id=uid)),
        offered=[dict(skill=o.skill_id, reported_level=o.reported_level) for o in SkillOffered.query.filter_by(user_id=uid)],
        goals=[dict(skill=l.skill_id, target_level=l.target_level) for l in LearningGoal.query.filter_by(user_id=uid)],
    )


@bp.put("/profile")
@login_required
def update_profile():
    """Replace name, education level, languages (exactly one preferred) and availability slots."""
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
    if sum(1 for l in languages if l.get("preferred") is True) != 1:
        abort(400, "mark exactly one language as preferred")

    slots = data.get("availability", [])
    if not isinstance(slots, list) or not all(isinstance(s, list) and len(s) == 2 for s in slots):
        abort(400, "availability must be a list of [day, slot] pairs")
    slots = {(int_in(d, 0, 6, "day"), int_in(s, 0, 2, "slot")) for d, s in slots}

    uid = g.user.id
    profile = db.session.get(StudentProfile, uid)
    profile.name, profile.education_level = name, education
    UserLanguage.query.filter_by(user_id=uid).delete()
    db.session.add_all(UserLanguage(user_id=uid, language=l["language"], preferred=l.get("preferred") is True)
                       for l in languages)
    Availability.query.filter_by(user_id=uid).delete()
    db.session.add_all(Availability(user_id=uid, day=d, slot=s) for d, s in slots)
    db.session.commit()
    return get_profile()


@bp.put("/profile/skills")
@login_required
def update_skills():
    """Replace the skills a user teaches (level 1-5) and wants to learn (target 3-5).

    Teaching a skill needs quiz mastery (README "Assessment"); the reported level is only displayed.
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
    nodes = [dict(**s, depth=depth[s["id"]], mastery=mastery.get(s["id"], 0.0),
                  readiness=tree.readiness(s["id"], mastery), mastered=mastery.get(s["id"], 0.0) >= MASTERED,
                  missing=tree.missing(s["id"], mastery), path=tree.learning_path(s["id"], mastery),
                  goal=s["id"] in goals, offered=s["id"] in offered)
             for s in skills]
    return jsonify(nodes=nodes, mastered_threshold=MASTERED)



@bp.get("/matches")
@login_required
def find_matches():
    user_id = g.user.id
    goals = LearningGoal.query.filter_by(user_id=user_id).all()

    results = []

    for goal in goals:
        teachers = SkillOffered.query.filter_by(
            skill_id=goal.skill_id
        ).filter(SkillOffered.user_id != user_id).all()

        skill = db.session.get(Skill, goal.skill_id)

        for teacher in teachers:
            results.append({
                "teacher_id": teacher.user_id,
                "skill_id": goal.skill_id,
                "skill_name": skill.name if skill else goal.skill_id,
                "type": "peer_match"
            })

    return jsonify(matches=results)


@bp.post("/matches/request")
@login_required
def create_match_request():
    user_id = g.user.id
    data = json_body()

    teacher_id = data.get("teacher_id")
    skill_id = data.get("skill_id")

    if not isinstance(teacher_id, int) or isinstance(teacher_id, bool):
        abort(400, "Invalid teacher ID")

    if teacher_id == user_id:
        abort(400, "You cannot request yourself")

    if not isinstance(skill_id, str) or not skill_id.strip():
        abort(400, "A valid skill ID is required")

    skill = db.session.get(Skill, skill_id)
    if not skill:
        abort(404, "Skill not found")

    goal = LearningGoal.query.filter_by(
        user_id=user_id,
        skill_id=skill_id
    ).first()

    offer = SkillOffered.query.filter_by(
        user_id=teacher_id,
        skill_id=skill_id
    ).first()

    if not goal or not offer:
        abort(400, "No matching learning goal or teaching offer")

    existing = MatchRequest.query.filter(
        MatchRequest.learner_id == user_id,
        MatchRequest.teacher_id == teacher_id,
        MatchRequest.skill_id == skill_id,
        MatchRequest.status.in_(["pending", "accepted"])
    ).first()

    if existing:
        abort(409, "A request already exists")

    match = MatchRequest(
        learner_id=user_id,
        teacher_id=teacher_id,
        skill_id=skill_id
    )

    db.session.add(match)
    db.session.commit()

    return jsonify(
        message="Match request sent",
        request_id=match.id
    ), 201


@bp.get("/matches/requests")
@login_required
def list_match_requests():
    user_id = g.user.id

    received = MatchRequest.query.filter_by(
        teacher_id=user_id
    ).order_by(MatchRequest.created_at.desc()).all()

    sent = MatchRequest.query.filter_by(
        learner_id=user_id
    ).order_by(MatchRequest.created_at.desc()).all()

    def serialize(match):
        return {
            "id": match.id,
            "learner_id": match.learner_id,
            "teacher_id": match.teacher_id,
            "skill_id": match.skill_id,
            "status": match.status,
            "created_at": match.created_at.isoformat()
        }

    return jsonify(
        received=[serialize(m) for m in received],
        sent=[serialize(m) for m in sent]
    )


@bp.post("/matches/requests/<int:request_id>/respond")
@login_required
def respond_match_request(request_id):
    user_id = g.user.id
    data = json_body()
    action = data.get("action")

    match = db.session.get(MatchRequest, request_id)

    if not match:
        abort(404, "Match request not found")

    if match.teacher_id != user_id:
        abort(403, "You cannot respond to this request")

    if match.status != "pending":
        abort(400, "Request is no longer pending")

    if action not in ("accept", "decline"):
        abort(400, "Action must be accept or decline")

    match.status = "accepted" if action == "accept" else "declined"
    db.session.commit()

    return jsonify(
        message=f"Request {match.status}",
        status=match.status
    )


@bp.post("/matches/requests/<int:request_id>/cancel")
@login_required
def cancel_match_request(request_id):
    user_id = g.user.id
    match = db.session.get(MatchRequest, request_id)

    if not match:
        abort(404, "Match request not found")

    if match.learner_id != user_id:
        abort(403, "You cannot cancel this request")

    if match.status != "pending":
        abort(400, "Only pending requests can be cancelled")

    match.status = "cancelled"
    db.session.commit()

    return jsonify(message="Request cancelled")

# ---------------- TUTOR MARKETPLACE ----------------

def tutor_listing_json(listing):
    skill = db.session.get(Skill, listing.skill_id)

    return {
        "id": listing.id,
        "tutor_id": listing.tutor_id,
        "skill_id": listing.skill_id,
        "skill_name": skill.name if skill else None,
        "qualification": listing.qualification,
        "description": listing.description,
        "hourly_rate": listing.hourly_rate,
        "mode": listing.mode,
        "session_type": listing.session_type,
        "active": listing.active,
        "created_at": listing.created_at.isoformat()
    }


@bp.get("/tutors")
@login_required
def list_tutors():
    listings = TutorListing.query.filter_by(active=True).order_by(
        TutorListing.created_at.desc()
    ).all()

    return jsonify([
        tutor_listing_json(listing)
        for listing in listings
    ])


@bp.post("/tutors")
@login_required
def create_tutor_listing():
    data = json_body()

    skill_id = data.get("skill_id")
    qualification = str(data.get("qualification", "")).strip()
    description = str(data.get("description", "")).strip()
    hourly_rate = data.get("hourly_rate")
    mode = data.get("mode", "online")
    session_type = data.get("session_type", "one_to_one")

    if not isinstance(skill_id, str) or not db.session.get(Skill, skill_id):
        abort(400, "A valid skill_id is required")

    if not qualification or len(qualification) > 200:
        abort(400, "Qualification must be 1-200 characters")

    if len(description) > 2000:
        abort(400, "Description must be at most 2000 characters")

    if (
        not isinstance(hourly_rate, (int, float))
        or isinstance(hourly_rate, bool)
        or not 0 <= hourly_rate <= 100000
    ):
        abort(400, "Hourly rate must be between 0 and 100000")

    if mode not in ("online", "in_person"):
        abort(400, "Mode must be online or in_person")

    if session_type not in ("one_to_one", "group"):
        abort(400, "Session type must be one_to_one or group")

    listing = TutorListing(
        tutor_id=g.user.id,
        skill_id=skill_id,
        qualification=qualification,
        description=description,
        hourly_rate=float(hourly_rate),
        mode=mode,
        session_type=session_type
    )

    db.session.add(listing)
    db.session.commit()

    return jsonify(tutor_listing_json(listing)), 201


@bp.get("/tutors/<int:listing_id>")
@login_required
def get_tutor_listing(listing_id):
    listing = db.session.get(TutorListing, listing_id)

    if not listing or not listing.active:
        abort(404, "Tutor listing not found")

    return jsonify(tutor_listing_json(listing))


@bp.delete("/tutors/<int:listing_id>")
@login_required
def deactivate_tutor_listing(listing_id):
    listing = db.session.get(TutorListing, listing_id)

    if not listing:
        abort(404, "Tutor listing not found")

    if listing.tutor_id != g.user.id:
        abort(403, "You can only manage your own listings")

    listing.active = False
    db.session.commit()

    return jsonify(message="Tutor listing deactivated")


@bp.post("/tutors/<int:listing_id>/book")
@login_required
def book_tutor(listing_id):
    listing = db.session.get(TutorListing, listing_id)

    if not listing or not listing.active:
        abort(404, "Tutor listing not found")

    if listing.tutor_id == g.user.id:
        abort(400, "You cannot book your own listing")

    data = json_body()
    message = str(data.get("message", "")).strip()

    if len(message) > 500:
        abort(400, "Message must be at most 500 characters")

    existing = TutorBooking.query.filter_by(
        listing_id=listing_id,
        learner_id=g.user.id,
        status="pending"
    ).first()

    if existing:
        abort(409, "You already have a pending request")

    booking = TutorBooking(
        listing_id=listing_id,
        learner_id=g.user.id,
        message=message
    )

    db.session.add(booking)
    db.session.commit()

    return jsonify(
        message="Tutor booking request sent",
        booking_id=booking.id,
        status=booking.status
    ), 201


@bp.get("/tutor-bookings")
@login_required
def list_tutor_bookings():
    user_id = g.user.id

    received = TutorBooking.query.join(
        TutorListing,
        TutorBooking.listing_id == TutorListing.id
    ).filter(
        TutorListing.tutor_id == user_id
    ).all()

    sent = TutorBooking.query.filter_by(
        learner_id=user_id
    ).all()

    def serialize(booking):
        listing = db.session.get(TutorListing, booking.listing_id)

        return {
            "id": booking.id,
            "listing_id": booking.listing_id,
            "learner_id": booking.learner_id,
            "tutor_id": listing.tutor_id,
            "skill_id": listing.skill_id,
            "message": booking.message,
            "status": booking.status,
            "requested_at": booking.requested_at.isoformat()
        }

    return jsonify(
        received=[serialize(b) for b in received],
        sent=[serialize(b) for b in sent]
    )


@bp.post("/tutor-bookings/<int:booking_id>/respond")
@login_required
def respond_tutor_booking(booking_id):
    booking = db.session.get(TutorBooking, booking_id)

    if not booking:
        abort(404, "Booking not found")

    listing = db.session.get(TutorListing, booking.listing_id)

    if not listing or listing.tutor_id != g.user.id:
        abort(403, "Only the tutor can respond")

    if booking.status != "pending":
        abort(400, "Booking is no longer pending")

    data = json_body()
    action = data.get("action")

    if action not in ("accept", "decline"):
        abort(400, "Action must be accept or decline")

    booking.status = "accepted" if action == "accept" else "declined"
    db.session.commit()

    return jsonify(
        message=f"Booking {booking.status}",
        status=booking.status
    )