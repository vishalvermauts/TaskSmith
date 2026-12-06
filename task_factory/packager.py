"""Harbor v0.25.x compliant task package emitter."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .models import RepoProfile
from .synthesizer import SynthesizedPatch, read_lf, write_lf


def _render_task_toml(profile: RepoProfile, synth: SynthesizedPatch) -> str:
    spec = synth.spec
    keywords_toml = ", ".join(f'"{k}"' for k in spec.keywords)
    desc = spec.description.replace('"', '\\"')
    return f'''schema_version = "1.4"
artifacts = ["/app/src", "/app/tests"]

[task]
name = "innodata/{spec.task_id}"
version = "1.0.0"
description = "{desc}"
authors = []
keywords = [{keywords_toml}]

[metadata]
repo = "{profile.repo_url}"
base_commit = "{profile.base_commit}"
tag = "{profile.tag_or_ref}"
subsystem = "{spec.subsystem}"
license = "BSD-3-Clause"

[verifier]
timeout_sec = 600.0
environment_mode = "separate"
collect = []

[verifier.env]

[agent]
timeout_sec = 600.0

[environment]
network_mode = "public"
build_timeout_sec = 600.0
os = "linux"
mcp_servers = []

[environment.env]

[solution.env]
'''


def _render_env_dockerfile(profile: RepoProfile) -> str:
    return f'''FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git \\
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git clone {profile.repo_url}.git /app \\
    && git checkout {profile.base_commit} \\
    && pip install --no-cache-dir -e . pytest==8.4.1
'''


def _render_tests_dockerfile() -> str:
    return '''FROM python:3.12-slim

RUN pip install --no-cache-dir pytest==8.4.1 pytest-json-ctrf==0.3.5

WORKDIR /app

COPY . /tests/
'''


# pytest settings copied from click's pyproject.toml. The verifier uses THIS file (-c), so an
# agent cannot change how the grader runs pytest by editing pyproject.toml / pytest.ini.
GRADER_PYTEST_INI = """[pytest]
testpaths = tests
filterwarnings =
    error
markers =
    stress: high-iteration stress tests (deselect with '-m "not stress"')
addopts = -m "not stress"
"""

_HARDEN_BLOCK = r"""
# 0. Anti-cheat hardening: the agent only gets to change the library, not the grader.
rm -f /logs/verifier/ctrf.json /logs/verifier/reward.txt /logs/verifier/reward.json
find /app -type f -not -path '/app/.git/*' \( -name conftest.py -o -name pytest.ini -o -name tox.ini \
  -o -name sitecustomize.py -o -name usercustomize.py \) -print -delete
cp /tests/conftest_pristine.py /app/tests/conftest.py
PYTEST="pytest -c /tests/pytest.ini --rootdir=/app -p no:cacheprovider"
"""


_PLAIN_BLOCK = "\nPYTEST=pytest\n"


def _render_test_sh(spec_test_filename: str, pass_to_pass_files: list[str], hardened: bool = True) -> str:
    # With artifacts = ["/app/src", "/app/tests"] in task.toml, Harbor copies
    # the agent/oracle /app/src and /app/tests into /app/src and /app/tests in
    # the separate verifier container.
    test_basename = Path(spec_test_filename).name
    p2p_args = " ".join(f"/app/{p}" for p in pass_to_pass_files)
    harden = _HARDEN_BLOCK if hardened else _PLAIN_BLOCK
    return f'''#!/bin/bash
set -u

export PYTHONPATH="/app/src:${{PYTHONPATH:-}}"
mkdir -p /logs/verifier
{harden}
# 1. Run existing regression tests (pass_to_pass)
$PYTEST -q {p2p_args}
REG_RC=$?

if [ "$REG_RC" -ne 0 ]; then
  echo "0.0" > /logs/verifier/reward.txt
  echo '{{"reward": 0.0}}' > /logs/verifier/reward.json
  exit 0
fi

# 2. Run new feature tests (fail_to_pass) inside /app/tests so conftest.py resolves
cp /tests/{test_basename} /app/tests/{test_basename}
cd /app
$PYTEST --ctrf /logs/verifier/ctrf.json /app/tests/{test_basename} -rA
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
    summary = data.get("results", {{}}).get("summary", {{}})
    total = int(summary.get("tests", 0))
    passed = int(summary.get("passed", 0))
    if total > 0:
        reward = 1.0 if passed == total else round(passed / total, 4)

Path("/logs/verifier/reward.txt").write_text(f"{{reward}}\\n", encoding="utf-8")
Path("/logs/verifier/reward.json").write_text(
    json.dumps({{"reward": reward}}),
    encoding="utf-8",
)
PY
'''


def _render_solve_sh() -> str:
    return '''#!/bin/bash
set -euo pipefail

cd /app
git apply /solution/fix.patch
'''


def package_harbor_task(
    profile: RepoProfile,
    synth: SynthesizedPatch,
    output_root: Path,
) -> Path:
    """Write a complete Harbor v0.25.x task package directory."""
    spec = synth.spec
    task_dir = output_root / spec.task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)

    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    (task_dir / "solution").mkdir(parents=True, exist_ok=True)
    (task_dir / "tests").mkdir(parents=True, exist_ok=True)

    # 1. instruction.md
    write_lf(task_dir / "instruction.md", spec.instruction_md.strip() + "\n")

    # 2. task.toml
    write_lf(task_dir / "task.toml", _render_task_toml(profile, synth))

    # 3. environment/Dockerfile
    write_lf(task_dir / "environment" / "Dockerfile", _render_env_dockerfile(profile))

    # 4. solution/fix.patch + solution/solve.sh
    write_lf(task_dir / "solution" / "fix.patch", synth.fix_patch)
    solve_sh = task_dir / "solution" / "solve.sh"
    write_lf(solve_sh, _render_solve_sh())
    solve_sh.chmod(0o755)

    # 5. tests/
    write_lf(task_dir / "tests" / "Dockerfile", _render_tests_dockerfile())
    test_basename = Path(spec.test_filename).name
    write_lf(task_dir / "tests" / test_basename, spec.test_code)
    write_lf(task_dir / "tests" / "fail_to_pass.json", json.dumps(spec.fail_to_pass_tests, indent=2) + "\n")
    write_lf(task_dir / "tests" / "pass_to_pass.json", json.dumps(spec.pass_to_pass_files, indent=2) + "\n")
    write_lf(task_dir / "tests" / "pytest.ini", GRADER_PYTEST_INI)
    pristine = profile.repo_path / "tests" / "conftest.py"
    write_lf(task_dir / "tests" / "conftest_pristine.py", read_lf(pristine) if pristine.exists() else "")
    test_sh = task_dir / "tests" / "test.sh"
    write_lf(test_sh, _render_test_sh(spec.test_filename, spec.pass_to_pass_files))
    test_sh.chmod(0o755)

    return task_dir


def harden_task(task_dir: Path, repo: Path) -> None:
    """Upgrade an already-packaged task to the anti-cheat grader (pytest.ini, pristine conftest, test.sh)."""
    tests = task_dir / "tests"
    test_file = next(tests.glob("test_feature_*.py"))
    p2p = json.loads(read_lf(tests / "pass_to_pass.json"))
    write_lf(tests / "pytest.ini", GRADER_PYTEST_INI)
    pristine = repo / "tests" / "conftest.py"
    write_lf(tests / "conftest_pristine.py", read_lf(pristine) if pristine.exists() else "")
    write_lf(tests / "test.sh", _render_test_sh(test_file.name, p2p))
    (tests / "test.sh").chmod(0o755)
