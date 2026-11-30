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
        "openrouter": cli.Cached(account={}, error=cli.UsageError("Synthetic sign-out", credentials_missing=True)),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age: entries[service])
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
            }],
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
            }],
        },
        "openrouter": {
            "status": "signed_out",
            "fetched_at": None,
            "error": "Synthetic sign-out",
            "windows": [],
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
    }
