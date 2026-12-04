#!/usr/bin/env python3
"""KELVIN-LAYERS-0.1: Epistemic thermodynamic readiness over Warrant 3 stores.

Measures a repository layer's epistemic temperature in discrete Kelvin units:
  T_kelvin = open_obligations + unseeded_open_goals + challenged_lineages + stale_lineages

Phases:
  0K  FROZEN      (T_kelvin == 0 and pending_transitions == 0): crystal, ready to rely on
  0K* SUPERCOOLED (T_kelvin == 0 and pending_transitions > 0):  closures/releases await quorum
  >0K LIQUID      (T_kelvin > 0):                               active epistemic motion

Also audits counter-memory (`released` obligations) for explicit reopen triggers
("take up again when ..." / "reopen when ...").

Usage:
  python3 tools/kelvin.py [--root DIR ...] [--json]
  python3 tools/kelvin.py --selftest
"""
from __future__ import annotations

import argparse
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
    """Compute Kelvin thermodynamic metrics from an assessed Warrant 3 report."""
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

    for lid, lin in sorted((rep.get("lineages") or {}).items()):
        schema = lin.get("schema")
        state = lin.get("state")
        leaf_id = lin.get("leaf")
        leaf_body = (recs.get(leaf_id) or {}).get("body") or {}
        leaf_ver = versions.get(leaf_id) or {}
        leaf_pending = leaf_ver.get("guard") == "PENDING"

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

        if state == "done":
            done_obs += 1
        elif state == "released":
            res = list(eff_body.get("residual") or [])
            if has_reopen_trigger(res):
                released_with_trigger += 1
            else:
                released_without_trigger += 1
        elif state == "open":
            if ans:
                answered_goal_versions.add(ans)
            if leaf_pending and leaf_body.get("state") == "done":
                pending_done += 1
            elif leaf_pending and leaf_body.get("state") == "released":
                pending_release += 1
                res = list(leaf_body.get("residual") or [])
                if has_reopen_trigger(res):
                    released_with_trigger += 1
                else:
                    released_without_trigger += 1
            else:
                open_obs += 1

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
        "| Layer | Snapshot | T (K) | Phase | Open | Pending (`done`/`rel`) | Settled `done` | Deferred (`trigger`/`bare`) | Goals (`open`/`met`) |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        t_label = f"{r['kelvin']}K" + ("*" if r["phase"] == "SUPERCOOLED" else "")
        pend = f"{r['pending_done']}/{r['pending_release']}"
        def_s = f"{r['deferred_with_trigger']}/{r['deferred_missing_trigger']}"
        goals_s = f"{r['goals_open']}/{r['goals_met']}"
        lines.append(
            f"| `{r['layer']}` | `{r['snapshot']}` | **{t_label}** | `{r['phase']}` | "
            f"{r['open_obligations']} | {pend} | {r['done_obligations']} | {def_s} | {goals_s} |"
        )
    lines.append("")
    return "\n".join(lines)


def selftest() -> int:
    # 1. 0K FROZEN crystal: zero open obligations, zero pending transitions, zero challenges.
    frozen = measure_report(
        "crystal/sigma",
        {
            "snapshot": "0" * 64,
            "_recs": {
                "o1": {"body": {"state": "done", "statement": "proved"}},
            },
            "versions": {"o1": {"guard": "MET"}},
            "lineages": {
                "o1": {
                    "schema": "obligation@1",
                    "state": "done",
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
                "o1": {"body": {"state": "open", "statement": "audit D20"}},
                "o1_done": {"body": {"state": "done", "statement": "audit D20"}},
                "o2": {"body": {"state": "open", "statement": "mesh sync"}},
                "o2_rel": {
                    "body": {
                        "state": "released",
                        "statement": "mesh sync",
                        "residual": ["Deferred now. Take up again when core is air-gapped."],
                    }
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
                    "effective": "o1",
                    "leaf": "o1_done",
                    "verdict": "OK",
                    "reliance": "ELIGIBLE",
                },
                "o2": {
                    "schema": "obligation@2",
                    "state": "open",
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

    # 3. >0K LIQUID: open obligations + bare released item missing reopen trigger + challenged claim.
    liquid = measure_report(
        "layer/liquid",
        {
            "snapshot": "b" * 64,
            "_recs": {
                "g1": {"body": {"state": "open", "key": "G1", "text": "goal"}},
                "o1": {"body": {"state": "open", "statement": "unclosed debt"}},
                "o2": {"body": {"state": "released", "statement": "dropped idea", "residual": ["dropped without trigger"]}},
                "c1": {"body": {"state": "backed", "text": "claim"}},
            },
            "versions": {
                "g1": {"guard": "NONE"},
                "o1": {"guard": "NONE"},
                "o2": {"guard": "MET"},
                "c1": {"guard": "MET"},
            },
            "lineages": {
                "g1": {"schema": "goal@1", "state": "open", "effective": "g1", "leaf": "g1", "versions": ["g1"], "verdict": "OK", "reliance": "ELIGIBLE"},
                "o1": {"schema": "obligation@1", "state": "open", "effective": "o1", "leaf": "o1", "verdict": "OK", "reliance": "ELIGIBLE"},
                "o2": {"schema": "obligation@1", "state": "released", "effective": "o2", "leaf": "o2", "verdict": "OK", "reliance": "ELIGIBLE"},
                "c1": {"schema": "claim@1", "state": "backed", "effective": "c1", "leaf": "c1", "verdict": "CHALLENGED", "reliance": "STALE"},
            },
        },
    )
    assert liquid["kelvin"] == 4 and liquid["unseeded_goals"] == 1 and liquid["phase"] == "LIQUID", liquid
    assert liquid["deferred_missing_trigger"] == 1 and liquid["goals_open"] == 1, liquid

    md = render_markdown([frozen, supercooled, liquid])
    assert "| `crystal/sigma` |" in md and "**0K***" in md and "**4K**" in md, md

    with tempfile.TemporaryDirectory() as td:
        assert Path(td).exists()
    print("PASS: FROZEN (0K), SUPERCOOLED (0K*), LIQUID (>0K), pending transitions, and reopen-trigger audit")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Measure Warrant 3 layer readiness in Kelvin (KELVIN-LAYERS-0.1).")
    ap.add_argument("--root", action="append", default=[], help="Repository root containing .warrant/ (repeatable).")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown.")
    ap.add_argument("--selftest", action="store_true", help="Run deterministic unit controls.")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    roots = [Path(p) for p in (args.root or ["."])]
    rows = [measure_store(r) for r in roots]
    if args.json:
        print(json.dumps({"kelvin_layers": rows}, indent=2))
    else:
        sys.stdout.write(render_markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
