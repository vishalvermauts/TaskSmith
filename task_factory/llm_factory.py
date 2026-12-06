"""LLM-driven task factory with an automated generate -> verify -> repair loop.

For every task the factory:
  1. picks a real function/method of the repository (AST-based, seeded, one module at a time
     so consecutive tasks land in different subsystems),
  2. asks an LLM to invent ONE brand-new opt-in feature on top of that code, with the
     instruction, edits (reference solution) and tests,
  3. verifies the proposal with the same gates Harbor uses (novelty, nop, oracle, regression),
  4. if a gate fails, feeds the exact failure back to the LLM and asks for a corrected
     proposal (the repair loop), up to `max_attempts` times,
  5. packages only proposals that pass every gate, and logs every attempt as evidence.
"""

from __future__ import annotations

import ast
import json
import random
import re
import time
import urllib.error
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .analyzer import verify_novelty
from .ideator import _call_llm_json, score_difficulty_heuristic
from .models import FileEdit, RepoProfile, TaskSpec
from .packager import package_harbor_task
from .synthesizer import SynthesisError, _tail, synthesize_task

LLMFn = Callable[[str], str]

# Modules we shard over (one task per module first, so tasks differ in subsystem).
PREFERRED_MODULES = [
    "formatting", "termui", "types", "utils", "parser",
    "core", "exceptions", "decorators", "shell_completion", "testing",
]
MIN_FUNC_LINES, MAX_FUNC_LINES = 6, 90


# --------------------------------------------------------------------------- targets


@dataclass
class Target:
    module: str  # e.g. src/click/types.py
    qualname: str  # e.g. Choice.convert
    start: int
    end: int
    source: str
    regression_tests: list[str]

    @property
    def stem(self) -> str:
        return Path(self.module).stem

    @property
    def label(self) -> str:
        return f"{Path(self.module).name}::{self.qualname}"


def _regression_tests(profile: RepoProfile, stem: str) -> list[str]:
    existing = set(profile.test_files)
    if stem == "core":
        wanted = ["tests/test_basic.py", "tests/test_commands.py"]
    else:
        wanted = [f"tests/test_{stem}.py"]
    picked = [t for t in wanted if t in existing]
    return picked or [t for t in ["tests/test_basic.py"] if t in existing]


def _functions_in(module_path: Path, rel: str) -> list[tuple[str, int, int, str]]:
    source = module_path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    found: list[tuple[str, int, int, str]] = []

    def consider(node: ast.FunctionDef | ast.AsyncFunctionDef, prefix: str) -> None:
        if node.name.startswith("_") and node.name != "__init__":
            return
        start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno)
        end = node.end_lineno or node.lineno
        if not (MIN_FUNC_LINES <= end - start + 1 <= MAX_FUNC_LINES):
            return
        found.append((f"{prefix}{node.name}", start, end, "\n".join(lines[start - 1 : end])))

    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            consider(node, "")
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef):
                    consider(sub, f"{node.name}.")
    return found


def pick_targets(profile: RepoProfile, n: int, seed: int = 1) -> list[Target]:
    """Seeded, round-robin target selection across modules (deterministic and diverse)."""
    rng = random.Random(seed)
    pools: dict[str, list[Target]] = {}
    for mod in profile.modules:
        stem = Path(mod.rel_path).stem
        if stem not in PREFERRED_MODULES:
            continue
        funcs = _functions_in(profile.repo_path / mod.rel_path, mod.rel_path)
        rng.shuffle(funcs)
        pools[stem] = [
            Target(mod.rel_path, q, s, e, src, _regression_tests(profile, stem))
            for q, s, e, src in funcs
        ]
    order = [s for s in PREFERRED_MODULES if pools.get(s)]
    rng.shuffle(order)
    targets: list[Target] = []
    while len(targets) < n and any(pools[s] for s in order):
        for stem in order:
            if pools[stem] and len(targets) < n:
                targets.append(pools[stem].pop())
    return targets


# --------------------------------------------------------------------------- prompts

