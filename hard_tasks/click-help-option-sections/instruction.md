Add a `sections` parameter to `click.help_option` in `src/click/decorators.py` to allow filtering which help sections are displayed when the help option is invoked.

### Specifications

1. **`help_option` signature**:
   ```python
   def help_option(
       *param_decls: str,
       sections: t.Sequence[str] | str | None = None,
       **kwargs: t.Any,
   ) -> t.Callable[[FC], FC]:
   ```
   The parameter `sections` defaults to `None`.

2. **Valid section names**:
   Define `_VALID_HELP_SECTIONS: t.FrozenSet[str] = frozenset({"commands", "epilog", "help_text", "options", "usage"})`.

3. **Validation**:
   - If `sections` is passed as a `str`, normalize it to a 1-tuple `(sections,)`. If it is a sequence, normalize it to a tuple.
   - If specified and empty (e.g. `sections=[]`), raise `ValueError("At least one section must be specified.")`.
   - If any section name is not one of the five valid names, raise:
     ```python
     ValueError(f"Unknown help section {s!r}. Valid sections are: 'commands', 'epilog', 'help_text', 'options', 'usage'.")
     ```
     Validation must happen when `help_option` is called (at decorator creation time).

4. **Runtime behavior in `show_help` callback**:
   - If `sections` is `None`, standard behavior is preserved: call `echo(ctx.get_help(), color=ctx.color)`.
   - If `sections` is provided, format only the requested sections using `formatter = ctx.make_formatter()` and `cmd = ctx.command`:
     - If `"usage" in validated_sections`: call `cmd.format_usage(ctx, formatter)`.
     - If `"help_text" in validated_sections`: call `cmd.format_help_text(ctx, formatter)`.
     - If `hasattr(cmd, "format_commands")` (e.g. `MultiCommand` / `Group`):
       - If `"options" in validated_sections`: call `Command.format_options(cmd, ctx, formatter)`.
       - If `"commands" in validated_sections`: call `cmd.format_commands(ctx, formatter)`.
     - Otherwise (single `Command`):
       - If `"options" in validated_sections`: call `cmd.format_options(ctx, formatter)`.
     - If `"epilog" in validated_sections`: call `cmd.format_epilog(ctx, formatter)`.
     - Output the resulting help text with `echo(formatter.getvalue().rstrip("\b\n \t"), color=ctx.color)`.
   - Exit with `ctx.exit()` as usual.
