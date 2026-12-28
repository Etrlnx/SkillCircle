from datetime import date, timedelta

from core.streak import weekly_streak

MONDAY = date(2026, 1, 5)


def test_weekly_streak():
    weeks_ago = lambda *n: [MONDAY - timedelta(weeks=w) for w in n]
    assert weekly_streak([], MONDAY) == (0, False)
    assert weekly_streak(weeks_ago(0, 0, 1, 2), MONDAY) == (3, True)   # two in a week count once
    assert weekly_streak(weeks_ago(1, 2), MONDAY + timedelta(days=6)) == (2, False)  # still alive on Sunday
    assert weekly_streak(weeks_ago(2, 3), MONDAY) == (0, False)        # a whole week was missed
    assert weekly_streak([MONDAY - timedelta(days=1)], MONDAY) == (1, False)  # Sunday is the week before
