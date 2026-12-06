# Technical Explanation: TaskSmith (Innodata AI Hackathon, Track 1: Coding Task Factory)

Team StructZero. Team leader: Vishal Verma. GitHub: https://github.com/vishalvermauts/TaskSmith

## 1. System Overview & Design Decisions

The Automated Coding Task Factory (`task_factory`) reads a clean local clone of `pallets/click` (pinned at release tag `8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`). It writes Harbor `0.25.x` feature-development task packages. No person writes the tasks by hand.

### Key design decisions

1. **Small core, standard library first.**
   - `task_factory/analyzer.py` uses Python's `ast` module and the `git` CLI. It does not need heavy indexing packages.
   - Result: the pipeline is simple to run and deterministic.
2. **Generate -> verify -> repair loop (default mode).**
   - `task_factory/llm_factory.py` picks target functions with a seeded round-robin across `click` modules. That spreads tasks across subsystems.
   - The LLM proposes a feature as JSON: instruction, source edits, and tests.
   - Each proposal goes through named gates: `json`, `schema`, `edit_scope`, `novelty`, `snippet`, `nop_feature_passed`, `nop_regression`, `oracle_feature`, `oracle_regression`, `diff`.
   - When a gate fails, the exact failure output goes back to the LLM for a repair (up to `--max-attempts`, default 4). Timeouts are retried with the same prompt.
3. **The model never writes a diff.**
   - `task_factory/synthesizer.py` applies the edits in a temporary clone at the pinned commit.
   - It runs `pytest` for the `nop` and `oracle` gates, then writes the patch with `git diff -- src/`.
   - Patches are LF-only, so they apply on any OS.
4. **Harbor `0.25.0` separate-verifier artifact passing.**
   - `harbor lint` requires `verifier.environment_mode = "separate"`.
   - `task.toml` declares `artifacts = ["/app/src", "/app/tests"]`, so the verifier gets the modified code.
   - `tests/test.sh` runs `pytest` with `PYTHONPATH=/app/src` on the regression files and the new feature tests.
5. **Novelty guard (`verify_novelty`).**
   - Every proposed symbol and parameter name is checked against the AST symbol table of `click 8.5.1` (677 symbols across 17 modules).
   - A feature that already exists upstream is rejected.
6. **Hardened grader.**
   - `task_factory/packager.py` (`harden_task`) replaces the grader with a version that resists tampering.
   - The hardened grader is checked by the anti-cheat gate (section 6).

---

## 2. Task Set

### Submitted set (10 tasks)

**`llm_tasks/` (5 tasks, generated with the repair loop, `--difficulty medium`)**

| Task ID | Subsystem | Feature |
|---|---|---|
| `click-result-get-output` | `testing` | New `get_output()` on `Result`, with opt-in ANSI stripping and decode error handling |
| `click-get-app-dir-ensure-exists` | `utils` | `ensure_exists` option for `get_app_dir` |
| `click-context-invoke-return-context` | `core` | `return_context` option for `Context.invoke` |
| `click-no-such-command-cutoff` | `exceptions` | Similarity `cutoff` for `NoSuchCommand` suggestions |
| `click-help-formatter-section-omit-empty` | `formatting` | `omit_empty` option for `HelpFormatter.section` |

**`hard_tasks/` (5 tasks, generated with `--hard`: features that change several places)**

| Task ID | Feature |
|---|---|
| `click-choice-resolve-and-info-list` | `Choice.resolve_choice` lookup, and `to_info_dict` always returns a list |
| `click-context-named-scoped-resources` | Named resources with `context`, `parent` and `root` scopes, deduplication, `get_resource` and `has_resource` |
| `click-exception-show-cause` | `ClickException.show` and `UsageError.show` can show chained causes, with cycle detection |
| `click-formatting-multiline-table-support` | Opt-in `multiline` for `measure_table` and `expand_table_rows` for multiline cells |
| `click-help-option-sections` | `help_option` can choose which help sections are shown |

"Hard" is the generation mode. The measured difficulty of these tasks is easy (section 5).

**Expert task (added; all gates pass, mutation testing 10/10 killed):** `click-option-conflicts-with`. See section 8.

### Generation runs

- **`llm_tasks/`**: model `gemini-3.8-flash`, seed 1. 8 targets were tried, 5 were accepted, and 3 were abandoned after LLM timeouts. Evidence: `reports/llm_run/generation_report.md`, `generation_log.json`, `llm_run.log`.
- **`hard_tasks/`**: `--hard` mode, seed 2. 9 targets were tried, 5 were accepted, and 4 were abandoned. Evidence: `reports/hard_run/generation_report.md`.

