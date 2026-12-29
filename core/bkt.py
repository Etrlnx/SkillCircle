"""Bayesian Knowledge Tracing with fixed parameters (README "Assessment").

mastery = P(student knows the skill), updated after every quiz. Pure logic.
"""
LEARN, GUESS, SLIP = 0.15, 0.2, 0.1
PLACEMENT_PRIOR = 0.3   # before the first placement answer
PREREQ_MARGIN = 0.15    # a skill's mastery can't exceed its weakest prerequisite by more than this
PRIOR_CEILING = 0.99    # no earlier result is so sure that a later quiz can't move it


def observe(p, correct):
    """Bayes on one answer."""
    if correct:
        return p * (1 - SLIP) / (p * (1 - SLIP) + (1 - p) * GUESS)
    return p * SLIP / (p * SLIP + (1 - p) * (1 - GUESS))


def grade(p, kind, answers):
    """Mastery after a whole quiz. p: the stored estimate, None if the skill was never assessed.

    Nobody learns between two questions of a quiz that shows no answers, so the learning step is not applied
    per answer: the order of the answers doesn't matter. A placement measures afresh from the prior; a pre- or
    post-quiz starts from the stored estimate after one learning step, for what happened since.
    """
    if kind == "placement" or p is None:
        p = PLACEMENT_PRIOR
    else:
        p = min(p + (1 - p) * LEARN, PRIOR_CEILING)
    for correct in answers:
        p = observe(p, correct)
    return p


def apply_cap(raw, tree):
    """Effective mastery: each skill capped at its weakest prerequisite + PREREQ_MARGIN.

    raw: {skill_id: BKT estimate}. The cap is applied when reading, never stored, so improving a
    prerequisite gives the child its full estimate back.
    """
    effective = {}
    for skill in tree.order:  # prerequisites first
        if skill in raw:
            limit = min((effective.get(p, 0.0) + PREREQ_MARGIN for p in tree.prereqs[skill]), default=1.0)
            effective[skill] = min(raw[skill], limit)
    return effective
