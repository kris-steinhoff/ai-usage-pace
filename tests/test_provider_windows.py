import pytest

from ai_usage_pace import cli


def test_claude_named_windows_use_display_order_lengths_and_limit_kinds():
    data = {
        "seven_day_oauth_apps": {"utilization": 8},
        "seven_day_cowork": {"utilization": 4},
        "seven_day_sonnet": {"utilization": None, "used_dollars": 2, "limit_dollars": 5},
        "seven_day_opus": {"utilization": 0},
        "seven_day": {"utilization": 42},
        "five_hour": {"utilization": 27, "resets_at": "2025-01-02T04:00:00Z"},
        "limits": [
            {"kind": "weekly_opus", "severity": "high"},
            {"kind": "weekly_sonnet", "severity": "low"},
            {"kind": "session", "severity": "warning"},
            {"kind": "weekly_all", "severity": "critical"},
        ],
    }

    assert cli.build_windows(data) == [
        cli.Window("Session · 5h", 27, "2025-01-02T04:00:00Z", "warning",
                   key="five_hour", window_seconds=18_000),
        cli.Window("Week · all models", 42, severity="critical", key="seven_day", window_seconds=604_800),
        cli.Window("Week · Opus", 0, severity="high", key="seven_day_opus", window_seconds=604_800),
        cli.Window("Week · Sonnet", None, severity="low", used_dollars=2, limit_dollars=5,
                   key="seven_day_sonnet", window_seconds=604_800),
        cli.Window("Week · Cowork", 4, key="seven_day_cowork", window_seconds=604_800),
        cli.Window("Week · Apps", 8, key="seven_day_oauth_apps", window_seconds=604_800),
    ]


def test_claude_spend_stands_in_for_missing_named_windows():
    data = {
        "spend": {
            "enabled": True,
            "used": {"amount_minor": 1250, "exponent": 3},
            "limit": {"amount_minor": 500},
            "severity": "warning",
        },
    }

    assert cli.build_windows(data) == [
        cli.Window("Credits · monthly", None, severity="warning", used_dollars=1.25,
                   limit_dollars=5, key="credits"),
    ]
    data["five_hour"] = {"utilization": 0}
    assert [w.key for w in cli.build_windows(data)] == ["five_hour"]


def test_claude_skips_unreported_utilization_without_a_dollar_limit():
    assert cli.build_windows({"five_hour": {"utilization": None}}) == []


def test_chatgpt_top_level_windows_take_minutes_and_unix_reset(frozen_now):
    data = {
        "primary": {"used_percent": 17, "window_minutes": 300, "resets_at": frozen_now.timestamp()},
        "secondary": {"used_percent": 8, "window_minutes": 10_080},
    }

    assert cli.build_chatgpt_windows(data) == [
        cli.Window("Codex · primary · 5h", 17, "2025-01-02T01:00:00+00:00",
                   show_remaining=True, key="primary", window_seconds=18_000),
        cli.Window("Codex · secondary · 7d", 8, show_remaining=True, key="secondary", window_seconds=604_800),
    ]


def test_chatgpt_nested_windows_take_seconds_and_relative_reset(frozen_now):
    data = {
        "rate_limits": {
            "primary_window": {"used_percent": 0, "limit_window_seconds": 18_000, "reset_after_seconds": 90},
            "secondary_window": {"used_percent": 25, "limit_window_seconds": 604_800},
            "additional_rate_limits": [{"limit_name": "Example tool", "used_percent": 12}],
        },
    }

    assert cli.build_chatgpt_windows(data) == [
        cli.Window("Codex · primary · 5h", 0, "2025-01-02T01:01:30+00:00",
                   show_remaining=True, key="primary", window_seconds=18_000),
        cli.Window("Codex · secondary · 7d", 25, show_remaining=True, key="secondary", window_seconds=604_800),
        cli.Window("Example tool", 12, show_remaining=True, key="additional:Example tool"),
    ]


def test_openrouter_balance_and_one_window_per_budget():
    data = {
        "credits": {"total_credits": 50, "total_usage": 12.5},
        "key": {
            "budgets": [
                {"scope": "api_key", "reset_interval": "daily", "spend_usd": 1, "limit_usd": 5,
                 "resets_at": "2025-01-03T00:00:00Z"},
                {"scope": "member", "reset_interval": "weekly", "spend_usd": 3, "limit_usd": 20},
                {"scope": "workspace", "reset_interval": "monthly", "spend_usd": 10, "limit_usd": 100},
            ],
        },
    }

    assert cli.build_openrouter_windows(data) == [
        cli.Window("Credits · balance", None, used_dollars=12.5, limit_dollars=50,
                   show_remaining=True, key="balance"),
        cli.Window("Key · daily", None, "2025-01-03T00:00:00Z", used_dollars=1, limit_dollars=5,
                   key="budget:api_key:daily", window_seconds=86_400),
        cli.Window("Member · weekly", None, used_dollars=3, limit_dollars=20,
                   key="budget:member:weekly", window_seconds=604_800),
        cli.Window("Workspace · monthly", None, used_dollars=10, limit_dollars=100,
                   key="budget:workspace:monthly"),
    ]


@pytest.mark.parametrize("used", [0, 10])
def test_openrouter_free_models_window_only_after_use(used, frozen_now):
    data = {"key": {"free_model_daily_requests": {"limit": 40, "used": used}}}

    windows = cli.build_openrouter_windows(data)

    if used:
        assert windows == [
            cli.Window("Free models · day", 25, "2025-01-03T00:00:00+00:00",
                       key="free_model_daily", window_seconds=86_400),
        ]
    else:
        assert windows == []
