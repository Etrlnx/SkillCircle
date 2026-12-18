"""Credit rules checked with hand-worked numbers (README "Credits and learning hours")."""
from core.credits import Ledger, Session, gini, multiplier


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
