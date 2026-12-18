"""Skill tree rules checked on a small hand-drawn tree.

    python_basics -> pandas --------\
    statistics -------------------> machine_learning
    linear_algebra ----------------/
"""
import json
from pathlib import Path

import pytest

from core.skill_tree import SkillTree

TREE = {
    "python_basics": [],
    "statistics": [],
    "linear_algebra": [],
    "pandas": ["python_basics"],
    "machine_learning": ["pandas", "statistics", "linear_algebra"],
}


def test_order_puts_prerequisites_first():
    order = SkillTree(TREE).order
    assert order.index("python_basics") < order.index("pandas") < order.index("machine_learning")


def test_depth():
    d = SkillTree(TREE).depth()
    assert (d["python_basics"], d["pandas"], d["machine_learning"]) == (0, 1, 2)


def test_readiness_is_weakest_prerequisite():
    tree = SkillTree(TREE)
    mastery = {"pandas": 0.9, "statistics": 0.4, "linear_algebra": 0.7}
    assert tree.readiness("machine_learning", mastery) == 0.4   # statistics is the weakest
    assert tree.readiness("python_basics", mastery) == 1.0      # no prerequisites
    assert tree.readiness("pandas", {}) == 0.0                  # unknown mastery counts as 0


def test_missing_lists_unmastered_direct_prerequisites():
    tree = SkillTree(TREE)
    mastery = {"pandas": 0.9, "statistics": 0.85, "linear_algebra": 0.84}
    assert tree.missing("machine_learning", mastery) == ["linear_algebra"]  # 0.85 counts as mastered


def test_learning_path_skips_mastered_branches():
    tree = SkillTree(TREE)
    path = tree.learning_path("machine_learning", {"pandas": 0.9, "statistics": 0.2})
    # pandas is mastered, so python_basics beneath it is not needed either
    assert set(path) == {"statistics", "linear_algebra", "machine_learning"}
    assert path[-1] == "machine_learning"
    assert tree.learning_path("pandas", {"pandas": 0.95}) == []


def test_rejects_loops_and_unknown_prerequisites():
    with pytest.raises(ValueError, match="loop"):
        SkillTree({"a": ["b"], "b": ["a"]})
    with pytest.raises(ValueError, match="unknown"):
        SkillTree({"a": ["ghost"]})


def test_seed_skill_file_is_a_valid_tree():
    skills = json.loads((Path(__file__).parent.parent / "synthetic" / "skills.json").read_text())
    tree = SkillTree({s["id"]: s["prereqs"] for s in skills})
    # deepest chain: python_basics(0) -> pandas(1) -> machine_learning(2) -> deep_learning(3) -> nlp(4)
    assert tree.depth()["nlp"] == 4
