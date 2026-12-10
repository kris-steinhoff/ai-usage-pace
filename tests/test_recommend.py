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

    assert cli.recommend_service({"openrouter": entry, "claude": claude(10)}, frozen_now) == "claude"
    assert cli.recommend_service({"openrouter": entry}, frozen_now) == "openrouter"


def test_recommend_rejects_exhausted_openrouter_budget_even_with_credits_left(frozen_now):
    entry = openrouter(budgets=[{
        "scope": "api_key", "reset_interval": "daily", "spend_usd": 5, "limit_usd": 5,
        "resets_at": "2025-01-03T00:00:00Z",
    }])

    assert cli.recommend_service({"openrouter": entry}, frozen_now) is None


@pytest.mark.parametrize("used,total", [(10, 10), (0, 0), (0, -1)])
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


def test_recommend_fallback_picks_least_ahead_service_and_ignores_excluded(monkeypatch, capsys, frozen_now):
    cli.CONFIG_PATH.write_text('[recommend]\nservices = ["claude", "chatgpt", "google"]\n')
    fourteen_pct_elapsed_week = (frozen_now + timedelta(days=7) * 0.86).isoformat()
    fourteen_pct_elapsed_5h = (frozen_now + timedelta(hours=5) * 0.86).isoformat()
    loaded = []
    entries = {
        "claude": cli.Cached(account={}, data={
            "five_hour": {"utilization": 5, "resets_at": "2025-01-02T05:00:00Z"},
            "seven_day": {"utilization": 18, "resets_at": fourteen_pct_elapsed_week},
        }),
        "chatgpt": cli.Cached(account={}, error=cli.UsageError("Signed out", credentials_missing=True)),
        "google": cli.Cached(account={}, data={
            "groups": [{
                "name": "Gemini Models",
                "buckets": [{"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.83,
                             "reset_time": fourteen_pct_elapsed_5h}],
            }],
        }),
        "openrouter": openrouter(),
    }

    def load(service, max_age, force):
        loaded.append(service)
        return entries[service]

    monkeypatch.setattr(cli, "load_service", load)
    monkeypatch.setattr(sys, "argv", ["ai-usage-pace", "--recommend"])

    cli.main()

    assert loaded == ["claude", "chatgpt", "google"]
    assert capsys.readouterr() == ("google\n", "")


def test_recommend_fallback_judges_by_most_ahead_general_window(frozen_now):
    # Claude has five_hour 8% ahead and seven_day 1% ahead (plus exhausted Opus);
    # ChatGPT has primary 5% ahead and secondary behind pace.
    claude_entry = claude(58)
    claude_entry.data["seven_day"] = {
        "utilization": 51,
        "resets_at": (frozen_now + timedelta(days=3.5)).isoformat(),
    }
    chatgpt_entry = cli.Cached(account={}, data={
        "primary": {"used_percent": 55, "window_minutes": 300, "resets_at": "2025-01-02T03:30:00Z"},
        "secondary": {"used_percent": 10, "window_minutes": 10080,
                      "resets_at": (frozen_now + timedelta(days=3.5)).isoformat()},
        "additional_rate_limits": [{"limit_name": "Extra", "used_percent": 100}],
    })

    assert cli.recommend_service({"claude": claude_entry, "chatgpt": chatgpt_entry}, frozen_now) == "chatgpt"


def test_recommend_fallback_breaks_ties_by_priority_order(frozen_now):
    fourteen_pct_elapsed_5h = (frozen_now + timedelta(hours=5) * 0.86).isoformat()
    # 54% at 50% elapsed and 18% at 14% elapsed are both 4% ahead of pace.
    claude_entry = claude(54)
    google_entry = cli.Cached(account={}, data={
        "groups": [{
            "name": "Gemini Models",
            "buckets": [{"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.82,
                         "reset_time": fourteen_pct_elapsed_5h}],
        }],
    })

    assert cli.recommend_service({"claude": claude_entry, "google": google_entry}, frozen_now) == "claude"
    assert cli.recommend_service({"google": google_entry, "claude": claude_entry}, frozen_now) == "google"