_SCHEMA = """{
  "slug": "short-kebab-case-name",
  "title": "Short title",
  "description": "One sentence description",
  "instruction_md": "Markdown spec for the engineer (see rules)",
  "novel_symbols": ["new_parameter_or_function_name"],
  "edits": [
    {"rel_path": "src/click/<file>.py", "old_snippet": "VERBATIM text from the file", "new_snippet": "replacement text"}
  ],
  "test_code": "complete pytest module source"
}"""


HARD_RULES = """
HARD MODE (this task must be clearly harder than "add one optional argument"):
- The feature must need real logic, not a pass-through flag: for example new ordering/filtering/merging/caching behaviour,
  state kept across calls, or an interaction with an EXISTING option, environment variable or code path.
- The reference solution must change at least TWO separate places (two functions/classes, or two files under src/click/)
  that must cooperate. Each `old_snippet` is still short and verbatim.
- `instruction_md` describes observable behaviour and edge cases precisely, but does NOT name internal helper
  functions or tell the engineer where to put each line. The engineer must find the right places.
- `test_code` has at least 6 tests: normal use, at least two edge cases, an error case, and an interaction with existing behaviour.
"""


EASY_RULES = """
EASY MODE (a small, self-contained feature):
- ONE new optional parameter or small behaviour switch on this function/method, with straightforward behaviour.
- The reference solution changes ONE place only. It does not need to interact with other options.
- `test_code` has 3-4 focused tests: normal use, the default state, and one error or edge case.
"""

MEDIUM_RULES = """
MEDIUM MODE (more than a pass-through flag, less than a multi-place change):
- The feature needs a little real logic and must interact with at least one existing option, value or code path.
- The reference solution changes one or two places.
- `test_code` has 4-6 tests: normal use, at least one edge case, and one error case.
"""

EXPERT_RULES = """
EXPERT MODE (the hardest tier; a strong engineer should need to read and understand several parts of click first):
- The feature must span THREE or more separate places in src/click/ (at least two different files) that must stay consistent:
  for example parsing, the Context/Command object, help or error rendering, shell completion, or value conversion.
- It must interact with at least TWO existing behaviours (existing options, defaults, environment variables, multiple/nargs,
  callbacks, resilient parsing, ordering of processing, or usage and error messages).
- `instruction_md` states the goal, the new public signature and the observable rules, but does NOT list every
  edge case. The remaining rules must be derivable by reading how click already treats the closest existing
  feature, so say "behave consistently with how <existing option or feature> already works". Never leave a rule
  ambiguous: each test must check something a careful engineer can infer from the instruction plus the existing code.
- Do not name internal helper functions or say where each change goes.
- `test_code` has 8-12 tests: normal use, 3+ edge cases, 2+ error cases with exact exception type, and 2+
  interactions with existing behaviour. At least two tests must fail for a solution that only handles the obvious case.
"""

DIFFICULTY_RULES = {"easy": EASY_RULES, "medium": MEDIUM_RULES, "hard": HARD_RULES, "expert": EXPERT_RULES}
DIFFICULTIES = tuple(DIFFICULTY_RULES)


def difficulty_level(value) -> str:
    """Accept the old boolean `hard` flag or a level name; return easy | medium | hard | expert."""
    if value is True:
        return "hard"
    if not value:
        return "medium"
    level = str(value).lower()
    if level not in DIFFICULTY_RULES:
        raise ValueError(f"difficulty must be one of {DIFFICULTIES}, got {value!r}")
    return level


