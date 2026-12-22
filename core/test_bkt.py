"""BKT and the prerequisite cap, checked with hand-worked numbers."""
from core.bkt import apply_cap, update
from core.skill_tree import SkillTree


def test_correct_answer_by_hand():
    # known = 0.3x0.9 / (0.3x0.9 + 0.7x0.2) = 0.27/0.41 = 0.65854; then + 0.34146 x 0.15
    assert abs(update(0.3, True) - 0.70976) < 1e-5


def test_wrong_answer_by_hand():
    # known = 0.3x0.1 / (0.3x0.1 + 0.7x0.8) = 0.03/0.59 = 0.05085; then + 0.94915 x 0.15
    assert abs(update(0.3, False) - 0.19322) < 1e-5


def test_prerequisite_cap_follows_the_chain():
    tree = SkillTree({"a": [], "b": ["a"], "c": ["b"]})
    assert apply_cap({"a": 0.5, "b": 0.9, "c": 0.9}, tree) == {"a": 0.5, "b": 0.65, "c": 0.8}
    assert apply_cap({"b": 0.9}, tree) == {"b": 0.15}              # prerequisite never assessed
    assert apply_cap({"a": 0.9, "b": 0.9}, tree)["b"] == 0.9       # raw estimate comes back
