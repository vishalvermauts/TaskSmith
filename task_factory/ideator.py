"""Subsystem-sharded feature ideator for pallets/click (LLM + verified blueprints)."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Literal

from .analyzer import verify_novelty
from .models import FileEdit, RepoProfile, TaskSpec


def score_difficulty_heuristic(instruction_md: str, num_files: int) -> str:
    """Fallback difficulty estimator (trivial | moderate | hard) when Ysolveth is offline."""
    words = len(instruction_md.split())
    if num_files >= 2 or words >= 180:
        return "hard"
    if words >= 90:
        return "moderate"
    return "trivial"


def score_difficulty_ysolveth(instruction_md: str, ysolveth_url: str | None) -> str | None:
    """Optionally query a running Ysolveth service for prompt difficulty triage."""
    if not ysolveth_url:
        return None
    try:
        req = urllib.request.Request(
            ysolveth_url.rstrip("/") + "/classify",
            data=json.dumps({"prompt": instruction_md}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload.get("tier") or payload.get("label")
    except Exception:
        return None


def _blueprint_specs(profile: RepoProfile) -> list[TaskSpec]:
    """Return 5 genuinely distinct feature specs across 5 separate Click subsystems."""
    specs = [
        # 1. Formatting subsystem: HelpFormatter.write_dl(..., col_min=0)
        TaskSpec(
            task_id="click-formatting-col-min",
            slug="formatting-col-min",
            subsystem="formatting",
            title="Add col_min alignment constraint to HelpFormatter.write_dl",
            description="Support a minimum first-column width (col_min) in HelpFormatter.write_dl for consistent cross-section alignment.",
            instruction_md="""# Feature Request: Minimum First-Column Width in `HelpFormatter.write_dl`

## Summary
Enhance `click.formatting.HelpFormatter.write_dl` to accept an optional `col_min: int = 0` parameter so callers can enforce a minimum alignment width for the first column across multiple definition lists.

## Requirements
1. Update `HelpFormatter.write_dl` signature in `src/click/formatting.py` to:
   `def write_dl(self, rows: cabc.Iterable[tuple[str, str]], col_max: int = 30, col_spacing: int = 2, col_min: int = 0) -> None:`
2. Validate bounds before rendering:
   - If `col_min < 0`, raise `ValueError("col_min must be >= 0")`.
   - If `col_min > col_max`, raise `ValueError("col_min must be <= col_max")`.
3. Compute the first column width as `first_col = max(min(widths[0], col_max), col_min) + col_spacing` (when `rows` is non-empty).
4. Preserve all existing behavior when `col_min=0` (the default), including `TypeError` when `rows` does not have 2 columns.
""",
            target_files=["src/click/formatting.py"],
            novel_symbols=["col_min"],
            edits=[
                FileEdit(
                    rel_path="src/click/formatting.py",
                    old_snippet="""    def write_dl(
        self,
        rows: cabc.Iterable[tuple[str, str]],
        col_max: int = 30,
        col_spacing: int = 2,
    ) -> None:
        \"\"\"Writes a definition list into the buffer.  This is how options
        and commands are usually formatted.

        :param rows: a list of two item tuples for the terms and values.
        :param col_max: the maximum width of the first column.
        :param col_spacing: the number of spaces between the first and
                            second column.
        \"\"\"
        rows = list(rows)
        widths = measure_table(rows)
        if len(widths) != 2:
            raise TypeError("Expected two columns for definition list")

        first_col = min(widths[0], col_max) + col_spacing""",
                    new_snippet="""    def write_dl(
        self,
        rows: cabc.Iterable[tuple[str, str]],
        col_max: int = 30,
        col_spacing: int = 2,
        col_min: int = 0,
    ) -> None:
        \"\"\"Writes a definition list into the buffer.  This is how options
        and commands are usually formatted.

        :param rows: a list of two item tuples for the terms and values.
        :param col_max: the maximum width of the first column.
        :param col_spacing: the number of spaces between the first and
                            second column.
        :param col_min: the minimum width of the first column.
        \"\"\"
        if col_min < 0:
            raise ValueError("col_min must be >= 0")
        if col_min > col_max:
            raise ValueError("col_min must be <= col_max")

        rows = list(rows)
        widths = measure_table(rows)
        if len(widths) != 2:
            raise TypeError("Expected two columns for definition list")

        first_col = max(min(widths[0], col_max), col_min) + col_spacing""",
                )
            ],
            test_filename="tests/test_feature_formatting_col_min.py",
            test_code="""import pytest
