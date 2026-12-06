"""Multi-model LLM benchmark for the Automated Coding Task Factory."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .analyzer import verify_novelty
from .ideator import _call_llm_json
from .models import FileEdit, RepoProfile, TaskSpec
from .packager import package_harbor_task
from .synthesizer import synthesize_task
from .validator import run_mutation_test


@dataclass
class ModelBenchmarkResult:
    model: str
    latency_sec: float
    json_valid: bool
    novelty_passed: bool
    synth_passed: bool
    nop_passed: bool
    oracle_passed: bool
    mutation_killed: bool
    score: float
    task_id: str | None = None
    error: str | None = None


def _build_localized_prompt(profile: RepoProfile, model_name: str) -> str:
    """Build a focused, localization-first prompt using a real slice of pallets/click."""
    target_file = profile.repo_path / "src" / "click" / "formatting.py"
    lines = target_file.read_text(encoding="utf-8").splitlines()
    snippet = "\n".join(lines[55:155])  # HelpFormatter.__init__, write_usage, write_heading, write_paragraph
    slug_safe = model_name.replace(".", "-").replace("_", "-").lower()[:24]

    return f"""You are a senior Python engineer building a benchmark task for pallets/click ({profile.tag_or_ref}).
Below are lines 56-155 of `src/click/formatting.py`:

```python
{snippet}
```

Invent ONE realistic, brand-new feature in `src/click/formatting.py` (within those lines) that does NOT exist in pallets/click.
Do NOT invent `col_min`. Examples of good features: adding a new optional parameter to `HelpFormatter.write_heading`, `HelpFormatter.write_usage`, or `HelpFormatter.write_paragraph` (e.g. `uppercase: bool = False`, `underline_char: str = "-"`, `indent_first: int = 0`, etc.).

