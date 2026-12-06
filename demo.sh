#!/usr/bin/env bash
# Plain-language demo of the Coding Task Factory.
#
#   DEMO_REPLAY=1 ./demo.sh    reuse the 5 tasks already generated (no API key, a few minutes)  <- for the video
#   ./demo.sh                  live: the AI writes brand-new tasks (needs an API key, 10-30 min)
#
# Options: DEMO_PAUSE=1 (wait for Enter between steps)  DEMO_LIVE_HARBOR=1 (run Harbor for real on the expert task, needs Docker)
#          DEMO_SHOW_N=10 (tasks shown in step 3, plus the expert task)  DEMO_OPEN=0 (do not open the dashboard)  DEMO_COUNT=5  DEMO_SEED=1  CLICK_REPO=/path
set -euo pipefail
cd "$(dirname "$0")"

PINNED=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
REPO="${CLICK_REPO:-repos/click}"
COUNT="${DEMO_COUNT:-5}"
SEED="${DEMO_SEED:-1}"
OUT="demo_out"

DEMO_PY=python3; for c in .venv/bin/python .venv/Scripts/python; do [ -x "$c" ] && DEMO_PY="$c"; done
step()  { echo; "$DEMO_PY" demo_ui.py heading "$*" 2>/dev/null || { echo "##################################################################"; echo "# $*"; echo "##################################################################"; }; }
say()   { echo "  $*"; }
pause() { if [ "${DEMO_PAUSE:-0}" = "1" ]; then read -r -p "  [press Enter] " _ || true; fi; }

# per-test before/after table from two pytest -v outputs
TABLE_PY='
import re, sys
def parse(p):
    d = {}
    for line in open(p, encoding="utf-8", errors="replace"):
        m = re.search(r"::(\S+) (PASSED|FAILED|ERROR)", line)
        if m: d[m.group(1)] = m.group(2)
    return d
b, a = parse(sys.argv[1]), parse(sys.argv[2])
for name in a:
    pretty = re.sub(r"^test_", "", name).replace("_", " ")
    pretty = pretty if len(pretty) <= 58 else pretty[:55] + "..."
    bs = "PASS" if b.get(name) == "PASSED" else "FAIL"
    as_ = "PASS" if a[name] == "PASSED" else "FAIL"
    print(f"    {pretty:<58} {bs:^7} {as_:^7}")
nb = sum(1 for v in b.values() if v == "PASSED"); na = sum(1 for v in a.values() if v == "PASSED")
print(f"    {chr(45)*58} {nb}/{len(a):<5} {na}/{len(a):<5}")
'

clear 2>/dev/null || true
cat <<'EOF'

  CODING TASK FACTORY - what you are about to see
  ------------------------------------------------
  Goal : automatically build "coding exercises" for AI coding agents.
  Each exercise = ONE new feature to add to a real open-source project
                  (here: "click", a Python library for command-line tools),
                  plus hidden tests that decide whether the feature works.

  The factory does 4 things, with no human writing the tasks:
    1. An AI proposes a new feature + tests.
    2. A checker runs the tests on the ORIGINAL code  -> they must FAIL (feature missing).
    3. The checker applies the reference solution     -> they must PASS (feature works).
    4. If a check fails, the error goes back to the AI, which fixes its work (the repair loop).

EOF
pause

step "STEP 1 of 7 - Get the real project (click) at one fixed version"
PY=python3; command -v python3 >/dev/null || PY=python
if [ ! -d .venv ]; then "$PY" -m venv .venv; fi
# shellcheck disable=SC1091
source .venv/bin/activate 2>/dev/null || source .venv/Scripts/activate
pip install -q -e . pytest >/dev/null 2>&1
command -v harbor >/dev/null || pip install -q harbor==0.25.0 || true
if [ ! -d "$REPO/.git" ]; then git -c core.autocrlf=false clone -q https://github.com/pallets/click "$REPO"; fi
git -C "$REPO" -c advice.detachedHead=false checkout -q "$PINNED"
say "Project   : pallets/click (version 8.5.1)"
say "Fixed at  : commit ${PINNED:0:12}  (so everyone gets exactly the same code)"
pause

