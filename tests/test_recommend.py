import sys
from datetime import timedelta

import pytest

from ai_usage_pace import cli


def claude(used):
    return cli.Cached(account={}, data={
        "five_hour": {"utilization": used, "resets_at": "2025-01-02T03:30:00Z"},
        "seven_day_opus": {"utilization": 100},
    })


def openrouter(used=9, total=10, budgets=()):
    return cli.Cached(account={}, data={
        "credits": {"total_credits": total, "total_usage": used},
        "key": {"budgets": budgets},
    })


@pytest.mark.parametrize(("used", "expected"), [(50, "claude"), (50.001, "openrouter")])
def test_recommend_cli_emits_only_the_service_id(monkeypatch, capsys, frozen_now, used, expected):
    entries = {"claude": claude(used), "openrouter": openrouter()}
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", [
        "ai-usage-pace", "--recommend", "--service", "claude", "--service", "openrouter",
    ])

    cli.main()

    assert capsys.readouterr() == (f"{expected}\n", "")


def test_recommend_honors_priority(frozen_now):
    entries = {"openrouter": openrouter(), "claude": claude(10)}

    assert cli.recommend_service(entries, frozen_now) == "openrouter"


def test_recommend_default_prefers_chatgpt_over_openrouter(monkeypatch, capsys, frozen_now):
    entries = {
        "claude": claude(100),
        "chatgpt": cli.Cached(account={}, data={
            "primary": {"used_percent": 10},
            "additional_rate_limits": [{"limit_name": "Example tool", "used_percent": 100}],
        }),
        "google": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "openrouter": openrouter(),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    cli.main()

    assert capsys.readouterr() == ("chatgpt\n", "")


def test_recommend_default_prefers_google_over_openrouter_and_ignores_3p_pool(monkeypatch, capsys, frozen_now):
    entries = {
        "claude": claude(100),
        "chatgpt": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "google": cli.Cached(account={}, data={
            "groups": [
                {
                    "name": "Gemini Models",
                    "buckets": [{"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.9,
                                 "reset_time": "2025-01-03T01:00:00Z"}],
                },
                {
                    "name": "Claude and GPT models",
                    "buckets": [{"id": "3p-weekly", "window": "weekly", "remaining_fraction": 0.0,
                                 "reset_time": "2025-01-03T01:00:00Z"}],
                },
            ],
        }),
        "openrouter": openrouter(),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    cli.main()

    assert capsys.readouterr() == ("google\n", "")


def test_recommend_recalculates_pace_from_the_same_payload(frozen_now):
    entries = {"claude": claude(60), "openrouter": openrouter()}

    assert cli.recommend_service(entries, frozen_now) == "openrouter"
    assert cli.recommend_service(entries, frozen_now + timedelta(hours=1)) == "claude"


def test_recommend_considers_both_general_claude_windows(frozen_now):
    entry = claude(10)
    entry.data["seven_day"] = {"utilization": 20, "resets_at": "2025-01-09T01:00:00Z"}

    assert cli.recommend_service({"claude": entry, "openrouter": openrouter()}, frozen_now) == "openrouter"


def test_recommend_checks_openrouter_budgets_even_with_credits_left(frozen_now):
    entry = openrouter(budgets=[{
        "scope": "api_key", "reset_interval": "daily", "spend_usd": 2, "limit_usd": 5,
        "resets_at": "2025-01-03T00:00:00Z",
    }])

    assert cli.recommend_service({"openrouter": entry}, frozen_now) is None


@pytest.mark.parametrize("used,total", [(10, 10), (0, 0)])
def test_recommend_rejects_empty_openrouter_balance(frozen_now, used, total):
    assert cli.recommend_service({"openrouter": openrouter(used, total)}, frozen_now) is None


def test_recommend_cli_writes_no_service_when_none_qualify(monkeypatch, capsys, frozen_now):
    stale = claude(10)
    stale.error = cli.UsageError("Synthetic refresh failure")
    entries = {
        "claude": stale,
        "chatgpt": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "google": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "openrouter": cli.Cached(account={}, data={"key": {"usage": 1}}),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "No recommendation" in output.err


def test_recommend_uses_config_services_and_priority(monkeypatch, capsys, frozen_now):
    cli.CONFIG_PATH.write_text('[recommend]\nservices = ["openrouter", "claude"]\n')
    loaded = []
    entries = {"claude": claude(10), "openrouter": openrouter()}

    def load(service, max_age, force):
        loaded.append(service)
        return entries[service]

    monkeypatch.setattr(cli, "load_service", load)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    cli.main()

    assert loaded == ["openrouter", "claude"]
    assert capsys.readouterr() == ("openrouter\n", "")


def test_recommend_cli_service_overrides_config(monkeypatch, capsys, frozen_now):
    cli.CONFIG_PATH.write_text('[recommend]\nservices = ["typo"]\n')
    entries = {"claude": claude(10), "openrouter": openrouter()}
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend", "--service", "claude"])

    cli.main()

    assert capsys.readouterr() == ("claude\n", "")


def test_recommend_config_empty_list_selects_no_services(monkeypatch, capsys, frozen_now):
    cli.CONFIG_PATH.write_text("[recommend]\nservices = []\n")
    loaded = []
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: loaded.append(service))
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert loaded == []
    output = capsys.readouterr()
    assert output.out == ""
    assert "No recommendation" in output.err


@pytest.mark.parametrize(("config", "warns"), [
    ("[recommend]\n", False),
    ('recommend = ["openrouter"]\n', True),
    ('[recommend]\nservices = "openrouter"\n', True),
    ("[recommend]\nservices = [123]\n", True),
    ('[recommend]\nservices = ["openrouter", "typo"]\n', True),
    ("not toml", True),
])
def test_recommend_invalid_or_unset_config_falls_back_to_default(monkeypatch, capsys, frozen_now, config, warns):
    cli.CONFIG_PATH.write_text(config)
    entries = {
        "claude": claude(10),
        "chatgpt": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "google": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "openrouter": openrouter(),
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    cli.main()

    output = capsys.readouterr()
    assert output.out == "claude\n"
    assert ("ignoring" in output.err) == warns


def test_recommend_config_does_not_filter_other_modes(monkeypatch, capsys, frozen_now):
    cli.CONFIG_PATH.write_text('[recommend]\nservices = ["openrouter"]\n')
    loaded = []
    entry = cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True))

    def load(service, max_age, force):
        loaded.append(service)
        return entry

    monkeypatch.setattr(cli, "load_service", load)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--json", "windows"])

    cli.main()

    assert loaded == list(cli.SERVICE_TITLES)
    assert capsys.readouterr().err == ""
