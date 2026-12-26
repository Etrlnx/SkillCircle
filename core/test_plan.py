"""Hand-worked study plan numbers."""
from datetime import date

from core.plan import schedule, step_hours
from core.skill_tree import SkillTree

DIFFICULTY = {"python": 0.2, "pandas": 0.4}   # expected hours 4 + 16 x d: 7.2 and 10.4
START = date(2026, 1, 1)


def test_hours_shrink_with_mastery_and_round_up_to_half_hours():
    assert step_hours(0.2, 0.0) == 7.5        # all of 7.2
    assert step_hours(0.4, 0.17) == 8.5       # 0.17 is a fifth of 0.85: 10.4 x 0.8 = 8.32
    assert step_hours(0.4, 0.425) == 5.5      # half way: 5.2
    assert step_hours(0.4, 0.84) == 0.5       # almost there still takes a session


def test_steps_are_ordered_prerequisites_first_and_dated_in_turn():
    path = SkillTree({"pandas": ["python"], "python": []}).learning_path("pandas", {})
    plan = schedule(path, DIFFICULTY, {}, 6, START, date(2026, 2, 1))
    assert [(s["skill"], s["hours"]) for s in plan["steps"]] == [("python", 7.5), ("pandas", 10.5)]
    # at 6 h a week: 7.5 h take 8.75 -> 9 days; all 18 h take 21 days
    assert [s["done_by"] for s in plan["steps"]] == [date(2026, 1, 10), date(2026, 1, 22)]
    assert plan["total_hours"] == 18 and plan["finish"] == date(2026, 1, 22) and plan["realistic"]


def test_a_target_date_too_soon_says_how_many_hours_a_week_it_needs():
    plan = schedule(["python", "pandas"], DIFFICULTY, {}, 6, START, date(2026, 1, 15))
    assert not plan["realistic"]
    assert plan["needed_hours_per_week"] == 9          # 18 h in 2 weeks
    on_time = schedule(["python", "pandas"], DIFFICULTY, {}, 9, START, date(2026, 1, 15))
    assert on_time["realistic"] and on_time["finish"] == date(2026, 1, 15)


def test_a_target_date_already_past_has_no_pace_that_would_do():
    plan = schedule(["python"], DIFFICULTY, {}, 6, START, START)
    assert not plan["realistic"] and plan["needed_hours_per_week"] is None
