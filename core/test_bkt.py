"""BKT and the prerequisite cap, checked with hand-worked numbers."""
from core.bkt import apply_cap, grade
from core.skill_tree import SkillTree


def test_one_answer_by_hand():
    # right: 0.3x0.9 / (0.3x0.9 + 0.7x0.2) = 0.27/0.41; wrong: 0.3x0.1 / (0.3x0.1 + 0.7x0.8) = 0.03/0.59
    assert abs(grade(None, "placement", [True]) - 0.27 / 0.41) < 1e-9
    assert abs(grade(None, "placement", [False]) - 0.03 / 0.59) < 1e-9


def test_order_does_not_matter_and_two_of_ten_is_not_mastery():
    late = grade(None, "placement", [False] * 8 + [True] * 2)
    assert abs(late - grade(None, "placement", [True] * 2 + [False] * 8)) < 1e-12 and late < 0.001
    assert grade(None, "placement", [True] * 6 + [False] * 4) < 0.85 < grade(None, "placement", [True] * 7 + [False] * 3)


def test_a_session_quiz_builds_on_the_estimate_and_a_placement_does_not():
    # 0.5 + 0.5x0.15 = 0.575, then one right answer: 0.5175 / (0.5175 + 0.425x0.2)
    assert abs(grade(0.5, "post", [True]) - 0.5175 / 0.6025) < 1e-9
    assert grade(0.999, "placement", [False]) == grade(None, "placement", [False])
    assert grade(1.0, "post", [False] * 3) < 0.85   # capped at 0.99, so evidence still counts
    assert grade(0.0001, "post", [True] * 5) > 0.85  # and a poor start can be recovered from


def test_prerequisite_cap_follows_the_chain():
    tree = SkillTree({"a": [], "b": ["a"], "c": ["b"]})
    assert apply_cap({"a": 0.5, "b": 0.9, "c": 0.9}, tree) == {"a": 0.5, "b": 0.65, "c": 0.8}
    assert apply_cap({"b": 0.9}, tree) == {"b": 0.15}              # prerequisite never assessed
    assert apply_cap({"a": 0.9, "b": 0.9}, tree)["b"] == 0.9       # raw estimate comes back
