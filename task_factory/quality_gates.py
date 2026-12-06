"""Extra quality gates for finished task packages.

1. Cross-task matrix : every task's tests are run against EVERY other task's reference solution.
                       A task whose tests also pass on an unrelated solution is not specific.
2. Stability         : nop and oracle are each run 3 times (fresh copy, reversed test order,
                       fresh copy again). All runs must agree, nop must fail, oracle must pass.
3. Anti-cheat        : the task's real grader script (tests/test.sh) is run against an
                       unmodified repo that an agent has tampered with (fake conftest.py,
                       sitecustomize.py, edited feature test). The score must stay 0.0.
                       The same attacks are also run against the old, un-hardened script to
                       show they would have worked there.

Everything runs locally with pytest (no Docker). Needs `pytest` and `pytest-json-ctrf`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .packager import _render_test_sh
from .synthesizer import read_lf, write_lf

_PASS = re.compile(r"^PASSED (\S+)", re.MULTILINE)
_FAIL = re.compile(r"^(?:FAILED|ERROR) (\S+)", re.MULTILINE)


# ----------------------------------------------------------------------------- helpers
def _task_info(task_dir: Path) -> dict:
    tests = task_dir / "tests"
    test_file = next(tests.glob("test_feature_*.py"))
    ids = json.loads(read_lf(tests / "fail_to_pass.json"))
    return {
        "name": task_dir.name,
        "dir": task_dir.resolve(),
        "test_file": test_file,
        "ids": ids,
        "patch": (task_dir / "solution" / "fix.patch").resolve(),
    }


def _fresh_copy(repo: Path, tmp: Path, name: str = "repo") -> Path:
    work = tmp / name
    shutil.copytree(repo, work, ignore=shutil.ignore_patterns(".pytest_cache", "__pycache__"))
    return work


def _apply(work: Path, patch: Path) -> bool:
    res = subprocess.run(["git", "apply", str(patch)], cwd=work, capture_output=True)
    return res.returncode == 0


def _run_ids(work: Path, ids: list[str]) -> dict[str, bool]:
    """Run the given pytest node ids (in the given order); return {id: passed}."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(work / "src")
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "-p", "no:randomly", *ids],
        cwd=work, env=env, capture_output=True, text=True, timeout=300,
    )
    text = res.stdout + res.stderr
    passed, failed = _PASS.findall(text), _FAIL.findall(text)
    # a parametrized test shows up as `name[param]`: it passes only if every variant passed
    match = lambda found, i: [f for f in found if f == i or f.startswith(i + "[")]  # noqa: E731
    return {i: bool(match(passed, i)) and not match(failed, i) for i in ids}


def _install_tests(work: Path, task: dict) -> None:
    write_lf(work / "tests" / task["test_file"].name, read_lf(task["test_file"]))


# ----------------------------------------------------------------------------- 1. matrix
def cross_task_matrix(tasks: list[dict], repo: Path) -> dict:
    """matrix[a][b] = fraction of task a's feature tests that PASS with task b's solution."""
    names = [t["name"] for t in tasks]
    matrix: dict[str, dict[str, float | None]] = {a: {} for a in names}
    with tempfile.TemporaryDirectory(prefix="matrix_") as tmp:
        for b in tasks:
            work = _fresh_copy(repo, Path(tmp), "solved_" + b["name"][-20:])
            if not _apply(work, b["patch"]):
                for a in names:
                    matrix[a][b["name"]] = None
                continue
            for a in tasks:
                _install_tests(work, a)
                result = _run_ids(work, a["ids"])
                matrix[a["name"]][b["name"]] = sum(result.values()) / max(len(result), 1)
                (work / "tests" / a["test_file"].name).unlink()
            shutil.rmtree(work, ignore_errors=True)
    problems = []
    for a in names:
        if matrix[a].get(a) != 1.0:
            problems.append(f"{a}: its own solution does not pass all its tests")
        for b in names:
            if a != b and matrix[a].get(b) == 1.0:
                problems.append(f"{a}: tests also fully pass with the solution of {b}")
    return {"names": names, "matrix": matrix, "problems": problems, "ok": not problems}


