# Contributing to ai-usage-pace

Run `uv run pytest` from the repository root. The tests use synthetic usage and fail if they try to read real credentials or contact a provider.

## Version bumps

Before pushing an update to `main`, raise `[project].version` in `pyproject.toml`, run `uv lock`, and commit both files. Use a patch bump for compatible fixes and a minor bump for new features or breaking changes while the project is below 1.0. A push can include several commits with one version bump. Feature branches do not need bumps.

Enable the local check in each clone with Git 2.54 or later. These commands leave existing hooks in place:

```sh
git config --local hook.ai-usage-pace-version.event pre-push
git config --local hook.ai-usage-pace-version.command .githooks/pre-push
```

On older Git, use `git config --local core.hooksPath .githooks` only if you don't have existing hooks; otherwise, integrate `.githooks/pre-push` into your existing hooks. The check runs through pre-commit and compares the committed versions without modifying files. GitHub Actions also runs it on updates and pull requests targeting `main`. On a push, CI reports a missing bump after GitHub has received the update.

## Herdr mod checks

Check the Herdr mod in a scratch install, not in `mods/ai-usage-pace` in the repository. The checker can leave `gpui-kit.d.ts` and `jsconfig.json` beside the mod; those files are ignored in the repository and aren't shipped. With `herdr-app` available:

```sh
scratch=$(mktemp -d)
HERDR_APP_HOME="$scratch" XDG_STATE_HOME="$scratch/state" uv run ai-usage-pace --install-herdr-mod
HERDR_APP_HOME="$scratch" herdr-app check "$scratch/mods/ai-usage-pace"
```

## Keep the CLI and the mod in agreement

The CLI owns the pace calculation and severity thresholds. The mod reads `ahead_of_pace` for pace and `level` for color instead of keeping a second set of rules. The difference between used and elapsed shares is stable at the start of a window and translates directly into time to catch up if usage stops. Compute it when rendering or emitting JSON, not when fetching: time keeps moving while the payload is cached.

Treat `--json windows` as an interface. Its top-level keys are service IDs, each with `status`, `fetched_at`, `error`, and `windows`. The mod displays `ok` and `stale` services with windows, dimming stale rings. It uses `label`, `used_percent` (0–100, not remaining), `window_seconds`, `resets_at`, `ahead_of_pace` (a signed fraction, not a percentage), `level` (`ok`, `warn`, `high`, or `danger`), and `in_rings`, which the CLI sets from the config file's `[rings]` table. The choice lives there rather than in layout props so it can differ between machines that sync the same layout. The panel also shows each service's `plan` and `summary` and each window's `amount` and `show_remaining`, which the CLI derives with the same functions the live view prints with, so the two read the same. Keep nulls for timing and pace when they aren't known, and keep the other service statuses (`error` and `signed_out`) distinct so consumers can tell failure from missing credentials. See `tests/test_windows_json.py` for the contract.

## Share fetches, not credentials

All modes use the same cache, so additional views don't need their own provider requests. On a miss, take a per-service lock and check the cache again: a caller that has just waited for a fetch shouldn't start another, even on a forced refresh. Replace cache entries atomically so concurrent readers never see partial JSON.

Keep the last good payload and record failed attempts so callers can show stale usage and throttle retries together. Share the 429 deadline even for forced refreshes; let the retry run as soon as the deadline lifts. Claude Code also uses Claude's per-account usage endpoint, so avoid lowering the default fetch interval just to make a view redraw sooner.

Never persist credentials or cache a credentials-missing error. In particular, two callers can have different OpenRouter environment variables; one missing a key must not hide usage or delay a fetch for another caller that has it.

## Keep redraws and checks separate from fetching

- The live view uses the alternate screen because a resize can reflow the previous frame. An in-place cursor-up redraw can leave a ghost copy behind, especially when Herdr opens a peek and resizes it.
- `herdr-app check` runs the mod's `init()`. Keep the `checking()` guard before the first refresh, timer, or watcher so a check never runs the CLI or contacts providers.
- Watch the installed cache directory so a fetch by another caller, including a live `Ctrl-R`, updates the block without waiting for the minute timer. Keep the timer: it updates pace as time passes, allows due fetches, and covers a failed watcher. Both mod launches use the cache path recorded at install time.
- Size the block to the measured content plus padding so it takes only the space it needs. Skip redundant resizes to avoid a resize/redraw loop.
- The `button` and `panel` parts each run their own refresh rather than sharing results through Herdr's shared state: the panel's copy starts only once its block first shows, and one more cached read a minute costs less than keeping two copies in step.
- Peek at a tab-less terminal so opening the view doesn't add a tab. Closing the peek leaves the terminal running for reuse; quit the live view to remove it. Reuse only a live local terminal with the matching executable and cache identity.
