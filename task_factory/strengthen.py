"""Mutation-guided test strengthening.

After a task is packaged, we break its reference solution in several small ways (mutants).
Mutants that the tests fail to notice ("survivors") show exactly which behaviours are untested.
The survivors are sent back to the model, which must add NEW tests for them. A new test is
kept only if it obeys the same rules as the original tests:
  * it FAILS on the original repo (nop gate), and
  * it PASSES with the reference solution (oracle gate),
and the extended test file must kill more mutants than before.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

from .llm_factory import LLMFn, _test_ids, extract_json
from .synthesizer import read_lf, write_lf
from .validator import mutation_stats

_PASSED = re.compile(r"^PASSED (\S+)", re.MULTILINE)


def _pytest(work: Path, test_rel: str) -> tuple[int, str]:
    import os

    env = os.environ.copy()
    env["PYTHONPATH"] = str(work / "src")
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", test_rel],
        cwd=work, env=env, capture_output=True, text=True, timeout=300,
    )
    return res.returncode, res.stdout + res.stderr


def _check_new_tests(repo: Path, patch: Path, test_code: str, test_name: str, new_ids: set[str]) -> str | None:
    """Return an error string if the new tests break the nop/oracle rules, else None."""
    with tempfile.TemporaryDirectory(prefix="strengthen_") as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(repo, work)
        write_lf(work / "tests" / test_name, test_code)
        rel = f"tests/{test_name}"
        _, out = _pytest(work, rel)
        leaked = [i for i in _PASSED.findall(out) if i.split("::")[-1] in new_ids]
        if leaked:
            return f"these new tests already PASS without the feature (they must fail): {leaked}"
        if subprocess.run(["git", "apply", str(patch)], cwd=work, capture_output=True).returncode != 0:
            return "reference patch did not apply"
        rc, out = _pytest(work, rel)
        if rc != 0:
            fails = [ln for ln in out.splitlines() if ln.startswith(("FAILED", "ERROR"))]
            return "tests fail with the reference solution:\n" + "\n".join(fails[:6])
    return None


def _prompt(instruction: str, patch: str, tests: str, survivors: list[str], error: str = "") -> str:
    extra = f"\nYour previous attempt was rejected: {error}\nFix that.\n" if error else ""
    return f"""You are strengthening the test suite of a coding task for the Python library `click`.

TASK INSTRUCTION (what the feature must do):
{instruction}

REFERENCE SOLUTION (patch):
{patch}

CURRENT TESTS:
{tests}

MUTATION TESTING: we broke the reference solution in small ways. These broken versions still PASSED the current tests, so the tests do not cover that behaviour:
{chr(10).join('- ' + s for s in survivors)}
{extra}
Write 1-4 NEW pytest test functions that would FAIL on each broken version above but PASS on the correct reference solution.
Rules:
- Test only behaviour stated in the TASK INSTRUCTION. Do not test implementation details.
- Every new test must FAIL on the original code (the feature does not exist there), so call the new API/parameter directly.
- Module-level functions named test_*, using only imports already in the current tests or listed in "imports".
- No new files, no network, no randomness.

Reply with ONLY a JSON object: {{"imports": ["import x", ...], "extra_tests": "def test_...():\\n    ..."}}"""


def strengthen_task(
    task_dir: Path,
    repo: Path,
    llm: LLMFn,
    rounds: int = 2,
    log: Callable[[str], None] = print,
) -> dict:
    """Try to raise the task's mutation kill rate. Returns a small summary dict."""
    stats = mutation_stats(task_dir, repo)
    if "error" in stats:
        return {"task": task_dir.name, "error": stats["error"]}
    before = (stats["killed"], stats["total"])
    summary = {"task": task_dir.name, "before": before, "after": before, "rounds": 0, "added_tests": 0}
    task_dir, repo = task_dir.resolve(), repo.resolve()
    patch = task_dir / "solution" / "fix.patch"
    test_file = next((task_dir / "tests").glob("test_feature_*.py"))
    instruction = read_lf(task_dir / "instruction.md")

    for rnd in range(1, rounds + 1):
        if not stats["survivors"]:
            break
        summary["rounds"] = rnd
        current = read_lf(test_file)
        error = ""
        accepted = False
        for attempt in range(2):
            try:
                reply = llm(_prompt(instruction, read_lf(patch), current, stats["survivors"], error))
                data = extract_json(reply)
                extra = str(data.get("extra_tests", "")).strip("\n")
                imports = [i for i in data.get("imports", []) if isinstance(i, str) and i.startswith(("import ", "from "))]
                ast.parse(extra)
                new_ids = {i.split("::")[-1] for i in _test_ids(extra, test_file.name)}
                if not new_ids:
                    raise ValueError("no test_* functions in extra_tests")
                clash = new_ids & {i.split("::")[-1] for i in _test_ids(current, test_file.name)}
                if clash:
                    raise ValueError(f"test names already exist: {sorted(clash)}")
                head = "".join(f"{i}\n" for i in imports if i not in current)
                candidate = head + current.rstrip(chr(10)) + chr(10) * 3 + extra + chr(10)
                err = _check_new_tests(repo, patch, candidate, test_file.name, new_ids)
                if err:
                    error = err
                    continue
                # does it actually help?
                backup = read_lf(test_file)
                write_lf(test_file, candidate)
                new_stats = mutation_stats(task_dir, repo)
                if "error" in new_stats or new_stats["killed"] <= stats["killed"]:
                    write_lf(test_file, backup)
                    error = "the new tests did not kill any additional mutant"
                    continue
                stats = new_stats
                summary["added_tests"] += len(new_ids)
                accepted = True
                break
            except Exception as exc:  # model/JSON/validation problems: try once more, then move on
                error = f"{type(exc).__name__}: {exc}"
        log(f"    round {rnd}: {'added tests' if accepted else 'no usable tests (' + error[:80] + ')'}"
            f" -> kill {stats['killed']}/{stats['total']}")
        if not accepted:
            break

    summary["after"] = (stats["killed"], stats["total"])
    if summary["added_tests"]:
        ids = _test_ids(read_lf(test_file), f"tests/{test_file.name}")
        write_lf(task_dir / "tests" / "fail_to_pass.json", json.dumps(ids, indent=2) + "\n")
    return summary