from click.formatting import HelpFormatter


def test_write_dl_col_min_pads_short_terms():
    fmt = HelpFormatter(width=80)
    fmt.write_dl([("-a", "Alpha"), ("-b", "Beta")], col_min=12, col_spacing=2)
    out = fmt.getvalue()
    lines = out.splitlines()
    assert lines[0] == "-a            Alpha"
    assert lines[1] == "-b            Beta"


def test_write_dl_col_min_respects_col_max_and_wider_terms():
    fmt = HelpFormatter(width=80)
    fmt.write_dl([("--very-long-option", "Desc")], col_max=20, col_min=10, col_spacing=2)
    out = fmt.getvalue()
    assert out.splitlines()[0] == "--very-long-option  Desc"


def test_write_dl_col_min_validation():
    fmt = HelpFormatter(width=80)
    with pytest.raises(ValueError, match="col_min must be >= 0"):
        fmt.write_dl([("-a", "Alpha")], col_min=-1)
    with pytest.raises(ValueError, match="col_min must be <= col_max"):
        fmt.write_dl([("-a", "Alpha")], col_max=10, col_min=15)
""",
            fail_to_pass_tests=[
                "tests/test_feature_formatting_col_min.py::test_write_dl_col_min_pads_short_terms",
                "tests/test_feature_formatting_col_min.py::test_write_dl_col_min_respects_col_max_and_wider_terms",
                "tests/test_feature_formatting_col_min.py::test_write_dl_col_min_validation",
            ],
            pass_to_pass_files=["tests/test_formatting.py"],
            keywords=["formatting", "HelpFormatter", "alignment"],
        ),

        # 2. Core Group subsystem: prefix_matching in Group.resolve_command
        TaskSpec(
            task_id="click-group-prefix-matching",
            slug="group-prefix-matching",
            subsystem="core",
            title="Add unambiguous command prefix matching to click.Group",
            description="Allow click.Group to resolve unambiguous subcommand prefixes when prefix_matching=True.",
            instruction_md="""# Feature Request: Unambiguous Command Prefix Matching on `click.Group`

## Summary
Add a `prefix_matching: bool = False` option to `click.Group` so users can invoke subcommands by an unambiguous prefix (e.g., `dep` for `deploy`) when enabled.

## Requirements
1. Update `Group.__init__` in `src/click/core.py` to accept `prefix_matching: bool = False` and store `self.prefix_matching = prefix_matching`.
2. In `Group.resolve_command`, when `cmd is None` and `self.prefix_matching` is `True` (and `cmd_name` does not start with an option prefix via `_split_opt(cmd_name)[0]`):
   - Find all subcommand names returned by `self.list_commands(ctx)` that start with `cmd_name` (excluding hidden commands if `subcmd.hidden` is `True`).
   - If **exactly one** command matches, resolve `cmd_name` to that full command name and fetch `cmd = self.get_command(ctx, cmd_name)`.
   - If **multiple** commands match, raise `UsageError` with a message indicating ambiguity and listing the sorted matching command names (e.g., `f"Command {cmd_name!r} is ambiguous. Matches: {', '.join(sorted(matches))}"`).
   - If **zero** commands match, preserve existing `NoSuchCommand` behavior.
