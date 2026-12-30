"""Study plan endpoints (M9, docs/RULES.md "AI tools").

The plan's steps, hours and dates come from the rules (core/plan.py); the LLM only writes each step's practice
activities and revision suggestions, so a plan still works without it. The recommended peer and the stuck flags
are worked out each time the plan is read. A plan is rebuilt when the learner is newly stuck on one of its steps:
the page asks for that (refresh_plans) when a plan says it is outdated.
Text the learner has edited is never replaced.
"""
from datetime import date
from types import SimpleNamespace

from flask import Blueprint, abort, current_app, g, jsonify

from core.plan import schedule
from core.skill_tree import MASTERED

from .api import load_skills, mastery_of
from .auth import json_body, login_required
from .generator import MAX_STEP_TEXT, GenerationError, write_activities
from .limits import AI_PLAN_CALLS, PLAN_BUILDS, limit, take
from .matching import ranked_teachers
from .models import LearningGoal, Skill, StudyPlan, db, locked, utc_now
from .progress import confirmed_sessions, topic_state

bp = Blueprint("plans", __name__, url_prefix="/api/study-plans")

MIN_HOURS_PER_WEEK, MAX_HOURS_PER_WEEK = 1, 80
DEFAULT_TARGET_LEVEL = 4  # goal fit for a step the learner has not listed as a learning goal
TEXT = ("activities", "revision")


def today():
    return utc_now().date()


def plans_of(user_id):
    """{goal skill: the learner's plan for it}."""
    rows = StudyPlan.query.filter_by(user_id=user_id).order_by(StudyPlan.id)
    return {row.goal_skill_id: row for row in rows}  # the newest wins if two were created at once


def stuck_steps(user_id, goal_id):
    """Skills on the way to the goal that the learner is stuck on (docs/RULES.md "Cutoff rules"), in study order."""
    tree, mastery = load_skills()[1], mastery_of(user_id)
    return [k for k in tree.learning_path(goal_id, mastery) if topic_state(user_id, k, tree, mastery)["stuck"]]


def build(user_id, goal_id, hours_per_week, target, old=None, rewrite=False):
    """The plan to store. old: the plan it replaces, whose text is carried over.

    The LLM writes text for steps that have none, for a newly stuck step and its weak prerequisites, and
    with rewrite for every step; never for a step the learner has edited.
    """
    skills, tree = load_skills()
    mastery = mastery_of(user_id)
    by_id = {s["id"]: s for s in skills}
    path = tree.learning_path(goal_id, mastery)
    plan = schedule(path, {k: by_id[k]["difficulty"] for k in path}, mastery, hours_per_week, today(), target)
    states = {k: topic_state(user_id, k, tree, mastery) for k in path}
    stuck = [k for k in path if states[k]["stuck"]]

    previous = {s["skill"]: s for s in old["steps"]} if old else {}
    newly_stuck = set(stuck) - set(old["stuck"]) if old else set()
    refresh = newly_stuck.union(*(states[k]["weak_prerequisites"] for k in newly_stuck))
    wanted = []
    for step in plan["steps"]:
        before = previous.get(step["skill"], {})
        step.update({k: before.get(k, "") for k in TEXT}, edited=before.get("edited", False),
                    done_by=step["done_by"].isoformat())
        if not step["edited"] and (rewrite or step["skill"] in refresh or not any(step[k] for k in TEXT)):
            wanted.append(step)

    ai_failed = False
    if wanted:
        asked = [dict(skill=s["skill"], name=by_id[s["skill"]]["name"], hours=s["hours"],
                      stuck=s["skill"] in stuck,
                      weak=[by_id[w]["name"] for w in states[s["skill"]]["weak_prerequisites"]]) for s in wanted]
        try:
            if not take(("ai plan text",), AI_PLAN_CALLS):
                raise GenerationError("the site's daily limit of AI study plan calls is reached")
            texts = write_activities(by_id[goal_id]["name"], asked)
        except GenerationError as e:
            current_app.logger.warning("%s", e)
            ai_failed = True
        else:
            for step in wanted:
                step.update(texts.get(step["skill"], {}))
    return dict(plan, finish=plan["finish"].isoformat(), stuck=stuck, ai_failed=ai_failed)


def replace(row, plan):
    """Store a rebuilt plan, keeping any edit saved while the LLM was writing."""
    locked(StudyPlan, row.id)  # reloads row
    mine = {s["skill"]: s for s in row.plan["steps"] if s["edited"]}
    for step in plan["steps"]:
        if step["skill"] in mine:
            step.update({k: mine[step["skill"]][k] for k in TEXT}, edited=True)
    row.plan = plan


def refresh_if_stuck(row, stuck):
    """Regenerate a plan whose learner has become stuck on one of its steps since it was built. stuck: stuck_steps."""
    if set(stuck) - set(row.plan["stuck"]):
        replace(row, build(row.user_id, row.goal_skill_id, row.hours_per_week, row.target_date, old=row.plan))
    elif stuck != row.plan["stuck"]:
        row.plan = dict(row.plan, stuck=stuck)  # no longer stuck: getting stuck again counts as new


