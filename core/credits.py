"""Credit rules for SkillCircle (README "Credits and learning hours").

Credits are currency: earned by teaching, spent on learning. They say nothing about skill;
that is the teaching score. This module is pure logic with no database, so the app (M5) and
the synthetic replay use the same rules.
"""
from collections import defaultdict
from dataclasses import dataclass, field

STARTER_CREDITS = 3.0
SPEND_PER_HOUR = 1.0
WEEKLY_EARN_CAP = 10.0
LOOP_BONUS = 0.25            # teacher learned this topic on SkillCircle
MULTIPLIER_MIN, MULTIPLIER_MAX = 0.75, 1.5
SAME_PAIR_FREE_SESSIONS = 3  # the 4th session in the window earns half
SAME_PAIR_WINDOW_DAYS = 30
NO_SHOW_PENALTY = 1.0
NEUTRAL_RATING = 3           # used when a learner leaves no rating

STATUSES = {"completed", "no_show_learner", "no_show_teacher", "no_show_both", "unscheduled"}


def multiplier(rating, learned_here):
    """Earning multiplier from the review rating (1-5), capped to 0.75-1.5.

    rating 1 -> 0.75, rating 3 -> 1.0, rating 5 -> 1.25; +0.25 loop bonus if the teacher
    learned the topic on the platform. The cap stops traded 5-star reviews from farming credits.
    """
    rating = NEUTRAL_RATING if rating is None else rating
    raw = 0.75 + 0.5 * (rating - 1) / 4 + (LOOP_BONUS if learned_here else 0.0)
    return min(MULTIPLIER_MAX, max(MULTIPLIER_MIN, raw))


@dataclass
class Session:
    """One booked session, as the ledger sees it."""
    day: int
    learner: int
    teacher: int
    hours: float
    status: str
    confirmed: bool = False     # both people confirmed the hours
    has_quizzes: bool = False   # pre- and post-quiz were taken
    rating: int | None = None
    learned_here: bool = False  # teacher learned this skill on SkillCircle


@dataclass
class Ledger:
    """Append-only credit ledger. Balances are derived from entries, never edited directly."""
    entries: list = field(default_factory=list)
    balance: dict = field(default_factory=lambda: defaultdict(float))
    _earned_in_week: dict = field(default_factory=lambda: defaultdict(float))
    _pair_days: dict = field(default_factory=lambda: defaultdict(list))

    def _post(self, day, student, amount, reason):
        self.entries.append(dict(day=day, student=student, amount=amount, reason=reason))
        self.balance[student] += amount

    def open_account(self, student, day=0):
        """Give a new student starter credits so they can book their first sessions."""
        self._post(day, student, STARTER_CREDITS, "starter")

    def can_afford(self, student, hours):
        return self.balance[student] >= hours * SPEND_PER_HOUR

    def apply(self, s: Session):
        """Settle one session and return what happened.

        Outcomes: "settled", "penalised", "not_eligible" (unconfirmed or no quizzes: nothing
        moves), "blocked" (learner can't afford it; the app would refuse the booking),
        "ignored" (never scheduled).
        """
        assert s.status in STATUSES, f"unknown status {s.status}"
        if s.status == "unscheduled":
            return "ignored"
        if s.status != "completed":
            if s.status in ("no_show_learner", "no_show_both"):
                self._post(s.day, s.learner, -NO_SHOW_PENALTY, "no_show")
            if s.status in ("no_show_teacher", "no_show_both"):
                self._post(s.day, s.teacher, -NO_SHOW_PENALTY, "no_show")
            return "penalised"  # the learner was never charged, so the refund is implicit
        if not (s.confirmed and s.has_quizzes):
            return "not_eligible"
        if not self.can_afford(s.learner, s.hours):
            return "blocked"

        self._post(s.day, s.learner, -s.hours * SPEND_PER_HOUR, "learn")

        pair = (s.teacher, s.learner)
        recent = [d for d in self._pair_days[pair] if s.day - d < SAME_PAIR_WINDOW_DAYS]
        mult = multiplier(s.rating, s.learned_here)
        if len(recent) >= SAME_PAIR_FREE_SESSIONS:
            mult *= 0.5
        self._pair_days[pair] = recent + [s.day]

        week_key = (s.teacher, s.day // 7)
        room = max(0.0, WEEKLY_EARN_CAP - self._earned_in_week[week_key])
        earned = min(s.hours * mult, room)
        self._earned_in_week[week_key] += earned
        if earned > 0:
            self._post(s.day, s.teacher, earned, "teach")
        return "settled"


def gini(values):
    """Gini coefficient of non-negative values: 0 = everyone equal, 1 = one person has everything."""
    xs = sorted(max(0.0, v) for v in values)
    n, total = len(xs), sum(xs)
    if n == 0 or total == 0:
        return 0.0
    weighted = sum((i + 1) * x for i, x in enumerate(xs))
    return (2 * weighted) / (n * total) - (n + 1) / n
