"""Mastery estimate (docs/RULES.md "Assessment"): the share of the skill a student knows, updated after every quiz.

A quiz score, corrected for guesses and slips, averaged with what was known before. Pure logic.
"""
GUESS, SLIP = 0.2, 0.1
PLACEMENT_PRIOR = 0.3   # before the first placement answer
PRIOR_WEIGHT = 1        # that prior counts as much as this many questions
# An earlier estimate counts as much as this many. At 5, a perfect post-quiz either masters the skill or adds at
# least 0.1 to the estimate before it, the least progress the warnings accept.
ESTIMATE_WEIGHT = 5
PREREQ_MARGIN = 0.15    # a skill's mastery can't exceed its weakest prerequisite by more than this


def known_share(answers):
    """The share of the skill that would give this quiz score: 0 at the guess rate, 1 at 1 - SLIP."""
    score = sum(answers) / len(answers)
    return min(1.0, max(0.0, (score - GUESS) / (1 - SLIP - GUESS)))


def grade(p, kind, answers):
    """Mastery after a whole quiz. p: the stored estimate, None if the skill was never assessed.

    A placement measures afresh from the prior; a pre- or post-quiz moves the stored estimate.
    """
    if kind == "placement" or p is None:
        p, weight = PLACEMENT_PRIOR, PRIOR_WEIGHT
    else:
        weight = ESTIMATE_WEIGHT
    return (p * weight + known_share(answers) * len(answers)) / (weight + len(answers))


def grade_part(p, answers, covered):
    """Mastery after a placement that tested only part of a skill. covered: that part, 0 to 1.

    It proves no more than the part, so it only moves an earlier estimate that is higher, and never up.
    """
    fresh = grade(p, "placement", answers)
    if p is None or fresh <= covered:
        return min(fresh, covered)
    return max(covered, min(p, grade(p, "post", answers)))


def apply_cap(raw, tree):
    """Effective mastery: each skill capped at its weakest prerequisite + PREREQ_MARGIN.

    raw: {skill_id: estimate}. The cap is applied when reading, never stored, so improving a
    prerequisite gives the child its full estimate back.
    """
    effective = {}
    for skill in tree.order:  # prerequisites first
        if skill in raw:
            limit = min((effective.get(p, 0.0) + PREREQ_MARGIN for p in tree.prereqs[skill]), default=1.0)
            effective[skill] = min(raw[skill], limit)
    return effective
