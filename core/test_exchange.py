from core.exchange import cycle_edges, find_cycles, select_cycles


def test_two_and_three_cycles_are_found_but_no_longer_ones():
    swap = {(1, 2): 50, (2, 1): 70}
    triple = {(3, 4): 60, (4, 5): 60, (5, 3): 60}
    four = {(6, 7): 90, (7, 8): 90, (8, 9): 90, (9, 6): 90}
    one_way = {(1, 3): 99}
    assert find_cycles({**swap, **triple, **four, **one_way}) == [(180, [3, 4, 5]), (120, [1, 2])]


def test_greedy_takes_the_best_cycle_first_and_each_member_once():
    scores = {(1, 2): 80, (2, 1): 80, (2, 3): 40, (3, 2): 40}
    assert select_cycles(scores) == [[1, 2]]                       # 160 beats 80; 3 is left out
    assert select_cycles(scores, rejected={frozenset(cycle_edges([1, 2]))}) == [[2, 3]]


def test_greedy_can_block_two_cycles_worth_more_together():
    """The known MVP issue ILP would fix (README "Future scope"): 1-2-3 scores 180 and blocks swaps 1-4 and 2-5 (240 in all)."""
    scores = {(1, 2): 60, (2, 3): 60, (3, 1): 60, (1, 4): 60, (4, 1): 60, (2, 5): 60, (5, 2): 60}
    assert select_cycles(scores) == [[1, 2, 3]]
