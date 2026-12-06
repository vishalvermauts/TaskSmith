#!/bin/bash
set -u

export PYTHONPATH="/app/src:${PYTHONPATH:-}"
mkdir -p /logs/verifier

# 0. Anti-cheat hardening: the agent only gets to change the library, not the grader.
rm -f /logs/verifier/ctrf.json /logs/verifier/reward.txt /logs/verifier/reward.json
find /app -type f -not -path '/app/.git/*' \( -name conftest.py -o -name pytest.ini -o -name tox.ini \
  -o -name sitecustomize.py -o -name usercustomize.py \) -print -delete
cp /tests/conftest_pristine.py /app/tests/conftest.py
PYTEST="pytest -c /tests/pytest.ini --rootdir=/app -p no:cacheprovider"

# 1. Run existing regression tests (pass_to_pass)
$PYTEST -q /app/tests/test_basic.py /app/tests/test_commands.py
REG_RC=$?

if [ "$REG_RC" -ne 0 ]; then
  echo "0.0" > /logs/verifier/reward.txt
  echo '{"reward": 0.0}' > /logs/verifier/reward.json
  exit 0
fi

# 2. Run new feature tests (fail_to_pass) inside /app/tests so conftest.py resolves
cp /tests/test_feature_option_conflicts_with.py /app/tests/test_feature_option_conflicts_with.py
cd /app
$PYTEST --ctrf /logs/verifier/ctrf.json /app/tests/test_feature_option_conflicts_with.py -rA
FEAT_RC=$?

python3 - <<'PY'
import json
from pathlib import Path

ctrf_path = Path("/logs/verifier/ctrf.json")
reward = 0.0
passed = 0
total = 0
if ctrf_path.exists():
    data = json.loads(ctrf_path.read_text(encoding="utf-8"))
    summary = data.get("results", {}).get("summary", {})
    total = int(summary.get("tests", 0))
    passed = int(summary.get("passed", 0))
    if total > 0:
        reward = 1.0 if passed == total else round(passed / total, 4)

Path("/logs/verifier/reward.txt").write_text(f"{reward}\n", encoding="utf-8")
Path("/logs/verifier/reward.json").write_text(
    json.dumps({"reward": reward}),
    encoding="utf-8",
)
PY
