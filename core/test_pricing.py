from core.pricing import DEFAULTS, band, price_per_hour, round_half_up


def test_bands_follow_difficulty():
    assert [band(d) for d in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8)] == ["basic"] * 2 + ["intermediate"] * 2 + ["advanced"] * 2


def test_level_times_band_capped_then_discounted():
    assert price_per_hour(DEFAULTS, 1, 0.2) == 200
    assert price_per_hour(DEFAULTS, 2, 0.5) == 375
    assert price_per_hour(DEFAULTS, 2, 0.5, discounted=True) == 338  # 337.5 rounds up
    assert price_per_hour(DEFAULTS, 3, 0.8) == 675
    assert price_per_hour(dict(DEFAULTS, cap=500), 3, 0.8) == 500
    assert price_per_hour(dict(DEFAULTS, cap=500), 3, 0.8, discounted=True) == 450  # off the capped price
    assert round_half_up(375 * 1.5) == 563
