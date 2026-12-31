"""Matching rules with hand-worked numbers, so the score can be checked on paper."""
from datetime import datetime

from core.matching import (availability_overlap, eligible, goal_fit, is_beginner, level_fit, match_score,
                           online_only, reliability, slot_of, slots_covered,
                           teaching_factor, top_reasons, rating_factor)


def close(a, b):
    return abs(a - b) < 0.005


def test_hard_filters():
    english, tamil = {"english"}, {"tamil"}
    assert eligible(0.85, 0.65, english, english)                 # gap exactly 0.2
    assert not eligible(0.85, 0.66, english, english)             # gap 0.19
    assert not eligible(0.84, 0.10, english, english)             # teacher hasn't mastered it
    assert not eligible(0.95, 0.10, english, tamil)               # no shared language
    assert eligible(0.95, 0.10, english | tamil, tamil)


def test_factors():
    assert close(level_fit(0.9, 0.6), 1.0)                        # gap 0.3
    assert close(level_fit(0.85, 0.65), 2 / 3)                    # gap 0.2: 0.2 / 0.3
    assert close(level_fit(0.95, 0.15), 2 / 7)                    # gap 0.8: (1 - 0.8) / 0.7
    assert level_fit(0.9, 0.0) > level_fit(0.99, 0.0) > 0         # still tells teachers apart for a beginner
    assert level_fit(1.0, 0.0) == level_fit(0.9, 0.9) == 0.0
    assert reliability(3, 4) == 0.75 and reliability(0, 0) == 1.0
    slots = {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert availability_overlap(slots, {(0, 0), (1, 1), (6, 2)}) == 0.5    # 2 of the learner's 4
    assert availability_overlap(set(), slots) == 0.0
    assert goal_fit(0.95, 5) == 1.0 and goal_fit(0.88, 5) == 0.0 and goal_fit(0.88, 4) == 1.0


def test_beginner_is_under_30_percent_of_expected_hours():
    # difficulty 0.4: expected 4 + 16 x 0.4 = 10.4 h, 30% = 3.12 h
    assert is_beginner(3.0, 0.4)
    assert not is_beginner(3.5, 0.4)


def test_teaching_factor_and_weights():
    assert close(teaching_factor(0.2, True), 0.6) and teaching_factor(-1, True) == 0.0
    assert teaching_factor(0.5, False) == 0.5                     # 0.5 is only core/teaching.py's placeholder
    factors = dict(teaching=0.6, level_fit=2 / 3, reliability=0.75, availability=0.5, goal_fit=1.0)
    # beginner: (10 x .6 + 42.083) / 70; continuing: (10 x .6 + 53.75) / 85
    assert close(match_score(factors, beginner=True), 68.69)
    assert close(match_score(factors, beginner=False), 70.29)
    rated = dict(factors, rating=0.75)
    # beginner: (48.083 + 30 x .75) / 100
    assert close(match_score(rated, beginner=True), 70.58)
    assert top_reasons(rated, beginner=True) == ["rating", "level_fit"]            # 22.5, 13.33


def test_score_and_reasons():
    factors = dict(level_fit=2 / 3, reliability=0.75, availability=0.5, goal_fit=1.0)
    # beginner: (20 x 2/3 + 15 x .75 + 15 x .5 + 10 x 1) / 60 = 42.083 / 60
    assert close(match_score(factors, beginner=True), 70.14)
    assert top_reasons(factors, beginner=True) == ["level_fit", "reliability"]     # 13.33, 11.25
    # continuing: (30 x 2/3 + 15 x .75 + 15 x .5 + 15 x 1) / 75 = 53.75 / 75
    assert close(match_score(factors, beginner=False), 71.67)
    assert top_reasons(factors, beginner=False) == ["level_fit", "goal_fit"]       # 20, 15
    none = dict.fromkeys(factors, 0.0)
    assert match_score(none, True) == 0 and top_reasons(none, True) == []


def test_slot_of_a_start_time():
    monday = lambda hour, minute=0: slot_of(datetime(2026, 1, 5, hour, minute))
    assert monday(4) == (0, 4) and monday(11, 30) == (0, 11.5) and monday(23) == (0, 23)
    assert slot_of(datetime(2026, 1, 6, 0)) == (0, 0)           # just after midnight is still Monday evening
    assert slot_of(datetime(2026, 1, 6, 3, 30)) == (0, 3.5)
    assert slot_of(datetime(2026, 1, 6, 4)) == (1, 4)           # Tuesday starts
    assert slot_of(datetime(2026, 1, 5, 2)) == (6, 2)           # early Monday belongs to Sunday


def test_every_hour_a_session_runs_into_is_a_slot_and_night_is_online_only():
    monday = lambda hour, minute=0: datetime(2026, 1, 5, hour, minute)
    assert slots_covered(monday(10), 1) == {(0, 10), (0, 10.5)}
    assert slots_covered(monday(10, 30), 1) == {(0, 10.5), (0, 11)}
    assert slots_covered(monday(23), 2) == {(0, 23), (0, 23.5), (0, 0), (0, 0.5)}    # over midnight
    assert slots_covered(monday(3, 30), 1) == {(6, 3.5), (0, 4)}  # over 04:00, into the next day
    night = lambda hour, minute, hours: online_only(slots_covered(monday(hour, minute), hours))
    assert not night(19, 0, 1) and not night(6, 0, 1)           # ending at 20:00, starting at 06:00
    assert night(19, 30, 1) and night(20, 0, 0.5) and night(5, 30, 1) and night(1, 0, 1)


def test_a_rating_counts_only_from_three():
    assert rating_factor([]) == rating_factor([5, 5]) == 0.5
    assert close(rating_factor([5, 4, 3]), 0.75)
