import json
import sys

import pytest

from ai_usage_pace import cli


def test_cli_emits_exact_herdr_windows_json(monkeypatch, capsys, frozen_now):
    """The Herdr mod consumes this exact service and window JSON shape."""
    entries = {
        "claude": cli.Cached(
            account={},
            fetched_at=frozen_now.timestamp() - 3600,
            data={"five_hour": {"utilization": 66.666666, "resets_at": "2025-01-02T03:30:00Z"}},
            error=cli.UsageError("Synthetic rate limit", hint="Not part of the JSON contract", status=429),
        ),
        "chatgpt": cli.Cached(
            account={}, fetched_at=frozen_now.timestamp(),
            data={"primary": {"used_percent": 28.999999999999996}},
        ),
        "google": cli.Cached(
            account={},
            fetched_at=frozen_now.timestamp(),
            data={
                "groups": [{
                    "name": "Gemini Models",
                    "buckets": [{
                        "id": "gemini-weekly",
                        "window": "weekly",
                        "remaining_fraction": 0.85,
                        "reset_time": "2025-01-09T01:00:00Z",
                    }],
                }],
            },
        ),
        "openrouter": cli.Cached(account={}, error=cli.UsageError("Synthetic sign-out", credentials_missing=True)),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--json", "windows"])

    cli.main()

    output = capsys.readouterr()
    assert output.err == ""
    assert json.loads(output.out) == {
        "claude": {
            "status": "stale",
            "fetched_at": "2025-01-02T00:00:00+00:00",
            "error": "Synthetic rate limit",
            "windows": [{
                "key": "five_hour",
                "label": "Session · 5h",
                "used_percent": 66.6667,
                "window_seconds": 18_000,
                "resets_at": "2025-01-02T03:30:00Z",
                "ahead_of_pace": 0.1667,
                "level": "danger",
                "amount": "66% used",
                "show_remaining": False,
                "in_rings": True,
            }],
            "plan": None,
            "summary": None,
        },
        "chatgpt": {
            "status": "ok",
            "fetched_at": "2025-01-02T01:00:00+00:00",
            "error": None,
            "windows": [{
                "key": "primary",
                "label": "Codex · primary",
                "used_percent": 29,
                "window_seconds": None,
                "resets_at": None,
                "ahead_of_pace": None,
                "level": "ok",
                "amount": "71% left",
                "show_remaining": True,
                "in_rings": True,
            }],
            "plan": None,
            "summary": None,
        },
        "google": {
            "status": "ok",
            "fetched_at": "2025-01-02T01:00:00+00:00",
            "error": None,
            "windows": [{
                "key": "gemini-weekly",
                "label": "Gemini · 7d",
                "used_percent": 15.0,
                "window_seconds": 604_800,
                "resets_at": "2025-01-09T01:00:00Z",
                "ahead_of_pace": 0.15,
                "level": "danger",
                "amount": "85% left",
                "show_remaining": True,
                "in_rings": True,
            }],
            "plan": None,
            "summary": None,
        },
        "openrouter": {
            "status": "signed_out",
            "fetched_at": None,
            "error": "Synthetic sign-out",
            "windows": [],
            "plan": None,
            "summary": None,
        },
    }


@pytest.mark.parametrize("error_message", [None, "Synthetic failure"])
def test_windows_json_without_payload_reports_error(error_message):
    """The Herdr mod distinguishes missing data from a sign-out."""
    error = cli.UsageError(error_message) if error_message else None

    assert cli.windows_json("claude", cli.Cached(account={}, error=error)) == {
        "status": "error",
        "fetched_at": None,
        "error": error_message,
        "windows": [],
        "plan": None,
        "summary": None,
    }


def test_windows_json_carries_plan_summary_and_amounts(frozen_now):
    """The Herdr panel shows what the live view prints: the plan, each bar's
    amount, and the line under the bars."""
    entry = cli.Cached(
        account={},
        fetched_at=frozen_now.timestamp(),
        data={
            "key": {"is_free_tier": False, "usage_daily": 1.5, "usage_weekly": 2, "usage_monthly": 12.25},
            "credits": {"total_credits": 50, "total_usage": 12.25},
        },
    )

    out = cli.windows_json("openrouter", entry)

    assert out["plan"] == "prepaid"
    assert out["summary"] == {"label": "Spend", "text": "$1.50 today · $2.00 this week · $12.25 this month"}
    assert [(w["amount"], w["show_remaining"]) for w in out["windows"]] == [
        (cli.amount_text(w).plain, w.show_remaining) for w in cli.build_openrouter_windows(entry.data)
    ]


def test_windows_json_names_the_claude_plan(frozen_now):
    entry = cli.Cached(
        account={"subscriptionType": "max_20x"},
        fetched_at=frozen_now.timestamp(),
        data={"five_hour": {"utilization": 10, "resets_at": "2025-01-02T03:30:00Z"}},
    )

    assert cli.windows_json("claude", entry)["plan"] == "max 20x"


@pytest.mark.parametrize(("argv", "forced"), [([], False), (["--refresh"], True)])
def test_refresh_forces_the_fetch(monkeypatch, capsys, argv, forced):
    """The Herdr panel's refresh asks for a fetch now, as Ctrl-R does."""
    calls = []

    def load(service, max_age, force):
        calls.append(force)
        return cli.Cached(account={})

    monkeypatch.setattr(cli, "load_service", load)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--json", "windows", *argv])

    cli.main()

    assert calls == [forced] * len(cli.SERVICE_TITLES)


@pytest.mark.parametrize(("config", "drawn", "warns"), [
    (None, [True, True], False),
    ('[rings]\nclaude = ["seven_day"]', [False, True], False),
    ("[rings]\nclaude = []", [False, False], False),
    ('[rings]\nclaude = ["typo"]', [True, True], False),
    ("[rings]\nopenrouter = []", [True, True], False),
    ('[rings]\nclaude = "seven_day"', [True, True], True),
    ("not toml", [True, True], True),
])
def test_config_picks_the_ring_windows(monkeypatch, capsys, config, drawn, warns):
    if config is not None:
        cli.CONFIG_PATH.write_text(config)
    entry = cli.Cached(account={}, data={"five_hour": {"utilization": 10}, "seven_day": {"utilization": 20}})
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entry)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--json", "windows", "--service", "claude"])

    cli.main()

    output = capsys.readouterr()
    assert [w["in_rings"] for w in json.loads(output.out)["claude"]["windows"]] == drawn
    assert ("ignoring" in output.err) == warns


def test_once_renders_google_panel_without_errors(monkeypatch, capsys, frozen_now):
    entry = cli.Cached(
        account={},
        fetched_at=frozen_now.timestamp(),
        data={
            "groups": [{
                "name": "Gemini Models",
                "buckets": [{
                    "id": "gemini-weekly",
                    "window": "weekly",
                    "remaining_fraction": 0.85,
                    "reset_time": "2025-01-09T01:00:00Z",
                }],
            }],
        },
    )
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entry)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--once", "--service", "google"])

    cli.main()

    out = capsys.readouterr().out
    assert "Google AI Usage" in out
    assert "Antigravity" in out
    assert "Gemini · 7d" in out
    assert "85% left" in out