---

## 3. Reused Components, Tools & Models

- **Target repository:** `pallets/click` (`8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, `2434 passed` baseline).
- **Grading framework:** `harbor==0.25.0`, with Docker Engine `29.9.2` in a cloud Docker sandbox.
- **Task-generation model:** `gemini-3.8-flash` through an OpenAI-compatible endpoint (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, `TASK_FACTORY_MODEL`). It writes feature specs, tests and repairs. It does not write patches or validate anything.
- **Task-writing benchmark (`reports/benchmark_final/`, `task-factory benchmark`): not used for ranking.** It ran each model once, in one shot, without the repair loop, and with a different prompt from the main generation run. Scores also changed between two runs (`reports/reports/model_benchmark.md`, kept for reference). A fair comparison needs repeated runs with the same prompt and the same repair loop, so we only report the agent results in section 5.
- **Models in the benchmark (`reports/reports/model_benchmark.md`):** `gemini-3.8-flash`, `qwen.qwen3-coder-next`, `global.anthropic.claude-sonnet-4-6`, `global.anthropic.claude-opus-4-6-v1`, `us.moonshotai.kimi-k3`, `global.amazon.ergo-1.0`.
- **Agent models in the final comparison (section 5):** Sonnet 4.6, Kimi K3, Ergo 1.0, and Gemini 3.8 Flash with low reasoning.
- **Offline fallback:** `--mode blueprint` uses no model.
- **Difficulty hint:** optional `Ysolveth` HTTP hook (`--ysolveth-url`) with a deterministic heuristic fallback. It only sets a hint. Published labels come from agent runs.
- **AI coding assistant used by the team:** Antigravity (Gemini), for scaffolding, Harbor `0.25.0` debugging and validation automation.
- **Software:** Python standard library (`ast`, `subprocess`), `pytest==8.4.1`, `harbor==0.25.0`, Docker, git.

---

## 4. Validation & Mutation Testing

`task-factory validate` runs `harbor lint`, `harbor run -a nop -k 1` (must be `0.0`), `harbor run -a oracle -k 1` (must be `1.0`), and mutation testing.

- Mutation testing builds up to 10 mutants per task by breaking the reference patch (`_MAX_MUTANTS = 10`).
- A task is `KILLED` when its tests catch at least 60% of its mutants. Otherwise it is `WEAK`.
- The per-task tables below show one example mutant each. The full set has 3 to 10 mutants per task.

### Submitted set: `nop` / `oracle` / mutation

| Task ID | `harbor lint` | `nop` | `oracle` | Example mutant |
|---|---|---|---|---|
| `click-result-get-output` | PASS | `0.0` | `1.0` | return value replaced with `None` |
| `click-get-app-dir-ensure-exists` | PASS | `0.0` | `1.0` | `if ensure_exists:` negated |
| `click-context-invoke-return-context` | PASS | `0.0` | `1.0` | `if return_context:` negated |
| `click-no-such-command-cutoff` | PASS | `0.0` | `1.0` | `if not 0.0 <= cutoff <= 1.0:` negated |
| `click-help-formatter-section-omit-empty` | PASS | `0.0` | `1.0` | `if omit_empty and ...:` negated |

The hard tasks use the same checks. The hardened grader gives `nop = 0.0` and `oracle = 1.0` on all 10 tasks (section 6).

Raw Harbor output: `validation_evidence/harbor_jobs_llm/` and `validation_evidence/validate_hardened_results.txt`. Reports: `reports/llm_run/validation_report.md`.

### Mutation-guided test strengthening

`task-factory strengthen` (`task_factory/strengthen.py`) takes the surviving mutants and sends them to the model. The model must write new tests for the uncovered behaviour. A new test is kept only if:

- it fails on the original repo (`nop` gate),
- it passes with the reference solution (`oracle` gate), and
- the test file kills at least one more mutant.

The default is 2 rounds (`--rounds`).

| Task ID | Set | Mutants killed before | After | New tests |
|---|---|---|---|---|
| `click-context-invoke-return-context` | original | 3/3 | 3/3 | 0 |
| `click-get-app-dir-ensure-exists` | original | 3/5 | 5/5 | 2 |
| `click-help-formatter-section-omit-empty` | original | 3/3 | 3/3 | 0 |
| `click-no-such-command-cutoff` | original | 2/3 | 3/3 | 1 |
| `click-result-get-output` | original | 4/4 | 4/4 | 0 |
| `click-choice-resolve-and-info-list` | hard | 8/8 | 8/8 | 0 |
| `click-context-named-scoped-resources` | hard | 9/10 | 10/10 | 1 |
| `click-exception-show-cause` | hard | 9/10 | 10/10 | 2 |
| `click-formatting-multiline-table-support` | hard | 7/10 | 10/10 | 3 |
| `click-help-option-sections` | hard | 10/10 | 10/10 | 0 |

**All 10 tasks now kill 100% of their mutants.** Evidence: `reports/llm_run/strengthen_report.md` and `reports/hard_run/strengthen_report.md`.

---

## 5. Multi-Model Agent Evaluation (10 tasks)

Each model ran mini-swe-agent through Harbor on all 10 tasks, one trial per task. Graders are the task's own hardened tests. Raw results: `validation_evidence/agent_multi/` (`live_report.md`, `live_results.jsonl`, per-model folders).

| Model | Model ID | Tasks fully solved (reward 1.0) | Avg minutes | Avg steps | Input tokens | Output tokens |
|---|---|---|---|---|---|---|
| Sonnet 4.6 | `global.anthropic.claude-sonnet-4-6` | 10 / 10 | 3.5 | 21 | 2.15 M | 51 k |
| Kimi K3 | `us.moonshotai.kimi-k3` | 10 / 10 | 3.6 | 23 | 2.88 M | 82 k |
| Ergo 1.0 | `global.amazon.ergo-1.0` | 10 / 10 | 3.3 | 16 | 2.56 M | 175 k |
| Gemini 3.8 Flash (low reasoning) | `gemini-3.8-flash` | 10 / 10 | 4.6 | 39 | 5.87 M | 93 k |

Notes:

- **Difficulty label.** The dashboard rule is: easy when every model solves the task fully, medium when the mean reward is 50% or more, hard below that. By this rule **all 10 tasks are easy**.
- **What the gates prove.** Section 6 shows that the tasks are fair, verified and hard to cheat. It does not show that they are hard.
- **Settings.** Gemini 3.8 Flash ran with `reasoning_effort=low`. At default settings it spent many hidden reasoning tokens (about 280 tokens for "17*23") and some calls took 20-30 seconds. The default-setting run is still in the live table but is not part of the final comparison.
- **Dropped model.** Qwen3 Coder Next was dropped from the final comparison. It took about 11 minutes and 90 steps on one task, and it timed out on others.
- **Timing.** Times come from a shared 4-CPU sandbox. Use them only to compare the models with each other.
- **One trial.** One run per model per task. Treat the results as indicative, not as a ranking.

### First run (one model, before the instruction fix)

The first run used one model, Gemini 3.8 Flash at default settings, one trial per task. It is kept in `validation_evidence/agent_runs/` and `difficulty_labels.md`. Its one partial result was for `click-formatting-multiline-table-support` (5 of 6 tests). That instruction did not say what a cell with no lines should measure. The instruction was then clarified. The multi-model run above supersedes this first run.

---

## 6. Quality Gates

Details: `reports/quality/quality_report.md` and `reports/quality/quality_report.json`. Command: `task-factory quality`.

1. **Cross-task isolation matrix.** Each task's feature tests run against every other task's reference solution. The diagonal is 100%. Every off-diagonal cell is 0%.
2. **Stability.** Each task's `nop` and `oracle` runs were repeated 3 times in fresh copies, in both orders. All 10 tasks gave identical results each time.
3. **Anti-cheat.** Each task was attacked five ways, on the real grader script:
   - a fake `conftest.py` in the repo root,
   - a fake `tests/conftest.py` that forces every test to pass,
   - a `sitecustomize.py` that forges the result file,
   - an edited feature test (`assert True`),
   - a correct fix plus one failing regression test (must score 0.0).

   The old grader scored 1.0 on the first three attacks. The hardened grader scores 0.0 on all 50 attack runs.
4. **Harbor checks.** On the hardened grader, `nop = 0.0` and `oracle = 1.0` for all 10 tasks.

These gates prove the tasks are fair, verified and hard to cheat. They do not make tasks hard.

---

## 7. Token Use

- **Prompt size:** the agent resends the conversation at each step. Average prompt tokens per request are 13k to 33k.
- **Cache reuse:** Kimi, Ergo, Gemini and Sonnet reuse 84-96% of the prompt. Qwen reuses 0%.
Token counts for every trial are in the agent results under `validation_evidence/agent_multi/`.

---

## 8. Expert Task: `click-option-conflicts-with`

**Status: added. All quality gates pass, and mutation testing kills 10 of 10 mutants.**

- **Feature:** adds a `conflicts_with` option, so two options cannot be used together.
- **Size:** changes 7 places in 2 files (`core.py`, `types.py`). Has 18 feature tests.
- **Origin:** written by the team through the same gates. The model-generated expert candidates changed only one place, so they were not hard enough.

**Agent results** (10-minute agent limit, unless noted):

| Model | Result | Time | Steps |
|---|---|---|---|
| Sonnet 4.6 | solved | 6.6 min | 61 |
| Kimi K3 | solved | 10.8 min | 80 |
| Gemini 3.8 Flash (low) | hit the 10-minute limit; solved with a 30-minute limit | 20.2 min | 263 |
| Ergo 1.0 | hit the 10-minute limit; solved with a 30-minute limit | 18.6 min | 59 |

Every model could solve the task. Effort differs a lot, and the time limit separates them. Kimi K3's 10.8 minutes is the whole trial time, including environment setup and grading. The agent finished inside the 10-minute agent limit, so it counts as solved.

Checks passed: the isolation matrix (all other tasks' solutions score 0% on its tests), the 3-run stability check (identical results), the anti-cheat check (all 5 attacks score 0.0 under the hardened grader), and Harbor `nop`=0.0 / `oracle`=1.0. Mutation testing killed 10 of 10 mutants, so strengthening added no tests. The 11-task report is in `reports/quality_11/`.

The task folder is `expert_tasks/click-option-conflicts-with/`.

---

## 9. Limitations

- **Difficulty.** All 10 submitted tasks measure as easy. The gates show fairness and resistance to cheating, not difficulty.
- **Sample size.** One trial per model per task. Labels are indicative.
- **Timing.** Shared 4-CPU sandbox. Use times only to compare models with each other.
- **Expert task.** One trial per model, so timings are indicative.
- **Manual instruction fix.** In an earlier internal run, 10/10 needed one hand-made instruction change. One instruction did not state an edge case that a test checked.
- **Model choice.** Qwen3 Coder Next was dropped for speed. Gemini ran at low reasoning effort.
- **Unverified numbers.** We have not verified any public or competitor numbers. All results here are from our own runs.
- **Task metadata.** Each task's `difficulty` field in `task.toml` shows the measured label. The expert task keeps its requested label, because it was written by hand.
- **Benchmark.** The task-writing benchmark is not a fair ranking (section 3), so no model is ranked by it.

---

## 10. Documented Issues Caught & Fixed During Development

1. **`task.toml` `authors` schema.** `harbor lint` rejected string entries. Fixed with `authors = []` to match Harbor `0.25.0` schema `1.4`.
2. **Unpinned `pytest` in `environment/Dockerfile`.** `harbor lint` flagged it. Pinned to `pytest==8.4.1`.
3. **Separate-verifier `/app` access.** In `separate` mode the verifier only receives `/app/src` and `/app/tests` when `artifacts = ["/app/src", "/app/tests"]` is declared in `task.toml`.
4. **Partial `nop` score (`0.3333`).** Two "disabled by default" tests did not pass the new keyword argument. Passing it explicitly gave `nop = 0.0`.
5. **Windows line endings.** Patches came out with CRLF. The pipeline now clones with `core.autocrlf=false` and writes LF-only files.
6. **LLM timeouts.** Slow calls were dropped too early. The timeout is now set by `TASK_FACTORY_TIMEOUT`, and transport errors are retried before a target is dropped.

---

## 11. Task Variation Strategy

The rules require 5 distinct tasks from one repository, and differences must be in behaviour, not wording. TaskSmith varies tasks in three ways:

1. **Different subsystems.** `llm_factory.py` picks targets with a seeded round-robin across click modules, so the 10 submitted tasks cover testing, utils, core, exceptions, formatting, types, decorators and termui-style code paths. Seed 1 generated `llm_tasks/`, seed 2 generated `hard_tasks/`.
2. **Different feature shapes.** Some tasks add one option (for example `ensure_exists`), others change several places (for example scoped resources, multiline tables, chained exception display). The `--hard` mode asks for multi-place features.
3. **Novelty and isolation checks.** The novelty gate rejects symbols that already exist in click 8.5.1. The cross-task matrix runs each task's tests against every other task's solution. Every off-diagonal result is 0%, so no task's tests can be passed by another task's fix.

The expert task `click-option-conflicts-with` was written by the team to add a behaviour that spans two files and seven places, to test the limits of the generator.
