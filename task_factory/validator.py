"""Automated Harbor validation (lint, nop, oracle) and mutation testing harness."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .models import ValidationResult


def _extract_harbor_reward(jobs_dir: Path) -> float | None:
    """Read the scalar reward from the most recent Harbor job result.json."""
    result_files = sorted(jobs_dir.glob("*/result.json"), key=lambda p: p.stat().st_mtime)
    if not result_files:
        return None
    latest = result_files[-1]
    data = json.loads(latest.read_text(encoding="utf-8"))
    # Harbor 0.25.x JobResult stores mean under stats.evals.<key>.metrics[0].mean
    stats = data.get("stats", {})
    evals = stats.get("evals", {})
    for eval_entry in evals.values():
        metrics = eval_entry.get("metrics", [])
        if metrics and "mean" in metrics[0]:
            return float(metrics[0]["mean"])
    # Fallback: check trial-level result.json
    trial_results = list(latest.parent.glob("*/result.json"))
    for tr in trial_results:
        tdata = json.loads(tr.read_text(encoding="utf-8"))
        vr = tdata.get("verifier_result", {})
        rewards = vr.get("rewards", {})
        if "reward" in rewards:
            return float(rewards["reward"])
    return None


def _mutate_patch(patch_text: str) -> tuple[str, str]:
    """Create a deliberately broken mutant of a unified diff patch."""
    lines = patch_text.splitlines(keepends=True)
    for idx, line in enumerate(lines):
        if line.startswith("+") and not line.startswith("+++"):
            stripped = line[1:].strip()
            # Mutate a meaningful added statement (raise, return, assignment, or condition)
            if stripped.startswith("if "):
                mutated = lines.copy()
                mutated[idx] = line.replace("if ", "if False and ", 1)
                return "".join(mutated), f"Negated condition at line {idx + 1}: {stripped}"
            if stripped.startswith("raise "):
                mutated = lines.copy()
                mutated[idx] = line[: len(line) - len(line.lstrip("+ "))] + "pass\n"
                return "".join(mutated), f"Replaced raise with pass at line {idx + 1}: {stripped}"
            if "return " in stripped:
                mutated = lines.copy()
                mutated[idx] = line.split("return ")[0] + "return None\n"
                return "".join(mutated), f"Replaced return value with None at line {idx + 1}: {stripped}"
    # Fallback: drop the last added code line
    for idx in range(len(lines) - 1, -1, -1):
        if lines[idx].startswith("+") and not lines[idx].startswith("+++") and lines[idx][1:].strip():
            mutated = lines[:idx] + lines[idx + 1 :]
            return "".join(mutated), f"Deleted added line {idx + 1}: {lines[idx][1:].strip()}"
    return patch_text, "No mutatable line found"


_CMP_SWAPS = [("<=", "<"), (">=", ">"), ("==", "!="), ("!=", "=="), (" is not ", " is "), (" < ", " <= "), (" > ", " >= ")]
_MAX_MUTANTS = 10


def _line_mutations(code: str) -> list[tuple[str, str]]:
    """Single-line behavioural mutations of one added source line: (new_code, description)."""
    out: list[tuple[str, str]] = []
    indent = code[: len(code) - len(code.lstrip())]
    st = code.strip()
    if not st or st.startswith(("#", '"', "'", ":", "def ", "class ", "@", "from ", "import ")):
        return out
    balanced = st.count("(") == st.count(")") and st.count("[") == st.count("]")
    m = re.match(r"^(if|elif|while)\s+(.*):$", st)
    if m and balanced:
        out.append((f"{indent}{m.group(1)} not ({m.group(2)}):", "negated condition"))
    for old, new in _CMP_SWAPS:
        if old in st and balanced and not st.startswith("return "):
            out.append((code.replace(old, new, 1), f"changed `{old.strip()}` to `{new.strip()}`"))
            break
    if " and " in st and balanced:
        out.append((code.replace(" and ", " or ", 1), "changed `and` to `or`"))
    if re.search(r"True", st) and balanced:
        out.append((re.sub(r"True", "False", code, count=1), "flipped `True` to `False`"))
    elif re.search(r"False", st) and balanced:
        out.append((re.sub(r"False", "True", code, count=1), "flipped `False` to `True`"))
    if st.startswith("return ") and st != "return None" and balanced:
        out.append((f"{indent}return None", "return value replaced with None"))
    if st.startswith("raise ") and balanced:
        out.append((f"{indent}pass", "removed `raise`"))
    mnum = re.search(r"(?<![\w.])(\d+)(?![\w.])", st) if not st.startswith("return ") else None
    if mnum and balanced and not st.startswith(("def ", "if ", "elif ")) and "=" in st:
        n = int(mnum.group(1))
        out.append((code.replace(mnum.group(1), str(n + 1), 1), f"changed constant {n} to {n + 1}"))
    return out


def generate_mutants(patch_text: str, limit: int = _MAX_MUTANTS) -> list[tuple[str, str]]:
    """Return up to `limit` (mutated_patch, description) pairs; every mutant keeps the hunk line counts valid."""
    lines = patch_text.splitlines(keepends=True)
    per_line: list[list[tuple[str, str, int]]] = []
    in_src = False
    for idx, line in enumerate(lines):
        if line.startswith("+++ "):
            in_src = "/src/" in line or line.startswith("+++ b/src/")
            continue
        if in_src and line.startswith("+") and not line.startswith("+++"):
            muts = [(c, d, idx) for c, d in _line_mutations(line[1:].rstrip(chr(10)))]
            if muts:
                per_line.append(muts)
    chosen: list[tuple[str, str, int]] = []
    depth = 0
    while len(chosen) < limit and any(len(m) > depth for m in per_line):
        for muts in per_line:
            if len(muts) > depth and len(chosen) < limit:
                chosen.append(muts[depth])
        depth += 1
    result = []
    for code, desc, idx in chosen:
        mutated = lines.copy()
        mutated[idx] = "+" + code + chr(10)
        result.append(("".join(mutated), f"line {idx + 1}: {desc} -> `{code.strip()[:60]}`"))
    return result


def _git_clean(work_repo: Path) -> None:
    subprocess.run(["git", "checkout", "-q", "--", "."], cwd=work_repo, capture_output=True)


def mutation_stats(task_dir: Path, repo_path: Path) -> dict:
    """Apply many deliberately broken versions of the reference patch; the task's tests must catch them."""
    patch_path = task_dir / "solution" / "fix.patch"
    patch_text = patch_path.read_text(encoding="utf-8")
    mutants = generate_mutants(patch_text)
    if not mutants:
        return {"error": "Could not generate any mutant from fix.patch"}

    test_files = list((task_dir / "tests").glob("test_feature_*.py"))
    if not test_files:
        return {"error": "No test_feature_*.py found"}
    test_file = test_files[0]

    killed = survived = invalid = 0
    survivors: list[str] = []
    with tempfile.TemporaryDirectory(prefix=f"mutant_{task_dir.name}_") as tmp_dir:
        work_repo = Path(tmp_dir) / "repo"
        shutil.copytree(repo_path, work_repo)
        target_test = work_repo / "tests" / test_file.name
        shutil.copy2(test_file, target_test)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(work_repo / "src")
        mfile = Path(tmp_dir) / "mutant.patch"
        # Sanity: the unmutated reference patch must make the tests pass, otherwise "killed" means nothing.
        mfile.write_bytes(patch_text.encode("utf-8"))
        if subprocess.run(["git", "apply", str(mfile)], cwd=work_repo, capture_output=True).returncode != 0:
            return {"error": "Reference patch does not apply"}
        base = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target_test)],
            cwd=work_repo, env=env, capture_output=True, text=True,
        )
        if base.returncode != 0:
            return {"error": "Tests fail even with the unmutated reference patch"}
        for mutated, desc in mutants:
            _git_clean(work_repo)
            mfile.write_bytes(mutated.encode("utf-8"))
            if subprocess.run(["git", "apply", str(mfile)], cwd=work_repo, capture_output=True).returncode != 0:
                invalid += 1
                continue
            changed = subprocess.run(["git", "diff", "--name-only"], cwd=work_repo, capture_output=True, text=True).stdout.split()
            comp = subprocess.run([sys.executable, "-m", "py_compile", *changed], cwd=work_repo, capture_output=True)
            if comp.returncode != 0:
                invalid += 1  # does not even compile: not a meaningful mutant
                continue
            try:
                res = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", str(target_test)],
                    cwd=work_repo, env=env, capture_output=True, text=True, timeout=120,
                )
                dead = res.returncode != 0
            except subprocess.TimeoutExpired:
                dead = True  # infinite loop = behaviour changed
            if dead:
                killed += 1
            else:
                survived += 1
                survivors.append(desc)
        _git_clean(work_repo)
    total = killed + survived
    if total == 0:
        return {"error": "No valid mutants could be applied"}
    return {"killed": killed, "total": total, "survivors": survivors, "invalid": invalid}


