"""Isolated git synthesizer that verifies baseline/oracle behavior and emits git diff patches."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .models import RepoProfile, TaskSpec


class SynthesisError(RuntimeError):
    """A verification gate failed. `stage` names the gate so a repair loop can react to it.

    Stages: schema, json, edit_scope, novelty, snippet, nop_feature_passed,
    nop_regression, oracle_feature, oracle_regression, diff.
    """

    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


@dataclass
class SynthesizedPatch:
    """Verified implementation patch and local pytest verification summary."""

    spec: TaskSpec
    fix_patch: str
    baseline_feature_failed: bool
    baseline_regression_passed: bool
    oracle_feature_passed: bool
    oracle_regression_passed: bool


def write_lf(path: Path, text: str) -> None:
    """Write text with LF endings on every OS (Windows `write_text` would emit CRLF)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def read_lf(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _git(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", *args],
        cwd=cwd,
        capture_output=True,
    )


def _tail(text: str, max_lines: int = 60, max_chars: int = 4000) -> str:
    out = "\n".join(text.splitlines()[-max_lines:])
    return out[-max_chars:]


_PASSED_RE = re.compile(r"^PASSED (\S+)", re.MULTILINE)


def synthesize_task(profile: RepoProfile, spec: TaskSpec) -> SynthesizedPatch:
    """Apply edits in an isolated clone, verify nop/oracle pytest gates, and extract git diff.

    The clone is made from the git object database at `base_commit` with LF line endings,
    so patches are identical on Windows, macOS and Linux and always start from a clean commit.
    """
    with tempfile.TemporaryDirectory(prefix=f"synth_{spec.slug}_", ignore_cleanup_errors=True) as tmp_dir:
        work_repo = Path(tmp_dir) / "repo"
        clone = _git(["clone", "-q", "--no-hardlinks", str(profile.repo_path), str(work_repo)])
        if clone.returncode != 0:
            raise SynthesisError("diff", f"git clone failed: {clone.stderr.decode(errors='replace')}")
        checkout = _git(["checkout", "-q", profile.base_commit], cwd=work_repo)
        if checkout.returncode != 0:
            raise SynthesisError("diff", f"git checkout failed: {checkout.stderr.decode(errors='replace')}")

        env = os.environ.copy()
        env["PYTHONPATH"] = str(work_repo / "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        def run_pytest(targets: list[str]) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", *targets],
                cwd=work_repo,
                env=env,
                capture_output=True,
                text=True,
            )

        # 1. Write new feature test file
        write_lf(work_repo / spec.test_filename, spec.test_code)

        # 2. Baseline (nop) check: EVERY feature test MUST fail, regression tests MUST pass
        nop_feat = run_pytest([spec.test_filename])
        baseline_feature_failed = nop_feat.returncode != 0
        if not baseline_feature_failed:
            raise SynthesisError(
                "nop_feature_passed",
                f"[{spec.task_id}] Baseline feature tests unexpectedly passed before applying patch!",
            )
        leaked = _PASSED_RE.findall(nop_feat.stdout)
        if leaked:
            raise SynthesisError(
                "nop_feature_passed",
                f"[{spec.task_id}] These feature tests already PASS without the patch "
                f"(every feature test must fail before the patch, e.g. pass the new keyword "
                f"argument explicitly even in 'disabled' tests): {leaked}",
            )

        nop_reg = run_pytest(spec.pass_to_pass_files)
        baseline_regression_passed = nop_reg.returncode == 0
        if not baseline_regression_passed:
            raise SynthesisError(
                "nop_regression",
                f"[{spec.task_id}] Baseline regression tests failed:\n{_tail(nop_reg.stdout + nop_reg.stderr)}",
            )

        # 3. Apply implementation edits
        for edit in spec.edits:
            target = work_repo / edit.rel_path
            if not target.is_file():
                raise SynthesisError("snippet", f"[{spec.task_id}] File does not exist: {edit.rel_path}")
            content = read_lf(target)
            old = edit.old_snippet.replace("\r\n", "\n")
            if old not in content:
                raise SynthesisError(
                    "snippet",
                    f"[{spec.task_id}] Could not locate target snippet in {edit.rel_path}. "
                    f"old_snippet must be copied VERBATIM (whitespace and indentation included) "
                    f"from the file. Snippet was:\n{old}",
                )
            write_lf(target, content.replace(old, edit.new_snippet, 1))

        # 4. Oracle check: both feature tests and regression tests MUST pass
        ora_feat = run_pytest([spec.test_filename])
        oracle_feature_passed = ora_feat.returncode == 0
        if not oracle_feature_passed:
            raise SynthesisError(
                "oracle_feature",
                f"[{spec.task_id}] Oracle feature tests failed:\n{_tail(ora_feat.stdout + ora_feat.stderr)}",
            )

        ora_reg = run_pytest(spec.pass_to_pass_files)
        oracle_regression_passed = ora_reg.returncode == 0
        if not oracle_regression_passed:
            raise SynthesisError(
                "oracle_regression",
                f"[{spec.task_id}] Oracle regression tests failed (the patch broke existing behaviour):\n"
                f"{_tail(ora_reg.stdout + ora_reg.stderr)}",
            )

        # 5. Extract clean git diff of src/ only (bytes -> LF text, no newline translation)
        diff_res = _git(["diff", "--", "src/"], cwd=work_repo)
        fix_patch = diff_res.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        if diff_res.returncode != 0 or not fix_patch.strip():
            raise SynthesisError("diff", f"[{spec.task_id}] Failed to generate git diff: {diff_res.stderr.decode(errors='replace')}")

        if not fix_patch.endswith("\n"):
            fix_patch += "\n"

        return SynthesizedPatch(
            spec=spec,
            fix_patch=fix_patch,
            baseline_feature_failed=baseline_feature_failed,
            baseline_regression_passed=baseline_regression_passed,
            oracle_feature_passed=oracle_feature_passed,
            oracle_regression_passed=oracle_regression_passed,
        )
