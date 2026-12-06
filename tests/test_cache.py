import json
from types import SimpleNamespace

import pytest

from ai_usage_pace import cli


@pytest.mark.parametrize(
    ("attempted_at", "retry_at", "force", "expected"),
    [
        (None, None, False, True),
        (941, None, False, False),
        (940, None, False, True),
        (941, None, True, True),
        (800, 1001, False, False),
        (800, 1001, True, False),
        (999, 1000, False, True),
    ],
    ids=["never-attempted", "inside-interval", "interval-boundary", "forced",
         "backing-off", "force-cannot-bypass-backoff", "retry-boundary"],
)
def test_fetch_due_honors_interval_force_and_retry_at(attempted_at, retry_at, force, expected):
    # The last attempt, not the last success, controls the interval.
    entry = cli.Cached(account={}, fetched_at=700, attempted_at=attempted_at, retry_at=retry_at)

    assert cli.fetch_due(entry, max_age=60, now=1000, force=force) is expected


def test_load_service_persists_success_and_shares_429_backoff(monkeypatch, tmp_path):
    now = 1000
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: now))
    data = {"five_hour": {"utilization": 17}}
    calls = []

    def fetch(service):
        calls.append(service)
        if len(calls) == 2:
            raise cli.UsageError("429 Too Many Requests", retry_after=30, status=429)
        return {"subscriptionType": "example-plan", "accessToken": "synthetic-not-a-token"}, data

    monkeypatch.setattr(cli, "fetch_service", fetch)

    first = cli.load_service("claude", max_age=60)
    assert first == cli.Cached(
        account={"subscriptionType": "example-plan"}, data=data, fetched_at=1000, attempted_at=1000,
    )
    path = tmp_path / "claude.json"
    assert json.loads(path.read_text()) == {
        "account": {"subscriptionType": "example-plan"},
        "data": data,
        "fetched_at": 1000,
        "attempted_at": 1000,
        "error": None,
        "retry_at": None,
    }
    now = 1001
    assert cli.load_service("claude", max_age=60) == first
    assert calls == ["claude"]

    now = 1002
    failed = cli.load_service("claude", max_age=60, force=True)
    assert failed.error.status == 429
    assert failed.retry_at == 1035  # Retry-After plus the three-second buffer
    assert failed.data == data
    assert failed.fetched_at == 1000
    assert failed.attempted_at == 1002

    now = 1034
    cached = cli.load_service("claude", max_age=60, force=True)
    assert cached.error.status == 429
    assert cached.error.message == "429 Too Many Requests"
    assert cached.retry_at == 1035
    assert cached.data == data
    assert calls == ["claude", "claude"]

    now = 1035
    recovered = cli.load_service("claude", max_age=60)
    assert recovered.fetched_at == 1035
    assert recovered.error is None
    assert recovered.retry_at is None
    assert calls == ["claude", "claude", "claude"]


@pytest.mark.parametrize("preexisting", [False, True], ids=["no-entry", "keep-existing"])
def test_load_service_does_not_write_cache_for_missing_credentials(monkeypatch, tmp_path, preexisting):
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: 1000))
    path = tmp_path / "openrouter.json"
    if preexisting:
        original = '{"data": {"credits": {"total_credits": 10}}, "fetched_at": 900, "attempted_at": 900}\n'
        path.write_text(original)

    def fetch(service):
        assert service == "openrouter"
        raise cli.UsageError("Synthetic sign-out", credentials_missing=True)

    monkeypatch.setattr(cli, "fetch_service", fetch)

    entry = cli.load_service("openrouter", max_age=60)

    assert entry.error.credentials_missing is True
    assert entry.retry_at is None
    if preexisting:
        assert path.read_text() == original
        assert entry.data == {"credits": {"total_credits": 10}}
    else:
        assert not path.exists()


def write_auth_failure(path, status=401):
    """A cached ChatGPT entry whose last fetch failed but is still inside the interval."""
    path.write_text(json.dumps({
        "data": {"plan_type": "plus"},
        "fetched_at": 800,
        "attempted_at": 990,
        "error": {"message": f"{status} Synthetic", "hint": None, "status": status, "credentials_missing": False},
    }))


@pytest.mark.parametrize("status", [401, 403])
def test_load_service_reports_sign_out_after_cached_auth_failure(monkeypatch, tmp_path, status):
    # Signing out after an auth failure hides the service on the next read,
    # not after the interval, and leaves the shared entry for other callers.
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: 1000))
    path = tmp_path / "chatgpt.json"
    write_auth_failure(path, status)
    original = path.read_text()

    def signed_out():
        raise cli.UsageError("Synthetic sign-out", credentials_missing=True)

    monkeypatch.setattr(cli, "load_chatgpt_oauth", signed_out)

    entry = cli.load_service("chatgpt", max_age=60)

    assert entry.error.credentials_missing is True
    assert entry.data == {"plan_type": "plus"}
    assert cli.windows_json("chatgpt", entry)["status"] == "signed_out"
    assert path.read_text() == original


def test_load_service_keeps_cached_auth_failure_while_signed_in(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: 1000))
    write_auth_failure(tmp_path / "chatgpt.json")
    monkeypatch.setattr(cli, "load_chatgpt_oauth", lambda: {"access_token": "synthetic-not-a-token"})

    entry = cli.load_service("chatgpt", max_age=60)

    assert entry.error.status == 401
    assert entry.error.credentials_missing is False


@pytest.mark.parametrize("error", [None, {"message": "500 Synthetic", "status": 500}], ids=["ok", "server-error"])
def test_load_service_reads_no_credentials_for_other_cached_entries(monkeypatch, tmp_path, error):
    # The autouse fixture fails the test if a credential loader runs.
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: 1000))
    (tmp_path / "claude.json").write_text(json.dumps({
        "data": {"five_hour": {"utilization": 17}}, "fetched_at": 990, "attempted_at": 990, "error": error,
    }))

    assert cli.load_service("claude", max_age=60).data == {"five_hour": {"utilization": 17}}


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("42", 42.0),
        (" 42.5 ", 42.5),
        ("Thu, 02 Jan 2025 01:01:30 GMT", 90.0),
        ("Thu, 02 Jan 2025 00:59:59 GMT", 0.0),
        ("not a Retry-After value", None),
        (None, None),
    ],
)
def test_parse_retry_after_accepts_seconds_and_http_dates(header, expected, frozen_now):
    assert cli.parse_retry_after(header) == expected
