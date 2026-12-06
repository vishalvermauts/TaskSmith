"""AST-based repository analyzer for pallets/click."""

import ast
import subprocess
from pathlib import Path

from .models import ModuleInfo, RepoProfile


def _run_git(repo_path: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def analyze_repository(
    repo_path: Path,
    repo_url: str = "https://github.com/pallets/click",
) -> RepoProfile:
    """Inspect a clean git checkout and build an AST symbol & test profile."""
    repo_path = repo_path.resolve()
    status = _run_git(repo_path, "status", "--porcelain")
    if status:
        raise RuntimeError(
            f"Repository at {repo_path} has uncommitted changes. "
            "Tasks must start from a clean commit."
        )

    base_commit = _run_git(repo_path, "rev-parse", "HEAD")
    if len(base_commit) != 40:
        raise RuntimeError(f"Expected 40-char commit hash, got: {base_commit!r}")

    try:
        tag_or_ref = _run_git(repo_path, "describe", "--tags", "--exact-match", "HEAD")
    except subprocess.CalledProcessError:
        tag_or_ref = base_commit[:12]

    src_root = repo_path / "src" / "click"
    if not src_root.is_dir():
        raise RuntimeError(f"Expected pallets/click source layout at {src_root}")

    modules: list[ModuleInfo] = []
    all_symbols: set[str] = set()

    for py_file in sorted(src_root.glob("*.py")):
        rel_path = py_file.relative_to(repo_path).as_posix()
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_path)

        classes: list[str] = []
        functions: list[str] = []
        symbols: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.append(node.name)
                symbols.add(node.name)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                functions.append(node.name)
                symbols.add(node.name)
            elif isinstance(node, ast.arg):
                symbols.add(node.arg)

        all_symbols.update(symbols)
        modules.append(
            ModuleInfo(
                rel_path=rel_path,
                classes=classes,
                functions=functions,
                symbols=symbols,
            )
        )

    tests_dir = repo_path / "tests"
    test_files = [
        p.relative_to(repo_path).as_posix()
        for p in sorted(tests_dir.glob("test_*.py"))
    ]

    return RepoProfile(
        repo_path=repo_path,
        repo_url=repo_url,
        base_commit=base_commit,
        tag_or_ref=tag_or_ref,
        modules=modules,
        test_files=test_files,
        all_symbols=all_symbols,
    )


def verify_novelty(profile: RepoProfile, novel_symbols: list[str]) -> list[str]:
    """Return any proposed symbols that already exist in the upstream codebase."""
    conflicts: list[str] = []
    for sym in novel_symbols:
        if sym in profile.all_symbols:
            conflicts.append(sym)
    return conflicts
