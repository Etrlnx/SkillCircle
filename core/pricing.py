"""Tiered pricing for sessions with a teacher account (docs/RULES.md "Pricing"). Pure logic; amounts are whole credits.

price per hour = rate for the teacher's level x multiplier for the course band, no more than the cap, less the
prerequisite discount. Quiz scores play no part.
"""
LEVELS = (1, 2, 3)
BANDS = ("basic", "intermediate", "advanced")
# placeholders until the reviewer names the qualifications and rates: an admin changes them in the app
# rates: a 1-to-1 session, per level; group_rates: one seat of a group session, per level
DEFAULTS = dict(rates=[10, 13, 20], group_rates=[2, 3, 4],
                multipliers=dict(basic=1.0, intermediate=1.25, advanced=1.5), cap=25, discount=10, discount_on=True)


def band(difficulty):
    """The course band of a skill's difficulty (0 to 1)."""
    return "basic" if difficulty < 0.4 else "intermediate" if difficulty < 0.6 else "advanced"


def round_half_up(amount):
    return int(amount + 0.5)


def price_per_hour(settings, level, difficulty, discounted=False):
    full = min(settings["rates"][level - 1] * settings["multipliers"][band(difficulty)], settings["cap"])
    return round_half_up(full * (100 - settings["discount"]) / 100 if discounted else full)
