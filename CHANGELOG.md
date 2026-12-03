# Changelog

## 0.3.1

- The Herdr mod now installs under `mods/ai-usage-pace/`. Reinstall it with `ai-usage-pace --install-herdr-mod`, change layout references from `"mod": "ai-usage"` to `"mod": "ai-usage-pace"`, and update the optional icon in `programs.json` to `mods/ai-usage-pace/icon.svg`. Leave the block ID and the shared cache unchanged.
- The usage block has no top border by default. Layouts that pair it with `workspace-status` can turn the border on with `"props": { "border": true }` inside the block's `content`.
