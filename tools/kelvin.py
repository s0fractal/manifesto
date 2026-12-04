#!/usr/bin/env python3
"""KELVIN-LAYERS-0.1: Epistemic thermodynamic readiness & Ecosystem Decision Score over Warrant 3 stores.

Measures a repository layer's epistemic temperature in discrete Kelvin units:
  T_kelvin = open_obligations + unseeded_open_goals + challenged_lineages + stale_lineages

Phases:
  0K  FROZEN      (T_kelvin == 0 and pending_transitions == 0): crystal, ready to rely on
  0K* SUPERCOOLED (T_kelvin == 0 and pending_transitions > 0):  closures/releases await quorum
  >0K LIQUID      (T_kelvin > 0):                               active epistemic motion

Also audits counter-memory (`released` obligations) for explicit reopen triggers
("take up again when ..." / "reopen when ..."), detects cross-actor echoes (where a `done`
or pending-`done` obligation serves a still-`open` obligation), and renders an offline
self-contained HTML Ecosystem Decision Score (`--html OUT`).

Usage:
  python3 tools/kelvin.py [--root DIR ...] [--json] [--html OUT]
  python3 tools/kelvin.py --selftest
"""
from __future__ import annotations

import argparse
from html import escape
import json
import re
import sys
import tempfile
from pathlib import Path

OBLIGATION_SCHEMAS = ("obligation@1", "obligation@2")
REOPEN_RE = re.compile(r"\b(take up again when|reopen when|revisit when)\b|повернутись,\s*коли", re.I)


def has_reopen_trigger(texts: list[str]) -> bool:
    return any(isinstance(t, str) and bool(REOPEN_RE.search(t)) for t in texts)