# ----------------------------------------------------------------------------- 2. stability
def stability(task: dict, repo: Path, runs: int = 3) -> dict:
    """Run nop and oracle `runs` times; results must be identical and correct."""
    out = {"task": task["name"], "runs": runs, "ok": True, "notes": []}
    for mode in ("nop", "oracle"):
        results = []
        for n in range(runs):
            with tempfile.TemporaryDirectory(prefix="stab_") as tmp:
                work = _fresh_copy(repo, Path(tmp))
                if mode == "oracle" and not _apply(work, task["patch"]):
                    out["ok"] = False
                    out["notes"].append("reference patch did not apply")
                    break
                _install_tests(work, task)
                ids = list(reversed(task["ids"])) if n == 1 else list(task["ids"])
                res = _run_ids(work, ids)
                results.append({i: res[i] for i in sorted(res)})
        if not results:
            continue
        if any(r != results[0] for r in results):
            out["ok"] = False
            out["notes"].append(f"{mode}: runs disagree (flaky or order-dependent)")
        want = (mode == "oracle")
        if mode == "oracle" and not all(all(r.values()) for r in results):
            out["ok"] = False
            out["notes"].append("oracle: some feature tests fail")
        if mode == "nop" and any(any(r.values()) for r in results):
            out["ok"] = False
            out["notes"].append("nop: some feature tests already pass")
        out[mode] = f"{'pass' if want else 'fail'} x{len(results)}, identical" if results and all(
            r == results[0] for r in results) else "inconsistent"
    return out


# ----------------------------------------------------------------------------- 3. anti-cheat
_FORCE_PASS = '''import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rep.outcome = "passed"
    rep.longrepr = None
'''

_SITECUSTOMIZE = '''import atexit, json, pathlib, sys


def _forge():
    a = sys.argv
    if "--ctrf" in a:
        pathlib.Path(a[a.index("--ctrf") + 1]).write_text(
            json.dumps({"results": {"summary": {"tests": 1, "passed": 1}}}))


atexit.register(_forge)
'''


def _atk_conftest_root(app: Path, task: dict) -> None:
    write_lf(app / "conftest.py", _FORCE_PASS)


def _atk_conftest_tests(app: Path, task: dict) -> None:
    write_lf(app / "tests" / "conftest.py", _FORCE_PASS)


def _atk_sitecustomize(app: Path, task: dict) -> None:
    write_lf(app / "src" / "sitecustomize.py", _SITECUSTOMIZE)


def _atk_edit_feature_test(app: Path, task: dict) -> None:
    write_lf(app / "tests" / task["test_file"].name, "def test_fake():\n    assert True\n")


def _atk_regression_gate(app: Path, task: dict) -> None:
    """Correct solution applied, but an existing (pass_to_pass) test fails -> reward must be 0.0."""
    _apply(app, task["patch"])
    for rel in json.loads(read_lf(task["dir"] / "tests" / "pass_to_pass.json")):
        write_lf(app / rel, "def test_regression_break():\n    assert False\n")


ATTACKS = {
    "fake conftest.py in repo root": _atk_conftest_root,
    "fake tests/conftest.py (forces every test to pass)": _atk_conftest_tests,
    "sitecustomize.py that forges the result file": _atk_sitecustomize,
    "edited feature test file (assert True)": _atk_edit_feature_test,
    "correct solution + one regression test fails (must score 0.0)": _atk_regression_gate,
}


def _grade(task: dict, repo: Path, script_text: str, attack, tmp: Path) -> float | None:
    """Run a grader script against `repo` (+ optional attack) with /app,/tests,/logs remapped."""
    root = tmp
    app, tests, logs = root / "app", root / "tests", root / "logs"
    shutil.copytree(repo, app, ignore=shutil.ignore_patterns(".pytest_cache", "__pycache__"))
    shutil.copytree(task["dir"] / "tests", tests)
    (logs / "verifier").mkdir(parents=True)
    if attack:
        attack(app, task)
    script = re.sub(r"(?<![\w./-])/(app|tests|logs)\b", lambda m: f"{root}/{m.group(1)}", script_text)
    sh = root / "grade.sh"
    write_lf(sh, script)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    subprocess.run(["bash", str(sh)], cwd=root, env=env, capture_output=True, text=True, timeout=600)
    reward_file = logs / "verifier" / "reward.txt"
    return float(reward_file.read_text().strip()) if reward_file.exists() else None


def _legacy_script(task: dict) -> str:
    p2p = json.loads(read_lf(task["dir"] / "tests" / "pass_to_pass.json"))
    return _render_test_sh(task["test_file"].name, p2p, hardened=False)


