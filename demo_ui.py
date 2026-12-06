"""Colored output for demo.sh (uses Rich). demo.sh falls back to plain text if this fails."""
import re
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table


def _parse(path):
    found = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.search(r"::(\S+) (PASSED|FAILED|ERROR)", line)
        if m:
            found[m.group(1)] = m.group(2)
    return found


def heading(text):
    Console().print(Panel.fit(f"[bold cyan]{text}[/]", border_style="bright_blue"))


def table(before_path, after_path):
    before, after = _parse(before_path), _parse(after_path)
    t = Table(title="What the tests check", header_style="bold magenta", title_style="bold")
    t.add_column("Test")
    t.add_column("BEFORE", justify="center")
    t.add_column("AFTER", justify="center")
    for name in after:
        pretty = re.sub(r"^test_", "", name).replace("_", " ")
        b = "[red]FAIL[/]" if before.get(name) != "PASSED" else "[green]PASS[/]"
        a = "[green]PASS[/]" if after[name] == "PASSED" else "[red]FAIL[/]"
        t.add_row(pretty[:70], b, a)
    nb = sum(1 for v in before.values() if v == "PASSED")
    na = sum(1 for v in after.values() if v == "PASSED")
    t.add_section()
    t.add_row("[bold]Total[/]", f"[bold]{nb}/{len(after)}[/]", f"[bold]{na}/{len(after)}[/]")
    Console().print(t)


if __name__ == "__main__":
    if sys.argv[1] == "heading":
        heading(sys.argv[2])
    elif sys.argv[1] == "table":
        table(sys.argv[2], sys.argv[3])