3. Preserve all existing behavior when `prefix_matching=False`.
""",
            target_files=["src/click/core.py"],
            novel_symbols=["prefix_matching"],
            edits=[
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        subcommand_metavar: str | None = None,
        chain: bool = False,
        result_callback: t.Callable[..., t.Any] | None = None,
        **kwargs: t.Any,
    ) -> None:
        super().__init__(name, **kwargs)""",
                    new_snippet="""        subcommand_metavar: str | None = None,
        chain: bool = False,
        result_callback: t.Callable[..., t.Any] | None = None,
        prefix_matching: bool = False,
        **kwargs: t.Any,
    ) -> None:
        super().__init__(name, **kwargs)""",
                ),
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        self.subcommand_metavar = subcommand_metavar
        self.chain = chain""",
                    new_snippet="""        self.subcommand_metavar = subcommand_metavar
        self.chain = chain
        self.prefix_matching = prefix_matching""",
                ),
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        if cmd is None and ctx.token_normalize_func is not None:
            cmd_name = ctx.token_normalize_func(cmd_name)
            cmd = self.get_command(ctx, cmd_name)

        # If we don't find the command we want to show an error message""",
                    new_snippet="""        if cmd is None and ctx.token_normalize_func is not None:
            cmd_name = ctx.token_normalize_func(cmd_name)
            cmd = self.get_command(ctx, cmd_name)

        if cmd is None and self.prefix_matching and not _split_opt(cmd_name)[0]:
            matches = []
            for candidate_name in self.list_commands(ctx):
                if candidate_name.startswith(cmd_name):
                    candidate = self.get_command(ctx, candidate_name)
                    if candidate is not None and not candidate.hidden:
                        matches.append(candidate_name)
            if len(matches) == 1:
                cmd_name = matches[0]
                cmd = self.get_command(ctx, cmd_name)
            elif len(matches) > 1 and not ctx.resilient_parsing:
                raise UsageError(
                    _("Command {name!r} is ambiguous. Matches: {matches}").format(
                        name=cmd_name, matches=", ".join(sorted(matches))
                    ),
                    ctx=ctx,
                )

        # If we don't find the command we want to show an error message""",
                ),
            ],
            test_filename="tests/test_feature_group_prefix_matching.py",
            test_code="""import click


def _make_cli(prefix_matching: bool = True) -> click.Group:
    @click.group(prefix_matching=prefix_matching)
    def cli():
        pass

    @cli.command()
    def deploy():
        click.echo("deployed")

    @cli.command()
    def status():
        click.echo("ok")

    @cli.command()
    def start():
        click.echo("started")

    @cli.command(hidden=True)
    def debug_secret():
        click.echo("secret")

    return cli


def test_prefix_matching_resolves_unique_prefix(runner):
    cli = _make_cli(prefix_matching=True)
    res = runner.invoke(cli, ["dep"])
    assert res.exit_code == 0
    assert res.output == "deployed\\n"


def test_prefix_matching_ambiguous_error(runner):
    cli = _make_cli(prefix_matching=True)
    res = runner.invoke(cli, ["st"])
    assert res.exit_code == 2
    assert "ambiguous" in res.output.lower()
    assert "start" in res.output
    assert "status" in res.output


def test_prefix_matching_ignores_hidden_and_respects_disabled(runner):
    cli_on = _make_cli(prefix_matching=True)
    res_hidden = runner.invoke(cli_on, ["deb"])
    assert res_hidden.exit_code == 2

    cli_off = _make_cli(prefix_matching=False)
    res_off = runner.invoke(cli_off, ["dep"])
    assert res_off.exit_code == 2
""",
            fail_to_pass_tests=[
                "tests/test_feature_group_prefix_matching.py::test_prefix_matching_resolves_unique_prefix",
                "tests/test_feature_group_prefix_matching.py::test_prefix_matching_ambiguous_error",
                "tests/test_feature_group_prefix_matching.py::test_prefix_matching_ignores_hidden_and_respects_disabled",
            ],
            pass_to_pass_files=["tests/test_basic.py", "tests/test_commands.py"],
            keywords=["core", "Group", "prefix_matching"],
        ),

        # 3. Types subsystem: Choice(..., allow_prefix=False)
        TaskSpec(
            task_id="click-choice-allow-prefix",
            slug="choice-allow-prefix",
            subsystem="types",
            title="Add allow_prefix matching mode to click.Choice",
            description="Allow click.Choice to accept unambiguous prefix matches when allow_prefix=True.",
            instruction_md="""# Feature Request: Prefix Matching in `click.Choice`

## Summary
Add an `allow_prefix: bool = False` parameter to `click.types.Choice` so that when enabled, unambiguous prefixes of valid choices resolve to their canonical choice value.

## Requirements
1. Update `Choice.__init__` in `src/click/types.py` to accept `allow_prefix: bool = False` and store `self.allow_prefix = allow_prefix`.
2. In `Choice.convert`:
   - First attempt an exact normalized match (existing behavior).
   - If no exact match is found and `self.allow_prefix` is `True`:
     - Find all `(original, normalized)` pairs in `normalized_mapping` where `normalized.startswith(normed_value)`.
     - If **exactly one** choice matches, return that `original` choice.
     - If **multiple** choices match, call `self.fail(...)` with a message indicating ambiguity and listing the matching normalized choices (e.g. `f"{value!r} is ambiguous; matches: {', '.join(m for _, m in prefix_matches)}."`).
     - If **zero** choices match, fall through to `self.fail(self.get_invalid_choice_message(value=value, ctx=ctx), ...)`.
3. Respect `case_sensitive` and `ctx.token_normalize_func` automatically via `normalize_choice`.
""",
            target_files=["src/click/types.py"],
            novel_symbols=["allow_prefix"],
            edits=[
                FileEdit(
                    rel_path="src/click/types.py",
                    old_snippet="""    choices: tuple[_ValueT_co, ...]
    case_sensitive: bool

    def __init__(
        self, choices: cabc.Iterable[_ValueT_co], case_sensitive: bool = True
    ) -> None:
        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive""",
                    new_snippet="""    choices: tuple[_ValueT_co, ...]
    case_sensitive: bool
    allow_prefix: bool

    def __init__(
        self,
        choices: cabc.Iterable[_ValueT_co],
        case_sensitive: bool = True,
        allow_prefix: bool = False,
    ) -> None:
        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive
        self.allow_prefix = allow_prefix""",
                ),
                FileEdit(
                    rel_path="src/click/types.py",
                    old_snippet="""        except StopIteration:
            self.fail(
                self.get_invalid_choice_message(value=value, ctx=ctx),
                param=param,
                ctx=ctx,
            )""",
                    new_snippet="""        except StopIteration:
            if self.allow_prefix:
                prefix_matches = [
                    (original, normalized)
                    for original, normalized in normalized_mapping.items()
                    if normalized.startswith(normed_value)
                ]
                if len(prefix_matches) == 1:
                    return prefix_matches[0][0]
                if len(prefix_matches) > 1:
                    matches_str = ", ".join(repr(n) for _, n in prefix_matches)
                    self.fail(
                        _(
                            "{value!r} is ambiguous; matches: {matches}."
                        ).format(value=value, matches=matches_str),
                        param=param,
                        ctx=ctx,
                    )
            self.fail(
                self.get_invalid_choice_message(value=value, ctx=ctx),
                param=param,
                ctx=ctx,
            )""",
                ),
            ],
            test_filename="tests/test_feature_choice_allow_prefix.py",
            test_code="""import pytest
import click


def test_choice_allow_prefix_unique_and_case_insensitive():
    c = click.Choice(["json", "yaml", "toml"], case_sensitive=False, allow_prefix=True)
    assert c.convert("JS", None, None) == "json"
    assert c.convert("t", None, None) == "toml"


def test_choice_allow_prefix_ambiguous_fails():
    c = click.Choice(["start", "stop", "status"], allow_prefix=True)
    with pytest.raises(click.BadParameter, match="ambiguous"):
        c.convert("st", None, None)


def test_choice_allow_prefix_disabled_by_default():
    c = click.Choice(["json", "yaml"], allow_prefix=False)
    with pytest.raises(click.BadParameter):
        c.convert("j", None, None)
""",
            fail_to_pass_tests=[
                "tests/test_feature_choice_allow_prefix.py::test_choice_allow_prefix_unique_and_case_insensitive",
                "tests/test_feature_choice_allow_prefix.py::test_choice_allow_prefix_ambiguous_fails",
                "tests/test_feature_choice_allow_prefix.py::test_choice_allow_prefix_disabled_by_default",
            ],
            pass_to_pass_files=["tests/test_types", "tests/test_normalization.py"],
            keywords=["types", "Choice", "allow_prefix"],
        ),

        # 4. Envvar / Parameter subsystem: Parameter(..., envvar_strip=False)
        TaskSpec(
            task_id="click-parameter-envvar-strip",
            slug="parameter-envvar-strip",
            subsystem="envvar",
            title="Add envvar_strip option to click.Parameter",
            description="Strip leading/trailing whitespace from resolved environment variable values when envvar_strip=True.",
            instruction_md="""# Feature Request: Whitespace Stripping for Environment Variables (`envvar_strip`)

## Summary
Add an `envvar_strip: bool = False` parameter to `click.Parameter` (inherited by `Option` and `Argument`) so whitespace-only environment variables are treated as empty and non-empty values are trimmed before type conversion.

## Requirements
1. Update `Parameter.__init__` in `src/click/core.py` to accept `envvar_strip: bool = False` and store `self.envvar_strip = envvar_strip`.
2. In `Parameter.resolve_envvar_value`:
   - When `self.envvar_strip` is `True`, call `.strip()` on each candidate environment variable string before checking if it is truthy (non-empty).
   - If an envvar contains only whitespace (e.g., `"   "`), treat it as empty so that a list of `envvar=["PRIMARY", "FALLBACK"]` falls through to `"FALLBACK"`, or returns `None` if none are non-empty.
   - Return the stripped string when non-empty.
3. Preserve exact existing behavior when `envvar_strip=False`.
""",
            target_files=["src/click/core.py"],
            novel_symbols=["envvar_strip"],
            edits=[
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        envvar: str | cabc.Sequence[str] | None = None,
        shell_complete: t.Callable[""",
                    new_snippet="""        envvar: str | cabc.Sequence[str] | None = None,
        envvar_strip: bool = False,
        shell_complete: t.Callable[""",
                ),
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        self.metavar = metavar
        self.envvar = envvar""",
                    new_snippet="""        self.metavar = metavar
        self.envvar = envvar
        self.envvar_strip = envvar_strip""",
                ),
                FileEdit(
                    rel_path="src/click/core.py",
                    old_snippet="""        if isinstance(self.envvar, str):
            rv = os.environ.get(self.envvar)

            if rv:
                return rv
        else:
            for envvar in self.envvar:
                rv = os.environ.get(envvar)

                # Return the first non-empty value of the list of environment variables.
                if rv:
                    return rv
                # Else, absence of value is interpreted as an environment variable that
                # is not set, so proceed to the next one.""",
                    new_snippet="""        if isinstance(self.envvar, str):
            rv = os.environ.get(self.envvar)
            if rv is not None and self.envvar_strip:
                rv = rv.strip()

            if rv:
                return rv
        else:
            for envvar in self.envvar:
                rv = os.environ.get(envvar)
                if rv is not None and self.envvar_strip:
                    rv = rv.strip()

                # Return the first non-empty value of the list of environment variables.
                if rv:
                    return rv
                # Else, absence of value is interpreted as an environment variable that
                # is not set, so proceed to the next one.""",
                ),
            ],
            test_filename="tests/test_feature_envvar_strip.py",
            test_code="""import click


def test_envvar_strip_trims_and_falls_through(runner):
    @click.command()
    @click.option(
        "--token",
        envvar=["PRIMARY_TOKEN", "FALLBACK_TOKEN"],
        envvar_strip=True,
        default="none",
    )
    def cli(token):
        click.echo(f"[{token}]")

    res = runner.invoke(
        cli,
        [],
        env={"PRIMARY_TOKEN": "   \\t  ", "FALLBACK_TOKEN": "  secret123  "},
    )
    assert res.exit_code == 0
    assert res.output == "[secret123]\\n"


def test_envvar_strip_whitespace_only_uses_default(runner):
    @click.command()
    @click.option("--mode", envvar="APP_MODE", envvar_strip=True, default="dev")
    def cli(mode):
        click.echo(mode)

    res = runner.invoke(cli, [], env={"APP_MODE": "   "})
    assert res.exit_code == 0
    assert res.output == "dev\\n"


def test_envvar_strip_disabled_preserves_whitespace(runner):
    @click.command()
    @click.option("--mode", envvar="APP_MODE", envvar_strip=False, default="dev")
    def cli(mode):
        click.echo(f"[{mode}]")

    res = runner.invoke(cli, [], env={"APP_MODE": "  prod  "})
    assert res.exit_code == 0
    assert res.output == "[  prod  ]\\n"
""",
            fail_to_pass_tests=[
                "tests/test_feature_envvar_strip.py::test_envvar_strip_trims_and_falls_through",
                "tests/test_feature_envvar_strip.py::test_envvar_strip_whitespace_only_uses_default",
                "tests/test_feature_envvar_strip.py::test_envvar_strip_disabled_preserves_whitespace",
            ],
            pass_to_pass_files=["tests/test_options.py"],
            keywords=["envvar", "Parameter", "envvar_strip"],
        ),

        # 5. TermUI subsystem: confirm(..., max_retries=None)
        TaskSpec(
            task_id="click-termui-confirm-max-retries",
            slug="termui-confirm-max-retries",
            subsystem="termui",
            title="Add max_retries limit to click.confirm",
            description="Prevent infinite invalid-input loops in click.confirm by raising Abort after max_retries failed attempts.",
            instruction_md="""# Feature Request: Bounded Retry Limit (`max_retries`) in `click.confirm`

## Summary
Add an optional `max_retries: int | None = None` parameter to `click.termui.confirm` so callers can cap the number of invalid responses before raising `click.Abort`.

## Requirements
1. Update `confirm` signature in `src/click/termui.py` to include `max_retries: int | None = None`.
2. If `max_retries is not None` and `max_retries < 1`, raise `ValueError("max_retries must be >= 1")` immediately (before prompting).
3. Track invalid input attempts in `confirm`:
   - Each time the user enters an unrecognized value (hitting the `else` branch after printing `"Error: invalid input"`), increment the attempt counter.
   - If `max_retries is not None` and the number of invalid attempts reaches `max_retries`, raise `click.Abort()`.
4. Preserve all existing behavior when `max_retries=None`.
""",
            target_files=["src/click/termui.py"],
            novel_symbols=["max_retries"],
            edits=[
                FileEdit(
                    rel_path="src/click/termui.py",
                    old_snippet="""def confirm(
    text: str,
    default: bool | None = False,
    abort: bool = False,
    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
) -> bool:""",
                    new_snippet="""def confirm(
    text: str,
    default: bool | None = False,
    abort: bool = False,
    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
    max_retries: int | None = None,
) -> bool:""",
                ),
                FileEdit(
                    rel_path="src/click/termui.py",
                    old_snippet="""    prompt = _build_prompt(
        text,
        prompt_suffix,
        show_default,
        "y/n" if default is None else ("Y/n" if default else "y/N"),
    )

    while True:
        try:
            value = _readline_prompt(visible_prompt_func, prompt, err).lower().strip()
        except (KeyboardInterrupt, EOFError):
            raise Abort() from None
        if value in ("y", "yes"):
            rv = True
        elif value in ("n", "no"):
            rv = False
        elif default is not None and value == "":
            rv = default
        else:
            echo(_("Error: invalid input"), err=err)
            continue
        break""",
                    new_snippet="""    if max_retries is not None and max_retries < 1:
        raise ValueError("max_retries must be >= 1")

    prompt = _build_prompt(
        text,
        prompt_suffix,
        show_default,
        "y/n" if default is None else ("Y/n" if default else "y/N"),
    )

    attempts = 0
    while True:
        try:
            value = _readline_prompt(visible_prompt_func, prompt, err).lower().strip()
        except (KeyboardInterrupt, EOFError):
            raise Abort() from None
        if value in ("y", "yes"):
            rv = True
        elif value in ("n", "no"):
            rv = False
        elif default is not None and value == "":
            rv = default
        else:
            attempts += 1
            echo(_("Error: invalid input"), err=err)
            if max_retries is not None and attempts >= max_retries:
                raise Abort()
            continue
        break""",
                ),
            ],
            test_filename="tests/test_feature_termui_confirm_retries.py",
            test_code="""import pytest
import click


def test_confirm_max_retries_aborts_after_limit(runner):
    @click.command()
    def cli():
        click.confirm("Continue?", default=None, max_retries=2)

    res = runner.invoke(cli, input="maybe\\nunsure\\n")
    assert res.exit_code == 1
    assert "Aborted!" in res.output


def test_confirm_max_retries_succeeds_before_limit(runner):
    @click.command()
    def cli():
        ok = click.confirm("Continue?", default=None, max_retries=2)
        click.echo(f"ok={ok}")

    res = runner.invoke(cli, input="maybe\\nyes\\n")
    assert res.exit_code == 0
    assert "ok=True" in res.output


def test_confirm_max_retries_invalid_bound():
    with pytest.raises(ValueError, match="max_retries must be >= 1"):
        click.confirm("Continue?", max_retries=0)
""",
            fail_to_pass_tests=[
                "tests/test_feature_termui_confirm_retries.py::test_confirm_max_retries_aborts_after_limit",
                "tests/test_feature_termui_confirm_retries.py::test_confirm_max_retries_succeeds_before_limit",
                "tests/test_feature_termui_confirm_retries.py::test_confirm_max_retries_invalid_bound",
            ],
            pass_to_pass_files=["tests/test_termui.py"],
            keywords=["termui", "confirm", "max_retries"],
        ),
    ]

    for spec in specs:
        conflicts = verify_novelty(profile, spec.novel_symbols)
        if conflicts:
            raise RuntimeError(
                f"Upstream novelty check failed for {spec.task_id}: "
                f"symbols already exist in {profile.tag_or_ref}: {conflicts}"
            )
    return specs


