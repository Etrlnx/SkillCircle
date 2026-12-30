"""Price management and price quotes (docs/RULES.md "Pricing"). Prices are in credits.

The rules are in core/pricing.py. Only a teacher account has a price; students who teach have none. A price is
locked when the session is booked (sessions.py).
"""
from flask import Blueprint, abort, g, jsonify

from core.pricing import BANDS, DEFAULTS, LEVELS, band, price_per_hour

from .api import load_skills, mastery_of
from .auth import admin_required, json_body
from .models import DiscountOffer, PriceChange, Skill, StudentProfile, Teacher, TeacherLevel, db

bp = Blueprint("pricing", __name__, url_prefix="/api/admin")


def current_settings():
    """The latest rates an admin saved; the defaults before the first save."""
    last = PriceChange.query.order_by(PriceChange.id.desc()).first()
    return {**DEFAULTS, **(last.settings if last else {})}


def level_of(user_id):
    """The price level an admin gave this teacher. The lowest until then: a typed qualification proves nothing."""
    row = db.session.get(TeacherLevel, user_id)
    return row.level if row else LEVELS[0]


def quotes(teacher_ids, learner_id, skill_id):
    """{teacher id: their hourly price for this learner and skill}, teachers without an account left out.

    The discount needs all of: the admin's switch, the teacher's agreement, a course with prerequisites, and a
    learner who has mastered every one of them.
    """
    accounts = [t.user_id for t in Teacher.query.filter(Teacher.user_id.in_(teacher_ids))]
    if not accounts:
        return {}
    settings, tree = current_settings(), load_skills()[1]
    difficulty = db.session.get(Skill, skill_id).difficulty
    levels = {t.user_id: t.level for t in TeacherLevel.query.filter(TeacherLevel.user_id.in_(accounts))}
    offering = {o.user_id for o in DiscountOffer.query.filter(DiscountOffer.user_id.in_(accounts))}
    earned = bool(settings["discount_on"] and tree.prereqs[skill_id]
                  and not tree.missing(skill_id, mastery_of(learner_id)))
    found = {}
    for user_id in accounts:
        level, discounted = levels.get(user_id, LEVELS[0]), earned and user_id in offering
        found[user_id] = dict(per_hour=price_per_hour(settings, level, difficulty, discounted), level=level,
                              band=band(difficulty), discount=settings["discount"] if discounted else 0)
    return found


def quote(teacher_id, learner_id, skill_id):
    """quotes for one teacher: None without an account."""
    return quotes([teacher_id], learner_id, skill_id).get(teacher_id)


def seat_quote(teacher_id, skill_id):
    """{level, per_hour} of one seat in this teacher's group session on the skill."""
    settings, level = current_settings(), level_of(teacher_id)
    seats = dict(settings, rates=settings["group_rates"])
    return dict(level=level, per_hour=price_per_hour(seats, level, db.session.get(Skill, skill_id).difficulty))


def number(value, low, high, what, whole=True):
    kinds = int if whole else (int, float)
    if not isinstance(value, kinds) or isinstance(value, bool) or not low <= value <= high:
        abort(400, f"{what} must be a {'whole number' if whole else 'number'} from {low} to {high}")
    return value


def pricing_json():
    history = PriceChange.query.order_by(PriceChange.id.desc()).limit(20)
    name = lambda user_id: db.session.get(StudentProfile, user_id).name if user_id else ""
    return jsonify(
        settings=current_settings(),
        history=[dict(at=c.at.isoformat() + "Z", by=name(c.admin_id), settings=c.settings) for c in history],
        teachers=[dict(user_id=t.user_id, name=name(t.user_id), qualification=t.qualification,
                       institution=t.institution, level=level_of(t.user_id),
                       offers_discount=db.session.get(DiscountOffer, t.user_id) is not None)
                  for t in Teacher.query.order_by(Teacher.user_id)])


@bp.get("/pricing")
@admin_required
def get_pricing():
    return pricing_json()


@bp.put("/pricing")
@admin_required
def set_pricing():
    """Save new rates: {rates, group_rates?, multipliers, cap, discount, discount_on}. Sessions already booked
    keep theirs."""
    data = json_body()
    rates, multipliers = data.get("rates"), data.get("multipliers")
    group_rates = data.get("group_rates", current_settings()["group_rates"])
    for given in (rates, group_rates):
        if not isinstance(given, list) or len(given) != len(LEVELS):
            abort(400, f"send one rate for each of the {len(LEVELS)} levels")
    if not isinstance(multipliers, dict) or set(multipliers) != set(BANDS):
        abort(400, f"send a multiplier for each of {', '.join(BANDS)}")
    if not isinstance(data.get("discount_on"), bool):
        abort(400, "discount_on must be true or false")
    settings = dict(rates=[number(r, 0, 100000, "a rate") for r in rates],
                    group_rates=[number(r, 0, 100000, "a rate") for r in group_rates],
                    multipliers={b: number(multipliers[b], 0.1, 10, "a multiplier", whole=False) for b in BANDS},
                    cap=number(data.get("cap"), 0, 100000, "the price cap"),
                    discount=number(data.get("discount"), 0, 100, "the discount"),
                    discount_on=data["discount_on"])
    db.session.add(PriceChange(admin_id=g.user.id, settings=settings))
    db.session.commit()
    return pricing_json()


@bp.put("/teachers/<int:user_id>/level")
@admin_required
def set_level(user_id):
    level = number(json_body().get("level"), LEVELS[0], LEVELS[-1], "the level")
    if db.session.get(Teacher, user_id) is None:
        abort(404, "no such teacher")
    db.session.merge(TeacherLevel(user_id=user_id, level=level))
    db.session.commit()
    return pricing_json()
