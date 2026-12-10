// Show AI service usage in a Herdr layout. The `ai-usage-pace` command shares
// a cache with the live view and only fetches when the cache is due for a refresh.
// Watching the cache lets the mod reflect changes from the live view right away.
//
// Each service is one glyph of nested rings, one ring per limit window, the
// longest window innermost. A ring fills with the share used. Its color goes
// by pace, not by the raw percent: 70% of a week with a day left is fine, 40%
// of five hours after twenty minutes is not.
//
// One mod in three places, told apart by props:
// - none: a status-bar block of rings; a click peeks at the live view.
// - `{ part: "button" }`: a "Usage" button with the rings, for a row such as
//   the tab row, that shows and hides the panel below in the layout's side
//   panel stack.
// - `{ part: "panel" }`: the usage itself as a native view, one card per
//   service with its bars, amounts, resets, and pace, for that stack. It
//   updates itself as the bar does, and its refresh fetches right away, so it
//   stands in for the live view.
import { View, div, PathBuilder } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { checking, exec, hc, home, layout, notify, props, run, settings, terminals, theme, watchFolder } from "herdr";

// ai-usage-pace --install-herdr-mod fills in the command path.
const COMMAND = null;
// ai-usage-pace --install-herdr-mod fills in the cache directory.
const STATE_DIR = null;

// What the button part toggles, unless its props name others: the column
// shown and hidden, the stack inside it, and this mod's child in that stack.
const PANEL = { panel: "panel", stack: "panel-body", view: "usage" };
const BLOCK_ID = "ai-usage";
const POLL_MS = 60_000;
const PAD_X = 14; // horizontal inset on each side of the status-bar rings
const GLYPH = 18; // px; the bar is 28 tall
const MAX_RINGS = 3;
const VIEW_LABEL = "herdr-ai-usage";
const VIEW_IDENTITY_VERSION = "v1";
const NAMES = { claude: "Claude", chatgpt: "ChatGPT", google: "Google AI", openrouter: "OpenRouter" };

const command = () => COMMAND ?? `${home()}/.local/bin/ai-usage-pace`;
const cacheDir = () => STATE_DIR ?? `${home()}/.local/state/ai-usage`;
// The CLI appends /ai-usage to XDG_STATE_HOME. Pin it for both launches so
// they write to the directory the mod watches, regardless of their environment.
const stateEnv = () => `XDG_STATE_HOME=${cacheDir().slice(0, -"/ai-usage".length) || "/"}`;
const shellQuote = (value) => `'${value.replace(/'/g, "'\\''")}'`;

// Hash the command/cache pair so terminal labels don't expose either path.
// Bump the version if the launch contract changes.
function viewIdentity(executable, cache) {
  const paths = JSON.stringify([executable, cache]);
  let hash = 0xcbf29ce484222325n;
  for (let i = 0; i < paths.length; i++) {
    hash = BigInt.asUintN(64, (hash ^ BigInt(paths.charCodeAt(i))) * 0x100000001b3n);
  }
  return `${VIEW_IDENTITY_VERSION}-${hash.toString(16).padStart(16, "0")}`;
}

function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = find(child, id);
    if (found) return found;
  }
  return null;
}

// How far the window is ahead of the even pace, as a share of its length,
// from `ai-usage-pace` (see `ahead_of_pace` there). Ahead at all means on track to
// run out before the reset; negative when behind pace, null when the window
// has no fixed length or reset time.
const ahead = (w) => w.ahead_of_pace ?? null;

// ok, warn, high, or danger, from `ai-usage-pace`, which colors its own bars by
// the same rule (see `level` there). The theme has no orange, so high shows
// in the warning color.
const level = (w) => w.level ?? "ok";
const levelColors = (t) => ({ ok: t.accent, warn: t.ansi3, high: t.ansi3, danger: t.ansi1 });