def build_prompt(profile: RepoProfile, target: Target, avoid: list[str], hard=False) -> str:
    """`hard` may be a bool (legacy) or a difficulty name: easy | medium | hard."""
    avoid_txt = ", ".join(sorted(set(avoid))) or "(none yet)"
    hard_txt = DIFFICULTY_RULES[difficulty_level(hard)]
    return f"""You are a senior Python engineer designing a benchmark task for pallets/click ({profile.tag_or_ref}).

Target: `{target.module}` -> `{target.qualname}` (lines {target.start}-{target.end}). Verbatim excerpt:

```python
{target.source}
```

Invent ONE realistic, brand-new FEATURE (a new capability or a change of behaviour; NOT a bug fix) that
extends this function/method or its class. Make it opt-in with a default that preserves current behaviour.

Hard rules:
1. The feature must not already exist in click. New names must not collide with existing symbols.
   Already used by other tasks in this batch (do not reuse or restate): {avoid_txt}
2. `edits` is the reference solution. Every `old_snippet` must be copied VERBATIM (same whitespace and
   indentation) from the real file, occur exactly once, and be short (3-15 lines). Only edit files under src/click/.
3. `instruction_md` is the ONLY thing the evaluated engineer sees. State the exact file, the exact new signature
   with defaults, the precise behaviour, error types and messages, and edge cases. Do not paste the solution.
4. `test_code`: complete pytest module (>=3 tests), no network, no real credentials, no randomness or sleeping.
   It must import click from the installed package. EVERY test must FAIL before the patch and PASS after it, so
   pass the new argument explicitly in every test, including tests of the disabled/default state.
5. Keep all existing click tests passing.
{hard_txt}
Return ONLY one JSON object (no markdown fences) with exactly this shape:
{_SCHEMA}
"""


def build_repair_prompt(profile: RepoProfile, target: Target, previous: str, stage: str, error: str) -> str:
    return f"""Your previous proposal for the pallets/click ({profile.tag_or_ref}) benchmark task failed verification.

Failed gate: `{stage}`
Evidence (truncated):
{_tail(error)}

Target `{target.module}` -> `{target.qualname}` (lines {target.start}-{target.end}), verbatim excerpt:

```python
{target.source}
```

Your previous JSON:
{previous[:6000]}

Return a corrected, COMPLETE JSON object with the same shape, fixing the failure above while keeping the
feature idea unless it is unfixable. All earlier rules still apply: verbatim unique `old_snippet`s, every test
fails before and passes after the patch, existing tests keep passing, novel names must not already exist.
Return ONLY the JSON object, no markdown fences.
"""


# --------------------------------------------------------------------------- parsing


def extract_json(raw: str) -> dict:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise SynthesisError("json", "No JSON object found in the reply (was it cut off or wrapped in prose?).")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise SynthesisError("json", f"Invalid JSON: {exc}. The reply may have been truncated; keep it compact.") from exc


def _test_ids(test_code: str, test_filename: str) -> list[str]:
    try:
        tree = ast.parse(test_code)
    except SyntaxError as exc:
        raise SynthesisError("schema", f"test_code is not valid Python: {exc}") from exc
    ids: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            ids.append(f"{test_filename}::{node.name}")
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            ids += [
                f"{test_filename}::{node.name}::{f.name}"
                for f in node.body
                if isinstance(f, ast.FunctionDef) and f.name.startswith("test_")
            ]
    return ids


