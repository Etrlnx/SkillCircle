"""Credit rules checked with hand-worked numbers (docs/RULES.md "Credits and learning hours")."""
from core.credits import (Ledger, Session, expected_hours, gini, is_stuck, multiplier, swap_is_free,
                          warning_sessions)


def completed(day=0, learner=1, teacher=2, hours=1.0, rating=3, learned_here=False):
    return Session(day=day, learner=learner, teacher=teacher, hours=hours, status="completed",
                   confirmed=True, has_quizzes=True, rating=rating, learned_here=learned_here)


def fresh_ledger(*students):
    ledger = Ledger()
    for s in students:
        ledger.open_account(s)
    return ledger


def test_multiplier_by_hand():
    assert multiplier(1, False) == 0.75          # 0.75 + 0.5*0/4
    assert multiplier(3, False) == 1.0           # 0.75 + 0.5*2/4
    assert multiplier(5, False) == 1.25          # 0.75 + 0.5*4/4
    assert multiplier(5, True) == 1.5            # 1.25 + 0.25 loop bonus, at the cap
    assert multiplier(None, False) == 1.0        # no rating -> neutral 3


def test_settled_session_moves_credits():
    ledger = fresh_ledger(1, 2)                  # both start with 3
    assert ledger.apply(completed(hours=2.0, rating=5)) == "settled"
    assert ledger.balance[1] == 1.0              # 3 - 2 h x 1
    assert ledger.balance[2] == 5.5              # 3 + 2 h x 1.25


def test_unconfirmed_or_unquizzed_moves_nothing():
    ledger = fresh_ledger(1, 2)
    s = completed()
    s.confirmed = False
    assert ledger.apply(s) == "not_eligible"
    s.confirmed, s.has_quizzes = True, False
    assert ledger.apply(s) == "not_eligible"
    assert ledger.balance[1] == ledger.balance[2] == 3.0


def test_blocked_when_learner_cannot_afford():
    ledger = fresh_ledger(1, 2)
    assert ledger.apply(completed(hours=2.0)) == "settled"   # learner 3 -> 1
    assert ledger.apply(completed(hours=1.5)) == "blocked"   # needs 1.5, has 1
    assert ledger.balance[1] == 1.0


def test_no_show_penalises_only_the_absent():
    ledger = fresh_ledger(1, 2)
    ledger.apply(Session(day=0, learner=1, teacher=2, hours=1, status="no_show_teacher"))
    assert (ledger.balance[1], ledger.balance[2]) == (3.0, 2.0)
    ledger.apply(Session(day=1, learner=1, teacher=2, hours=1, status="no_show_both"))
    assert (ledger.balance[1], ledger.balance[2]) == (2.0, 1.0)
    assert ledger.apply(Session(day=2, learner=1, teacher=2, hours=1, status="unscheduled")) == "ignored"


def test_same_pair_fourth_session_earns_half():
    ledger = fresh_ledger(1, 2)
    ledger.balance[1] = 100                      # learner can afford everything
    for day in (0, 5, 10):
        ledger.apply(completed(day=day))         # 3 x 1.0 earned
    assert ledger.balance[2] == 6.0
    ledger.apply(completed(day=15))              # 4th within 30 days -> 0.5
    assert ledger.balance[2] == 6.5
    ledger.apply(completed(day=40))              # only day 15 is within 30 days -> full again
    assert ledger.balance[2] == 7.5


def test_weekly_earning_cap():
    ledger = Ledger()
    for learner in range(10, 16):                # 6 different learners, so no same-pair halving
        ledger.balance[learner] = 10
        ledger.apply(completed(day=1, learner=learner, teacher=2, hours=2.0, rating=5))
    # 6 x 2 h x 1.25 = 15 would be earned; the cap allows 10 in week 0
    assert ledger.balance[2] == 10.0
    ledger.apply(completed(day=8, learner=10, teacher=2, hours=1.0))  # new week, cap resets
    assert ledger.balance[2] == 11.0


def test_balance_equals_sum_of_entries():
    ledger = fresh_ledger(1, 2, 3)
    ledger.apply(completed(learner=1, teacher=2))
    ledger.apply(Session(day=1, learner=3, teacher=2, hours=1, status="no_show_learner"))
    for student in (1, 2, 3):
        assert ledger.balance[student] == sum(e["amount"] for e in ledger.entries if e["student"] == student)


def test_gini():
    assert gini([5, 5, 5, 5]) == 0.0
    assert abs(gini([0, 0, 0, 12]) - 0.75) < 1e-9  # one of four holds everything: (n-1)/n
    assert gini([-3, 0]) == 0.0                      # negatives count as 0


def test_expected_hours_by_hand():
    assert expected_hours(0.25) == 8.0   # 4 + 16 x 0.25
    assert expected_hours(1.0) == 20.0


def test_stuck_needs_hours_three_sessions_and_little_rise():
    flat = [(0.30, 0.32), (0.32, 0.35), (0.35, 0.39)]          # rose 0.09
    assert is_stuck(8, 0.25, flat)
    assert not is_stuck(7.5, 0.25, flat)                       # expected hours (8) not used up
    assert not is_stuck(8, 0.25, flat[:2])                     # only two sessions
    assert not is_stuck(8, 0.25, flat[:2] + [(0.35, 0.40)])    # rose exactly 0.1
    assert is_stuck(8, 0.25, [(0.0, 0.3)] + flat)              # only the last three count


def test_restored_ledger_continues_the_rules():
    ledger = Ledger()
    ledger.restore({1: 10, 2: 0}, {(2, 0): 9.0}, {(2, 1): [0, 1, 2]})
    assert ledger.apply(completed(day=3, hours=2.0)) == "settled"
    assert ledger.balance[2] == 1.0      # 2 h x 1.0 halved = 1, which just fits under the weekly cap


def test_swap_sessions_move_no_credits_but_no_shows_still_cost():
    ledger = Ledger()
    s = Session(day=0, learner=1, teacher=2, hours=2, status="completed", confirmed=True, has_quizzes=True, swap=True)
    assert ledger.apply(s) == "settled"               # the learner has no credits and doesn't need any
    assert ledger.balance[1] == 0 and ledger.balance[2] == 0
    ledger.apply(Session(day=1, learner=1, teacher=2, hours=1, status="no_show_teacher", swap=True))
    assert ledger.balance[2] == -1


def test_swap_is_free_until_the_learner_is_four_hours_ahead():
    assert swap_is_free(received=0, given=0, hours=4)          # 4 ahead: still free
    assert not swap_is_free(received=4, given=0, hours=0.5)    # 4.5 ahead
    assert swap_is_free(received=4, given=1.5, hours=1.5)      # taught 1.5 h back: exactly 4 ahead
    assert not swap_is_free(received=4, given=1.5, hours=2)


def test_warnings_start_after_the_expected_hours():
    history = [(1, 4, 0.0), (2, 4, 0.05), (3, 0, 0.0), (4, 2, 0.1), (5, 2, None), (6, 2, -0.2)]
    # 8 expected: sessions 1 and 2 are inside them; 3 is a no-show, 4 improved enough, 5 is not judged yet
    assert warning_sessions(history, 8) == [3, 6]


def test_a_teacher_account_is_paid_the_locked_price():
    ledger = fresh_ledger(1, 2)
    paid = completed(hours=1.0, rating=5)
    paid.price = 10
    assert ledger.apply(paid) == "blocked"       # 3 credits don't cover 10
    ledger.balance[1] += 7
    assert ledger.apply(paid) == "settled"
    assert (ledger.balance[1], ledger.balance[2]) == (0, 13)  # no multiplier on the price