def measure_report(name: str, rep: dict) -> dict:
    """Compute Kelvin thermodynamic metrics, decision pool items, and echoes from a Warrant 3 report."""
    recs = rep.get("_recs") or {}
    versions = rep.get("versions") or {}
    open_obs = 0
    done_obs = 0
    pending_done = 0
    pending_release = 0
    released_with_trigger = 0
    released_without_trigger = 0
    challenged = 0
    stale = 0
    goals_open = 0
    goals_met = 0
    open_goal_versions: dict[str, set[str]] = {}
    answered_goal_versions: set[str] = set()
    goals: list[dict] = []
    goal_key_by_ver: dict[str, str] = {}
    items: list[dict] = []

    lineages = sorted((rep.get("lineages") or {}).items())

    for lid, lin in lineages:
        if lin.get("schema") != "goal@1":
            continue
        eff_id = lin.get("effective") or lid
        eff_body = (recs.get(eff_id) or {}).get("body") or {}
        g_key = str(eff_body.get("key") or lid[:12])
        vers = list(lin.get("versions") or [lid])
        for v in vers:
            goal_key_by_ver[v] = g_key
        goals.append({
            "id": lid,
            "key": g_key,
            "state": str(lin.get("state") or "open"),
            "text": str(eff_body.get("text") or eff_body.get("statement") or ""),
            "actor": str(lin.get("actor") or (recs.get(lid) or {}).get("actor") or ""),
        })

    for lid, lin in lineages:
        schema = lin.get("schema")
        state = lin.get("state")
        leaf_id = lin.get("leaf")
        leaf_rec = recs.get(leaf_id) or {}
        leaf_body = leaf_rec.get("body") or {}
        leaf_ver = versions.get(leaf_id) or {}
        leaf_pending = leaf_ver.get("guard") == "PENDING"
        actor = str(lin.get("actor") or (recs.get(lid) or {}).get("actor") or "")

        if lin.get("verdict") == "CHALLENGED" or state == "challenged":
            challenged += 1
        if lin.get("reliance") == "STALE":
            stale += 1

        if schema == "goal@1":
            if state == "met":
                goals_met += 1
            elif state == "open":
                goals_open += 1
                open_goal_versions[lid] = set(lin.get("versions") or [lid])
            continue

        if schema not in OBLIGATION_SCHEMAS:
            continue

        eff_id = lin.get("effective") or lid
        eff_body = (recs.get(eff_id) or {}).get("body") or {}
        ans = leaf_body.get("answers") or eff_body.get("answers")
        serves = sorted({str(s) for s in (leaf_body.get("serves") or eff_body.get("serves") or []) if s})

        if state == "done":
            done_obs += 1
            res = [str(r) for r in (eff_body.get("residual") or []) if r]
            eff_status = "done"
            stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
            trig = has_reopen_trigger(res)
        elif state == "released":
            res = [str(r) for r in (eff_body.get("residual") or []) if r]
            trig = has_reopen_trigger(res)
            if trig:
                released_with_trigger += 1
            else:
                released_without_trigger += 1
            eff_status = "released"
            stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
        elif state == "open":
            if ans:
                answered_goal_versions.add(ans)
            if leaf_pending and leaf_body.get("state") == "done":
                pending_done += 1
                eff_status = "pending_done"
                res = [str(r) for r in (leaf_body.get("residual") or []) if r]
                stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
                trig = has_reopen_trigger(res)
            elif leaf_pending and leaf_body.get("state") == "released":
                pending_release += 1
                eff_status = "pending_release"
                res = [str(r) for r in (leaf_body.get("residual") or []) if r]
                trig = has_reopen_trigger(res)
                if trig:
                    released_with_trigger += 1
                else:
                    released_without_trigger += 1
                stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
            else:
                open_obs += 1
                eff_status = "open"
                res = [str(r) for r in (eff_body.get("residual") or []) if r]
                stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
                trig = has_reopen_trigger(res)
        else:
            eff_status = str(state or "unknown")
            res = [str(r) for r in (eff_body.get("residual") or []) if r]
            stmt = str(eff_body.get("statement") or leaf_body.get("statement") or "")
            trig = has_reopen_trigger(res)

        items.append({
            "id": lid,
            "versions": list(lin.get("versions") or [lid]),
            "state": eff_status,
            "leaf_state": str(leaf_body.get("state") or state or ""),
            "pending": bool(leaf_pending),
            "actor": actor,
            "goal": goal_key_by_ver.get(str(ans), "-") if ans else "-",
            "statement": stmt,
            "residual": res,
            "has_trigger": trig,
            "serves": serves,
        })

    by_version: dict[str, dict] = {}
    for it in items:
        for v in it["versions"]:
            by_version[v] = it

    echoes: list[dict] = []
    seen_echo: set[tuple[str, str]] = set()
    for it in items:
        if it["state"] not in ("done", "pending_done"):
            continue
        for target_id in it["serves"]:
            target = by_version.get(target_id)
            if target is None or target["id"] == it["id"]:
                continue
            if target["state"] == "open" and (it["id"], target["id"]) not in seen_echo:
                seen_echo.add((it["id"], target["id"]))
                echoes.append({
                    "layer": name,
                    "done_id": it["id"],
                    "done_actor": it["actor"],
                    "done_state": it["state"],
                    "open_id": target["id"],
                    "open_actor": target["actor"],
                    "open_statement": target["statement"],
                })

    unseeded_goals = sum(1 for g_vers in open_goal_versions.values() if not (g_vers & answered_goal_versions))
    pending_total = pending_done + pending_release
    kelvin = open_obs + unseeded_goals + challenged + stale
    if kelvin == 0 and pending_total == 0:
        phase = "FROZEN"
    elif kelvin == 0:
        phase = "SUPERCOOLED"
    else:
        phase = "LIQUID"

    return {
        "layer": name,
        "snapshot": str(rep.get("snapshot") or "")[:12],
        "kelvin": kelvin,
        "phase": phase,
        "open_obligations": open_obs,
        "pending_done": pending_done,
        "pending_release": pending_release,
        "done_obligations": done_obs,
        "challenged": challenged,
        "stale": stale,
        "goals_open": goals_open,
        "unseeded_goals": unseeded_goals,
        "goals_met": goals_met,
        "deferred_with_trigger": released_with_trigger,
        "deferred_missing_trigger": released_without_trigger,
        "goals": goals,
        "items": items,
        "echoes": echoes,
    }


def measure_store(root: Path) -> dict:
    from warrant import repo as RP

    r = RP.Repo(str(root))
    _, _, repo_name = r.config()
    rep = r.report()
    return measure_report(repo_name or root.resolve().name, rep)