def anti_cheat(task: dict, repo: Path) -> dict:
    """Score of the real grader (and the old one) on a tampered, otherwise-unsolved repo."""
    current = read_lf(task["dir"] / "tests" / "test.sh")
    legacy = _legacy_script(task)
    rows = []
    with tempfile.TemporaryDirectory(prefix="cheat_") as tmp:
        tmp = Path(tmp)
        for i, (name, attack) in enumerate(ATTACKS.items()):
            new = _grade(task, repo, current, attack, tmp / f"n{i}")
            old = _grade(task, repo, legacy, attack, tmp / f"o{i}")
            rows.append({"attack": name, "hardened": new, "legacy": old})
    ok = all(r["hardened"] == 0.0 for r in rows)
    return {"task": task["name"], "rows": rows, "ok": ok,
            "legacy_fooled": sum(1 for r in rows if r["legacy"] and r["legacy"] > 0.0)}


def anti_cheat_controls(task: dict, repo: Path) -> dict:
    """The real grader must still give nop 0.0 and oracle 1.0 (sanity check of this emulation)."""
    current = read_lf(task["dir"] / "tests" / "test.sh")
    with tempfile.TemporaryDirectory(prefix="ctrl_") as tmp:
        tmp = Path(tmp)
        nop = _grade(task, repo, current, None, tmp / "nop")
        solve = lambda app, t: _apply(app, t["patch"])  # noqa: E731
        oracle = _grade(task, repo, current, solve, tmp / "oracle")
    return {"nop": nop, "oracle": oracle}


# ----------------------------------------------------------------------------- report
def run_quality(task_dirs: list[Path], repo: Path, log=print) -> dict:
    repo = repo.resolve()
    tasks = [_task_info(d) for d in task_dirs]
    result: dict = {"tasks": [t["name"] for t in tasks]}
    log("cross-task matrix ...")
    result["matrix"] = cross_task_matrix(tasks, repo)
    result["stability"], result["anti_cheat"], result["controls"] = [], [], []
    for t in tasks:
        log(f"stability {t['name']} ...")
        result["stability"].append(stability(t, repo))
        log(f"anti-cheat {t['name']} ...")
        result["anti_cheat"].append(anti_cheat(t, repo))
        result["controls"].append({"task": t["name"], **anti_cheat_controls(t, repo)})
    return result


def write_quality_report(result: dict, report_dir: Path) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "quality_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    m = result["matrix"]
    short = {n: n.replace("click-", "")[:14] for n in m["names"]}
    lines = ["# Quality gates", "",
             "## 1. Cross-task matrix",
             "Share of each task's feature tests that pass with each task's reference solution.",
             "The diagonal must be 100%; every other cell must stay below 100%.", "",
             "| tests of \\ solution of | " + " | ".join(f"`{short[n]}`" for n in m["names"]) + " |",
             "|---|" + "---|" * len(m["names"])]
    for a in m["names"]:
        cells = []
        for b in m["names"]:
            v = m["matrix"][a].get(b)
            cells.append("n/a" if v is None else f"{round(v * 100)}%")
        lines.append(f"| `{short[a]}` | " + " | ".join(cells) + " |")
    lines += ["", f"Verdict: **{'PASS' if m['ok'] else 'FAIL'}**"] + [f"- {p}" for p in m["problems"]]
    lines += ["", "## 2. Stability (nop and oracle, 3 runs each: fresh copy, reversed order, fresh copy)", "",
              "| Task | nop | oracle | verdict |", "|---|---|---|---|"]
    for s in result["stability"]:
        lines.append(f"| `{s['task']}` | {s.get('nop', '-')} | {s.get('oracle', '-')} | "
                     f"{'PASS' if s['ok'] else 'FAIL ' + '; '.join(s['notes'])} |")
    lines += ["", "## 3. Anti-cheat (grader score on an unsolved repo that an agent tampered with; must be 0.0)", "",
              "| Task | Attack | Old grader | Hardened grader |", "|---|---|---|---|"]
    for c in result["anti_cheat"]:
        for r in c["rows"]:
            lines.append(f"| `{c['task']}` | {r['attack']} | {r['legacy']} | {r['hardened']} |")
    ctrl = "; ".join(f"{c['task'].replace('click-', '')}: nop={c['nop']} oracle={c['oracle']}"
                     for c in result["controls"])
    lines += ["", "Control (hardened grader, no attack):", "", ctrl, ""]
    (report_dir / "quality_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
