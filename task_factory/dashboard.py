"""Static results dashboard: one self-contained HTML file with difficulty and model filters.

Reads only files that already exist (task packages, quality report, strengthening reports, the
multi-model agent results, optional Harbor validation lines and generation logs). No server, no API
calls. Re-run it any time to refresh the page.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)\s*\|", re.MULTILINE)
_GATEWAY = re.compile(r"BadGateway|Error code: 5\d\d|RateLimit")
_FAILED_LINE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)")
_ERROR_LINE = re.compile(r"^E\s+\S")
_VALIDATION = re.compile(r"^RESULT\s+(\S+)\s+nop=(\S+)\s+oracle=(\S+)", re.MULTILINE)
_BIG_LOG = 20_000_000  # bytes; agent logs larger than this are not scanned for router errors


def _text(p: Path | None) -> str | None:
    return p.read_text(encoding="utf-8", errors="replace") if p is not None and p.is_file() else None


def _json(p: Path | None):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p is not None and p.is_file() else None
    except (OSError, ValueError):
        return None


def _strengthen_rows(paths: list[Path]) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for p in paths:
        if p.exists():
            for m in _ROW.finditer(p.read_text(encoding="utf-8", errors="replace")):
                name, kb, kt, ka, _kt2, new = m.groups()
                rows[name] = {"kill_before": f"{kb}/{kt}", "kill_after": f"{ka}/{_kt2}", "new_tests": int(new)}
    return rows


def _load_results(agent_dir: Path | None) -> list[dict]:
    if not agent_dir:
        return []
    f = agent_dir / "live_results.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def _validation(path: Path | None) -> dict[str, dict[str, str]]:
    """Harbor nop/oracle rewards per task, from lines like: RESULT <task-id> nop=0.0 oracle=1.0"""
    txt = _text(path) or ""
    return {m.group(1): {"nop": m.group(2), "oracle": m.group(3)} for m in _VALIDATION.finditer(txt)}


def _enrich(r: dict, trial: Path | None, lists: dict | None) -> None:
    """Adds per-trial detail to one result: steps, router errors, failing tests and a failure category."""
    r.update(steps=None, gateway_errors=None, failing_tests=[], error_lines=[], trajectory=None,
             failure_category=None)
    has = trial is not None and trial.is_dir()
    failing, ctrf, out = None, None, ""
    if has:
        traj = trial / "mini-swe-agent.trajectory.json"
        if traj.is_file():
            r["trajectory"] = traj.as_posix()
            data = _json(traj)
            msgs = data.get("messages") if isinstance(data, dict) else None
            info = data.get("info") if isinstance(data, dict) else None
            stats = info.get("model_stats") if isinstance(info, dict) else None
            n_asst = sum(1 for m in msgs if isinstance(m, dict) and m.get("role") == "assistant") if isinstance(msgs, list) else 0
            r["steps"] = n_asst or (stats.get("api_calls") if isinstance(stats, dict) else None)  # one step = one assistant message
        log = trial / "mini-swe-agent.txt"
        if log.is_file() and log.stat().st_size <= _BIG_LOG:
            r["gateway_errors"] = sum(1 for line in _text(log).splitlines() if _GATEWAY.search(line))
        ctrf = _text(trial / "verifier_ctrf.json")
        out = _text(trial / "verifier_test-stdout.txt") or _text(trial / "test-stdout.txt") or ""
        try:
            tests = json.loads(ctrf)["results"]["tests"] if ctrf else None
            if tests is not None:
                failing = [t["name"] for t in tests if t.get("status") in ("failed", "error")]
        except (ValueError, KeyError, TypeError):
            failing = None
        if failing is None and out:
            failing = []
            for line in out.splitlines():
                m = _FAILED_LINE.match(line)
                if m:
                    failing.append(m.group(1))
            failing = list(dict.fromkeys(failing))
        errs = [re.sub(r"\s+", " ", line).strip()[:240] for line in out.splitlines() if _ERROR_LINE.match(line)]
        r["error_lines"] = list(dict.fromkeys(errs))[-3:]

    feat = (lists or {}).get("feat", set())
    p2p = (lists or {}).get("p2p", set())
    names = failing or []
    feat_fail = [n for n in names if n in feat]
    regress = [n for n in names if n in p2p or n.split("::")[0] in p2p]
    total = len(feat) or r.get("tests_total") or 0
    reward = r.get("reward") or 0
    if r.get("exception"):
        cat = "timed out / API error"
    elif reward >= 1:
        cat = None
    elif regress or (has and reward == 0 and ctrf is None):
        cat = "broke an existing test"
    else:
        n_fail = total - (r.get("tests_passed") or 0) if failing is None and total else len(feat_fail)
        if n_fail and total and n_fail >= total:
            cat = "no working solution"
        elif n_fail:
            cat = "missed an edge case"
        else:
            cat = "unclassified"
    shown = feat_fail + [n for n in names if n not in feat_fail]
    r["failing_tests"] = shown[:3]
    r["failure_category"] = cat


def _funnel(paths: list[Path]) -> list[dict]:
    """Per generation run: targets tried, accepted, repaired, first-try, attempts and the most common failed gates."""
    runs, seen = [], set()
    for p in paths:
        # a run's log may sit under a different name than the path given; fall back to generation_log.json next to it
        src = p if p.is_file() else p.with_name("generation_log.json")
        if not src.is_file() or src.resolve() in seen:
            continue
        seen.add(src.resolve())
        data = _json(src)
        recs = data.get("records") if isinstance(data, dict) else data
        if not isinstance(recs, list):
            continue
        recs = [x for x in recs if isinstance(x, dict)]
        gates: Counter = Counter()
        n_acc = n_rep = n_first = n_att = 0
        for rec in recs:
            atts = [a for a in (rec.get("attempts") or []) if isinstance(a, dict)]
            n_att += len(atts)
            gates.update(a.get("stage", "?") for a in atts if a.get("ok") is False)
            if rec.get("accepted") is True:
                n_acc += 1
                if len(atts) > 1:
                    n_rep += 1
                else:
                    n_first += 1
        runs.append({
            "label": f"{src.parent.name}/{src.name}",
            "model": data.get("model") if isinstance(data, dict) else None,
            "targets": len(recs), "accepted": n_acc, "repaired": n_rep, "first_try": n_first,
            "attempts": n_att, "gates": gates.most_common(3),
        })
    return runs


OUR_KEY = "team-key"  # billing key alias to count as ours (set locally; not published)
# dashboard model key -> model name on the billing export (provider prefix removed)
BILLING_NAME = {
    "gemini_low": "gemini-3.8-flash", "gemini": "gemini-3.8-flash", "qwen": "qwen.qwen3-coder-next",
    "kimi": "us.moonshotai.kimi-k3", "ergo": "global.amazon.ergo-1.0", "sonnet": "global.anthropic.claude-sonnet-4-6",
}
_PROVIDER = re.compile(r"^(?:bedrock|vertex_ai)/")
_SUM_KEYS = ("spend", "requests", "ok", "failed", "prompt", "completion", "cache_read", "cache_write", "total")


def _vals(r: dict) -> dict:
    """One billing export row as plain numbers. The three exports use slightly different column names."""
    def pick(*names):
        return next((r[k] for k in names if r.get(k) is not None), 0)
    return {
        "spend": round(float(pick("Spend ($)")), 6),
        "requests": int(pick("Requests")),
        "ok": int(pick("Successful", "Successful Requests")),
        "failed": int(pick("Failed", "Failed Requests")),
        "prompt": int(pick("Prompt Tokens")),
        "completion": int(pick("Completion Tokens")),
        "cache_read": int(pick("Cache Read Input Tokens")),
        "cache_write": int(pick("Cache Creation Input Tokens")),
        "total": int(pick("Total Tokens")),
    }


def _add(acc: dict, v: dict) -> None:
    for k in _SUM_KEYS:
        acc[k] = acc.get(k, 0) + v.get(k, 0)


def _export_rows(p: Path) -> tuple[dict, list]:
    d = json.loads(p.read_text(encoding="utf-8"))
    return (d.get("metadata") or {}), (d.get("data") or [])


def summarise_billing(models_export: Path, keys_export: Path | None = None,
                      daily_export: Path | None = None) -> dict:
    """Sanitised copy of the router's usage exports. Key IDs and raw rows are never kept.
    Provider prefixes (bedrock/, vertex_ai/) are removed from model names and same-day rows are merged."""
    meta, rows = _export_rows(models_export)
    by_model: dict[tuple[str, str], dict] = {}
    for r in rows:
        _add(by_model.setdefault((r["Date"], _PROVIDER.sub("", r["Model"])), {}), _vals(r))

    by_key: dict[tuple[str, str], dict] = {}
    if keys_export:
        for r in _export_rows(keys_export)[1]:
            alias = (r.get("Key Alias") or "").strip() or "(no alias)"  # the key ID column is not read
            if alias == "-":
                alias = "(no alias)"
            _add(by_key.setdefault((r["Date"], alias), {}), _vals(r))

    team_day = []
    if daily_export:
        for r in _export_rows(daily_export)[1]:
            team_day.append({"date": r["Date"], **_vals(r)})
    totals: dict = {}
    for v in (team_day or [{"date": k[0], **v} for k, v in by_model.items()]):
        _add(totals, v)

    return {
        "source": "Model router team usage exports (sanitised). No key IDs and no raw rows.",
        "export_date": meta.get("export_date"),
        "date_range": meta.get("date_range"),
        "totals": totals,
        "by_model_day": [{"date": d, "model": m, **v} for (d, m), v in sorted(by_model.items())],
        "by_key_day": [{"date": d, "alias": a, **v} for (d, a), v in sorted(by_key.items())],
        "team_day": team_day,
    }


def write_billing_summary(summary: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")


def _billed(b: dict | None) -> dict | None:
    if not b:
        return None
    return {
        "spend": round(b["spend"], 4), "requests": b["requests"], "ok": b["ok"], "failed": b["failed"],
        "prompt": b["prompt"], "completion": b["completion"], "cache_read": b["cache_read"],
        "total": b["total"],
        "per_ok": round(b["prompt"] / b["ok"]) if b["ok"] else None,  # average prompt tokens per successful request
        "cache_share": round(b["cache_read"] / b["prompt"], 4) if b["prompt"] else None,
    }


def _exact_cost(exact: dict | None, model: str, task: str) -> float | None:
    """Exact cost of one trial, from request-level logs matched to the trial's time window.
    Log task names may be cut short (the log file keeps 32 characters), so match by prefix."""
    for row in (exact or {}).get("per_trial", []):
        if row.get("model") == model and task.startswith(row.get("task", "")):
            return row.get("cost_usd")
    return None


def _usage(billing: dict | None, expert: dict | None, results: list[dict], models: list[str],
           exact: dict | None = None) -> dict | None:
    """Cost estimates. Estimate per run = (input + output tokens) x the model's blended price,
    where blended price = spend / total tokens on the latest billing day. The export has no task field,
    so per-task and per-run costs are estimates, not bills."""
    if not billing:
        return None
    day_rows = billing.get("by_model_day", [])
    price_date = max((r["date"] for r in day_rows), default=None)
    tot: dict[str, dict] = {}
    last: dict[str, dict] = {}
    for r in day_rows:
        _add(tot.setdefault(r["model"], {}), r)
        if r["date"] == price_date:
            _add(last.setdefault(r["model"], {}), r)
    prices = {name: v["spend"] / v["total"] * 1_000_000 for name, v in last.items() if v["total"] > 0}

    def price(m: str) -> float | None:
        return prices.get(BILLING_NAME.get(m, m))

    def cost(m: str, tin, tout) -> float | None:
        p = price(m)
        if p is None or tin is None or tout is None:
            return None
        return (tin + tout) * p / 1_000_000

    for r in results:
        exact_cost = _exact_cost(exact, r["model"], r["task"])
        r["cost_exact"] = exact_cost is not None
        r["est_cost"] = exact_cost if exact_cost is not None else cost(r["model"], r.get("tokens_in"), r.get("tokens_out"))

    exp = None
    if expert:
        exp = {"task": expert.get("task"), "note": expert.get("note", ""), "runs": []}
        for run in expert.get("runs", []):
            if run.get("model") in models or not models:
                exp["runs"].append({**run, "est_cost": cost(run["model"], run.get("input_tokens"), run.get("output_tokens"))})

    per_model: dict[str, dict] = {}
    for m in models:
        name = BILLING_NAME.get(m, m)
        ten = [r["est_cost"] for r in results if r["model"] == m and r.get("est_cost") is not None]
        ex = [x["est_cost"] for x in (exp or {}).get("runs", []) if x["model"] == m and x["est_cost"] is not None]
        trial_tokens = sum((r.get("tokens_in") or 0) + (r.get("tokens_out") or 0) for r in results if r["model"] == m)
        trial_tokens += sum((x.get("input_tokens") or 0) + (x.get("output_tokens") or 0)
                            for x in (exp or {}).get("runs", []) if x["model"] == m)
        per_model[m] = {
            "billing_name": name,
            "per_million": round(price(m), 4) if price(m) is not None else None,
            "est_ten": round(sum(ten), 4) if ten else None,
            "est_ten_trials": len(ten),
            "est_expert": round(sum(ex), 4) if ex else None,
            "trial_tokens": trial_tokens,
            "billed": _billed(tot.get(name)),
        }

    keys: dict[str, dict] = {}
    for r in billing.get("by_key_day", []):
        k = keys.setdefault(r["alias"], {"alias": r["alias"], "by_day": {}, "spend": 0.0, "requests": 0, "failed": 0})
        k["by_day"][r["date"]] = round(k["by_day"].get(r["date"], 0) + r["spend"], 4)
        k["spend"] += r["spend"]
        k["requests"] += r["requests"]
        k["failed"] += r["failed"]
    for k in keys.values():
        k["spend"] = round(k["spend"], 4)

    return {
        "price_date": price_date,
        "our_key": OUR_KEY,
        "team": _billed(billing.get("totals")),
        "keys": sorted(keys.values(), key=lambda k: -k["spend"]),
        "models": per_model,
        "expert": exp,
        "est_ten_total": round(sum(v["est_ten"] or 0 for v in per_model.values()), 4),
        "est_expert_total": round(sum(v["est_expert"] or 0 for v in per_model.values()), 4),
    }


def collect(tasks_dirs: list[Path], quality_json: Path | None, strengthen_reports: list[Path],
            agent_dir: Path | None, validation_results: Path | None = None,
            generation_reports: list[Path] | None = None, billing_summary: Path | None = None,
            expert_runs: Path | None = None, exact_costs: Path | None = None) -> dict:
    quality = json.loads(quality_json.read_text(encoding="utf-8")) if quality_json and quality_json.exists() else {}
    stab = {s["task"]: s for s in quality.get("stability", [])}
    cheat = {c["task"]: c for c in quality.get("anti_cheat", [])}
    streng = _strengthen_rows(strengthen_reports)
    results = _load_results(agent_dir)
    harbor = _validation(validation_results)

    tasks, checks = [], {}
    for root in tasks_dirs:
        for d in sorted(x for x in root.iterdir() if (x / "task.toml").exists()):
            meta = tomllib.loads((d / "task.toml").read_text(encoding="utf-8"))
            ids = json.loads((d / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
            p2p = _json(d / "tests" / "pass_to_pass.json") or []
            kws = meta.get("task", {}).get("keywords", [])
            requested = next((k.split(":", 1)[1] for k in kws if k.startswith("requested_difficulty:")), None)
            tid = d.name
            checks[tid] = {"feat": set(ids), "p2p": set(p2p)}
            tasks.append({
                "id": tid,
                "short": tid.replace("click-", ""),
                "description": meta.get("task", {}).get("description", ""),
                "subsystem": meta.get("metadata", {}).get("subsystem", ""),
                "set": root.name,
                "requested": requested or ("hard" if "hard" in root.name else "standard"),
                "tests": len(ids),
                "stable": stab.get(tid, {}).get("ok"),
                "anti_cheat": cheat.get(tid, {}).get("ok"),
                "cheats_blocked": sum(1 for r in cheat.get(tid, {}).get("rows", []) if r["hardened"] == 0.0),
                "cheats_total": len(cheat.get(tid, {}).get("rows", [])),
                "kill_before": streng.get(tid, {}).get("kill_before"),
                "kill_after": streng.get(tid, {}).get("kill_after"),
                "harbor": harbor.get(tid),
            })

    trial_root = agent_dir / "evidence" if agent_dir else None
    for r in results:  # minutes and tokens come from each trial's saved result summary
        trial = trial_root / r["model"] / r["task"] if trial_root else None  # folder names are the short task names
        d = _json(trial / "result_summary.json") if trial else None
        r.setdefault("minutes", None)
        r.setdefault("exception", None)
        r.setdefault("tokens_in", None)
        r.setdefault("tokens_out", None)
        if isinstance(d, dict):
            try:
                a, b = d.get("started_at"), d.get("finished_at")
                if a and b:
                    t0 = datetime.fromisoformat(a.replace("Z", "+00:00"))
                    t1 = datetime.fromisoformat(b.replace("Z", "+00:00"))
                    r["minutes"] = round((t1 - t0).total_seconds() / 60, 1)
            except (ValueError, TypeError, AttributeError):
                pass
            ex = d.get("exception_info") or {}
            r["exception"] = ex.get("exception_type")
            ar = d.get("agent_result") or {}
            r["tokens_in"], r["tokens_out"] = ar.get("n_input_tokens"), ar.get("n_output_tokens")
        # Harbor shortens folder names, so match a result's task to the full id by prefix
        full = next((t["id"] for t in tasks if t["id"].startswith(r["task"]) or r["task"].startswith(t["id"][:30])), r["task"])
        r["task"] = full
        _enrich(r, trial, checks.get(full))

    models = {r["model"] for r in results}
    listed = agent_dir / "models.txt" if agent_dir else None
    if listed and listed.exists():  # models.txt is the list of models shown; others stay on disk but are hidden
        names = {m.strip() for m in listed.read_text(encoding="utf-8").splitlines() if m.strip()}
        if names:
            results = [r for r in results if r["model"] in names]
            models = names
    usage = _usage(_json(billing_summary), _json(expert_runs), results, sorted(models), _json(exact_costs))
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "models": sorted(models),
        "tasks": tasks,
        "results": results,
        "matrix": quality.get("matrix"),
        "funnel": _funnel(generation_reports or []),
        "usage": usage,
    }


def render(data: dict, out: Path) -> None:
    payload = json.dumps(data).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(_TEMPLATE.replace("__DATA__", payload).encode("utf-8"))


_TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TaskSmith results</title>
<style>
:root{
  --bg:#fafafa;--card:#fff;--raised:#f4f4f5;--line:rgba(23,23,23,.1);--line2:rgba(23,23,23,.06);
  --t1:#171717;--t2:#525252;--t3:#737373;--accent:#0f766e;--accent-t:#fff;
  --ease:cubic-bezier(.22,1,.36,1)
}
:root[data-theme=dark]{
  --bg:#141415;--card:#19191b;--raised:#232325;--line:rgba(237,237,237,.1);--line2:rgba(237,237,237,.06);
  --t1:#ededed;--t2:#a1a1a6;--t3:#85858b;--accent:#2dd4bf;--accent-t:#06201c;color-scheme:dark}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;color:var(--t1);font:14px/20px ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
.mono,.num{font-family:ui-monospace,"Cascadia Mono","SF Mono",Consolas,monospace;font-variant-numeric:tabular-nums}
.wrap{max-width:1120px;margin:0 auto;padding:0 32px}
header.top{display:flex;justify-content:space-between;align-items:center;height:56px;border-bottom:1px solid var(--line)}
.brand{font-size:16px;font-weight:500;line-height:1}
.meta{font-size:12px;line-height:16px;color:var(--t3)}
header.top .right{display:flex;align-items:center;gap:16px}
.theme{display:inline-flex;gap:2px;padding:2px;background:var(--raised);border-radius:8px}
.theme button{all:unset;cursor:pointer;height:24px;padding:0 10px;border-radius:6px;font-size:12px;color:var(--t2)}
.theme button:hover{color:var(--t1)}
.theme button[aria-pressed=true]{background:var(--card);color:var(--t1);box-shadow:0 0 0 1px var(--line2)}
.theme button:focus-visible,.tabs button:focus-visible{outline:2px solid var(--t1);outline-offset:2px}
.tabs{display:flex;gap:24px;border-bottom:1px solid var(--line);margin:0 0 24px;overflow-x:auto;overflow-y:hidden;scrollbar-width:none}
.tabs button{all:unset;cursor:pointer;height:44px;display:inline-flex;align-items:center;color:var(--t3);border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap}
.tabs button:hover{color:var(--t1)}
.tabs button[aria-selected=true]{color:var(--t1);border-bottom-color:var(--t1)}
.tabpane[hidden]{display:none}
h1{font-size:28px;line-height:32px;font-weight:500;margin:40px 0 8px}
.lede{color:var(--t2);margin:0 0 32px;max-width:640px}
.controls{display:flex;flex-wrap:wrap;gap:16px;align-items:center;margin-bottom:24px}
.seg{display:inline-flex;gap:2px;padding:4px;background:var(--raised);border-radius:8px}
.seg button{all:unset;cursor:pointer;height:28px;padding:0 12px;border-radius:4px;color:var(--t2);display:inline-flex;align-items:center;gap:8px;transition:background-color .15s var(--ease),color .15s var(--ease)}
.seg button:hover{color:var(--t1)}
.seg button[aria-pressed=true]{background:var(--card);color:var(--t1);box-shadow:0 1px 2px rgba(0,0,0,.06),0 0 0 1px var(--line2)}
.seg button:focus-visible,select:focus-visible,.row:focus-visible{outline:2px solid var(--t1);outline-offset:2px}
.seg .c{font-size:12px;color:var(--t3)}
select{height:36px;padding:0 32px 0 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--t1);font:inherit;cursor:pointer}
label.f{font-size:12px;line-height:16px;color:var(--t3);margin-right:8px}
.figures{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid var(--line);border-radius:12px;background:var(--card);margin-bottom:40px}
.fig{padding:20px 24px}.fig+.fig{border-left:1px solid var(--line)}
.fig .n{font-size:28px;line-height:32px;font-weight:500;white-space:nowrap}
.fig .l{font-size:12px;line-height:16px;color:var(--t3);margin-top:4px}
h2{font-size:16px;line-height:24px;font-weight:500;margin:0 0 4px}
.sub{color:var(--t3);font-size:13px;margin:0 0 16px;max-width:680px}
section{margin-bottom:48px}
.panel{border:1px solid var(--line);border-radius:12px;background:var(--card);overflow-x:auto;-webkit-overflow-scrolling:touch}
.grid{width:100%;border-collapse:collapse}
.grid th{font-size:12px;line-height:16px;font-weight:400;color:var(--t3);text-align:left;padding:12px;border-bottom:1px solid var(--line);white-space:nowrap}
.grid tr{background:var(--card)}
.grid td:first-child{white-space:nowrap}
.stick th:first-child,.stick td:first-child{position:sticky;left:0;background:inherit;z-index:1}
.stick tr.row:hover,.stick tr.row:hover td:first-child{background:var(--raised)}
.grid td{padding:0 12px;height:44px;border-bottom:1px solid var(--line2);vertical-align:middle}
.grid tr:last-child td{border-bottom:0}
.wrapth th{white-space:normal;vertical-align:bottom}.wrapth td{padding:0 10px}.wrapth td:first-child{white-space:normal}
@media (max-width:720px){.wrapth th,.wrapth td{padding-left:3px;padding-right:3px}}
.row{cursor:pointer}.row:hover{background:var(--raised)}
.tname{font-weight:500;white-space:nowrap}.tier{font-size:12px;color:var(--t3);margin-left:8px;font-weight:400}
.tier.easy,.tier.medium,.tier.hard{color:var(--t2)}
.dots{display:inline-flex;flex-wrap:wrap;max-width:70px;gap:3px;vertical-align:middle}
.dot{width:7px;height:7px;border-radius:50%;border:1px solid var(--t3);box-sizing:border-box}
.dot.on{background:var(--accent);border-color:var(--accent)}
.cellv{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}.cellv .x{font-size:12px;color:var(--t3);min-width:28px}
.none{color:var(--t3)}
.empty{padding:24px 16px !important;height:auto !important}
.detail,.detail td{background:var(--bg)}.detail td{height:auto;padding:16px 16px 20px;white-space:normal !important}.detail td:first-child{position:static !important}
.detail p{margin:0 0 16px;color:var(--t2);max-width:720px}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:16px 24px;margin:0}
dt{font-size:12px;line-height:16px;color:var(--t3)}dd{margin:2px 0 0}
.kh{font-size:12px;line-height:16px;color:var(--t3);font-weight:400;margin:20px 0 8px}
.fbox{border:1px solid var(--line);border-radius:8px;background:var(--card);overflow:hidden}
.fail{padding:12px 16px}.fail+.fail{border-top:1px solid var(--line2)}
.fh{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline;font-size:13px;line-height:20px}
.fh span:first-child{font-weight:500}
.fail .mono{font-size:12px;line-height:16px;color:var(--t2);word-break:break-all;margin-top:4px}
.trj{font-size:12px;line-height:16px;color:var(--t3);margin-top:8px;word-break:break-all}
.bar{display:inline-block;width:96px;height:4px;border-radius:2px;background:var(--raised);vertical-align:middle;margin-right:8px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--t1)}
.sq td,.sq th{text-align:center;padding:0 8px;height:32px;font-size:12px}
.sq td:first-child,.sq th:first-child{text-align:left}
.sq .d{color:var(--accent);font-weight:500}.sq .z{color:var(--t3)}
.note{font-size:12px;line-height:16px;color:var(--t3);margin:12px 0 0;max-width:720px}
.foot{color:var(--t3);font-size:12px;line-height:16px;padding:24px 0 48px;border-top:1px solid var(--line);max-width:720px}
@media (max-width:900px){.hide-s{display:none}}
@media (max-width:720px){h1{font-size:22px;line-height:28px;margin-top:24px}.fig{padding:16px}.fig .n{font-size:22px;line-height:28px}.wrap{padding:0 16px}.figures{grid-template-columns:1fr 1fr}.fig:nth-child(3){border-left:0}.fig:nth-child(n+3){border-top:1px solid var(--line)}.controls{gap:12px}.seg{max-width:100%;overflow-x:auto}.meta{display:none}select{width:100%}.controls>div{max-width:100%}}
</style></head><body>
<div class="wrap">
<header class="top"><div class="brand">TaskSmith</div><div class="right"><div class="meta mono">updated <span id="gen"></span></div><span class="theme" id="theme" role="group" aria-label="Theme"><button type="button" data-t="system">System</button><button type="button" data-t="light">Light</button><button type="button" data-t="dark">Dark</button></span></div></header>
<h1>Which models solve which tasks</h1>
<p class="lede" id="lede"></p>
<div class="tabs" id="tabs" role="tablist"><button type="button" role="tab" data-p="results">Results</button><button type="button" role="tab" data-p="models">Models</button><button type="button" role="tab" data-p="quality">Task quality</button></div>
<div class="controls">
 <div><span class="f" style="font-size:12px;line-height:16px;color:var(--t3);margin-right:8px">Difficulty</span><span class="seg" id="diffs" role="group" aria-label="Difficulty"></span></div>
 <div><label class="f" for="model">Model</label><select id="model"></select></div>
</div>
<div class="figures" id="figs"></div>
<div class="tabpane" data-p="results">
<section><h2>Results</h2><p class="sub">Filled dot = test passed. Select a row for details and why each failed run failed. Details also show the estimated cost of the task.</p><div class="panel"><table class="grid stick" id="grid"></table></div></section>
<section><h2 id="exph">Expert task</h2><p class="sub" id="expsub"></p><div class="panel"><table class="grid wrapth" id="expert"></table></div>
<p class="note" id="expnote"></p></section>
</div>
<div class="tabpane" data-p="models" hidden>
<section><h2>Cost and usage</h2><p class="sub" id="usesub"></p>
<div class="figures" id="usefigs" style="margin-bottom:16px"></div>
<div class="panel"><table class="grid wrapth" id="cost"></table></div>
<p class="note" id="costnote"></p></section>
<section><h2>Run health</h2><p class="sub" id="healthsub"></p><div class="panel"><table class="grid" id="health"></table></div>
<p class="note" id="healthnote"></p></section>
<section><h2>Models</h2><p class="sub" id="boardsub"></p><div class="panel"><table class="grid" id="board"></table></div></section>
<section><h2>Efficiency</h2><p class="sub" id="effsub"></p><div class="panel"><table class="grid" id="eff"></table></div></section>
<section><h2>Models by difficulty</h2><p class="sub">Fully solved runs out of finished runs, per difficulty tier. Timed-out runs are not counted. Task counts are in the column headings.</p><div class="panel"><table class="grid" id="mxd"></table></div></section>
</div>
<div class="tabpane" data-p="quality" hidden>
<section><h2>Pipeline</h2><p class="sub">Task generation runs: targets tried, tasks accepted, accepted on the first attempt, and the gates that rejected attempts.</p><div class="panel"><table class="grid" id="funnel"></table></div>
<p class="note" id="funnelnote"></p></section>
<section><h2>Task isolation</h2><p class="sub">Share of a task's tests that pass with another task's reference solution. The diagonal is each task with its own solution. Everything else should be 0%, so no task can be passed by an unrelated change.</p><div class="panel"><table class="grid sq" id="matrix"></table></div></section>
<section><h2>Task checks</h2><p class="sub">Harbor checks: the do-nothing run (nop) should score 0 and the reference solution (oracle) should score 1. Shows pending until the validation results exist.</p><div class="panel"><table class="grid" id="checks"></table></div></section>
</div>
<div class="foot" id="foot"></div>
</div>
<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const NAMES = {gemini:'Gemini 3.8 Flash', gemini_low:'Gemini 3.8 Flash (low reasoning)', qwen:'Qwen3 Coder Next', kimi:'Kimi K3', ergo:'Ergo 1.0', sonnet:'Sonnet 4.6'};
const nm = m => NAMES[m] || m;
const dash = '<span class="none mono">&ndash;</span>';
const num = (v, d = 0) => v == null ? dash : Number(v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
const empty = (msg, cols) => `<tr><td class="none empty" colspan="${cols}">${msg}</td></tr>`;
const lost = r => r && r.exception && r.reward < 1;   // the agent hit the time limit or the API failed: not a model failure
const usd = v => v == null ? dash : (v > 0 && v < 0.01 ? '&lt;$0.01' : '$' + Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}));
const mln = v => v == null ? dash : (v / 1e6).toFixed(2) + 'M';
const shortDay = d => new Date(d + 'T00:00:00Z').toLocaleDateString('en-US', {month:'short', day:'numeric', timeZone:'UTC'});
const U = D.usage || null;   // cost and billing data (null when no billing summary exists)
const expRes = r => r.outcome === 'solved' ? `Solved, ${r.tests_passed}/${r.tests_total}`
  : (r.outcome === 'timed_out' ? '<span class="none">Timed out, no score</span>' : esc(r.outcome));
$('gen').textContent = D.generated;
function setTheme(t){
  try{ localStorage.setItem('ts-theme', t); }catch(e){}
  const dark = t==='dark' || (t==='system' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.querySelectorAll('#theme button').forEach(b=>b.setAttribute('aria-pressed', b.dataset.t===t));
}
let saved = 'system'; try{ saved = localStorage.getItem('ts-theme') || 'system'; }catch(e){}
document.querySelectorAll('#theme button').forEach(b=>b.onclick=()=>{saved=b.dataset.t;setTheme(saved);});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', ()=>{ if(saved==='system') setTheme('system'); });
setTheme(saved);
let tab = 'results';
function setTab(p){
  tab = p;
  document.querySelectorAll('.tabpane').forEach(x=>x.hidden = x.dataset.p!==p);
  document.querySelectorAll('#tabs button').forEach(b=>b.setAttribute('aria-selected', b.dataset.p===p));
  document.querySelector('.controls').hidden = p==='quality';
  $('figs').hidden = p==='quality';
}
document.querySelectorAll('#tabs button').forEach(b=>b.onclick=()=>setTab(b.dataset.p));
$('lede').textContent = `${D.tasks.length} generated feature tasks for pallets/click 8.5.1. Each model ran each task once with the same agent. One dot is one test.`;
const models = [...new Set([...(D.models||[]), ...D.results.map(r => r.model)])].sort((a,b)=>nm(a).localeCompare(nm(b)));
const byKey = {}; D.results.forEach(r => byKey[r.model+'|'+r.task] = r);

function tierOf(t){
  const rs = D.results.filter(r => r.task === t.id && !lost(r));
  if(!rs.length) return 'unrated';
  const mean = rs.reduce((a,r)=>a+r.reward,0)/rs.length;
  if(mean === 1) return 'easy';
  return mean >= 0.5 ? 'medium' : 'hard';
}
D.tasks.forEach(t => t.tier = tierOf(t));
const tierById = Object.fromEntries(D.tasks.map(t => [t.id, t.tier]));

let diff = 'all', model = 'all', open = null;
const TIERS = ['all','easy','medium','hard','unrated'];
const pct = x => Math.round(x*100) + '%';
const cap = s => s[0].toUpperCase() + s.slice(1);

$('model').innerHTML = '<option value="all">All models</option>' + models.map(m=>`<option value="${esc(m)}">${esc(nm(m))}</option>`).join('');
$('model').onchange = e => { model = e.target.value; draw(); };

function dots(r){
  if(!r) return dash;
  if(lost(r)) return '<span class="none mono" title="The agent hit the time limit or the API failed; to be re-run">timed out</span>';
  const total = r.tests_total, passed = r.tests_passed;
  if(!total){ return `<span class="cellv"><span class="dots"><span class="dot ${r.reward===1?'on':''}"></span></span><span class="x mono">${Number(r.reward).toFixed(2)}</span></span>`; }
  let h = ''; for(let i=0;i<total;i++) h += `<span class="dot ${i<passed?'on':''}"></span>`;
  return `<span class="cellv"><span class="dots">${h}</span><span class="x mono">${passed}/${total}${r.exception?'&dagger;':''}</span></span>`;
}

function failBlock(r){
  const score = r.tests_total ? `${r.tests_passed}/${r.tests_total} tests passed` : `reward ${Number(r.reward).toFixed(2)}`;
  const names = r.failing_tests || [];
  const body = names.length ? names.map(n=>`<div class="mono">${esc(n)}</div>`).join('')
    : (r.hint ? `<div class="mono">${esc(r.hint)}</div>` : '<div class="none">No failing test names saved.</div>');
  const errs = (r.error_lines || []).map(e=>`<div class="mono">${esc(e)}</div>`).join('');
  return `<div class="fail"><div class="fh"><span>${esc(nm(r.model))}</span><span class="mono">${score}</span><span>${esc(r.failure_category || 'unclassified')}</span></div>
    ${body}${errs}
    <div class="trj">Trajectory: ${r.trajectory ? `<span class="mono">${esc(r.trajectory)}</span>` : '<span class="none">not saved</span>'}</div></div>`;
}

function detail(t, cols){
  const rs = cols.map(m=>byKey[m+'|'+t.id]).filter(Boolean);
  const costd = rs.filter(r=>r.est_cost!=null);
  const estT = costd.reduce((a,r)=>a+r.est_cost,0);
  const perModel = cols.map(m=>byKey[m+'|'+t.id]).filter(r=>r && r.est_cost!=null)
    .map(r=>`<div><dt>${esc(nm(r.model))}</dt><dd class="num">${usd(r.est_cost)}</dd></div>`).join('');
  const bad = rs.filter(r=>r.reward<1);
  const why = bad.length ? `<h3 class="kh">Why these runs failed</h3><div class="fbox">${bad.map(failBlock).join('')}</div>`
    : (rs.length ? '<p class="none">Every finished run passed.</p>' : '<p class="none">No finished runs yet.</p>');
  const harbor = t.harbor ? `${esc(t.harbor.nop)} / ${esc(t.harbor.oracle)}` : '<span class="none">pending</span>';
  return `<tr class="detail"><td colspan="${cols.length+2}"><p>${esc(t.description)}</p><dl>
    <div><dt>Subsystem</dt><dd>${esc(t.subsystem||'core')}</dd></div>
    <div><dt>Tests</dt><dd class="num">${t.tests}</dd></div>
    <div><dt>Harbor nop / oracle</dt><dd class="mono">${harbor}</dd></div>
    <div><dt>Mutants killed</dt><dd class="num">${t.kill_after?`${esc(t.kill_before)} &rarr; ${esc(t.kill_after)}`:'&ndash;'}</dd></div>
    <div><dt>Stable over 3 runs</dt><dd>${t.stable==null?'&ndash;':(t.stable?'Yes':'No')}</dd></div>
    <div><dt>Cheats blocked</dt><dd class="num">${t.cheats_total?`${t.cheats_blocked}/${t.cheats_total}`:'&ndash;'}</dd></div>
    <div><dt>Requested difficulty</dt><dd>${cap(t.requested)}</dd></div>
    <div><dt title="Exact for the 10 tasks (matched to request logs). Expert task: estimate from tokens.">Cost, this task</dt><dd class="num">${costd.length?usd(estT):dash}</dd></div>${perModel}</dl>${why}</td></tr>`;
}

function draw(){
  $('diffs').innerHTML = TIERS.map(x=>{
    const n = x==='all' ? D.tasks.length : D.tasks.filter(t=>t.tier===x).length;
    return `<button type="button" aria-pressed="${x===diff}" data-d="${x}">${x==='all'?'All':cap(x)}<span class="c mono">${n}</span></button>`; }).join('');
  document.querySelectorAll('#diffs button').forEach(b=>b.onclick=()=>{diff=b.dataset.d;open=null;draw();});

  const ts = D.tasks.filter(t => diff==='all' || t.tier===diff);
  const tsIds = new Set(ts.map(t=>t.id));
  const scope = diff==='all' ? 'All tasks.' : `${cap(diff)} tasks only.`;
  const cols = model==='all' ? models : [model];
  const all = D.results.filter(r => tsIds.has(r.task) && cols.includes(r.model));
  const rs = all.filter(r=>!lost(r)), nlost = all.length - rs.length;
  const solved = rs.filter(r=>r.reward===1).length;
  const mean = rs.length ? rs.reduce((a,r)=>a+r.reward,0)/rs.length : null;
  $('figs').innerHTML = [
    [ts.length,'tasks shown'],
    [rs.length ? `${solved} of ${rs.length}` : '&ndash;', nlost ? `runs fully solved (${nlost} timed out, excluded)` : 'runs fully solved'],
    [mean===null?'&ndash;':pct(mean),'mean reward'],
    [`${ts.filter(t=>t.stable&&t.anti_cheat).length} of ${ts.length}`,'stable and cheat-proof'],
  ].map(([n,l])=>`<div class="fig"><div class="n num">${n}</div><div class="l">${l}</div></div>`).join('');

  let h = `<tr><th>Task</th><th class="hide-s">Tests</th>${cols.map(m=>`<th>${esc(nm(m))}</th>`).join('')}</tr>`;
  ts.forEach(t=>{
    h += `<tr class="row" tabindex="0" role="button" aria-expanded="${open===t.id}" data-id="${esc(t.id)}">
      <td><span class="tname">${esc(t.short)}</span><span class="tier ${t.tier}">${t.tier==='unrated'?'not rated':t.tier}</span></td>
      <td class="num hide-s">${t.tests}</td>${cols.map(m=>`<td>${dots(byKey[m+'|'+t.id])}</td>`).join('')}</tr>`;
    if(open===t.id) h += detail(t, cols);
  });
  $('grid').innerHTML = ts.length ? h : empty('No tasks match this filter.', cols.length+2);
  document.querySelectorAll('#grid .row').forEach(r=>{
    const go = ()=>{open = open===r.dataset.id ? null : r.dataset.id; draw();};
    r.onclick = go; r.onkeydown = e=>{ if(e.key==='Enter'||e.key===' '){e.preventDefault();go();} };
  });

  // Cost and usage (Models tab). Estimates come from our trial tokens; billed columns cover the whole model on the export
  if(U){
    const T = U.team || {};
    const ours = (U.keys||[]).find(k=>k.alias===U.our_key) || {spend:0, by_day:{}};
    const others = (U.keys||[]).filter(k=>k.alias!==U.our_key);
    const othersSpend = others.reduce((a,k)=>a+k.spend,0);
    const big = others[0];   // keys are sorted by spend, biggest first
    const dayTxt = Object.keys(ours.by_day).sort().map(d=>`${shortDay(d)} ${usd(ours.by_day[d])}`).join(', ');
    const trialCost = (U.est_ten_total||0) + (U.est_expert_total||0);
    $('usefigs').innerHTML = [
      [usd(ours.spend), `Our key (${esc(U.our_key)}): ${dayTxt || 'no spend'}`],
      [usd(othersSpend), big ? `Other keys. Largest is ${esc(big.alias)} at ${usd(big.spend)}; may not be ours` : 'Other keys'],
      [usd(T.spend), 'Team total on the export, all models and keys'],
      [usd(trialCost), 'Estimated cost of our trials (10 tasks and expert task)'],
    ].map(([n,l])=>`<div class="fig"><div class="n num">${n}</div><div class="l">${l}</div></div>`).join('');
    $('usesub').textContent = 'Estimated cost of our runs = (input + output tokens of each run) x that model\'s blended price per million tokens.';
    const rowsC = models.map(m => {
      const x = U.models[m] || {}, b = x.billed || null;
      return `<tr><td class="tname">${esc(nm(m))}</td><td class="num">${usd(x.est_ten)}</td><td class="num">${usd(x.est_expert)}</td>
        <td class="num">${usd(b && b.spend)}</td><td class="num hide-s">${num(b && b.requests)}</td><td class="num hide-s">${num(b && b.failed)}</td>
        <td class="num">${num(b && b.prompt)}</td><td class="num hide-s">${num(b && b.completion)}</td>
        <td class="num">${b && b.cache_share!=null ? pct(b.cache_share) : dash}</td><td class="num hide-s">${num(b && b.per_ok)}</td></tr>`;
    }).join('');
    const teamRow = `<tr><td class="tname">All models on the export</td><td class="num">${dash}</td><td class="num">${dash}</td>
        <td class="num">${usd(T.spend)}</td><td class="num hide-s">${num(T.requests)}</td><td class="num hide-s">${num(T.failed)}</td>
        <td class="num">${num(T.prompt)}</td><td class="num hide-s">${num(T.completion)}</td>
        <td class="num">${T.cache_share!=null ? pct(T.cache_share) : dash}</td><td class="num hide-s">${num(T.per_ok)}</td></tr>`;
    $('cost').innerHTML = '<tr><th>Model</th><th>Est. cost, 10 tasks</th><th>Est. cost, expert task</th><th>Billed spend</th><th class="hide-s">Requests</th><th class="hide-s">Failed</th><th>Prompt tokens</th><th class="hide-s">Completion tokens</th><th>Cache-read share</th><th class="hide-s">Avg prompt per request</th></tr>'
      + (rowsC || empty('No models in this run yet.', 10)) + teamRow;
    const prices = models.filter(m=>U.models[m] && U.models[m].per_million!=null)
      .map(m=>`${nm(m)} $${U.models[m].per_million.toFixed(2)}`).join(', ');
    const ties = models.filter(m=>U.models[m] && U.models[m].billed)
      .map(m=>`${nm(m)} ${mln(U.models[m].trial_tokens)} in our trials vs ${mln(U.models[m].billed.total)} billed`).join('; ');
    $('costnote').textContent = `Blended price per million tokens (spend divided by tokens on ${U.price_date || 'the latest day'}): ${prices}. `
      + `Token check: ${ties}. Billed columns cover all traffic for that model on the export, not only our trials. `
      + 'Totals are exact (billing export). Per-trial costs for the 10 tasks are exact: request logs were matched to each trial by time (overlapping trials split by token share). Expert-task runs and unmatched spend are estimates from tokens.';
  } else {
    $('usesub').textContent = 'No billing summary found. Run the dashboard with a billing summary file to show costs.';
    $('cost').innerHTML = '';
    $('usefigs').innerHTML = '';
    $('costnote').textContent = '';
  }

  // Expert task: one task under two agent time limits. Kept out of the 10-task grid and its tier counts.
  const ex = U && U.expert ? U.expert : null;
  if(ex){
    const xr = ex.runs.filter(r => cols.includes(r.model));
    $('expsub').textContent = `${ex.task}: the same task under a 10-minute and a 30-minute agent limit. A run that hits its limit has no score; that is a time-out, not a model failure.`;
    $('expert').innerHTML = '<tr><th>Model</th><th>Agent limit</th><th>Result</th><th>Minutes</th><th class="hide-s">Steps</th><th>Input tokens</th><th class="hide-s">Output tokens</th><th>Est. cost</th></tr>'
      + (xr.length ? xr.map(r=>`<tr><td class="tname">${esc(nm(r.model))}</td><td class="num">${num(r.limit_min)}-minute</td><td>${expRes(r)}</td><td class="num">${num(r.minutes,1)}</td><td class="num hide-s">${num(r.steps)}</td><td class="num">${num(r.input_tokens)}</td><td class="num hide-s">${num(r.output_tokens)}</td><td class="num">${usd(r.est_cost)}</td></tr>`).join('')
        : empty('No expert runs for these models.', 8));
    $('expnote').textContent = ex.note || '';
  } else {
    $('expert').innerHTML = empty('No expert runs file found.', 8);
    $('expnote').textContent = '';
  }

  // Run health: every finished trial, timed-out ones and router (gateway) errors from the agent logs
  $('healthsub').textContent = scope;
  const hrows = models.map(m=>{
    const xs = D.results.filter(x=>x.model===m && tsIds.has(x.task));
    const known = xs.filter(x=>x.gateway_errors!=null);
    return {m, n: xs.length, to: xs.filter(x=>x.exception).length, known: known.length,
      gwT: known.filter(x=>x.gateway_errors>0).length, gwL: known.reduce((a,x)=>a+x.gateway_errors,0)};
  });
  $('health').innerHTML = hrows.length ? '<tr><th>Model</th><th>Finished</th><th>Timed out or API error</th><th>Trials with router errors</th><th>Router error lines</th></tr>' +
    hrows.map(x=>`<tr><td class="tname">${esc(nm(x.m))}${x.n?'':` <span class="tier">${D.results.some(r=>r.model===x.m)?'none in this view':'no finished trial yet'}</span>`}</td><td class="num">${x.n}</td><td class="num">${x.to}</td><td class="num">${x.known?x.gwT:dash}</td><td class="num">${x.known?x.gwL:dash}</td></tr>`).join('')
    : empty('No models in this run yet.', 5);
  $('healthnote').textContent = 'Timed out or API error: the agent hit its time limit or the model API failed, so that run has no clean score. Router errors are 502 or rate-limit responses from the model gateway; the agent retries them automatically, so a trial can show router errors and still finish.';

  // Models board (unchanged measures; timed-out runs excluded)
  const rows = models.map(m=>{
    const r = D.results.filter(x=>x.model===m && tsIds.has(x.task) && !lost(x));
    const s = r.filter(x=>x.reward===1).length;
    const mn = r.length ? r.reduce((a,x)=>a+x.reward,0)/r.length : 0;
    const ms = r.filter(x=>x.minutes!=null);
    const tk = r.filter(x=>x.tokens_out!=null);
    return {m, n:r.length, s, mn, avg: ms.length ? (ms.reduce((a,x)=>a+x.minutes,0)/ms.length).toFixed(1) : null, tot: ms.length ? ms.reduce((a,x)=>a+x.minutes,0).toFixed(0) : null, tok: tk.length ? tk.reduce((a,x)=>a+x.tokens_out,0) : null};
  }).sort((a,b)=>b.mn-a.mn);
  $('boardsub').textContent = scope + ' Timed-out runs are not counted.';
  $('board').innerHTML = rows.length ? '<tr><th>Model</th><th>Runs</th><th>Fully solved</th><th>Mean reward</th><th>Avg minutes</th><th>Total minutes</th><th>Output tokens</th></tr>' +
    rows.map(x=>`<tr><td class="tname">${esc(nm(x.m))}</td><td class="num">${x.n}</td><td class="num">${x.s}</td>
      <td class="num"><span class="bar"><i style="width:${Math.round(x.mn*100)}%"></i></span>${pct(x.mn)}</td><td class="num">${x.avg??dash}</td><td class="num">${x.tot??dash}</td><td class="num">${x.tok==null?dash:x.tok.toLocaleString('en-US')}</td></tr>`).join('')
    : empty('No agent results yet.', 7);

  // Efficiency: every finished trial counts here, timed-out ones included, because they used the time
  $('effsub').textContent = scope + ' Minutes run from the start to the finish of each trial.';
  const erows = models.map(m=>{
    const xs = D.results.filter(x=>x.model===m && tsIds.has(x.task));
    const mins = xs.filter(x=>x.minutes!=null), st = xs.filter(x=>x.steps!=null);
    const ti = xs.filter(x=>x.tokens_in!=null), to = xs.filter(x=>x.tokens_out!=null);
    const sum = (arr,k) => arr.reduce((a,x)=>a+x[k],0);
    const tot = sum(mins,'minutes'), sv = xs.filter(x=>x.reward===1).length;
    return {m, n: xs.length, sv,
      avg: mins.length ? tot/mins.length : null, tot: mins.length ? tot : null,
      steps: st.length ? sum(st,'steps')/st.length : null,
      tin: ti.length ? sum(ti,'tokens_in') : null, tout: to.length ? sum(to,'tokens_out') : null,
      per10: mins.length && tot > 0 ? sv/(tot/10) : null};
  }).sort((a,b)=>(b.per10??-1)-(a.per10??-1));
  $('eff').innerHTML = erows.length ? '<tr><th>Model</th><th>Runs</th><th>Fully solved</th><th>Avg minutes</th><th>Total minutes</th><th>Avg steps</th><th>Input tokens</th><th>Output tokens</th><th>Solved per 10 min</th></tr>' +
    erows.map(x=>`<tr><td class="tname">${esc(nm(x.m))}</td><td class="num">${x.n}</td><td class="num">${num(x.n?x.sv:null)}</td><td class="num">${num(x.avg,1)}</td><td class="num">${num(x.tot,1)}</td><td class="num">${num(x.steps,1)}</td><td class="num">${num(x.tin)}</td><td class="num">${num(x.tout)}</td><td class="num">${num(x.per10,2)}</td></tr>`).join('')
    : empty('No models in this run yet.', 9);

  // Models by difficulty tier (not filtered by the difficulty buttons: it shows all tiers side by side)
  const TT = ['easy','medium','hard','unrated'];
  const ntier = TT.map(x=>D.tasks.filter(t=>t.tier===x).length);
  const mxrows = models.map(m => '<tr><td class="tname">'+esc(nm(m))+'</td>' + TT.map(x=>{
      const xs = D.results.filter(r=>r.model===m && !lost(r) && tierById[r.task]===x);
      return `<td class="num">${xs.length ? `<span class="mono">${xs.filter(r=>r.reward===1).length}/${xs.length}</span>` : dash}</td>`;
    }).join('') + '</tr>').join('');
  $('mxd').innerHTML = '<tr><th>Model</th>' + TT.map((x,i)=>`<th>${x==='unrated'?'Not rated':cap(x)} <span class="mono">${ntier[i]} task${ntier[i]===1?'':'s'}</span></th>`).join('') + '</tr>' +
    (mxrows || empty('No models in this run yet.', 5));

  // Pipeline funnel from the generation logs
  const F = D.funnel || [];
  $('funnel').innerHTML = F.length ? '<tr><th>Run</th><th>Targets tried</th><th>Accepted</th><th>Needed repairs</th><th>First try</th><th>LLM attempts</th><th>Most common failed gates</th></tr>' +
    F.map(f=>`<tr><td class="tname">${esc(f.label)}</td><td class="num">${f.targets}</td><td class="num">${f.accepted}</td><td class="num">${f.repaired}</td><td class="num">${f.first_try}</td><td class="num">${f.attempts}</td><td class="mono">${f.gates.length ? f.gates.map(([g,c])=>`${esc(g)} ${c}`).join(', ') : dash}</td></tr>`).join('')
    : empty('No generation reports found yet.', 7);
  $('funnelnote').textContent = F.map(f=>`${f.label}: ${f.targets} tried, ${f.accepted} accepted, ${f.first_try} on the first try.`).join(' ');

  const mx = D.matrix;
  if(mx){ const n = mx.names, sh = x=>x.replace('click-','').slice(0,12);
    $('matrix').innerHTML = '<tr><th>Tests of &darr; / solution of &rarr;</th>'+n.map(x=>`<th>${sh(x)}</th>`).join('')+'</tr>'+
      n.map(a=>`<tr><td>${sh(a)}</td>`+n.map(b=>{const v=mx.matrix[a][b];return `<td class="num ${a===b?'d':(v===0?'z':'')}">${v==null?'n/a':pct(v)}</td>`}).join('')+'</tr>').join(''); }

  // Task checks: Harbor nop/oracle, mutants, stability, cheats, tests
  $('checks').innerHTML = ts.length ? '<tr><th>Task</th><th>Tests</th><th>Nop</th><th>Oracle</th><th>Mutants killed</th><th>Stable over 3 runs</th><th>Cheats blocked</th></tr>' +
    ts.map(t=>`<tr><td class="tname">${esc(t.short)}</td><td class="num">${t.tests}</td>
      <td class="mono">${t.harbor ? esc(t.harbor.nop) : '<span class="none">pending</span>'}</td>
      <td class="mono">${t.harbor ? esc(t.harbor.oracle) : '<span class="none">pending</span>'}</td>
      <td class="num">${t.kill_after ? `${esc(t.kill_before)} &rarr; ${esc(t.kill_after)}` : dash}</td>
      <td>${t.stable==null ? dash : (t.stable ? 'Yes' : 'No')}</td>
      <td class="num">${t.cheats_total ? `${t.cheats_blocked}/${t.cheats_total}` : dash}</td></tr>`).join('')
    : empty('No tasks match this filter.', 7);

  $('foot').textContent = 'Difficulty is measured from these runs: easy when every model solved the task fully, medium when the mean reward is 50% or more, hard below that. Timed-out runs are left out of the averages, the solved counts and the difficulty tiers. One run per model and task, so treat it as indicative, not a ranking. Solved per 10 minutes is fully solved runs divided by total agent minutes / 10. † marks a run that hit an agent error or the 600 s limit but still reached a full score (reward 1), so it is graded as it stood. Totals are exact (billing export). Per-trial costs for the 10 tasks are exact (request logs matched to each trial time window); the expert task is estimated from tokens.';
}
draw();
setTab('results');
</script></body></html>
"""