function duration(ms) {
  const mins = Math.round(ms / 60_000);
  const d = Math.floor(mins / 1440);
  const h = Math.floor((mins % 1440) / 60);
  const m = mins % 60;
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function untilReset(iso, now) {
  if (!iso) return "";
  const ms = Date.parse(iso) - now;
  if (!(ms > 0)) return "resetting";
  return `resets in ${duration(ms)}`;
}

// How long, with no further use, until the even pace catches up; null unless
// the window is ahead of pace by at least a minute.
function catchUp(w) {
  const a = ahead(w);
  if (a === null || !w.window_seconds) return null;
  const ms = a * w.window_seconds * 1000;
  return ms >= 60_000 ? ms : null;
}

// The amount as the CLI prints it; computed here only for an older CLI.
const amount = (w) => w.amount ?? `${Math.floor(w.used_percent)}% used`;

// Ring geometry for n rings in the glyph: radii outermost first, and a stroke
// that leaves a hairline between neighbours. The outer edge is the same for any
// n, so every glyph is the same size.
function rings(n) {
  const outer = GLYPH / 2 - 1;
  if (n === 1) return { stroke: 2.5, radii: [outer - 1.25] };
  const step = Math.min(3.5, (outer - 3) / (n - 1));
  const stroke = Math.min(2, step - 1);
  return { stroke, radii: Array.from({ length: n }, (_, i) => outer - stroke / 2 - i * step) };
}

const C = GLYPH / 2;
const at = (r, frac) => [C + r * Math.sin(frac * 2 * Math.PI), C - r * Math.cos(frac * 2 * Math.PI)];

// A circle as two half arcs, added to a builder as its own subpath.
function circle(b, r) {
  return b.move_to(C, C - r).arc_to(r, r, 0, false, true, C, C + r).arc_to(r, r, 0, false, true, C, C - r);
}

// Clockwise from twelve o'clock, `frac` of the way round.
function arc(b, r, frac) {
  if (frac >= 0.999) return circle(b, r);
  const [x, y] = at(r, frac);
  return b.move_to(C, C - r).arc_to(r, r, 0, frac > 0.5, true, x, y);
}

function layer(path, color) {
  return window.paint_path(path, color).absolute().top(0).left(0).size(GLYPH);
}

export default class AiUsage extends View {
  init(_props, cx) {
    this.services = null; // [{ id, name, status, error, plan, summary, windows }]
    this.failure = null;
    this.readAt = null;
    // `herdr-app check` runs init() for real; a check shouldn't run the script.
    if (checking()) return;
    this.refresh(cx);
    // The timer keeps pace current and lets the script fetch when it's due.
    cx.timer.every(POLL_MS, (cx) => this.refresh(cx));
    cx.spawn(async (cx) => {
      try {
        for (;;) {
          await watchFolder(cacheDir());
          this.refresh(cx);
        }
      } catch (e) {
        console.log(`ai-usage-pace: can't watch the cache, polling only: ${e?.message ?? e}`);
      }
    });
  }

  // A refresh asked for while one runs (a cache write it caused, or a click)
  // runs again after it, so the last change is never missed. A forced one
  // fetches now, as the live view's Ctrl-R does, instead of when the cache is due.
  refresh(cx, force = false) {
    if (this.busy) {
      this.again = true;
      this.forceAgain ||= force;
      return;
    }
    this.busy = true;
    this.fetching = force;
    this.again = this.forceAgain = false;
    if (force) cx.notify();
    cx.spawn(async (cx) => {
      try {
        const args = [stateEnv(), command(), "--json", "windows", ...(force ? ["--refresh"] : [])];
        const r = await exec("/usr/bin/env", args, { timeout: 120_000 });
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `exit ${r.code}`);
        const data = JSON.parse(r.stdout);
        // A service without credentials is hidden, as in the live view. One
        // that failed with nothing cached shows in the panel as its error.
        this.services = Object.entries(data)
          .filter(([, s]) => s.status !== "signed_out")
          .map(([id, s]) => ({
            id, name: NAMES[id] ?? id, status: s.status, error: s.error, plan: s.plan ?? null,
            summary: s.summary ?? null, fetchedAt: s.fetched_at ? Date.parse(s.fetched_at) : null, windows: s.windows,
          }));
        this.failure = this.ringed().length ? null : "No service reported usage";
        this.readAt = Date.now();
      } catch (e) {
        this.failure = `ai-usage-pace failed: ${e?.message ?? e}`;
      } finally {
        this.busy = this.fetching = false;
      }
      cx.notify();
      if (this.again) this.refresh(cx, this.forceAgain);
    });
  }

  // The services that have rings to draw.
  ringed() {
    return (this.services ?? []).filter((s) => (s.status === "ok" || s.status === "stale") && s.windows.length > 0);
  }

  // A layout block can't size itself to its content, so the content is
  // measured and the block resized to fit, leaving the row's other blocks
  // their room.
  fitBlock(contentWidth, extra, cx) {
    const id = props()?.block ?? BLOCK_ID;
    const px = Math.ceil(contentWidth / (settings()?.zoom ?? 1)) + extra;
    const current = find(layout(), id)?.size?.px;
    if (current !== undefined && Math.abs(current - px) <= 1) return;
    if (this.resizingTo === px) return;
    this.resizingTo = px;
    cx.spawn(async () => {
      run("layout.resize", { id, px });
      this.resizingTo = null;
    });
  }

  // The windows the CLI's config picks for the rings; all from an older CLI.
  pickedWindows(s) {
    return s.windows.filter((w) => w.in_rings !== false);
  }

  // The windows a glyph draws, outermost first: the shortest outside, the
  // longest (and those with no fixed length) inside.
  // Past MAX_RINGS, the ones furthest along their pace are kept.
  ringWindows(s) {
    const length = (w) => w.window_seconds ?? Infinity;
    let ws = this.pickedWindows(s);
    if (ws.length > MAX_RINGS) {
      const urgency = (w) => ahead(w) ?? w.used_percent / 100 - 1;
      ws = ws.sort((a, b) => urgency(b) - urgency(a)).slice(0, MAX_RINGS);
    }
    return ws.sort((a, b) => (length(a) === length(b) ? 0 : length(a) - length(b)));
  }

  tooltip(s, ws, now) {
    const lines = ws.map((w) => {
      const parts = [`${w.label}: ${amount(w)}`];
      const back = catchUp(w);
      if (back !== null) parts.push(`on pace again in ${duration(back)}`);
      const reset = untilReset(w.resets_at, now);
      if (reset) parts.push(reset);
      return parts.join(" · ");
    });
    const hidden = s.windows.length - ws.length;
    if (hidden > 0) lines.push(`${hidden} more in the ${props()?.part === "button" ? "panel" : "live view"}`);
    if (s.status === "stale") lines.push(`Stale: ${s.error ?? "last fetch failed"}`);
    return [s.plan ? `${s.name} (${s.plan})` : s.name, ...lines].join("\n");
  }

  glyph(t, s, now) {
    const ws = this.ringWindows(s);
    const { stroke, radii } = rings(ws.length);
    const colors = levelColors(t);

    const track = radii.reduce((b, r) => circle(b, r), PathBuilder.stroke(stroke)).build();
    const layers = [layer(track, t.border)];

    ws.forEach((w, i) => {
      const frac = Math.max(0, Math.min(1, w.used_percent / 100));
      if (frac > 0.005) {
        const color = s.status === "stale" ? t.dim : colors[level(w)];
        layers.push(layer(arc(PathBuilder.stroke(stroke), radii[i], frac).build(), color));
      }
    });

    // No label: hovering names the service.
    return div().id(`svc-${s.id}`).relative().size(GLYPH).flex_none()
      .tooltip(this.tooltip(s, ws, now)).children(layers);
  }

  // Peeks at the live view, `ai-usage-pace` with no flags, over the tab, the way
  // Herdr shows any tab-less terminal. It runs as a herdr-core terminal with no
  // tab (--no-parent, --rm: quitting it removes it) and stays running after the
  // peek closes, so the next click can reuse it if the launch identity matches.
  async showView(cx) {
    if (this.starting) return;
    this.starting = true;
    try {
      const identity = viewIdentity(command(), cacheDir());
      // Local addresses are bare IDs; remote addresses are machine/ID.
      const liveLocal = () => terminals().filter((t) =>
        t.state === "live" && t.address && !t.address.includes("/"));
      let address = liveLocal().find((t) => t.labels?.[VIEW_LABEL] === identity)?.address;
      if (!address) {
        // Load login credentials, then set the cache path after shell startup.
        const launch = `exec /usr/bin/env ${shellQuote(stateEnv())} ${shellQuote(command())}`;
        const r = await hc([
          "run", "--bg", "--json", "--no-parent", "--rm", "--label", `${VIEW_LABEL}=${identity}`, "--cwd", home(),
          "--", "/bin/sh", "-c", 'exec "${SHELL:-/bin/sh}" -lic "$1"', "sh", launch,
        ]);
        if (r.code !== 0) throw new Error(r.stderr.trim().split("\n").pop() || `hc run exited ${r.code}`);
        const out = JSON.parse(r.stdout);
        address = out.address ?? out.terminal?.address;
        if (!address) throw new Error("hc run printed no address");
        // hc returns before the app's terminal list has the new terminal.
        for (let waited = 0; !liveLocal().some((t) => t.address === address); waited += 100) {
          if (waited >= 5_000) throw new Error(`${address} didn't appear`);
          await cx.sleep(100);
        }
      }
      run("terminal.peek", { terminal: address });
    } catch (e) {
      notify({ title: "Couldn't show AI usage", body: String(e?.message ?? e), level: "error" });
    } finally {
      this.starting = false;
    }
  }

  render() {
    const t = theme();
    const part = props()?.part;
    if (part === "button") return this.renderButton(t);
    if (part === "panel") return this.renderPanel(t);
    return this.renderBar(t);
  }

  // Rings, or a word while there are none.
  glyphs(t, now) {
    const shown = this.ringed();
    // A service with no window picked for the rings has no glyph.
    if (shown.length) {
      return shown.filter((s) => this.pickedWindows(s).length).map((s) => this.glyph(t, s, now));
    }
    return [div().id("empty").text_color(t.dim).tooltip(this.failure ?? "Loading AI usage")
      .child(this.services === null && !this.failure ? "…" : "unavailable")];
  }

  renderBar(t) {
    const now = Date.now();
    const content = this.ringed().length ? this.glyphs(t, now)
      : [div().id("empty").text_color(t.dim).tooltip(this.failure ?? "Loading AI usage")
          .child(this.services === null && !this.failure ? "AI usage …" : "AI usage unavailable")];

    let root = h_flex().id("root").size_full().px(PAD_X).justify_end().items_center()
      .bg(t.chrome).text_size(11.8).cursor_pointer();
    if (props()?.border === true) root = root.border_t(1).border_color(t.border);

    return root
      .on_click((_e, cx) => {
        this.refresh(cx);
        cx.spawn((cx) => this.showView(cx));
      })
      .child(h_flex().id("content").flex_none().gap(12).items_center()
        .on_size_change((size, cx) => this.fitBlock(size.width, 2 * PAD_X, cx))
        .children(content));
  }

  // Sized and placed like the buttons beside the shipped layout's tabs: 28px
  // tall, in the bottom 40px of the 46px tab row.
  renderButton(t) {
    const p = { ...PANEL, ...props() };
    const root = layout();
    const panel = find(root, p.panel), stack = find(root, p.stack);
    const on = Boolean(panel && !panel.hidden && stack?.active === p.view);
    const button = h_flex().id("usage-button").h(28).px(8).gap(7).flex_none().items_center().rounded(7)
      .text_size(12.5).cursor_pointer()
      .when(on, (el) => el.bg(t.selected)).text_color(on ? t.foreground : t.muted)
      .hover((s) => s.bg(t.hover))
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
      .on_click((_e, cx) => {
        this.refresh(cx);
        if (on) return run("layout.hide", { id: p.panel });
        run("layout.select", { stack: p.stack, child: p.view });
        run("layout.show", { id: p.panel });
      })
      .child("Usage")
      .child(h_flex().gap(5).items_center().children(this.glyphs(t, Date.now())));
    return h_flex().size_full().items_end().justify_end().pr(8)
      .child(h_flex().id("usage-button-content").h(40).flex_none().items_center()
        .on_size_change((size, cx) => this.fitBlock(size.width, 8, cx))
        .child(button));
  }

  renderPanel(t) {
    const now = Date.now();
    const services = this.services ?? [];
    const fetched = services.map((s) => s.fetchedAt).filter(Boolean);
    const updated = fetched.length ? new Date(Math.max(...fetched)) : null;
    // As the live view prints it. Herdr's runtime ignores toLocaleTimeString's options.
    const clock = (d) => [d.getHours(), d.getMinutes()].map((n) => String(n).padStart(2, "0")).join(":");

    const body = services.length
      ? services.map((s) => this.card(t, s, now))
      : [div().px(4).py(8).text_color(t.dim).child(this.failure ?? "Loading AI usage…")];

    return v_flex().size_full().min_h(0).text_size(13)
      .child(h_flex().h(32).px(16).flex_none().items_center().justify_between()
        .child(div().font_medium().text_color(t.foreground).child("Usage"))
        .child(h_flex().gap(8).items_center().text_color(t.dim).text_size(11.5)
          .child(this.fetching ? "fetching…" : updated !== null ? `updated at ${clock(updated)}` : "")
          .child(div().id("usage-refresh").px(4).rounded(4).text_size(13).cursor_pointer()
            .hover((s) => s.bg(t.hover).text_color(t.foreground))
            .tooltip("Fetch now. Otherwise usage is fetched every 10 minutes, and never before a rate limit's retry time.")
            .on_click((_e, cx) => this.refresh(cx, true))
            .child("↻"))))
      .child(v_flex().id("usage-list").flex_1().min_h(0).overflow_y_scrollbar()
        .child(v_flex().flex_none().px(12).pb(12).gap(10)
          .children(body)
          .when(services.length > 0 && this.failure && !this.failure.startsWith("No service"), (el) =>
            el.child(div().px(4).text_size(11.5).text_color(t.ansi1).child(this.failure)))));
  }

  // One service: its name and plan, a bar per window, then the line the live
  // view prints under its bars, and why the numbers may be old.
  card(t, s, now) {
    const stale = s.status === "stale";
    const head = h_flex().items_center().justify_between()
      .child(div().font_medium().text_color(t.foreground).child(s.name))
      .when(Boolean(s.plan), (el) => el.child(div().text_size(11.5).text_color(t.dim).child(s.plan)));
    let card = v_flex().id(`usage-${s.id}`).p(12).gap(10).rounded(9).bg(t.raised).border_1().border_color(t.border)
      .child(head);
    if (s.status === "error") {
      return card.child(div().text_size(12).text_color(t.ansi1).child(s.error ?? "No usage fetched yet"));
    }
    if (!s.windows.length && !s.summary) {
      card = card.child(div().text_size(12).text_color(t.dim).child("No active usage windows"));
    }
    card = card.children(s.windows.map((w, i) => this.windowRow(t, s, w, i, now)));
    if (s.summary) {
      card = card.child(h_flex().gap(8).text_size(12)
        .child(div().flex_none().text_color(t.muted).child(s.summary.label))
        .child(div().min_w(0).text_color(t.foreground).child(s.summary.text)));
    }
    if (stale) {
      card = card.child(div().text_size(11.5).text_color(t.ansi3)
        .child(`Showing cached usage: ${s.error ?? "the last fetch failed"}`));
    }
    return card;
  }

  windowRow(t, s, w, i, now) {
    const color = s.status === "stale" ? t.dim : levelColors(t)[level(w)];
    const used = Math.max(0, Math.min(100, w.used_percent));
    // A share or balance left drains from the left, so its edge sits where a
    // filling bar's would for the same usage, as in the live view.
    const shown = w.show_remaining ? 100 - used : used;
    const fill = div().h_full().rounded(3).bg(color).w(`${shown > 0 ? Math.max(shown, 1.5) : 0}%`);
    const bar = h_flex().h(6).w_full().rounded(3).bg(t.border).overflow_hidden()
      .when(w.show_remaining, (el) => el.justify_end())
      .child(fill);

    const back = catchUp(w);
    const reset = untilReset(w.resets_at, now);
    const notes = [
      reset && div().text_color(t.dim).child(reset),
      back !== null && div().text_color(color).child(`on pace again in ${duration(back)}`),
    ].filter(Boolean);

    return v_flex().id(`usage-${s.id}-${i}`).gap(5)
      .tooltip(back !== null
        ? `${w.label} is ${Math.round(ahead(w) * 100)}% ahead of pace: at this rate it runs out before it resets. `
          + `Back on pace in ${duration(back)} with no further use.`
        : w.label)
      .child(h_flex().items_center().justify_between().gap(8).text_size(12.5)
        .child(div().min_w(0).truncate().text_color(t.muted).child(w.label))
        .child(div().flex_none().font_medium().text_color(color).child(amount(w))))
      .child(bar)
      .when(notes.length > 0, (el) => el.child(h_flex().justify_between().gap(8).text_size(11.5).children(notes)));
  }
}
