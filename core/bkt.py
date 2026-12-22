"""Bayesian Knowledge Tracing with fixed parameters (README "Assessment").

mastery = P(student knows the skill), updated after every answer. Pure logic.
"""
LEARN, GUESS, SLIP = 0.15, 0.2, 0.1
PLACEMENT_PRIOR = 0.3   # before the first placement answer
PREREQ_MARGIN = 0.15    # a skill's mastery can't exceed its weakest prerequisite by more than this


def update(p, correct):
    """One BKT step: Bayes on the answer, then the chance the student learned from it."""
    if correct:
        known = p * (1 - SLIP) / (p * (1 - SLIP) + (1 - p) * GUESS)
    else:
        known = p * SLIP / (p * SLIP + (1 - p) * (1 - GUESS))
    return known + (1 - known) * LEARN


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