def _call_llm_json(prompt: str, model_override: str | None = None) -> str:
    """Call an available LLM API (OpenAI-compatible or Gemini) using env vars."""
    if os.environ.get("OPENAI_API_KEY"):
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model = model_override or os.environ.get("OPENAI_MODEL", "gemini-3.8-flash")
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(
                {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            },
        )
        with urllib.request.urlopen(req, timeout=int(os.environ.get("TASK_FACTORY_TIMEOUT", "300"))) as resp:
            return json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]

    if os.environ.get("GEMINI_API_KEY"):
        model = model_override or os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={os.environ['GEMINI_API_KEY']}"
        )
        req = urllib.request.Request(
            url,
            data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))["candidates"][0]["content"]["parts"][0]["text"]

    raise RuntimeError(
        "No supported LLM API key found (set OPENAI_API_KEY or GEMINI_API_KEY), "
        "or run with --mode blueprint."
    )


def generate_task_specs(
    profile: RepoProfile,
    count: int = 5,
    mode: Literal["blueprint"] = "blueprint",
    ysolveth_url: str | None = None,
) -> list[TaskSpec]:
    """Generate `count` distinct, novelty-verified TaskSpecs across Click subsystems."""
    specs = _blueprint_specs(profile)[:count]
    for spec in specs:
        tier = score_difficulty_ysolveth(spec.instruction_md, ysolveth_url) or score_difficulty_heuristic(
            spec.instruction_md, len(spec.target_files)
        )
        if f"difficulty:{tier}" not in spec.keywords:
            spec.keywords.append(f"difficulty:{tier}")
    return specs
