"""The mastery estimate and the prerequisite cap, checked with hand-worked numbers."""
from core.mastery import apply_cap, grade
from core.skill_tree import MASTERED, SkillTree


def quiz(right, asked):
    return [True] * right + [False] * (asked - right)


def placement(right, asked=10):
    return grade(None, "placement", quiz(right, asked))


def test_a_placement_by_hand():
    # 6 of 10: (0.6 - 0.2) / 0.7 = 0.5714 known, then (0.3 x 1 + 0.5714 x 10) / 11
    assert abs(placement(6) - 6.0143 / 11) < 1e-4
    assert placement(0) == placement(2) == 0.3 / 11        # no better than guessing


def test_mastery_rises_gradually_and_takes_nine_of_ten():
    steps = [placement(n + 1) - placement(n) for n in range(2, 9)]
    assert max(steps) < 0.14                               # no single answer decides it
    assert placement(8) < MASTERED < placement(9)
    assert placement(4, 5) < MASTERED < placement(5, 5) and placement(16, 20) < MASTERED < placement(17, 20)


def test_a_session_quiz_moves_the_estimate_and_a_placement_replaces_it():
    assert abs(grade(0.5, "post", quiz(5, 5)) - 0.75) < 1e-9           # (0.5 x 5 + 1 x 5) / 10
    assert grade(0.99, "placement", quiz(3, 10)) == placement(3)
    assert grade(1.0, "post", quiz(0, 5)) == 0.5                       # evidence always counts


def test_a_perfect_post_quiz_masters_the_skill_or_adds_a_tenth():
    for p in (n / 100 for n in range(int(MASTERED * 100))):
        after = grade(p, "post", quiz(5, 5))
        assert after >= MASTERED or after - p >= 0.1


def test_prerequisite_cap_follows_the_chain():
    tree = SkillTree({"a": [], "b": ["a"], "c": ["b"]})
    assert apply_cap({"a": 0.5, "b": 0.9, "c": 0.9}, tree) == {"a": 0.5, "b": 0.65, "c": 0.8}
    assert apply_cap({"b": 0.9}, tree) == {"b": 0.15}              # prerequisite never assessed
    assert apply_cap({"a": 0.9, "b": 0.9}, tree)["b"] == 0.9       # raw estimate comes back
