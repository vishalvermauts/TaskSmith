"""Core data models for the Automated Harbor Task Factory."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ModuleInfo:
    """Summary of a Python source module extracted via AST."""

    rel_path: str
    classes: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    symbols: set[str] = field(default_factory=set)


@dataclass
class RepoProfile:
    """Analyzed metadata and symbol inventory of the target repository."""

    repo_path: Path
    repo_url: str
    base_commit: str
    tag_or_ref: str
    modules: list[ModuleInfo] = field(default_factory=list)
    test_files: list[str] = field(default_factory=list)
    all_symbols: set[str] = field(default_factory=set)


@dataclass
class FileEdit:
    """A targeted file modification or creation."""

    rel_path: str
    old_snippet: str
    new_snippet: str


@dataclass
class TaskSpec:
    """Specification for a single generated feature-development task."""

    task_id: str
    slug: str
    subsystem: str
    title: str
    description: str
    instruction_md: str
    target_files: list[str]
    novel_symbols: list[str]
    edits: list[FileEdit]
    test_filename: str
    test_code: str
    fail_to_pass_tests: list[str]
    pass_to_pass_files: list[str]
    keywords: list[str] = field(default_factory=list)


@dataclass
class ValidationResult:
    """Validation and mutation-testing outcome for a generated Harbor task."""

    task_id: str
    lint_passed: bool
    nop_reward: float | None
    oracle_reward: float | None
    mutation_killed: bool
    mutation_details: str
    errors: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def passed_all(self) -> bool:
        return (
            self.lint_passed
            and self.nop_reward == 0.0
            and self.oracle_reward == 1.0
            and self.mutation_killed
            and not self.errors
        )
