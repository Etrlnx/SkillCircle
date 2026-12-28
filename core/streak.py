"""Activity streak: weeks in a row with at least one session, taught or learned."""


def week_of(day):
    return (day.toordinal() - 1) // 7  # Monday to Sunday


def weekly_streak(session_days, today):
    """(weeks in a row, whether this week is done). A week that isn't over yet doesn't break the streak."""
    weeks = {week_of(d) for d in session_days}
    this_week = week_of(today)
    week = this_week if this_week in weeks else this_week - 1
    length = 0
    while week in weeks:
        length, week = length + 1, week - 1
    return length, this_week in weeks
