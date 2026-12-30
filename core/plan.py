"""Study plan rules (docs/RULES.md "AI tools"): hours for each step, the date to finish it by, and whether the
target date is reachable. SkillTree.learning_path gives the steps, prerequisites first. Pure logic.
"""
import math
from datetime import timedelta

from .credits import expected_hours
from .skill_tree import MASTERED


def half_hours_up(hours):
    """Round up to a half hour, the smallest step a session can be booked in."""
    return math.ceil(round(hours * 2, 6)) / 2


def step_hours(difficulty, mastery):
    """Expected hours for the topic, scaled by the share of the way to mastery still to go."""
    return half_hours_up(expected_hours(difficulty) * max(0.0, 1 - mastery / MASTERED))


def schedule(path, difficulty, mastery, hours_per_week, start, target):
    """The plan's steps with hours and finish-by dates, and whether the last one falls by the target date.

    path: skill ids in study order; difficulty: {skill: 0-1}; mastery: {skill: probability}.
    needed_hours_per_week is None when the target date is not after the start: no pace would do.
    """
    steps, total = [], 0.0
    for skill in path:
        hours = step_hours(difficulty[skill], mastery.get(skill, 0.0))
        total += hours
        days = math.ceil(round(total / hours_per_week * 7, 6))
        steps.append(dict(skill=skill, hours=hours, done_by=start + timedelta(days=days)))
    finish = steps[-1]["done_by"] if steps else start
    weeks = (target - start).days / 7
    return dict(steps=steps, total_hours=total, finish=finish, realistic=finish <= target,
                needed_hours_per_week=half_hours_up(total / weeks) if weeks > 0 else None)
