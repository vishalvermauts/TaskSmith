"""Tests for the generate -> verify -> repair loop, using a scripted fake LLM (no API key needed).

Set CLICK_REPO to a clean checkout of pallets/click at the pinned tag, then run:  pytest tests -q
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from task_factory.analyzer import analyze_repository
from task_factory.ideator import _blueprint_specs
from task_factory.llm_factory import generate_tasks, pick_targets

REPO = os.environ.get("CLICK_REPO")
pytestmark = pytest.mark.skipif(not REPO, reason="set CLICK_REPO to a clean pallets/click checkout")


@pytest.fixture(scope="module")
def profile():
    return analyze_repository(Path(REPO))


def _as_json(spec) -> dict:
    return {
        "slug": spec.slug,
        "title": spec.title,
        "description": spec.description,
        "instruction_md": spec.instruction_md,
        "novel_symbols": spec.novel_symbols,
        "edits": [e.__dict__ for e in spec.edits],
        "test_code": spec.test_code,
    }


class Scripted:
    """Returns canned replies in order and records the prompts it was given."""

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_targets_are_deterministic_and_span_modules(profile):
    a = pick_targets(profile, 5, seed=1)
    b = pick_targets(profile, 5, seed=1)
    assert [t.label for t in a] == [t.label for t in b]
    assert len({t.module for t in a}) == 5  # five different subsystems


def test_repair_loop_recovers_from_json_and_snippet_errors(profile, tmp_path):
    good = _as_json(_blueprint_specs(profile)[0])
    broken = json.loads(json.dumps(good))
    broken["edits"][0]["old_snippet"] = "this text is not in the file at all"
    llm = Scripted(["Sure! Here is your task: (no json)", json.dumps(broken), json.dumps(good)])

    records = generate_tasks(profile, tmp_path / "out", count=1, llm=llm, max_attempts=4, log=lambda _m: None)

    rec = records[0]
    assert [a.stage for a in rec.attempts] == ["json", "snippet", "ok"]
    assert rec.accepted and not rec.first_try and rec.repairs_needed == 2
    # the failure evidence was fed back into the next prompt
    assert "Failed gate: `json`" in llm.prompts[1]
    assert "Failed gate: `snippet`" in llm.prompts[2]
    task = tmp_path / "out" / rec.task_id
    assert (task / "solution" / "fix.patch").read_bytes().count(b"\r") == 0  # LF only on every OS
    assert (task / "tests" / "fail_to_pass.json").exists()


def test_tests_that_pass_before_the_patch_are_rejected(profile, tmp_path):
    good = _as_json(_blueprint_specs(profile)[0])
    leaky = dict(good)
    leaky["test_code"] = good["test_code"] + "\n\ndef test_always_true():\n    assert True\n"
    llm = Scripted([json.dumps(leaky), json.dumps(good)])

    rec = generate_tasks(profile, tmp_path / "out", count=1, llm=llm, max_attempts=3, log=lambda _m: None)[0]

    assert [a.stage for a in rec.attempts] == ["nop_feature_passed", "ok"]


def test_gives_up_after_max_attempts(profile, tmp_path):
    llm = Scripted(["nope"] * 20)
    records = generate_tasks(profile, tmp_path / "out", count=1, llm=llm, max_attempts=2, max_candidates=2, log=lambda _m: None)
    assert records and not any(r.accepted for r in records)
    assert all(len(r.attempts) == 2 for r in records)
    assert not any((tmp_path / "out").iterdir())


def test_transient_llm_errors_are_retried_not_abandoned(profile, tmp_path):
    good = _as_json(_blueprint_specs(profile)[0])
    llm = Scripted([TimeoutError("read timed out"), json.dumps(good)])

    rec = generate_tasks(profile, tmp_path / "out", count=1, llm=llm, max_attempts=4, log=lambda _m: None)[0]

    assert [a.stage for a in rec.attempts] == ["llm_error", "ok"]
    assert rec.accepted
    assert llm.prompts[0] == llm.prompts[1]  # same prompt, no bogus "repair" of a transport error