def test_recommend_fallback_skips_exhausted_and_failed_services(frozen_now):
    exhausted = claude(51)
    exhausted.data["seven_day"] = {
        "utilization": 100,
        "resets_at": (frozen_now + timedelta(days=3.5)).isoformat(),
    }
    stale = cli.Cached(account={}, data={
        "primary": {"used_percent": 51, "window_minutes": 300, "resets_at": "2025-01-02T03:30:00Z"},
    }, error=cli.UsageError("500 Internal Server Error"))
    healthy_ahead = cli.Cached(account={}, data={
        "groups": [{
            "name": "Gemini Models",
            "buckets": [{"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.2,
                         "reset_time": "2025-01-02T03:30:00Z"}],
        }],
    })

    assert cli.recommend_service(
        {"claude": exhausted, "chatgpt": stale, "google": healthy_ahead}, frozen_now,
    ) == "google"


def test_recommend_cli_fails_when_all_selected_services_are_exhausted_or_excluded(monkeypatch, capsys, frozen_now):
    exhausted_claude = claude(100)
    exhausted_chatgpt = cli.Cached(account={}, data={
        "primary": {"used_percent": 100, "window_minutes": 300, "resets_at": "2025-01-02T03:30:00Z"},
    })
    entries = {
        "claude": exhausted_claude,
        "chatgpt": exhausted_chatgpt,
        "openrouter": openrouter(),  # has room, but excluded by --service
    }
    monkeypatch.setattr(cli, "load_service", lambda service, max_age, force: entries[service])
    monkeypatch.setattr(sys, "argv", [
        "ai-usage-pace", "--recommend", "--service", "claude", "--service", "chatgpt",
    ])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "No recommendation" in output.err
    assert "non-exhausted" in output.err


def test_recommend_fallback_ranks_unknown_pace_non_ok_after_known_pace(frozen_now):
    # Unknown pace with warn level (55% used, no resets_at) vs known pace danger (25% ahead).
    unknown_warn = cli.Cached(account={}, data={"five_hour": {"utilization": 55}})
    known_danger = cli.Cached(account={}, data={
        "primary": {"used_percent": 75, "window_minutes": 300, "resets_at": "2025-01-02T03:30:00Z"},
    })

    assert cli.recommend_service({"claude": unknown_warn, "chatgpt": known_danger}, frozen_now) == "chatgpt"


def test_recommend_fallback_orders_unknown_pace_services_by_level_then_priority(frozen_now):
    unknown_danger = cli.Cached(account={}, data={"five_hour": {"utilization": 92}})
    unknown_warn = cli.Cached(account={}, data={"primary": {"used_percent": 55}})
    unknown_warn_google = cli.Cached(account={}, data={
        "groups": [{
            "name": "Gemini Models",
            "buckets": [{"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.45}],
        }],
    })

    assert cli.recommend_service(
        {"claude": unknown_danger, "chatgpt": unknown_warn, "google": unknown_warn_google},
        frozen_now,
    ) == "chatgpt"


def test_recommend_fallback_ok_untimed_balance_does_not_demote_known_pace_budget(frozen_now):
    # OpenRouter balance is untimed and "ok", while its daily budget is 2% ahead
    # (elapsed = 1/24, spend 0.31/5 = 6.2% -> ~2% ahead), beating Claude at 10% ahead.
    or_entry = openrouter(budgets=[{
        "scope": "api_key", "reset_interval": "daily", "spend_usd": 0.31, "limit_usd": 5,
        "resets_at": "2025-01-03T00:00:00Z",
    }])

    assert cli.recommend_service({"claude": claude(60), "openrouter": or_entry}, frozen_now) == "openrouter"
