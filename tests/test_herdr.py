import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ai_usage_pace import __version__, cli
from ai_usage_pace.herdr import install_herdr_mod

SOURCE = Path(__file__).resolve().parents[1] / "mods" / "ai-usage-pace"


@pytest.fixture
def install_paths(monkeypatch, tmp_path):
    home = tmp_path / "herdr"
    monkeypatch.setenv("HERDR_APP_HOME", str(home))
    executable = tmp_path / "tool"
    executable.touch(mode=0o755)
    command = tmp_path / "bin with 'spaces'" / "ai-usage-pace"
    command.parent.mkdir()
    command.symlink_to(executable)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(command.relative_to(tmp_path)), "--install-herdr-mod"])
    return home / "mods" / "ai-usage-pace", command


def test_cli_installs_mod(install_paths, capsys):
    target, command = install_paths
    cli.main()

    assert {path.name for path in target.iterdir()} == {"main.js", "mod.json", "icon.svg"}
    main = (target / "main.js").read_text().splitlines()
    assert main[0] == f"// Installed by ai-usage-pace {__version__}; do not edit."
    assert f"const COMMAND = {json.dumps(str(command))};" in main
    assert f"const STATE_DIR = {json.dumps(str(cli.STATE_DIR))};" in main
    for name in ("mod.json", "icon.svg"):
        assert (target / name).read_bytes() == (SOURCE / name).read_bytes()
    assert "README" in capsys.readouterr().out


def test_installer_falls_back_to_renamed_command_on_path(install_paths, monkeypatch):
    target, command = install_paths
    (command.parent / "ai-usage").symlink_to(command)
    monkeypatch.setenv("PATH", str(command.parent))
    monkeypatch.setattr(sys, "argv", ["missing-wrapper", "--install-herdr-mod"])

    cli.main()

    assert f"const COMMAND = {json.dumps(str(command))};" in (target / "main.js").read_text()


def test_mod_top_border_is_opt_in():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the Herdr mod's rendering")
    main = "\n".join(
        line for line in (SOURCE / "main.js").read_text().splitlines()
        if not line.startswith("import ")
    )
    script = r"""
import assert from "node:assert/strict";

class View {}
let layoutProps;
const props = () => layoutProps;
const theme = () => ({ border: "border" });
const builder = () => {
  const borders = [];
  return new Proxy({}, {
    get(_target, method, self) {
      if (method === "borders") return borders;
      return (...args) => {
        if (method === "border_t" || method === "border_color") borders.push([method, ...args]);
        return self;
      };
    },
  });
};
const h_flex = builder;
const div = builder;
""" + main + r"""
const mod = new AiUsage();
for (layoutProps of [undefined, {}, { border: true }, { border: false }]) {
  assert.deepEqual(mod.render().borders,
    layoutProps?.border === true ? [["border_t", 1], ["border_color", "border"]] : []);
}
"""
    result = subprocess.run(
        [node, "--input-type=module"], input=script, text=True, capture_output=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_mod_launches_and_reuses_view_for_installed_cache(install_paths, tmp_path, monkeypatch):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the Herdr mod's launch code")
    target, command = install_paths
    state_home = Path("state with 'spaces'")
    monkeypatch.setattr(cli, "STATE_DIR", state_home / "ai-usage")

    command.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' \"$XDG_STATE_HOME\" \"$@\" >> \"$CALL_LOG\"\n"
        "printf '{}\\n'\n"
    )
    shell = tmp_path / "login shell"
    shell.write_text(
        "#!/bin/sh\n"
        "[ \"$1\" = -lic ] || exit 2\n"
        "export XDG_STATE_HOME=/conflicting/login/state\n"
        "printf 'login startup\\n' >> \"$CALL_LOG\"\n"
        "exec /bin/sh -c \"$2\"\n"
    )
    shell.chmod(0o755)
    cli.main()

    # Stub only the Herdr APIs. Run both child processes for real, against
    # the fake executable above, to exercise argv and login-shell quoting.
    main = "\n".join(
        line for line in (target / "main.js").read_text().splitlines()
        if not line.startswith("import ")
    )
    log = tmp_path / "calls"
    script = r"""
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";

class View {}
const checking = () => false;
const home = () => process.env.HOME;
const watchFolder = (dir) => {
  console.log(dir);
  return new Promise(() => {});
};
const exec = (command, args) => {
  const result = spawnSync(command, args, { encoding: "utf8" });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
  return { code: result.status, stdout: result.stdout, stderr: result.stderr };
};
const visible = [];
const peeks = [];
const terminals = () => visible;
const hc = (args) => {
  assert.equal(args[0], "run");
  const [key, identity] = args[args.indexOf("--label") + 1].split("=");
  assert.equal(key, "herdr-ai-usage");
  assert.match(identity, /^v1-[a-f0-9]{16}$/);
  const [command, ...argv] = args.slice(args.indexOf("--") + 1);
  exec(command, argv);
  visible.push({ state: "live", address: "t2c", labels: { [key]: identity } });
  return { code: 0, stdout: '{"address":"t2c"}' };
};
const run = (name, args) => {
  assert.equal(name, "terminal.peek");
  peeks.push(args.terminal);
};
const notify = ({ body }) => assert.fail(body);
""" + main + r"""
function liveTerminal(address, identity) {
  return { state: "live", address, labels: { "herdr-ai-usage": identity } };
}
visible.push(
  liveTerminal("remote/t2c", viewIdentity(command(), cacheDir())),
  liveTerminal("t11", "view"),
  liveTerminal("t12", viewIdentity(command(), cacheDir()).replace(/^v1-/, "v0-")),
  liveTerminal("t13", viewIdentity("/another/ai-usage-pace", cacheDir())),
  liveTerminal("t14", viewIdentity(command(), "/another/state/ai-usage")),
);
const original = JSON.parse(JSON.stringify(visible));

const mod = new AiUsage();
const tasks = [];
const cx = { spawn: (fn) => tasks.push(fn), timer: { every() {} }, notify() {} };
mod.init({}, cx);
await tasks[0](cx);
assert.equal(mod.failure, "No service reported usage");
void tasks[1](cx);
await mod.showView(cx);
await mod.showView(cx);
assert.deepEqual(peeks, ["t2c", "t2c"]);
assert.equal(visible.length, original.length + 1);
assert.deepEqual(visible.slice(0, original.length), original);
"""
    result = subprocess.run(
        [node, "--input-type=module"], input=script, text=True, capture_output=True, timeout=10,
        env={
            **os.environ, "HOME": str(tmp_path), "SHELL": str(shell), "CALL_LOG": str(log),
            "XDG_STATE_HOME": "/conflicting/herdr/state",
        },
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(state_home.absolute() / "ai-usage")]
    assert log.read_text().splitlines() == [
        str(state_home.absolute()), "--json", "windows",
        "login startup", str(state_home.absolute()),
    ]