def recommended_peer(learner_id, goal, stuck):
    """The best match for a step; a stuck learner is offered someone they haven't learned it from."""
    tried = {s.teacher_id for s in confirmed_sessions(learner_id=learner_id, skill_id=goal.skill_id)} if stuck else ()
    return next((t for t in ranked_teachers(learner_id, goal) if t["teacher_id"] not in tried), None)


def plan_json(row):
    tree, mastery = load_skills()[1], mastery_of(row.user_id)
    goals = {x.skill_id: x for x in LearningGoal.query.filter_by(user_id=row.user_id)}
    steps = []
    for step in row.plan["steps"]:
        skill = step["skill"]
        done = mastery.get(skill, 0.0) >= MASTERED
        state = topic_state(row.user_id, skill, tree, mastery)
        goal = goals.get(skill) or SimpleNamespace(skill_id=skill, target_level=DEFAULT_TARGET_LEVEL)
        steps.append(dict(step, done=done, stuck=state["stuck"], weak_prerequisites=state["weak_prerequisites"],
                          in_goals=skill in goals,
                          peer=None if done else recommended_peer(row.user_id, goal, state["stuck"])))
    stored = {k: row.plan[k] for k in ("total_hours", "finish", "realistic", "needed_hours_per_week", "ai_failed")}
    return dict(stored, id=row.id, outdated=stuck_steps(row.user_id, row.goal_skill_id) != row.plan["stuck"], goal=row.goal_skill_id, hours_per_week=row.hours_per_week,
                target_date=row.target_date.isoformat(), steps=steps)


@bp.get("")
@login_required
def list_plans():
    return jsonify([plan_json(row) for row in plans_of(g.user.id).values()])


@bp.post("/refresh")
@login_required
def refresh_plans():
    """Bring the plans marked "outdated" up to date with where the learner is stuck now. Returns all the plans."""
    for row in plans_of(g.user.id).values():
        refresh_if_stuck(row, stuck_steps(row.user_id, row.goal_skill_id))
        db.session.commit()  # per plan, so no row stays locked while the LLM writes the next one
    return list_plans()


@bp.post("")
@login_required
def make_plan():
    """Create the plan for a goal skill, or regenerate it: {goal, hours_per_week, target_date}."""
    data = json_body()
    goal_id, hours, uid = data.get("goal"), data.get("hours_per_week"), g.user.id
    if not isinstance(goal_id, str) or db.session.get(Skill, goal_id) is None:
        abort(400, "unknown skill")
    if (not isinstance(hours, (int, float)) or isinstance(hours, bool)
            or not MIN_HOURS_PER_WEEK <= hours <= MAX_HOURS_PER_WEEK):
        abort(400, f"hours per week must be from {MIN_HOURS_PER_WEEK} to {MAX_HOURS_PER_WEEK}")
    try:
        target = date.fromisoformat(str(data.get("target_date")))
    except ValueError:
        target = None
    if target is None or target <= today():
        abort(400, "choose a target date after today")
    if mastery_of(uid).get(goal_id, 0.0) >= MASTERED:
        abort(409, "you've mastered this topic: teach it to earn credits")

    limit(("plan", uid), PLAN_BUILDS, "you've made too many study plans: try again later")

    row = plans_of(uid).get(goal_id)
    plan = build(uid, goal_id, hours, target, old=row and row.plan, rewrite=True)
    status = 200 if row else 201
    if row:
        replace(row, plan)
    else:
        row = StudyPlan(user_id=uid, goal_skill_id=goal_id, plan=plan)
        db.session.add(row)
    row.hours_per_week, row.target_date = float(hours), target
    db.session.commit()
    return jsonify(plan_json(row)), status


@bp.put("/<int:plan_id>/steps/<skill_id>")
@login_required
def edit_step(plan_id, skill_id):
    """Save the learner's own activities and revision notes; clearing both hands the step back to the LLM."""
    data = json_body()
    row = locked(StudyPlan, plan_id)
    if row is None or row.user_id != g.user.id:
        abort(404, "no such study plan")
    texts = {k: data.get(k) for k in TEXT}
    if not all(isinstance(v, str) and len(v) <= MAX_STEP_TEXT for v in texts.values()):
        abort(400, f"activities and revision must be text of at most {MAX_STEP_TEXT} characters")
    texts = {k: v.strip() for k, v in texts.items()}
    steps = [dict(s, **texts, edited=any(texts.values())) if s["skill"] == skill_id else s for s in row.plan["steps"]]
    if all(s["skill"] != skill_id for s in steps):
        abort(404, "no such step in this plan")
    row.plan = dict(row.plan, steps=steps)
    db.session.commit()
    return jsonify(plan_json(row))
