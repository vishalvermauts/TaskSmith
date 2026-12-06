# Task difficulty labels

Labels come from real agent runs: mini-swe-agent through Harbor, one trial per model per task. Each label is the measured outcome of those runs, not a guarantee of how hard a task is.

Label rule (used by the dashboard, `task_factory/dashboard.py`):

- **easy**: every model solved the task fully (reward 1.0).
- **medium**: the mean reward is 50% or more.
- **hard**: the mean reward is below 50%.

The `--difficulty` flag of `task-factory generate` only asks the model for a difficulty. It does not set the label.

## Submitted set (10 tasks, 4 final models)

Models: Sonnet 4.6, Kimi K3, Ergo 1.0, Gemini 3.8 Flash (low reasoning). Raw results: `validation_evidence/agent_multi/`.

| Task ID | Source | Tests (fail_to_pass) | Models fully solved | Measured label |
|---|---|---|---|---|
| click-context-invoke-return-context | llm_tasks | 5 | 4 of 4 | easy |
| click-get-app-dir-ensure-exists | llm_tasks | 7 | 4 of 4 | easy |
| click-help-formatter-section-omit-empty | llm_tasks | 5 | 4 of 4 | easy |
| click-no-such-command-cutoff | llm_tasks | 6 | 4 of 4 | easy |
| click-result-get-output | llm_tasks | 4 | 4 of 4 | easy |
| click-choice-resolve-and-info-list | hard_tasks | 4 | 4 of 4 | easy |
| click-context-named-scoped-resources | hard_tasks | 5 | 4 of 4 | easy |
| click-exception-show-cause | hard_tasks | 11 | 4 of 4 | easy |
| click-formatting-multiline-table-support | hard_tasks | 6 | 4 of 4 | easy |
| click-help-option-sections | hard_tasks | 6 | 4 of 4 | easy |

Per-model averages over the 10 tasks: Ergo 3.3 min, Kimi K3 3.6 min, Sonnet 4.6 3.5 min, Gemini 3.8 Flash (low) 4.6 min.

Tests counts are the number of entries in each task's `tests/fail_to_pass.json`.

## Expert task (added; core gates pass)

| Task ID | Source | Tests (fail_to_pass) | Result | Label |
|---|---|---|---|---|
| click-option-conflicts-with | team-written, expert | 18 | Sonnet 4.6 solved in 6.6 min; Kimi K3 solved in 10.8 min (trial time includes setup and grading; the agent finished inside the limit, so it counts as solved); Gemini 3.8 Flash (low) and Ergo 1.0 hit the 10-minute limit and solved with a 30-minute limit | pending final checks |

Checks passed: isolation matrix, 3-run stability, anti-cheat, Harbor `nop`=0.0 / `oracle`=1.0. Mutation testing kills 10 of 10 mutants (`validation_evidence/expert_mutation_report.md`).

## Notes

- **All 10 submitted tasks measure as easy.** The quality gates show the tasks are fair, verified and hard to cheat. They do not make the tasks hard.
- **The `hard_tasks/` folder name is the generation mode**, not the measured label. Those tasks ask for changes in several places.
- **One trial per model per task.** The labels are indicative, not a ranking.
- **Timing comes from a shared 4-CPU sandbox.** Use the times only to compare models with each other.
- **First run (history).** The first run used one model (Gemini 3.8 Flash, default settings), one trial per task. Its one partial result was `click-formatting-multiline-table-support` (5 of 6 tests). That instruction did not say what a cell with no lines should measure, and it was then clarified. The multi-model results above supersede that run.
- **task.toml labels.** The `difficulty` field in each task's `task.toml` now shows the measured label from this file. The expert task keeps its requested label, because it was written by hand.
