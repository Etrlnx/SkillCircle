"""Hand-worked tests for learning gain and the teacher score."""
from core.teaching import learning_gain, teaching_score


def test_learning_gain():
    assert learning_gain([True, False, False, False], [True, True, True, False]) == 0.5   # 3/4 - 1/4
    assert learning_gain([True, True], [False, True]) == -0.5


def test_teaching_score_waits_for_three_sessions():
    assert teaching_score([]) == 0.5
    assert teaching_score([0.8, 0.8]) == 0.5
    assert teaching_score([0.1, 0.2, 0.6]) == (0.1 + 0.2 + 0.6) / 3