def test_reinstall_overwrites_own_files_only(install_paths):
    target, _ = install_paths
    cli.main()
    main = target / "main.js"
    installed = main.read_bytes()
    main.write_text("// Installed by ai-usage-pace 0.0.1; do not edit.\nold")
    (target / "mod.json").write_text("old")
    (target / "icon.svg").write_text("old")
    extra = target / "jsconfig.json"
    extra.write_text("leave me")

    cli.main()

    assert main.read_bytes() == installed
    for name in ("mod.json", "icon.svg"):
        assert (target / name).read_bytes() == (SOURCE / name).read_bytes()
    assert extra.read_text() == "leave me"


@pytest.mark.parametrize("name", ["main.js", "mod.json", "icon.svg"])
def test_refuses_foreign_files(install_paths, capsys, name):
    target, _ = install_paths
    target.mkdir(parents=True)
    (target / name).write_text("foreign")

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert "not installed by ai-usage-pace" in capsys.readouterr().err
    assert set(target.iterdir()) == {target / name}
    assert (target / name).read_text() == "foreign"


def test_refuses_symlink_in_owned_install(install_paths, tmp_path, capsys):
    target, _ = install_paths
    cli.main()
    foreign = tmp_path / "foreign"
    foreign.write_text("foreign")
    icon = target / "icon.svg"
    icon.unlink()
    icon.symlink_to(foreign)

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert "refusing to overwrite" in capsys.readouterr().err
    assert icon.is_symlink()
    assert foreign.read_text() == "foreign"


@pytest.mark.parametrize(
    "main, name",
    [
        ("const STATE_DIR = null;\n", "COMMAND"),
        ("const COMMAND = null;\n", "STATE_DIR"),
        ("const COMMAND = null;\nconst STATE_DIR = null;\nconst STATE_DIR = null;\n", "STATE_DIR"),
    ],
)
def test_requires_one_of_each_placeholder(install_paths, tmp_path, main, name):
    target, _ = install_paths
    source = tmp_path / "mod-source"
    source.mkdir()
    (source / "main.js").write_text(main)

    with pytest.raises(ValueError, match=f"expected exactly one line 'const {name} = null;'"):
        install_herdr_mod(cli.STATE_DIR, source)

    assert not target.exists()


