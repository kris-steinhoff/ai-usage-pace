# Changelog

## 0.3.2

- Signing out of a service after a 401 or 403 hides it in every view right away, instead of after the next fetch, and a forced refresh no longer brings the error back.
- The ChatGPT 401 message suggests `codex logout` when the plan has ended.

## 0.3.1

- The Herdr mod now installs under `mods/ai-usage-pace/`. Reinstall it with `ai-usage-pace --install-herdr-mod`, change layout references from `"mod": "ai-usage"` to `"mod": "ai-usage-pace"`, and update the optional icon in `programs.json` to `mods/ai-usage-pace/icon.svg`. Leave the block ID and the shared cache unchanged.
- The usage block has no top border by default. Layouts that pair it with `workspace-status` can turn the border on with `"props": { "border": true }` inside the block's `content`.
