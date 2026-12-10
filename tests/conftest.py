from datetime import datetime, timezone

import pytest

from ai_usage_pace import cli


@pytest.fixture(autouse=True)
def isolate_usage(monkeypatch, tmp_path):
    """Use scratch state and fail closed unless a test installs its own fetch."""
    monkeypatch.setattr(cli, "STATE_DIR", tmp_path)
    monkeypatch.setattr(cli, "CONFIG_PATH", tmp_path / "config.toml")

    def unexpected_io(*args, **kwargs):
        pytest.fail("Tests must not read credentials or contact providers")

    for name in (
        "fetch_service",
        "load_oauth",
        "load_chatgpt_oauth",
        "load_google_cli",
        "load_openrouter_keys",
        "fetch_google_usage",
        "get_json",
    ):
        monkeypatch.setattr(cli, name, unexpected_io)


@pytest.fixture
def frozen_now(monkeypatch):
    # Just after UTC midnight, but still the previous day in Los Angeles.
    instant = datetime(2025, 1, 2, 1, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return instant.astimezone().replace(tzinfo=None)
            return instant.astimezone(tz)

    monkeypatch.setattr(cli, "datetime", FrozenDateTime)
    return instant