def run_mod(script: str) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to exercise the Herdr mod's rendering")
    main = "\n".join(
        line for line in (SOURCE / "main.js").read_text().splitlines()
        if not line.startswith("import ")
    )
    stubs = r"""
import assert from "node:assert/strict";

class View {}
let layoutProps, root;
const ran = [];
const props = () => layoutProps;
const layout = () => root;
const run = (name, args) => ran.push([name, args]);
const settings = () => ({ zoom: 1 });
const home = () => "/home/me";
let exec = async () => ({ code: 0, stdout: "{}", stderr: "" });
const theme = () => new Proxy({}, { get: (_t, key) => key });
// Records each element's calls, and its text and children, so a test can
// find a handler or read what was drawn.
const builder = () => {
  const el = { calls: [], kids: [] };
  const self = new Proxy(el, {
    get(target, method) {
      if (method in target) return target[method];
      return (...args) => {
        if (method === "when") return args[0] ? args[1](self) : self;
        if (method === "child") target.kids.push(args[0]);
        else if (method === "children") target.kids.push(...args[0]);
        else target.calls.push([method, ...args]);
        return self;
      };
    },
  });
  return self;
};
const h_flex = builder, v_flex = builder, div = builder;
const handler = (el, id, name) => {
  const all = [];
  const walk = (e) => {
    if (!e || typeof e !== "object") return;
    if (e.calls.some(([m, v]) => m === "id" && v === id)) all.push(e);
    e.kids.forEach(walk);
  };
  walk(el);
  assert.equal(all.length, 1, `one element with id ${id}`);
  return all[0].calls.find(([m]) => m === name)[1];
};
const text = (e) => typeof e === "string" ? e : e && typeof e === "object" ? e.kids.map(text).join(" ") : "";
"""
    result = subprocess.run(
        [node, "--input-type=module"], input=stubs + main + script, text=True, capture_output=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_button_part_toggles_its_view_in_the_side_panel():
    run_mod(r"""
const mod = new AiUsage();
mod.services = [];
mod.refresh = () => {};
const tree = (hidden, active) => ({ id: "root", children: [
  { id: "panel", hidden, children: [{ id: "panel-body", active, children: [] }] },
] });
const click = () => handler(mod.render(), "usage-button", "on_click")({}, {});

layoutProps = { part: "button" };
for ([root] of [[tree(true, "usage")], [tree(false, "files")]]) {
  ran.length = 0;
  click();
  assert.deepEqual(ran, [
    ["layout.select", { stack: "panel-body", child: "usage" }],
    ["layout.show", { id: "panel" }],
  ]);
}
root = tree(false, "usage");
ran.length = 0;
click();
assert.deepEqual(ran, [["layout.hide", { id: "panel" }]]);

layoutProps = { part: "button", panel: "right", stack: "right-body", view: "ai" };
root = { id: "root", children: [{ id: "right", hidden: true, children: [{ id: "right-body", children: [] }] }] };
ran.length = 0;
click();
assert.deepEqual(ran, [
  ["layout.select", { stack: "right-body", child: "ai" }],
  ["layout.show", { id: "right" }],
]);
""")


def test_panel_part_shows_each_service_like_the_live_view():
    run_mod(r"""
globalThis.window = { paint_path: () => builder() };
const PathBuilder = { stroke: () => new Proxy({}, { get: (_t, m, self) => () => self }) };
const mod = new AiUsage();
mod.services = [
  { id: "claude", name: "Claude", status: "ok", plan: "pro", summary: null, fetchedAt: Date.now(), windows: [
    { label: "Session · 5h", used_percent: 40, amount: "40% used", window_seconds: 18000,
      resets_at: new Date(Date.now() + 3 * 3600_000).toISOString(), ahead_of_pace: 0.2, level: "danger" },
  ] },
  { id: "openrouter", name: "OpenRouter", status: "stale", error: "HTTP 500", plan: "prepaid",
    summary: { label: "Spend", text: "$1.50 today" }, fetchedAt: null, windows: [
    { label: "Workspace · daily", used_percent: 15, amount: "$1.50 / $10.00", show_remaining: false,
      window_seconds: 86400, resets_at: null, ahead_of_pace: null, level: "ok" },
  ] },
  { id: "chatgpt", name: "ChatGPT", status: "error", error: "Could not reach chatgpt.com", windows: [] },
  { id: "google", name: NAMES.google, status: "ok", plan: null, summary: null, fetchedAt: Date.now(), windows: [
    { label: "Gemini · 7d", used_percent: 15, amount: "85% left", show_remaining: true,
      window_seconds: 604800, resets_at: new Date(Date.now() + 86400_000).toISOString(), ahead_of_pace: null, level: "ok" },
  ] },
];
layoutProps = { part: "panel" };
const shown = text(mod.render());
for (const want of [
  "Claude", "pro", "Session · 5h", "40% used", "resets in 3h 0m", "on pace again in 1h 0m",
  "OpenRouter", "prepaid", "$1.50 / $10.00", "Spend", "$1.50 today", "Showing cached usage: HTTP 500",
  "Could not reach chatgpt.com",
  "Google AI", "Gemini · 7d", "85% left",
]) assert.ok(shown.includes(want), `${want} in: ${shown}`);

// The panel's refresh fetches now; the minute timer's doesn't.
const calls = [];
exec = async (_env, args) => { calls.push(args.slice(1)); return { code: 0, stdout: "{}", stderr: "" }; };
const tasks = [];
const cx = { spawn: (fn) => tasks.push(fn), notify() {} };
mod.busy = false;
handler(mod.render(), "usage-refresh", "on_click")({}, cx);
assert.equal(mod.fetching, true);
assert.ok(text(mod.render()).includes("fetching…"));
mod.refresh(cx);
await tasks.shift()(cx);
await tasks.shift()(cx);
assert.deepEqual(calls.map((a) => a.slice(1)), [["--json", "windows", "--refresh"], ["--json", "windows"]]);
assert.equal(mod.fetching, false);
""")


def test_glyphs_draw_only_the_windows_marked_for_rings():
    run_mod(r"""
const mod = new AiUsage();
const claude = { id: "claude", status: "ok", windows: [
  { key: "five_hour", window_seconds: 18000, used_percent: 10, in_rings: false },
  { key: "seven_day", window_seconds: 604800, used_percent: 20, in_rings: true },
] };
const chatgpt = { id: "chatgpt", status: "ok", windows: [{ key: "primary", used_percent: 5, in_rings: false }] };
mod.services = [claude, chatgpt];
mod.glyph = (_t, s) => s.id;
assert.deepEqual(mod.ringWindows(claude).map((w) => w.key), ["seven_day"]);
assert.deepEqual(mod.glyphs({}, 0), ["claude"]);
""")


def test_every_glyph_has_the_same_outer_diameter():
    run_mod(r"""
const edges = [1, 2, 3].map((n) => {
  const { stroke, radii } = rings(n);
  return radii[0] + stroke / 2;
});
assert.deepEqual(edges, [8, 8, 8]);
""")


def test_ring_tooltip_shows_only_label_and_percent_used():
    run_mod(r"""
globalThis.window = { paint_path: () => builder() };
const PathBuilder = { stroke: () => new Proxy({}, { get: (_t, m, self) => () => self }) };
const mod = new AiUsage();
const google = {
  id: "google", name: NAMES.google, status: "stale", error: "HTTP 500", plan: null,
  windows: [
    { label: "Gemini · 5h", used_percent: 1.4, amount: "99% left", show_remaining: true,
      window_seconds: 18000, resets_at: new Date(Date.now() + 4 * 3600_000).toISOString(), ahead_of_pace: null },
    { label: "Gemini · 7d", used_percent: 28.999999999999996, amount: "71% left", show_remaining: true,
      window_seconds: 604800, resets_at: new Date(Date.now() + 6 * 86400_000).toISOString(), ahead_of_pace: 0.2 },
    { label: "Claude · 5h", used_percent: 10, amount: "90% left", show_remaining: true, window_seconds: 18000 },
    { label: "Extra · 7d", used_percent: 0.5, amount: "99% left", show_remaining: true, window_seconds: 604800 },
  ],
};
const claude = {
  id: "claude", name: NAMES.claude, status: "ok", plan: "pro",
  windows: [{ label: "Session · 5h", used_percent: 66.6667, amount: "66% used", window_seconds: 18000 }],
};
mod.services = [google, claude];
for (layoutProps of [{ part: "button" }, undefined]) {
  root = { id: "root", children: [] };
  const rendered = mod.render();
  assert.equal(
    handler(rendered, "svc-google", "tooltip"),
    "Google AI\nClaude · 5h: 10% used\nGemini · 5h: 1% used\nGemini · 7d: 29% used",
  );
  assert.equal(
    handler(rendered, "svc-claude", "tooltip"),
    "Claude (pro)\nSession · 5h: 66% used",
  );
}
""")
