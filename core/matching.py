"""Matching rules (M7, docs/RULES.md "Matching (rule-based)"): hard filters, factors, score and reasons.

Pure logic. A factor left out of the dict is dropped and the other weights are rescaled, so the
score stays 0-100 (the synthetic evaluation uses this to measure what the teaching score adds).
"""
from datetime import timedelta

from core.credits import expected_hours
from core.skill_tree import MASTERED

MIN_GAP = 0.2            # the teacher must be at least this far ahead of the learner
TARGET_GAP = 0.3         # "one step ahead" scores highest
MAX_GAP = 1.0            # level fit reaches 0 only here: most beginners are 0.6 or more behind every teacher
BEGINNER_SHARE = 0.3     # a learner is a beginner under this share of the topic's expected hours
TARGET_MASTERY = {3: 0.6, 4: 0.75, 5: 0.9}  # goal target level -> mastery
NO_HISTORY_TEACHING = 0.5  # teaching factor before there is a score: the same as a gain of zero
MIN_RATINGS = 3          # a teacher's average rating is shown and counted only from this many
DAY_STARTS = 4           # a day in the availability grid runs from 04:00 to 04:00 the next morning
ONLINE_ONLY = (20, 6)    # no meeting in person from 20:00 to 06:00
# factor: (beginner weight, continuing weight)
# ratings outweigh the teaching score because they find good teachers better (synthetic/evaluate_teaching.py)
WEIGHTS = {"teaching": (10, 10), "level_fit": (20, 30), "reliability": (15, 15),
           "availability": (15, 15), "goal_fit": (10, 15), "rating": (30, 15)}


def eligible(teacher_mastery, learner_mastery, teacher_languages, learner_languages):
    """Hard filters on one pair: teacher mastered the skill, far enough ahead, and a shared language."""
    return (teacher_mastery >= MASTERED
            and round(teacher_mastery - learner_mastery, 9) >= MIN_GAP
            and bool(set(teacher_languages) & set(learner_languages)))


def is_beginner(hours, difficulty):
    """Whether the learner's hours in a topic are under 30% of its expected hours."""
    return hours < BEGINNER_SHARE * expected_hours(difficulty)


def teaching_factor(gain, scored):
    """Average learning gain (-1 to 1) moved onto 0-1; NO_HISTORY_TEACHING until the teacher is scored.

    core/teaching.py reports 0.5 for an unscored teacher, which as a gain would beat nearly everyone.
    """
    return (gain + 1) / 2 if scored else NO_HISTORY_TEACHING


def rating_factor(ratings):
    """Average 1-5 rating moved onto 0-1; 0.5 (a middling 3) until there are MIN_RATINGS."""
    return (sum(ratings) / len(ratings) - 1) / 4 if len(ratings) >= MIN_RATINGS else 0.5


def level_fit(teacher_mastery, learner_mastery):
    """1 at a mastery gap of 0.3, falling to 0 at a gap of 0 or 1."""
    gap = teacher_mastery - learner_mastery
    return max(0.0, gap / TARGET_GAP if gap < TARGET_GAP else (MAX_GAP - gap) / (MAX_GAP - TARGET_GAP))


def reliability(attended, total):
    """Teacher's share of sessions attended; 1.0 with no sessions yet (nothing missed)."""
    return attended / total if total else 1.0


def slot_of(moment):
    """The (day, hour) of the availability grid that this local time falls in.

    day 0 is Monday; hour is when the half-hour slot starts, so 9.5 is 09:30. 00:00 to 04:00 belongs to the day before.
    """
    return (moment - timedelta(hours=DAY_STARTS)).weekday(), moment.hour + (0.5 if moment.minute >= 30 else 0)


def free_hour(day, hour):
    """The two half-hour slots of one free hour that starts at this time of the grid."""
    return {(day, hour), (day, (hour + 0.5) % 24)}


def slots_covered(starts_at, hours):
    """Every slot a session starting at this local time runs into."""
    at = starts_at.replace(minute=30 if starts_at.minute >= 30 else 0, second=0, microsecond=0)
    end = starts_at + timedelta(hours=hours)
    slots = set()
    while at < end:
        slots.add(slot_of(at))
        at += timedelta(minutes=30)
    return slots


def online_only(slots):
    """Whether any of these slots is at night, when people may only meet online."""
    first, end = ONLINE_ONLY
    return any(hour >= first or hour < end for _, hour in slots)


def availability_overlap(learner_slots, teacher_slots):
    """Shared free slots / learner's free slots; 0 if the learner listed none."""
    if not learner_slots:
        return 0.0
    return len(set(learner_slots) & set(teacher_slots)) / len(set(learner_slots))


def goal_fit(teacher_mastery, target_level):
    """1 if the teacher's mastery reaches the learner's target level, else 0."""
    return 1.0 if teacher_mastery >= TARGET_MASTERY[target_level] else 0.0


def _weighted(factors, beginner):
    """Each factor's points before rescaling: weight x value."""
    return {name: WEIGHTS[name][0 if beginner else 1] * value for name, value in factors.items()}


def match_score(factors, beginner):
    """Weighted average of the factors (each 0-1), as 0-100."""
    total = sum(WEIGHTS[name][0 if beginner else 1] for name in factors)
    return 100 * sum(_weighted(factors, beginner).values()) / total


def top_reasons(factors, beginner, count=2):
    """"Why this match": the factors that added the most points, at most `count`, none that added nothing."""
    points = _weighted(factors, beginner)
    return [name for name in sorted(points, key=points.get, reverse=True) if points[name] > 0][:count]
