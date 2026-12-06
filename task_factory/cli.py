"""CLI entrypoint for the Automated Harbor Task Factory."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .analyzer import analyze_repository
from .benchmark import benchmark_models
from .ideator import generate_task_specs
from .llm_factory import generate_tasks, write_generation_report
from .dashboard import collect, render
from .packager import harden_task, package_harbor_task
from .quality_gates import run_quality, write_quality_report
from .strengthen import strengthen_task
from .synthesizer import synthesize_task
from .validator import validate_task, write_validation_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="task-factory",
        description="Automated Harbor v0.25.x Coding Task Factory",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate Harbor task packages from a local repo")
    gen.add_argument("--repo", type=Path, required=True, help="Path to clean git clone (e.g. pallets/click)")
    gen.add_argument("--out", type=Path, default=Path("generated_tasks"), help="Output directory for tasks")
    gen.add_argument("--count", type=int, default=5, help="Number of distinct tasks to generate")
    gen.add_argument(
        "--mode",
        choices=["auto", "llm", "blueprint"],
        default="auto",
        help="llm = LLM generate->verify->repair loop; blueprint = offline hand-written specs; "
        "auto = llm when an API key is set, otherwise blueprint (with a warning)",
    )
    gen.add_argument("--model", type=str, default=None, help="LLM model id (or env TASK_FACTORY_MODEL / OPENAI_MODEL)")
    gen.add_argument("--max-attempts", type=int, default=4, help="Max LLM attempts (1 generate + repairs) per task")
    gen.add_argument("--seed", type=int, default=1, help="Seed for deterministic target selection")
    gen.add_argument("--reports-dir", type=Path, default=Path("reports"), help="Where generation_report.md/json go")
    gen.add_argument("--difficulty", choices=["easy", "medium", "hard", "expert"], default=None,
                     help="Difficulty you ask the model for (default: medium). Published labels come from real agent runs.")
    gen.add_argument("--hard", action="store_true", help="Same as --difficulty hard")
    gen.add_argument("--ysolveth-url", type=str, default=None, help="Optional Ysolveth difficulty API URL")

    val = sub.add_parser("validate", help="Run Harbor nop/oracle + mutation tests on generated tasks")
    val.add_argument("--tasks-dir", type=Path, required=True, help="Directory containing Harbor task folders")
    val.add_argument("--repo", type=Path, required=True, help="Path to clean git clone for mutation testing")
    val.add_argument("--jobs-dir", type=Path, default=Path("harbor_jobs"), help="Directory for Harbor job outputs")
    val.add_argument("--reports-dir", type=Path, default=Path("reports"), help="Directory for validation reports")
    val.add_argument("--skip-harbor", action="store_true", help="Only run lint + mutation testing")

    stg = sub.add_parser("strengthen", help="Use surviving mutants to make the model add missing tests")
    stg.add_argument("--tasks-dir", type=Path, required=True)
    stg.add_argument("--repo", type=Path, required=True)
    stg.add_argument("--model", type=str, default=None)
    stg.add_argument("--rounds", type=int, default=2)
    stg.add_argument("--reports-dir", type=Path, default=Path("reports"))

    qlt = sub.add_parser("quality", help="Cross-task matrix, stability and anti-cheat checks on finished tasks")
    qlt.add_argument("--tasks-dir", type=Path, action="append", required=True, help="Repeatable: dirs holding task folders")
    qlt.add_argument("--repo", type=Path, required=True, help="Clean git clone of the target repo")
    qlt.add_argument("--reports-dir", type=Path, default=Path("reports"))

    hrd = sub.add_parser("harden", help="Upgrade packaged tasks to the anti-cheat grader script")
    hrd.add_argument("--tasks-dir", type=Path, required=True)
    hrd.add_argument("--repo", type=Path, required=True)

    dsh = sub.add_parser("dashboard", help="Build a static HTML results page with difficulty and model filters")
    dsh.add_argument("--tasks-dir", type=Path, action="append", required=True, help="Repeatable")
    dsh.add_argument("--quality-json", type=Path, default=None)
    dsh.add_argument("--strengthen-report", type=Path, action="append", default=[])
    dsh.add_argument("--agent-dir", type=Path, default=None, help="Folder with live_results.jsonl")
    dsh.add_argument("--out", type=Path, default=Path("reports/dashboard.html"))
    dsh.add_argument("--validation-results", type=Path, default=None, help="Optional Harbor lines: RESULT <task> nop=0.0 oracle=1.0")
    dsh.add_argument("--generation-report", type=Path, action="append", default=[], help="Repeatable: generation log JSON")
    dsh.add_argument("--billing-summary", type=Path, default=Path("validation_evidence/usage/billing_summary.json"),
                     help="Sanitised billing totals (see task_factory.dashboard.summarise_billing); missing file = no cost columns")
    dsh.add_argument("--exact-costs", type=Path, default=Path("validation_evidence/usage/exact_task_costs.json"),
                     help="Per-trial exact costs from request-level logs (missing file = estimates only)")
    dsh.add_argument("--expert-runs", type=Path, default=Path("validation_evidence/usage/expert_runs.json"),
                     help="Hand-written expert task runs (10 and 30 minute limits)")

    bench = sub.add_parser("benchmark", help="Benchmark multiple LLM models on end-to-end task generation")
    bench.add_argument("--repo", type=Path, required=True, help="Path to clean git clone")
    bench.add_argument("--models", nargs="+", required=True, help="Model IDs to benchmark")
    bench.add_argument("--out", type=Path, default=Path("benchmark_tasks"), help="Output dir for benchmark tasks")
    bench.add_argument("--reports-dir", type=Path, default=Path("reports"), help="Output dir for benchmark report")

    args = parser.parse_args(argv)

    if args.command == "generate":
        profile = analyze_repository(args.repo)
        print(f"Analyzed {profile.repo_url} @ {profile.tag_or_ref} ({profile.base_commit})")
        print(f"Indexed {len(profile.modules)} source modules, {len(profile.all_symbols)} symbols, {len(profile.test_files)} test files")

        mode = args.mode
        if mode == "auto":
            has_key = bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY"))
            mode = "llm" if has_key else "blueprint"
            if mode == "blueprint":
                print("WARNING: no OPENAI_API_KEY/GEMINI_API_KEY set; falling back to the offline blueprint specs.")

        if mode == "llm":
            model = args.model or os.environ.get("TASK_FACTORY_MODEL") or os.environ.get("OPENAI_MODEL") or "gemini-3.8-flash"
            print(f"LLM factory: model={model} difficulty={args.difficulty or ('hard' if args.hard else 'medium')} seed={args.seed} max_attempts={args.max_attempts}")
            records = generate_tasks(
                profile, args.out, count=args.count, model=model,
                max_attempts=args.max_attempts, seed=args.seed, hard=args.hard, difficulty=args.difficulty,
            )
            write_generation_report(records, args.reports_dir, model, args.seed)
            done = sum(r.accepted for r in records)
            print(f"Accepted {done}/{args.count} tasks. Report: {args.reports_dir / 'generation_report.md'}")
            return 0 if done >= args.count else 1

        specs = generate_task_specs(
            profile,
            count=args.count,
            mode="blueprint",
            ysolveth_url=args.ysolveth_url,
        )
        args.out.mkdir(parents=True, exist_ok=True)
        for spec in specs:
            synth = synthesize_task(profile, spec)
            task_dir = package_harbor_task(profile, synth, args.out)
            print(f"[OK] Packaged {task_dir} (subsystem={spec.subsystem})")
        return 0

    if args.command == "validate":
        task_dirs = sorted(p for p in args.tasks_dir.iterdir() if p.is_dir() and (p / "task.toml").exists())
        results = []
        for task_dir in task_dirs:
            print(f"Validating {task_dir.name}...")
            res = validate_task(
                task_dir=task_dir,
                repo_path=args.repo,
                jobs_root=args.jobs_dir,
                run_harbor=not args.skip_harbor,
            )
            results.append(res)
            print(
                f"  lint={res.lint_passed} nop={res.nop_reward} "
                f"oracle={res.oracle_reward} mutant={res.mutation_details}"
            )
        write_validation_report(results, args.reports_dir)
        all_ok = all(r.passed_all for r in results)
        print(f"Validation report written to {args.reports_dir / 'validation_report.md'}")
        return 0 if all_ok else 1

    if args.command == "strengthen":
        from .llm_factory import make_llm

        model = args.model or os.environ.get("TASK_FACTORY_MODEL") or os.environ.get("OPENAI_MODEL") or "gemini-3.8-flash"
        llm = make_llm(model)
        rows = []
        for task_dir in sorted(p for p in args.tasks_dir.iterdir() if p.is_dir() and (p / "task.toml").exists()):
            print(f"Strengthening {task_dir.name}...")
            rows.append(strengthen_task(task_dir, args.repo, llm, rounds=args.rounds))
        args.reports_dir.mkdir(parents=True, exist_ok=True)
        lines = ["# Mutation-guided test strengthening", "", "| Task | Mutants killed before | after | New tests |", "|---|---|---|---|"]
        for r in rows:
            if "error" in r:
                lines.append(f"| `{r['task']}` | error: {r['error']} | | |")
            else:
                lines.append(f"| `{r['task']}` | {r['before'][0]}/{r['before'][1]} | {r['after'][0]}/{r['after'][1]} | {r['added_tests']} |")
        (args.reports_dir / "strengthen_report.md").write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
        print(chr(10).join(lines))
        return 0

    if args.command == "dashboard":
        data = collect(args.tasks_dir, args.quality_json, args.strengthen_report, args.agent_dir,
                       args.validation_results, args.generation_report,
                       billing_summary=args.billing_summary, expert_runs=args.expert_runs,
                       exact_costs=args.exact_costs)
        render(data, args.out)
        print(f"Dashboard written to {args.out} ({len(data['tasks'])} tasks, {len(data['results'])} agent trials)")
        return 0

    if args.command == "harden":
        for d in sorted(x for x in args.tasks_dir.iterdir() if (x / "task.toml").exists()):
            harden_task(d, args.repo.resolve())
            print("hardened", d.name)
        return 0

    if args.command == "quality":
        dirs = sorted(d for root in args.tasks_dir for d in root.iterdir() if (d / "task.toml").exists())
        result = run_quality(dirs, args.repo, log=print)
        write_quality_report(result, args.reports_dir)
        ok = result["matrix"]["ok"] and all(x["ok"] for x in result["stability"]) and all(x["ok"] for x in result["anti_cheat"])
        print("Quality report written to", args.reports_dir / "quality_report.md", "->", "ALL PASS" if ok else "SOME FAILED")
        return 0 if ok else 1

    if args.command == "benchmark":
        profile = analyze_repository(args.repo)
        results = benchmark_models(profile, args.models, args.out, args.reports_dir)
        for r in results:
            print(
                f"{r.model}: score={r.score} latency={r.latency_sec}s "
                f"json={r.json_valid} nov={r.novelty_passed} nop={r.nop_passed} "
                f"ora={r.oracle_passed} mut={r.mutation_killed} err={r.error}"
            )
        if results:
            print(f"Best model: {results[0].model} (score={results[0].score})")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