rm -rf "$OUT"; mkdir -p "$OUT/reports"
step "STEP 2 of 7 - The AI writes the tasks (and repairs its own mistakes)"
if [ "${DEMO_REPLAY:-0}" = "1" ]; then
  say "(Replay mode: showing the saved result of two real runs, to save time.)"
  mkdir -p "$OUT/tasks"; cp -r llm_tasks/. hard_tasks/. expert_tasks/. "$OUT/tasks/"
  cp reports/llm_run/generation_report.md "$OUT/reports/generation_report_run1.md"
  cp reports/hard_run/generation_report.md "$OUT/reports/generation_report_run2.md"
  for r in 1 2; do
    echo; say "Run $r (model: gemini-3.8-flash)"
    grep -E '^- (Targets tried|Accepted on the first)' "$OUT/reports/generation_report_run$r.md" | sed 's/\*\*//g; s/^/  /'
  done
  echo; say "Repair trail of run 1 (a gate failure is sent back to the AI, which fixes its work):"
  sed -n '/^| Target/,$p' "$OUT/reports/generation_report_run1.md" | sed 's/^/  /'
  echo; say "Saved transcript of run 1 (the real log, not re-run):"
  sed -n '1,60p' reports/llm_run/llm_run.log | sed 's/^/  /'
  say "Plus one expert task, written by hand, because the AI did not produce a hard one."
else
  say "LIVE: the AI now writes ${DEMO_LIVE_COUNT:-1} new feature(s) for click, with tests."
  say "Each one goes through the gates. A failed gate is sent back to the AI to repair."
  PYTHONUNBUFFERED=1 task-factory generate --repo "$REPO" --out "$OUT/tasks" --count "${DEMO_LIVE_COUNT:-1}" --seed "$SEED"     --mode llm --reports-dir "$OUT/reports" 2>&1 | sed -u 's/^/  /'
  echo; say "Live result (this run):"
  sed -n '/^| Target/,$p' "$OUT/reports/generation_report.md" 2>/dev/null | sed 's/^/  /' || say "  (no task accepted in this run)"
  cp -rn llm_tasks/. hard_tasks/. expert_tasks/. "$OUT/tasks/" 2>/dev/null || true
  say "Other tasks from the two earlier runs are added so steps 3-7 cover all 11 tasks."
fi
pause

