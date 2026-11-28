from datetime import datetime, timezone

import pytest

from ai_usage_pace import cli


NOW = datetime(2025, 1, 2, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("reset", ["2025-01-02T04:00:00Z", "2025-01-02T04:00:00"])
def test_ahead_of_pace_is_used_share_minus_elapsed_share(reset):
    window = cli.Window("Session", 45, resets_at=reset, window_seconds=18_000)

    # Two hours elapsed out of five; 45% used puts the window 5 points ahead.
    assert cli.ahead_of_pace(window, NOW) == pytest.approx(0.05)


@pytest.mark.parametrize(
    ("length", "reset"),
    [(None, "2025-01-02T04:00:00Z"), (18_000, None), (18_000, "not a timestamp")],
    ids=["no-length", "no-reset", "bad-reset"],
)
def test_ahead_of_pace_needs_both_length_and_valid_reset(length, reset):
    window = cli.Window("Session", 45, resets_at=reset, window_seconds=length)

    assert cli.ahead_of_pace(window, NOW) is None


@pytest.mark.parametrize(
    ("percent", "ahead", "expected"),
    [(100, -0.01, "danger"), (25, 0.1, "danger"), (25, 0.0999, "warn"),
     (25, 0, "ok"), (25, -0.01, "ok")],
)
def test_level_prefers_pace_over_provider_severity(percent, ahead, expected):
    window = cli.Window("Session", percent, severity="high")

    assert cli.level(window, ahead) == expected


@pytest.mark.parametrize(
    ("severity", "expected"),
    [("normal", "ok"), ("low", "ok"), ("warning", "warn"),
     ("elevated", "warn"), ("high", "high"), ("critical", "danger")],
)
def test_level_uses_provider_severity_without_pace(severity, expected):
    # 89% would otherwise always be high.
    assert cli.level(cli.Window("Week", 89, severity=severity), None) == expected


@pytest.mark.parametrize(
    ("percent", "expected"),
    [(49.9, "ok"), (50, "warn"), (74.9, "warn"),
     (75, "high"), (89.9, "high"), (90, "danger")],
)
def test_level_uses_percent_thresholds_without_pace_or_severity(percent, expected):
    assert cli.level(cli.Window("Week", percent), None) == expected


@pytest.mark.parametrize(
    ("percent", "remaining", "expected"),
    [
        (28.999999999999996, False, "29% used"),
        (28.999999999999996, True, "71% left"),
        (53.97, False, "53% used"),
        (53.97, True, "47% left"),
    ],
)
def test_amount_text_rounds_away_float_noise_but_floors_real_fractions(percent, remaining, expected):
    assert cli.amount_text(cli.Window("Week", percent, show_remaining=remaining)).plain == expected


def test_amount_text_shows_dollars_left_for_credit_balance():
    balance = cli.Window("Credits", None, used_dollars=12.5, limit_dollars=50, show_remaining=True)

    assert cli.amount_text(balance).plain == "$37.50 left"
