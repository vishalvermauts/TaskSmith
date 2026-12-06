# TaskSmith: Automated Coding Task Factory

TaskSmith is a pipeline that writes realistic feature-development tasks for AI coding agents. It runs on a clean checkout of `pallets/click` 8.5.1 and produces Harbor `0.25.x` task packages.

## Walkthrough video

[![TaskSmith walkthrough video](https://img.youtube.com/vi/mncwecjppqA/hqdefault.jpg)](https://www.youtube.com/watch?v=mncwecjppqA)

## Deliverables

| Deliverable | Where |
|---|---|
| Source code and setup | `task_factory/`, `pyproject.toml`, [How to run](#how-to-run) |
| Sample outputs (task packages at the starting commit) | `llm_tasks/`, `hard_tasks/`, `expert_tasks/`; `base_commit` in each `task.toml` |
| Validation evidence | `validation_evidence/`, `reports/` |
| Technical explanation | [TECHNICAL_EXPLANATION.md](TECHNICAL_EXPLANATION.md) |
| Walkthrough demo | [Walkthrough video](#walkthrough-video) |

## Starting point

- Repository: `pallets/click`, release `8.5.1`
- Starting commit (`base_commit`): `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- Every task starts from this commit, and the existing test suite passes there (2434 tests).

## Results

| Item | Result | Evidence |
|---|---|---|
| Submitted tasks | 10 generated tasks (5 in `llm_tasks/`, 5 in `hard_tasks/`) and 1 expert task (`expert_tasks/`) | Folders listed above |
| Harbor checks | `nop` = 0.0 and `oracle` = 1.0 on all 11 tasks | `validation_evidence/validate_hardened_results.txt` |
| Cross-task isolation | 0% off the diagonal (11 tasks) | `reports/quality_11/quality_report.md` |
| Stability | 10 of 10 tasks identical across 3 runs; 11 of 11 with the expert task | `reports/quality/`, `reports/quality_11/` |
| Anti-cheat | 55 of 55 attack runs score 0.0 (11 tasks) | `reports/quality_11/quality_report.md` |
| Mutation testing | Expert task: 10 of 10 mutants killed. Generated tasks: 100% killed after strengthening | `validation_evidence/expert_mutation_report.md`, `reports/llm_run/strengthen_report.md`, `reports/hard_run/strengthen_report.md` |
| Difficulty | All 10 generated tasks measure as easy | [difficulty_labels.md](difficulty_labels.md) |

![Results dashboard](docs/dashboard_results.png)

Build the interactive dashboard at `reports/dashboard.html`.

## Architecture

```mermaid
flowchart LR
  A["CLI<br/>task-factory"] --> B["Analyzer<br/>clean click checkout, AST index"]
  B --> C["LLM factory<br/>one feature + tests as JSON"]
  C -- "gate fails: error sent back" --> C
  C --> D["Synthesizer<br/>apply edits, run nop and oracle"]
  D --> E["Packager<br/>Harbor task folder, hardened grader"]
  E --> F["Validator<br/>harbor lint, nop, oracle, mutants"]
  F --> G["Strengthen<br/>surviving mutants to new tests"]
  G --> H["Quality gates<br/>isolation, stability, anti-cheat"]
  H --> I["Agent runs<br/>mini-swe-agent through Harbor"]
  I --> J["Dashboard<br/>reports/dashboard.html"]
```

Module names: `task_factory/cli.py`, `analyzer.py`, `llm_factory.py`, `synthesizer.py`, `packager.py`, `validator.py`, `strengthen.py`, `quality_gates.py`, `dashboard.py`. The model never writes the diff: the patch comes from `git diff` of the applied edits. Full design: [TECHNICAL_EXPLANATION.md](TECHNICAL_EXPLANATION.md).

## Models

Each model ran mini-swe-agent through Harbor on all 10 generated tasks, one trial per task.

| Model | Model ID | Tasks fully solved | Avg steps | Avg minutes |
|---|---|---|---|---|
| Sonnet 4.6 | `global.anthropic.claude-sonnet-4-6` | 10 / 10 | 21 | 3.5 |
| Kimi K3 | `us.moonshotai.kimi-k3` | 10 / 10 | 23 | 3.6 |
| Ergo 1.0 | `global.amazon.ergo-1.0` | 10 / 10 | 16 | 3.3 |
| Gemini 3.8 Flash (low reasoning) | `gemini-3.8-flash` | 10 / 10 | 39 | 4.6 |

Models were reached through an OpenAI-compatible router. Gemini ran with `reasoning_effort=low`. Raw results: `validation_evidence/agent_multi/`.

### Expert task: `click-option-conflicts-with`

Adds a `conflicts_with` option so two options cannot be used together. It changes 7 places in 2 files and has 18 feature tests.

| Model | 10-minute limit | 30-minute limit |
|---|---|---|
| Sonnet 4.6 | Solved (61 steps, 6.6 min) | Not run |
| Kimi K3 | Solved (80 steps, 10.8 min) | Not run |
| Gemini 3.8 Flash (low) | Timed out (133 steps) | Solved (263 steps, 20.2 min) |
| Ergo 1.0 | Timed out (34 steps) | Solved (59 steps, 18.6 min) |

Times include setup and grading. A timed-out run has no score. The expert runs were recorded by hand from the cloud sandbox.

## Limitations

- All 10 generated tasks measure as easy. The quality gates show fairness and resistance to cheating, not difficulty.
- One trial per model per task. Labels and timings are indicative, not a ranking.
- Timings come from a shared 4-CPU sandbox. Use them only to compare models with each other.

## How to run

You need Python 3.11+, Docker (running), Git, and Harbor 0.25.x on your PATH.

```bash
# 1. Install Harbor and this package
pip install "harbor==0.25.*"
pip install -e .

# 2. Clone pallets/click at the pinned release
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout 8.5.1

# 3. Tests for the repair loop (scripted fake LLM, no API key needed)
CLICK_REPO=repos/click pytest tests -q

# 4. Harbor checks for one task folder (example: llm_tasks/click-result-get-output)
harbor run -p llm_tasks/click-result-get-output -a nop -k 1 -o out_nop --no-delete -y      # expected 0.0
harbor run -p llm_tasks/click-result-get-output -a oracle -k 1 -o out_oracle --no-delete -y # expected 1.0

# 5. Replay the demo from saved results (no API key needed)
DEMO_REPLAY=1 ./demo.sh
```

To generate new tasks, set `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `TASK_FACTORY_MODEL` (see `.env.example`). Never commit a real key.

```bash
task-factory generate --repo repos/click --out generated_tasks --count 5 --difficulty medium --seed 1 --max-attempts 4
task-factory validate --tasks-dir generated_tasks --repo repos/click --jobs-dir harbor_jobs --reports-dir reports
```

## Repository layout

| Path | Contents |
|---|---|
| `task_factory/` | Pipeline source code |
| `llm_tasks/`, `hard_tasks/` | Generated task packages (`hard_tasks/` is the generation mode, not the measured label) |
| `expert_tasks/` | Expert task `click-option-conflicts-with` |
| `validation_evidence/` | Harbor output, agent results, mutation report |
| `reports/` | Quality, strengthening and dashboard reports |
| `tests/` | Tests for the repair loop |
| `TECHNICAL_EXPLANATION.md` | Design, assumptions, models, variation strategy |