Return ONLY a single valid JSON object (no markdown fences) with these exact keys:
{{
  "task_id": "bench-{slug_safe}",
  "slug": "bench-{slug_safe}",
  "subsystem": "formatting",
  "title": "Short title",
  "description": "One sentence description",
  "instruction_md": "Clear markdown spec for an AI coding agent (mention exact file, method, parameter, and behavior; do NOT include the solution).",
  "target_files": ["src/click/formatting.py"],
  "novel_symbols": ["the_new_parameter_or_symbol_name"],
  "edits": [
    {{
      "rel_path": "src/click/formatting.py",
      "old_snippet": "EXACT verbatim substring from the snippet above",
      "new_snippet": "Updated replacement code"
    }}
  ],
  "test_filename": "tests/test_feature_bench_{slug_safe.replace('-', '_')}.py",
  "test_code": "Full pytest file testing the new feature (at least 2 tests: positive behavior + edge/error or explicit default=False check so ALL tests fail before the patch).",
  "fail_to_pass_tests": ["tests/test_feature_bench_{slug_safe.replace('-', '_')}.py::test_name_1"],
  "pass_to_pass_files": ["tests/test_formatting.py"]
}}
"""


def _extract_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        parts = text.split("```")
        for part in parts:
            p = part.strip()
            if p.startswith("json"):
                p = p[4:].strip()
            if p.startswith("{"):
                text = p
                break
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1:
        text = text[start : end + 1]
    return json.loads(text)


def benchmark_models(
    profile: RepoProfile,
    models: list[str],
    out_root: Path,
    reports_dir: Path,
) -> list[ModelBenchmarkResult]:
    """Benchmark all candidate models end-to-end on task generation, pytest gates, and mutation testing."""
    results: list[ModelBenchmarkResult] = []
    out_root.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    for model in models:
        t0 = time.perf_counter()
        json_valid = False
        novelty_passed = False
        synth_passed = False
        nop_passed = False
        oracle_passed = False
        mutation_killed = False
        task_id = None
        error = None

        try:
            prompt = _build_localized_prompt(profile, model)
            raw = _call_llm_json(prompt, model_override=model)
            data = _extract_json(raw)
            json_valid = True

            spec = TaskSpec(
                task_id=data["task_id"],
                slug=data["slug"],
                subsystem=data.get("subsystem", "formatting"),
                title=data["title"],
                description=data["description"],
                instruction_md=data["instruction_md"],
                target_files=data["target_files"],
                novel_symbols=data["novel_symbols"],
                edits=[FileEdit(**e) for e in data["edits"]],
                test_filename=data["test_filename"],
                test_code=data["test_code"],
                fail_to_pass_tests=data["fail_to_pass_tests"],
                pass_to_pass_files=data["pass_to_pass_files"],
                keywords=["benchmark", f"model:{model}"],
            )
            task_id = spec.task_id

            conflicts = verify_novelty(profile, spec.novel_symbols)
            if conflicts:
                raise RuntimeError(f"Non-novel symbols: {conflicts}")
            novelty_passed = True

            synth = synthesize_task(profile, spec)
            synth_passed = True
            nop_passed = synth.baseline_feature_failed and synth.baseline_regression_passed
            oracle_passed = synth.oracle_feature_passed and synth.oracle_regression_passed

            task_dir = package_harbor_task(profile, synth, out_root)
            killed, _details = run_mutation_test(task_dir, profile.repo_path)
            mutation_killed = killed

        except Exception as exc:
            error = str(exc).splitlines()[0][:200]

        latency = round(time.perf_counter() - t0, 2)
        # Composite score (0-100): 10 JSON + 10 novelty + 30 nop + 30 oracle + 15 mutation + up to 5 speed bonus
        speed_bonus = max(0.0, min(5.0, 5.0 * (1.0 - latency / 60.0))) if oracle_passed else 0.0
        score = round(
            (10.0 if json_valid else 0.0)
            + (10.0 if novelty_passed else 0.0)
            + (30.0 if nop_passed else 0.0)
            + (30.0 if oracle_passed else 0.0)
            + (15.0 if mutation_killed else 0.0)
            + speed_bonus,
            2,
        )
        results.append(
            ModelBenchmarkResult(
                model=model,
                latency_sec=latency,
                json_valid=json_valid,
                novelty_passed=novelty_passed,
                synth_passed=synth_passed,
                nop_passed=nop_passed,
                oracle_passed=oracle_passed,
                mutation_killed=mutation_killed,
                score=score,
                task_id=task_id,
                error=error,
            )
        )

    results.sort(key=lambda r: (-r.score, r.latency_sec))
    _write_benchmark_report(results, reports_dir)
    return results


def _write_benchmark_report(results: list[ModelBenchmarkResult], reports_dir: Path) -> None:
    (reports_dir / "model_benchmark.json").write_text(
        json.dumps([r.__dict__ for r in results], indent=2) + "\n",
        encoding="utf-8",
    )
    best = results[0] if results else None
    lines = [
        "# LLM Model Benchmark Report (Coding Task Factory)",
        "",
        "| Rank | Model | Score (/100) | Latency (s) | JSON | Novelty | NOP | Oracle | Mutant Killed | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for idx, r in enumerate(results, 1):
        note = "WINNER" if idx == 1 and r.oracle_passed else (r.error or "OK")
        lines.append(
            f"| {idx} | `{r.model}` | **{r.score}** | {r.latency_sec} | "
            f"{'PASS' if r.json_valid else 'FAIL'} | {'PASS' if r.novelty_passed else 'FAIL'} | "
            f"{'PASS' if r.nop_passed else 'FAIL'} | {'PASS' if r.oracle_passed else 'FAIL'} | "
            f"{'PASS' if r.mutation_killed else 'FAIL'} | {note} |"
        )
    if best:
        lines.extend(["", f"**Selected Best Model:** `{best.model}` (score `{best.score}/100`, latency `{best.latency_sec}s`)."])
    (reports_dir / "model_benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
