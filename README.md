# ai-usage-pace

`ai-usage-pace` shows Claude, ChatGPT (via Codex), Google AI (via Antigravity), and OpenRouter usage in one terminal view. The bars show how much of each allowance you've used or have left. Their color tells you whether you're ahead of pace to use up an allowance before it resets.

## How pace works

Even pace means using an allowance steadily enough to reach 100% exactly at its reset. The tool subtracts the share of time elapsed from the share of allowance used. If you've used 30% of a five-hour window and only 20% of its time has passed, you're 10 percentage points ahead. With no further use, you'll be back on pace in half an hour. This difference stays useful right from the start of the window, when projecting from a few minutes of usage would swing wildly.

At or below pace is green; any amount ahead is yellow, turning red at a tenth of the window ahead or when you hit the limit. If a window has no known length or reset time, the color uses the provider's severity when available, otherwise the raw percentage.

## Install and upgrade

You need macOS or Linux and [uv](https://docs.astral.sh/uv/). The tool requires Python 3.11 or later; uv can supply it.

Install from GitHub:

```sh
uv tool install git+https://github.com/kris-steinhoff/ai-usage-pace
```

If uv's tool directory isn't on your `PATH`, run `uv tool update-shell` and open a new shell before checking the version:

```sh
ai-usage-pace --version
```

To upgrade:

```sh
uv tool upgrade ai-usage-pace
```

If you previously used `ai-usage`, update your scripts to call `ai-usage-pace`. For Herdr upgrades, see the mod setup below.

## Sign in

- **Claude:** Sign in to Claude Code. `ai-usage-pace` reads `~/.claude/.credentials.json` or, on macOS if that file is absent, the `Claude Code-credentials` Keychain entry.
- **ChatGPT:** Sign in to Codex. `ai-usage-pace` reads `~/.codex/auth.json`.
- **Google AI:** Sign in to Antigravity (`agy`). `ai-usage-pace` runs `agy usage --json`.
- **OpenRouter:** Set `OPENROUTER_API_KEY` to see the key's spend and budgets, and `OPENROUTER_MANAGEMENT_KEY` to see the account's credit balance. Either key can be used on its own.

To stop showing a service, sign out of it, for example with `codex logout` after a ChatGPT plan ends. Every view hides a service without credentials once the tool notices the sign-out: right away after a 401 or 403, otherwise at its next fetch. The shared cache stores usage data, not sign-in tokens or keys.

## Use the terminal view

```sh
ai-usage-pace
```

Press `q`, `Esc`, or `Ctrl-D` to quit and `Ctrl-R` to request a refresh. For a single snapshot, use `--once`. Repeat `--service` to select from `claude`, `chatgpt`, `google`, and `openrouter` (the default is all four):

```sh
ai-usage-pace --once --service chatgpt --service openrouter
```

Use `--interval SECONDS` to change how old an attempt must be before the tool fetches again (default 600, minimum 5), or `--refresh` to fetch now, as `Ctrl-R` does.

### Recommend a provider

```sh
ai-usage-pace --recommend --service claude --service openrouter
```

This checks Claude first and recommends OpenRouter if Claude is ahead of pace and OpenRouter has room. If every candidate is ahead of pace (or above green when pace is unknown), it falls back to the non-exhausted candidate that is least ahead of pace, judging each service by its most-ahead general allowance and breaking ties by priority order. It prints one service ID to stdout, so scripts can use it without parsing the dashboard. If no service is eligible for either pass, it leaves stdout empty, writes a message to stderr, and exits with status 1. Without `--service` or a config setting, the order is Claude, ChatGPT, Google AI, then OpenRouter.

To set which providers `--recommend` considers and their priority order in `~/.config/ai-usage-pace/config.toml` (under `$XDG_CONFIG_HOME` if set):

```toml
[recommend]
services = ["claude", "openrouter"]
```

`--service` on the command line overrides this list.

A service needs usable data from the shared cache or a successful fetch. A failed refresh disqualifies it even if the dashboard can still show older usage, and an exhausted general allowance (100% used, or a dollar limit of zero or less) always disqualifies it. The recommendation checks general allowances, not limits specific to a model or feature (for Google AI, that is the Gemini model pool rather than third-party models). The first pass requires timed allowances to be at or below pace, and untimed allowances to have green status (except that a dollar allowance with no timing or reported severity only needs money left). If none pass, the fallback picks the non-exhausted service whose worst general allowance is least ahead of pace; services with a non-green allowance whose pace is unknown rank after those whose pace is known (ordered by level: yellow, orange, then red, then priority order). For OpenRouter, a reported credit balance or key budget is required; the free-model request allowance doesn't count.

### JSON output

```sh
ai-usage-pace --json
ai-usage-pace --json windows
```

`--json` prints provider payloads keyed by service. `--json windows` instead prints a common format and includes a status for each selected service, even if its usage couldn't be read:

| Service field | Meaning |
| --- | --- |
| `status` | `ok` (usage available), `stale` (cached usage after a failed fetch), `error` (no usage available), or `signed_out` (missing credentials detected) |
| `fetched_at` | Time of the last successful fetch as an ISO 8601 timestamp, or `null` |
| `error` | Error message or `null` |
| `windows` | Array of usage windows; may be empty |
| `plan` | The plan the live view names beside the service (`pro`, `plus`, `prepaid`), or `null` |
| `summary` | The line the live view prints under the bars, as `{label, text}` (OpenRouter's spend by period, or pay-as-you-go credits), or `null` |

| Window field | Meaning |
| --- | --- |
| `key` | Machine-readable identifier within the service |
| `label` | Display name |
| `used_percent` | Percentage used (0–100), even when the terminal shows what's left |
| `window_seconds` | Window length in seconds, or `null` |
| `resets_at` | Reported reset timestamp, or `null` |
| `ahead_of_pace` | Used share minus elapsed share (for example `0.10` means 10 percentage points ahead), or `null` when pace can't be measured |
| `level` | `ok`, `warn`, `high`, or `danger` |
| `amount` | The amount as the live view prints it: `53% used`, `$12.00 / $50.00`, or what's left (`87% left`) |
| `show_remaining` | Whether the live view shows what's left, with a bar that drains rather than fills |
| `in_rings` | Whether the Herdr mod draws this window as a ring (see [Choose the rings](#choose-the-rings)) |

### Shared cache and sandbox

The live view, one-shot commands, and Herdr mod share a per-service cache in `$XDG_STATE_HOME/ai-usage`, defaulting to `~/.local/state/ai-usage`. The default fetch interval is 10 minutes because Claude's usage endpoint is rate-limited per account and Claude Code calls it too. After an HTTP 429, callers share a retry deadline. The tool honors `Retry-After` with a short buffer (or uses a roughly one-minute delay if no usable hint is present); even `Ctrl-R` and `--refresh` won't retry before that deadline.

If you run `ai-usage-pace` inside Claude Code's sandbox, allow network access to `api.anthropic.com`, `chatgpt.com`, and `openrouter.ai`, and write access to the state directory above.

## Add the Herdr mod

The Herdr desktop app mod shows one glyph per service, with up to three nested rings for its usage windows. Hover for usage details. It can sit in a layout two ways: as a block of rings in a status row, which peeks at the live view without opening another tab when clicked, or as a **Usage** button with the rings beside the tabs, which opens the usage in the side panel, drawn by Herdr rather than by the terminal.

```sh
ai-usage-pace --install-herdr-mod
```

This installs the mod under `mods/ai-usage-pace` in `HERDR_APP_HOME` (default `~/.config/herdr-app`). Rerun it after each tool upgrade. If you installed the old `ai-usage` mod, change `"mod": "ai-usage"` to `"mod": "ai-usage-pace"` in your layouts and update the optional icon path in `programs.json` to `mods/ai-usage-pace/icon.svg`. Keep the block's `"id": "ai-usage"` so the mod can resize it. The usage cache stays where it is.

For OpenRouter polling, the keys need to be in the Herdr desktop app's environment. The mod runs its background checks directly, so keys loaded only by a login shell may work in the peek but won't be available to the polling process.

Open Herdr and use **Duplicate layout** in the command palette to clone the `Herdr` layout (`main.json`). Then edit your copy under `HERDR_APP_HOME/layouts`.

### A button and a panel

The `Herdr` layout's side panel is the `panel` column, holding the `panel-body` stack that the Files and Changes buttons switch between. Add the usage view as one more child of that stack:

```json
{
  "id": "usage",
  "type": "block",
  "content": { "mod": "ai-usage-pace", "props": { "part": "panel" } }
}
```

For the button, turn the tab row's `tabs` block into a row holding it and the button, which shows and hides the panel on that view:

```json
{
  "id": "tab-row",
  "type": "row",
  "size": { "px": 46 },
  "resizable": false,
  "children": [
    { "id": "tabs", "type": "block", "window_drag": true, "content": { "mod": "sheet-tabs" } },
    {
      "id": "ai-usage",
      "type": "block",
      "size": { "px": 120 },
      "window_drag": true,
      "content": { "mod": "ai-usage-pace", "props": { "part": "button" } }
    }
  ]
}
```

The button resizes the block named by its `block` prop (default `ai-usage`) to fit. If your panel, stack, or view have other IDs, name them in its `panel`, `stack`, and `view` props. The panel shows each service the live view would: its plan, a bar per window with the amount, the time to the reset, and how long until it's back on pace when it's ahead, then the line under the bars and why the numbers may be stale. It updates itself as the cache changes, and its ↻ fetches right away, as `Ctrl-R` does in the live view.

### A status row

Add a 28 px row below the sheet. If the usage block is alone in that row, put it at the right and set its `content` to:

```json
{ "mod": "ai-usage-pace" }
```

If your layout already has a `workspace-status` block, you can replace it with the row below to put both blocks side by side. Keep any custom fields on your status block except `size`, which would set its width inside the row. Set `"border": true` in the usage block’s `content.props` so the top border runs across both blocks.

```json
{
  "id": "status-row",
  "type": "row",
  "size": { "px": 28 },
  "children": [
    {
      "id": "status",
      "type": "block",
      "content": { "mod": "workspace-status" }
    },
    {
      "id": "ai-usage",
      "type": "block",
      "size": { "px": 100 },
      "content": { "mod": "ai-usage-pace", "props": { "border": true } }
    }
  ]
}
```

### Choose the rings

A glyph with several rings can be hard to read. To pick which windows each service draws on this machine, list their keys in `~/.config/ai-usage-pace/config.toml` (under `$XDG_CONFIG_HOME` if the Herdr app has it set):

```toml
[rings]
claude = ["five_hour", "seven_day"]
openrouter = ["budget:workspace:daily"]
```

`ai-usage-pace --json windows` shows each window's `key`, and warns if it can't read the file. A service you don't list draws all its windows, and `[]` removes its glyph. If none of the listed keys match what the service currently reports, all its windows are drawn. A glyph still has at most three rings. The panel and live view always show every window. The mod picks up an edit within a minute.

Optionally, add the following entry to the `programs` object in Herdr's `programs.json` (merge it with existing entries). It gives a tab running `ai-usage-pace` a name and icon:

```json
{
  "programs": {
    "ai-usage-pace": {
      "name": "AI Usage",
      "icon": "mods/ai-usage-pace/icon.svg"
    }
  }
}
```

The usage endpoints are unofficial and may change. This project is not affiliated with Anthropic, OpenAI, Google, or OpenRouter.