def spec_from_json(data: dict, target: Target, model: str) -> TaskSpec:
    missing = [k for k in ("slug", "title", "description", "instruction_md", "novel_symbols", "edits", "test_code") if k not in data]
    if missing:
        raise SynthesisError("schema", f"Missing keys in JSON: {missing}")

    slug = re.sub(r"[^a-z0-9]+", "-", str(data["slug"]).lower()).strip("-")
    slug = re.sub(r"^click-", "", slug)[:40].strip("-")
    if not slug:
        raise SynthesisError("schema", "slug is empty after sanitising.")

    edits_raw = data["edits"]
    if not isinstance(edits_raw, list) or not edits_raw:
        raise SynthesisError("schema", "`edits` must be a non-empty list.")
    edits: list[FileEdit] = []
    for e in edits_raw:
        try:
            edit = FileEdit(rel_path=str(e["rel_path"]), old_snippet=str(e["old_snippet"]), new_snippet=str(e["new_snippet"]))
        except (KeyError, TypeError) as exc:
            raise SynthesisError("schema", f"Each edit needs rel_path, old_snippet, new_snippet: {exc}") from exc
        if not (edit.rel_path.startswith("src/click/") and edit.rel_path.endswith(".py")):
            raise SynthesisError("edit_scope", f"Edits may only touch src/click/*.py, got {edit.rel_path!r}.")
        if not edit.old_snippet.strip() or edit.old_snippet == edit.new_snippet:
            raise SynthesisError("schema", "old_snippet must be non-empty and differ from new_snippet.")
        edits.append(edit)

    symbols = data["novel_symbols"]
    if not isinstance(symbols, list) or not symbols or not all(isinstance(s, str) and s.isidentifier() for s in symbols):
        raise SynthesisError("schema", "`novel_symbols` must be a non-empty list of identifiers.")

    task_id = f"click-{slug}"
    test_filename = f"tests/test_feature_{slug.replace('-', '_')}.py"
    f2p = _test_ids(str(data["test_code"]), test_filename)
    if len(f2p) < 3:
        raise SynthesisError("schema", f"test_code must define at least 3 test functions, found {len(f2p)}.")

    spec = TaskSpec(
        task_id=task_id,
        slug=slug,
        subsystem=target.stem,
        title=str(data["title"]),
        description=str(data["description"]),
        instruction_md=str(data["instruction_md"]),
        target_files=sorted({e.rel_path for e in edits}),
        novel_symbols=symbols,
        edits=edits,
        test_filename=test_filename,
        test_code=str(data["test_code"]),
        fail_to_pass_tests=f2p,
        pass_to_pass_files=target.regression_tests,
        keywords=[target.stem, "generated:llm", f"model:{model}"],
    )
    return spec


# --------------------------------------------------------------------------- loop


@dataclass
class Attempt:
    n: int
    stage: str  # "ok" or the failing gate
    ok: bool
    seconds: float
    error: str = ""


@dataclass
class TaskRecord:
    target: str
    model: str
    attempts: list[Attempt] = field(default_factory=list)
    accepted: bool = False
    task_id: str | None = None

    @property
    def first_try(self) -> bool:
        return self.accepted and len(self.attempts) == 1

    @property
    def repairs_needed(self) -> int:
        return max(0, len(self.attempts) - 1) if self.accepted else 0


def make_llm(model: str | None) -> LLMFn:
    """LLM callable with a small retry for transient network errors (not counted as repairs)."""

    def call(prompt: str) -> str:
        last: Exception | None = None
        for delay in (0, 5):
            if delay:
                time.sleep(delay)
            try:
                return _call_llm_json(prompt, model_override=model)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500 and exc.code != 429:
                    raise
                last = exc
        raise RuntimeError(f"LLM call failed after retries: {last}")

    return call


def _attempt_loop(
    profile: RepoProfile,
    target: Target,
    llm: LLMFn,
    model: str,
    avoid: list[str],
    max_attempts: int,
    log: Callable[[str], None],
    hard: bool = False,
):
    record = TaskRecord(target=target.label, model=model)
    prompt = build_prompt(profile, target, avoid, hard)
    previous = ""
    transport_errors = 0
    for n in range(1, max_attempts + 1):
        t0 = time.perf_counter()
        stage, error, patch = "ok", "", None
        try:
            previous = llm(prompt)
            data = extract_json(previous)
            spec = spec_from_json(data, target, model)
            conflicts = verify_novelty(profile, spec.novel_symbols)
            if conflicts:
                raise SynthesisError("novelty", f"These symbols already exist upstream: {conflicts}. Choose different, more specific names.")
            clash = sorted(set(spec.novel_symbols) & set(avoid))
            if clash:
                raise SynthesisError("novelty", f"These symbols are already used by another task in this batch: {clash}.")
            patch = synthesize_task(profile, spec)
        except SynthesisError as exc:
            stage, error = exc.stage, str(exc)
        except Exception as exc:  # LLM/transport problems: log, do not crash the whole run
            stage, error = "llm_error", f"{type(exc).__name__}: {exc}"

        secs = round(time.perf_counter() - t0, 2)
        ok = patch is not None
        record.attempts.append(Attempt(n, stage, ok, secs, "" if ok else error[:1500]))
        if ok:
            log(f"    attempt {n}: OK ({secs}s) -> nop=0.0, oracle=1.0 on local pytest gates")
            record.accepted, record.task_id = True, patch.spec.task_id
            return record, patch
        log(f"    attempt {n}: FAIL at gate `{stage}` ({secs}s) -> {error.splitlines()[0][:110]}")
        if stage == "llm_error":
            # transport/provider problem, not a bad proposal: retry the same prompt, give up after 2 in a row
            transport_errors += 1
            if transport_errors >= 2:
                break
            continue
        transport_errors = 0
        prompt = build_repair_prompt(profile, target, previous, stage, error)
    return record, None


