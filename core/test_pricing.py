from core.pricing import DEFAULTS, band, price_per_hour, round_half_up


def test_bands_follow_difficulty():
    assert [band(d) for d in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8)] == ["basic"] * 2 + ["intermediate"] * 2 + ["advanced"] * 2


def test_level_times_band_capped_then_discounted():
    assert price_per_hour(DEFAULTS, 1, 0.2) == 10
    assert price_per_hour(DEFAULTS, 2, 0.5) == 16                    # 13 x 1.25 = 16.25
    assert price_per_hour(DEFAULTS, 2, 0.5, discounted=True) == 15   # 14.625 rounds up
    assert price_per_hour(DEFAULTS, 3, 0.8) == 25                    # 20 x 1.5 = 30, capped
    assert price_per_hour(dict(DEFAULTS, cap=20), 3, 0.8) == 20
    assert price_per_hour(dict(DEFAULTS, cap=20), 3, 0.8, discounted=True) == 18  # off the capped price
    assert round_half_up(375 * 1.5) == 563
