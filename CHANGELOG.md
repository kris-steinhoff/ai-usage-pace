# Changelog

## 0.8.0

- `ai-usage-pace --recommend` now falls back to the non-exhausted selected service that is least ahead of pace (judged by each service's most-ahead general allowance, breaking ties by priority order) when every candidate is ahead of pace. Exhausted allowances (100% used or zero/negative dollar limits), failed refreshes, missing credentials, and excluded services still never qualify, and non-green allowances with unknown pace rank after known-pace ones.

## 0.6.0

- Add Google AI usage via Antigravity (`agy usage --json`) under the `google` service ID, including `--recommend` support (after Claude and ChatGPT, before OpenRouter) and Herdr mod display names.

## 0.5.1

- Every glyph in the Herdr mod is the same size; one with a single ring was larger than the rest. Reinstall the mod with `ai-usage-pace --install-herdr-mod`.

## 0.5.0

- A `[rings]` table in `~/.config/ai-usage-pace/config.toml` picks which windows each service's glyph draws in the Herdr mod. Reinstall the mod with `ai-usage-pace --install-herdr-mod`. `--json windows` adds each window's `in_rings`.

## 0.4.0

- The Herdr mod can show a **Usage** button with the rings beside the tabs (`"props": { "part": "button" }`) and the usage itself in the side panel (`"props": { "part": "panel" }`), drawn natively rather than as a peek at the live view. The status-row block is unchanged. See the README for the layout.
- `--json windows` adds each service's `plan` and `summary` and each window's `amount` and `show_remaining`, so other views can show what the live view does.
- `--refresh` fetches now rather than when the cache is due, as `Ctrl-R` does in the live view, still waiting out a rate limit's retry time. The Herdr panel's refresh uses it.

## 0.3.2

- Signing out of a service after a 401 or 403 hides it in every view right away, instead of after the next fetch, and a forced refresh no longer brings the error back.
- The ChatGPT 401 message suggests `codex logout` when the plan has ended.

## 0.3.1

- The Herdr mod now installs under `mods/ai-usage-pace/`. Reinstall it with `ai-usage-pace --install-herdr-mod`, change layout references from `"mod": "ai-usage"` to `"mod": "ai-usage-pace"`, and update the optional icon in `programs.json` to `mods/ai-usage-pace/icon.svg`. Leave the block ID and the shared cache unchanged.
- The usage block has no top border by default. Layouts that pair it with `workspace-status` can turn the border on with `"props": { "border": true }` inside the block's `content`.