def render_markdown(rows: list[dict]) -> str:
    lines = [
        "# Kelvin Layer Readiness (`KELVIN-LAYERS-0.1`)",
        "",
        "| Layer | Snapshot | T (K) | Phase | Open | Pending (`done`/`rel`) | Settled `done` | Deferred (`trigger`/`bare`) | Goals (`open`/`met`) | Echoes |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    all_echoes: list[dict] = []
    for r in rows:
        t_label = f"{r['kelvin']}K" + ("*" if r["phase"] == "SUPERCOOLED" else "")
        pend = f"{r['pending_done']}/{r['pending_release']}"
        def_s = f"{r['deferred_with_trigger']}/{r['deferred_missing_trigger']}"
        goals_s = f"{r['goals_open']}/{r['goals_met']}"
        ec = len(r.get("echoes") or [])
        all_echoes.extend(r.get("echoes") or [])
        lines.append(
            f"| `{r['layer']}` | `{r['snapshot']}` | **{t_label}** | `{r['phase']}` | "
            f"{r['open_obligations']} | {pend} | {r['done_obligations']} | {def_s} | {goals_s} | {ec} |"
        )
    lines.append("")
    if all_echoes:
        lines += [
            "## Cross-Actor Echoes",
            "",
        ]
        for e in all_echoes:
            lines.append(
                f"- `{e['layer']}`: `{e['done_id'][:12]}` ({e['done_actor']}, `{e['done_state']}`) serves still-open "
                f"`{e['open_id'][:12]}` ({e['open_actor']}): {e['open_statement']}"
            )
        lines.append("")
    return "\n".join(lines)


def render_html(rows: list[dict]) -> str:
    """Render an offline self-contained HTML Ecosystem Decision Score (read-only projection)."""
    all_echoes = [e for r in rows for e in (r.get("echoes") or [])]
    cards_html = []
    for r in rows:
        phase = r["phase"]
        p_cls = phase.lower()
        t_label = f"{r['kelvin']}K" + ("*" if phase == "SUPERCOOLED" else "")
        cards_html.append(
            f'<button class="layer-card" data-layer-pick="{escape(r["layer"])}">'
            f'<div class="lc-top"><span class="lc-name">{escape(r["layer"])}</span>'
            f'<span class="pill {p_cls}">{escape(t_label)} {escape(phase)}</span></div>'
            f'<div class="lc-meta">snap <code>{escape(r["snapshot"])}</code> · '
            f'open <b>{r["open_obligations"]}</b> · pending {r["pending_done"]}/{r["pending_release"]} · '
            f'done {r["done_obligations"]} · deferred {r["deferred_with_trigger"]}/{r["deferred_missing_trigger"]} · '
            f'echoes {len(r.get("echoes") or [])}</div>'
            f"</button>"
        )

    echo_html = []
    for e in all_echoes:
        echo_html.append(
            f'<div class="echo-row" data-layer="{escape(e["layer"])}" data-status="echoes">'
            f'<span class="tag echo">ECHO</span> <code>{escape(e["layer"])}</code> · '
            f'<code>{escape(e["done_id"][:12])}</code> ({escape(e["done_actor"])}, {escape(e["done_state"])}) '
            f'→ still open <code>{escape(e["open_id"][:12])}</code> ({escape(e["open_actor"])}): '
            f'<span class="stmt">{escape(e["open_statement"])}</span>'
            f"</div>"
        )

    item_html = []
    echo_ids = {(e["layer"], e["open_id"]) for e in all_echoes} | {(e["layer"], e["done_id"]) for e in all_echoes}
    for r in rows:
        lname = r["layer"]
        for it in r.get("items") or []:
            st = it["state"]
            group = (
                "open" if st == "open"
                else "pending" if st in ("pending_done", "pending_release")
                else "deferred" if st == "released"
                else "done" if st == "done"
                else "other"
            )
            has_echo = "1" if (lname, it["id"]) in echo_ids else "0"
            res_html = ""
            if it["residual"]:
                res_parts = "; ".join(it["residual"])
                trig_badge = '<span class="tag trig">REOPEN TRIGGER</span> ' if it["has_trigger"] else '<span class="tag bare">NO TRIGGER</span> '
                res_html = f'<div class="item-res">{trig_badge}{escape(res_parts)}</div>'
            item_html.append(
                f'<article class="item-card" data-layer="{escape(lname)}" data-group="{group}" data-echo="{has_echo}">'
                f'<div class="ic-head">'
                f'<span class="tag st-{escape(group)}">{escape(st.upper())}</span>'
                f'<code>{escape(lname)}</code> · <code>{escape(it["id"][:12])}</code> · '
                f'<span class="actor">{escape(it["actor"])}</span> · goal <b>{escape(it["goal"])}</b>'
                f'</div>'
                f'<div class="item-stmt">{escape(it["statement"])}</div>'
                f'{res_html}'
                f'</article>'
            )

    layer_btns = "".join(
        f'<button class="chip" data-layer-btn="{escape(r["layer"])}">{escape(r["layer"])}</button>' for r in rows
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ecosystem Decision Score (KELVIN-LAYERS-0.1)</title>
<style>
:root {{ --bg:#0d1117; --card:#161b22; --line:#30363d; --fg:#e6edf3; --muted:#8b949e; --frozen:#3fb950; --super:#d29922; --liquid:#58a6ff; --warn:#f85149; --echo:#a371f7; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; padding:24px; font:14px/1.5 ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--fg); max-width:1160px; margin-inline:auto; }}
h1 {{ margin:0 0 6px; font-size:22px; }}
.sub {{ color:var(--muted); margin-bottom:18px; }}
.layers {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; margin-bottom:20px; }}
.layer-card {{ text-align:left; background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; color:var(--fg); cursor:pointer; }}
.layer-card.active {{ border-color:var(--liquid); }}
.lc-top {{ display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px; }}
.lc-name {{ font-weight:600; }}
.lc-meta {{ font-size:12px; color:var(--muted); }}
.pill {{ font-size:11px; padding:2px 8px; border-radius:999px; font-weight:600; border:1px solid var(--line); }}
.pill.frozen {{ color:var(--frozen); border-color:var(--frozen); }}
.pill.supercooled {{ color:var(--super); border-color:var(--super); }}
.pill.liquid {{ color:var(--liquid); border-color:var(--liquid); }}
.controls {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:14px; }}
.chip {{ background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:999px; padding:5px 12px; cursor:pointer; font-size:12px; }}
.chip.active {{ background:#1f6feb33; border-color:var(--liquid); }}
input[type=search] {{ background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:8px; padding:6px 10px; min-width:240px; margin-left:auto; }}
.panel {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; margin-bottom:18px; }}
.echo-row {{ padding:6px 0; border-bottom:1px solid #21262d; font-size:13px; }}
.echo-row:last-child {{ border-bottom:0; }}
.items {{ display:grid; gap:10px; }}
.item-card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; }}
.ic-head {{ font-size:12px; color:var(--muted); margin-bottom:5px; display:flex; flex-wrap:wrap; gap:6px; align-items:center; }}
.item-stmt {{ font-size:14px; }}
.item-res {{ margin-top:8px; font-size:12px; color:var(--muted); padding-top:6px; border-top:1px dashed var(--line); }}
.tag {{ font-size:10px; padding:2px 6px; border-radius:4px; font-weight:700; text-transform:uppercase; }}
.st-open {{ background:#1f6feb22; color:var(--liquid); }}
.st-pending {{ background:#d2992222; color:var(--super); }}
.st-deferred {{ background:#8b949e22; color:var(--muted); }}
.st-done {{ background:#3fb95022; color:var(--frozen); }}
.tag.echo {{ background:#a371f722; color:var(--echo); }}
.tag.trig {{ background:#3fb95022; color:var(--frozen); }}
.tag.bare {{ background:#f8514922; color:var(--warn); }}
.hidden {{ display:none !important; }}
</style>
</head>
<body>
<h1>Ecosystem Decision Score</h1>
<div class="sub">Read-only projection from local <code>.warrant/records.jsonl</code> stores (<code>KELVIN-LAYERS-0.1</code>)</div>
<section class="layers">{"".join(cards_html)}</section>
<div class="controls">
  <button class="chip active" data-filter="all">All</button>
  <button class="chip" data-filter="open">Open</button>
  <button class="chip" data-filter="pending">Pending</button>
  <button class="chip" data-filter="deferred">Deferred</button>
  <button class="chip" data-filter="echoes">Echoes ({len(all_echoes)})</button>
  <button class="chip" data-filter="done">Done</button>
  <input id="q" type="search" placeholder="Filter by text, actor, goal, or id...">
</div>
<div class="controls">
  <button class="chip active" data-layer-btn="__all__">All layers</button>
  {layer_btns}
</div>
{f'<section class="panel" id="echo-panel"><strong>Cross-Actor Echoes ({len(all_echoes)})</strong>{"".join(echo_html)}</section>' if all_echoes else ''}
<section class="items" id="items">{"".join(item_html)}</section>
<script>
let statusFilter = "all", layerFilter = "__all__", query = "";
function apply() {{
  document.querySelectorAll(".item-card").forEach((el) => {{
    const g = el.dataset.group, l = el.dataset.layer, echo = el.dataset.echo === "1";
    const okS = statusFilter === "all" || (statusFilter === "echoes" ? echo : g === statusFilter);
    const okL = layerFilter === "__all__" || l === layerFilter;
    const okQ = !query || el.textContent.toLowerCase().includes(query);
    el.classList.toggle("hidden", !(okS && okL && okQ));
  }});
  const ep = document.getElementById("echo-panel");
  if (ep) ep.classList.toggle("hidden", !(statusFilter === "all" || statusFilter === "echoes"));
}}
document.querySelectorAll("[data-filter]").forEach((b) => b.onclick = () => {{
  document.querySelectorAll("[data-filter]").forEach((x) => x.classList.remove("active"));
  b.classList.add("active"); statusFilter = b.dataset.filter; apply();
}});
document.querySelectorAll("[data-layer-btn],[data-layer-pick]").forEach((b) => b.onclick = () => {{
  layerFilter = b.dataset.layerBtn || b.dataset.layerPick;
  document.querySelectorAll("[data-layer-btn]").forEach((x) => x.classList.toggle("active", x.dataset.layerBtn === layerFilter));
  apply();
}});
document.getElementById("q").oninput = (e) => {{ query = e.target.value.trim().toLowerCase(); apply(); }};
</script>
</body>
</html>
"""


def selftest() -> int:
    # 1. 0K FROZEN crystal: zero open obligations, zero pending transitions, zero challenges.
    frozen = measure_report(
        "crystal/sigma",
        {
            "snapshot": "0" * 64,
            "_recs": {
                "o1": {"actor": "codex", "body": {"state": "done", "statement": "proved"}},
            },
            "versions": {"o1": {"guard": "MET"}},
            "lineages": {
                "o1": {
                    "schema": "obligation@1",
                    "state": "done",
                    "actor": "codex",
                    "effective": "o1",
                    "leaf": "o1",
                    "verdict": "OK",
                    "reliance": "ELIGIBLE",
                }
            },
        },
    )
    assert frozen["kelvin"] == 0 and frozen["phase"] == "FROZEN", frozen

    # 2. 0K* SUPERCOOLED: active obligations have pending closures/releases awaiting quorum.
    supercooled = measure_report(
        "layer/cooling",
        {
            "snapshot": "a" * 64,
            "_recs": {
                "o1": {"actor": "claude", "body": {"state": "open", "statement": "audit D20"}},
                "o1_done": {"actor": "claude", "body": {"state": "done", "statement": "audit D20"}},
                "o2": {"actor": "antigravity", "body": {"state": "open", "statement": "mesh sync"}},
                "o2_rel": {
                    "actor": "antigravity",
                    "body": {
                        "state": "released",
                        "statement": "mesh sync",
                        "residual": ["Deferred now. Take up again when core is air-gapped."],
                    },
                },
            },
            "versions": {
                "o1_done": {"guard": "PENDING"},
                "o2_rel": {"guard": "PENDING"},
            },
            "lineages": {
                "o1": {
                    "schema": "obligation@2",
                    "state": "open",
                    "actor": "claude",
                    "effective": "o1",
                    "leaf": "o1_done",
                    "verdict": "OK",
                    "reliance": "ELIGIBLE",
                },
                "o2": {
                    "schema": "obligation@2",
                    "state": "open",
                    "actor": "antigravity",
                    "effective": "o2",
                    "leaf": "o2_rel",
                    "verdict": "OK",
                    "reliance": "ELIGIBLE",
                },
            },
        },
    )
    assert supercooled["kelvin"] == 0 and supercooled["phase"] == "SUPERCOOLED", supercooled
    assert supercooled["pending_done"] == 1 and supercooled["pending_release"] == 1, supercooled
    assert supercooled["deferred_with_trigger"] == 1 and supercooled["deferred_missing_trigger"] == 0, supercooled

    # 3. >0K LIQUID + Cross-Actor Echo + HTML XSS escaping:
    liquid = measure_report(
        "layer/liquid",
        {
            "snapshot": "b" * 64,
            "_recs": {
                "g1": {"actor": "claude", "body": {"state": "open", "key": "G1", "text": "goal"}},
                "o1": {"actor": "claude", "body": {"state": "open", "statement": "unclosed debt <script>alert(1)</script>"}},
                "o1_ans": {"actor": "antigravity", "body": {"state": "done", "statement": "delivered", "serves": ["o1"]}},
                "o2": {"actor": "codex", "body": {"state": "released", "statement": "dropped idea", "residual": ["dropped without trigger"]}},
                "c1": {"actor": "codex", "body": {"state": "backed", "text": "claim"}},
            },
            "versions": {
                "g1": {"guard": "NONE"},
                "o1": {"guard": "NONE"},
                "o1_ans": {"guard": "MET"},
                "o2": {"guard": "MET"},
                "c1": {"guard": "MET"},
            },
            "lineages": {
                "g1": {"schema": "goal@1", "state": "open", "actor": "claude", "effective": "g1", "leaf": "g1", "versions": ["g1"], "verdict": "OK", "reliance": "ELIGIBLE"},
                "o1": {"schema": "obligation@1", "state": "open", "actor": "claude", "effective": "o1", "leaf": "o1", "verdict": "OK", "reliance": "ELIGIBLE"},
                "o1_ans": {"schema": "obligation@2", "state": "done", "actor": "antigravity", "effective": "o1_ans", "leaf": "o1_ans", "verdict": "OK", "reliance": "ELIGIBLE"},
                "o2": {"schema": "obligation@1", "state": "released", "actor": "codex", "effective": "o2", "leaf": "o2", "verdict": "OK", "reliance": "ELIGIBLE"},
                "c1": {"schema": "claim@1", "state": "backed", "actor": "codex", "effective": "c1", "leaf": "c1", "verdict": "CHALLENGED", "reliance": "STALE"},
            },
        },
    )
    assert liquid["kelvin"] == 4 and liquid["unseeded_goals"] == 1 and liquid["phase"] == "LIQUID", liquid
    assert liquid["deferred_missing_trigger"] == 1 and liquid["goals_open"] == 1, liquid
    assert len(liquid["echoes"]) == 1 and liquid["echoes"][0]["done_actor"] == "antigravity" and liquid["echoes"][0]["open_id"] == "o1", liquid["echoes"]

    md = render_markdown([frozen, supercooled, liquid])
    assert "| `crystal/sigma` |" in md and "**0K***" in md and "**4K**" in md and "## Cross-Actor Echoes" in md, md

    doc = render_html([frozen, supercooled, liquid])
    assert "<script>alert(1)</script>" not in doc and "&lt;script&gt;alert(1)&lt;/script&gt;" in doc
    for tab in ('data-filter="all"', 'data-filter="open"', 'data-filter="pending"', 'data-filter="deferred"', 'data-filter="echoes"', 'data-filter="done"'):
        assert tab in doc, tab
    assert "Cross-Actor Echoes (1)" in doc

    with tempfile.TemporaryDirectory() as td:
        assert Path(td).exists()
    print("PASS: FROZEN (0K), SUPERCOOLED (0K*), LIQUID (>0K), echoes, HTML escaping, and reopen-trigger audit")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Measure Warrant 3 layer readiness in Kelvin (KELVIN-LAYERS-0.1).")
    ap.add_argument("--root", action="append", default=[], help="Repository root containing .warrant/ (repeatable).")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown.")
    ap.add_argument("--html", metavar="OUT", help="Write self-contained HTML Decision Score to OUT (or '-' for stdout).")
    ap.add_argument("--selftest", action="store_true", help="Run deterministic unit controls.")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    roots = [Path(p) for p in (args.root or ["."])]
    rows = [measure_store(r) for r in roots]
    if args.html:
        html_doc = render_html(rows)
        if args.html == "-":
            sys.stdout.write(html_doc)
        else:
            out = Path(args.html)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(html_doc, encoding="utf-8")
    elif args.json:
        print(json.dumps({"kelvin_layers": rows}, indent=2))
    else:
        sys.stdout.write(render_markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