def run_mutation_test(task_dir: Path, repo_path: Path, min_kill_rate: float = 0.6) -> tuple[bool, str]:
    """Apply many deliberately broken versions of the reference patch; the task's tests must catch them."""
    st = mutation_stats(task_dir, repo_path)
    if "error" in st:
        return False, st["error"]
    rate = st["killed"] / st["total"]
    ok = rate >= min_kill_rate
    detail = f"{'KILLED' if ok else 'WEAK'} {st['killed']}/{st['total']} mutants ({rate:.0%})"
    if st["survivors"]:
        detail += "; survived: " + " | ".join(st["survivors"][:3])
    return ok, detail


def validate_task(
    task_dir: Path,
    repo_path: Path,
    jobs_root: Path,
    run_harbor: bool = True,
) -> ValidationResult:
    """Run harbor lint, harbor nop, harbor oracle, and mutation testing on a task package."""
    task_id = task_dir.name
    errors: list[str] = []

    # 1. Harbor lint
    lint_res = subprocess.run(
        ["harbor", "lint", str(task_dir)],
        capture_output=True,
        text=True,
    )
    lint_passed = lint_res.returncode == 0
    if not lint_passed:
        errors.append(f"harbor lint failed: {lint_res.stdout} {lint_res.stderr}".strip())

    nop_reward: float | None = None
    oracle_reward: float | None = None

    if run_harbor:
        nop_out = jobs_root / f"{task_id}_nop"
        nop_out.mkdir(parents=True, exist_ok=True)
        nop_res = subprocess.run(
            [
                "harbor",
                "run",
                "-p",
                str(task_dir),
                "-a",
                "nop",
                "-k",
                "1",
                "-o",
                str(nop_out),
                "--no-delete",
                "-y",
            ],
            capture_output=True,
            text=True,
        )
        nop_reward = _extract_harbor_reward(nop_out)
        if nop_res.returncode != 0 or nop_reward != 0.0:
            errors.append(f"nop check expected 0.0, got {nop_reward} (rc={nop_res.returncode})")

        ora_out = jobs_root / f"{task_id}_oracle"
        ora_out.mkdir(parents=True, exist_ok=True)
        ora_res = subprocess.run(
            [
                "harbor",
                "run",
                "-p",
                str(task_dir),
                "-a",
                "oracle",
                "-k",
                "1",
                "-o",
                str(ora_out),
                "--no-delete",
                "-y",
            ],
            capture_output=True,
            text=True,
        )
        oracle_reward = _extract_harbor_reward(ora_out)
        if ora_res.returncode != 0 or oracle_reward != 1.0:
            errors.append(f"oracle check expected 1.0, got {oracle_reward} (rc={ora_res.returncode})")

    # 3. Mutation testing
    mutation_killed, mutation_details = run_mutation_test(task_dir, repo_path)
    if not mutation_killed:
        errors.append(f"mutation test survived: {mutation_details}")

    return ValidationResult(
        task_id=task_id,
        lint_passed=lint_passed,
        nop_reward=nop_reward,
        oracle_reward=oracle_reward,
        mutation_killed=mutation_killed,
        mutation_details=mutation_details,
        errors=errors,
    )


def write_validation_report(results: list[ValidationResult], report_dir: Path) -> None:
    """Persist machine-readable JSON and human-readable Markdown validation evidence."""
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "validation_results.json"
    json_path.write_text(
        json.dumps([r.__dict__ | {"passed_all": r.passed_all} for r in results], indent=2) + "\n",
        encoding="utf-8",
    )

    lines = [
        "# Harbor v0.25.x Validation & Mutation Testing Report",
        "",
        "| Task ID | Lint | NOP Reward | Oracle Reward | Mutation Test | Status |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        status = "PASS" if r.passed_all else "FAIL"
        lines.append(
            f"| `{r.task_id}` | {'PASS' if r.lint_passed else 'FAIL'} | "
            f"`{r.nop_reward}` | `{r.oracle_reward}` | {r.mutation_details} | **{status}** |"
        )
    if any(r.errors for r in results):
        lines.extend(["", "## Errors"])
        for r in results:
            for err in r.errors:
                lines.append(f"- `{r.task_id}`: {err}")

    (report_dir / "validation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