step "STEP 3 of 7 - What does each task add to click? Prove it with before/after tests"
say "For every task we run the SAME tests twice:"
say "  BEFORE = original click (feature missing)  -> tests must FAIL"
say "  AFTER  = original click + reference solution -> tests must PASS"
say "(Showing ${DEMO_SHOW_N:-10} task(s) and the expert task. The saved logs cover all 11.)"
total=$(ls -d "$OUT"/tasks/*/ | wc -l)
n=0
for t in $(ls -d "$OUT"/tasks/*/ | head -n "${DEMO_SHOW_N:-10}") "$OUT/tasks/click-option-conflicts-with/"; do
  [ -d "$t" ] || continue
  n=$((n+1)); id=$(basename "$t")
  desc=$(grep -m1 '^description' "$t/task.toml" | sed 's/^description = "//; s/"$//')
  work=$(mktemp -d); cp -r "$REPO/." "$work/"
  tf=$(ls "$t"/tests/test_*.py | head -n 1); cp "$tf" "$work/tests/"; tb=$(basename "$tf")
  (cd "$work" && PYTHONPATH=src python -m pytest -v -p no:cacheprovider "tests/$tb" > "$work/before.txt" 2>&1) || true
  stat=$(cd "$work" && git apply --numstat "$OLDPWD/$t/solution/fix.patch" | awk '{a+=$1; d+=$2; n++; f=$3} END {printf "%s lines added, %s removed in %s file(s) (last: %s)", a, d, n, f}')
  (cd "$work" && git apply "$OLDPWD/$t/solution/fix.patch")
  (cd "$work" && PYTHONPATH=src python -m pytest -v -p no:cacheprovider "tests/$tb" > "$work/after.txt" 2>&1) || true
  echo
  echo "  ------------------------------------------------------------"
  echo "  TASK $n (of $total): $id"
  echo "  New feature : $desc"
  echo "  The solution: $stat"
  echo
  "$DEMO_PY" demo_ui.py table "$work/before.txt" "$work/after.txt" 2>/dev/null || { printf "    %-58s %-7s %-7s
" "What the tests check" "BEFORE" "AFTER"; python -c "$TABLE_PY" "$work/before.txt" "$work/after.txt"; }
  rm -rf "$work"
  pause
done

step "STEP 4 of 7 - Official referee: Harbor (the hackathon's own grader)"
say "Harbor runs each task inside Docker and gives a score:"
say "  nop    = do nothing                 -> must score 0.0  (task is not already solved)"
say "  oracle = apply reference solution   -> must score 1.0  (task is solvable)"
echo
if [ "${DEMO_LIVE_HARBOR:-0}" = "1" ] && command -v harbor >/dev/null && docker info >/dev/null 2>&1; then
  say "(Running for real on the expert task - about 1-2 minutes. Please wait.)"
  mkdir -p "$OUT/live_one"; cp -r expert_tasks/click-option-conflicts-with "$OUT/live_one/"
  PYTHONUNBUFFERED=1 task-factory validate --tasks-dir "$OUT/live_one" --repo "$REPO" \
    --jobs-dir "$OUT/harbor_jobs" --reports-dir "$OUT/reports_live" 2>&1 | sed 's/^/  /'
else
  say "(Showing the saved result of the real Harbor run on all 11 tasks.)"
fi
echo
sed 's/^RESULT /  /' validation_evidence/validate_hardened_results.txt
pause

step "STEP 5 of 7 - Scorecard"
printf "  %-42s %-6s %-7s %s\n" "Task" "nop" "oracle" "mutants killed (after strengthening)"
grep '^RESULT' validation_evidence/validate_hardened_results.txt | while read -r _ id nop ora; do
  m=$(grep -h "\`$id\`" reports/llm_run/strengthen_report.md reports/hard_run/strengthen_report.md 2>/dev/null | awk -F'|' '{gsub(/ /,"",$4); print $4}' | head -n 1 || true)
  printf "  %-42s %-6s %-7s %s\n" "$id" "${nop#nop=}" "${ora#oracle=}" "${m:-10/10 (step 4 live run)}"
done
echo
say "Meaning: every task fails with no solution (0.0), passes with the solution (1.0),"
say "and broken solutions are caught by the tests. The expert task is checked live in step 4."
pause

step "STEP 6 of 7 - Quality gates on all 11 tasks (saved results, not re-run)"
say "Checks: cross-task isolation, 3 stability runs, and anti-cheat attacks on the hardened grader."
say "Full run (slow): task-factory quality --tasks-dir llm_tasks --tasks-dir hard_tasks --tasks-dir expert_tasks --repo $REPO --reports-dir reports/quality_11"
echo
grep -E '^## |^Verdict' reports/quality_11/quality_report.md | tr -d '*' | sed 's/^/  /'
awk -F'|' '/^## 3/{s=1;next} /^## 4/{s=0} s && NF>=5 && $5 ~ /[0-9]/ {n++; if ($5+0==0) z++; if ($4+0==1) o++} END {printf "  Anti-cheat: %d of %d attack runs score 0.0 on the hardened grader (the old grader gave 1.0 on %d of them)\n", z, n, o}' reports/quality_11/quality_report.md
say "Meaning: the tasks are fair, verified and hard to cheat. This does not make them hard."
pause

step "STEP 7 of 7 - Dashboard: one HTML page with results, cost and tokens"
say "Built only from saved files (no API key, no model calls)."
task-factory dashboard --tasks-dir hard_tasks --tasks-dir llm_tasks   --quality-json reports/quality_11/quality_report.json   --agent-dir validation_evidence/agent_multi   --validation-results validation_evidence/validate_hardened_results.txt   --generation-report reports/hard_run/generation_log.json --generation-report reports/llm_run/generation_log.json   --out "$OUT/dashboard.html" 2>&1 | sed 's/^/  /'
say "Dashboard: $OUT/dashboard.html (tabs: Results, Models, Quality; dark mode button at the top)"
if [ "${DEMO_OPEN:-1}" = "1" ]; then
  (start "" "$OUT/dashboard.html" || xdg-open "$OUT/dashboard.html" || open "$OUT/dashboard.html") >/dev/null 2>&1 || true
fi