def generate_tasks(
    profile: RepoProfile,
    out_dir: Path,
    count: int = 5,
    model: str | None = None,
    max_attempts: int = 4,
    max_candidates: int | None = None,
    seed: int = 1,
    llm: LLMFn | None = None,
    log: Callable[[str], None] = print,
    hard: bool = False,
    difficulty: str | None = None,
) -> list[TaskRecord]:
    """Run the full generate->verify->repair loop until `count` tasks are accepted."""
    import os

    level = difficulty_level(difficulty or hard)
    model_name = model or os.environ.get("TASK_FACTORY_MODEL") or os.environ.get("OPENAI_MODEL") or "gemini-3.8-flash"
    llm = llm or make_llm(model_name)
    max_candidates = max_candidates or count * 3
    targets = pick_targets(profile, max_candidates, seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    records: list[TaskRecord] = []
    accepted: list[TaskRecord] = []
    avoid: list[str] = []
    for target in targets:
        if len(accepted) >= count:
            break
        log(f"[{len(accepted) + 1}/{count}] target {target.label}  (subsystem: {target.stem})")
        record, patch = _attempt_loop(profile, target, llm, model_name, avoid, max_attempts, log, level)
        records.append(record)
        if patch is None:
            log(f"    gave up on {target.label} after {len(record.attempts)} attempt(s); trying next target")
            continue
        spec = patch.spec
        tier = score_difficulty_heuristic(spec.instruction_md, len(spec.target_files))
        spec.keywords.append(f"difficulty:{tier}")
        spec.keywords.append(f"requested_difficulty:{level}")
        package_harbor_task(profile, patch, out_dir)
        avoid += spec.novel_symbols
        accepted.append(record)
        log(f"    packaged {out_dir / spec.task_id}")
    return records


# --------------------------------------------------------------------------- reports


def write_generation_report(records: list[TaskRecord], reports_dir: Path, model: str, seed: int) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "generation_log.json").write_text(
        json.dumps({"model": model, "seed": seed, "records": [asdict(r) for r in records]}, indent=2) + "\n",
        encoding="utf-8",
    )
    done = [r for r in records if r.accepted]
    first = sum(r.first_try for r in done)
    total_attempts = sum(len(r.attempts) for r in records)
    lines = [
        "# Task Generation Report (LLM factory with repair loop)",
        "",
        f"- Model: `{model}`  |  seed: `{seed}`",
        f"- Targets tried: **{len(records)}**, accepted tasks: **{len(done)}**, abandoned: **{len(records) - len(done)}**",
        f"- Accepted on the first attempt: **{first}/{len(done)}**; needed repairs: **{len(done) - first}/{len(done)}**",
        f"- Total LLM attempts: **{total_attempts}**",
        "",
        "| Target | Result | Attempts | Gate failures before success (repair trail) | Task id |",
        "|---|---|---|---|---|",
    ]
    for r in records:
        fails = " -> ".join(a.stage for a in r.attempts if not a.ok) or "none"
        lines.append(
            f"| `{r.target}` | {'ACCEPTED' if r.accepted else 'ABANDONED'} | {len(r.attempts)} | {fails} | `{r.task_id or '-'}` |"
        )
    (reports_dir / "generation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
