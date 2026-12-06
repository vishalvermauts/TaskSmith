## Feature: `conflicts_with` for options (mutually exclusive options)

Add an opt-in `conflicts_with` argument to `click.Option` (so it works through `@click.option(...)`). It lets an
option declare that it must not be given on the command line together with other options of the same command.
When it is not used, nothing about click's behaviour, help output or `to_info_dict()` output changes.

### Declaring it

`conflicts_with` accepts `None` (default), one parameter name as a `str`, or a sequence of parameter names.
Names are the **Python parameter names** of other parameters of the same command (for example `"beta"` for
`--beta`), not option flags. The attribute `Option.conflicts_with` is always a `tuple` of those names (an empty
tuple when nothing was given).

* An option that lists its own parameter name raises `TypeError` at construction time with the message
  `Option 'alpha' cannot conflict with itself.` (using the real parameter name).
* When a command parses its arguments (not in the help output), every name listed by any of its options must
  be the name of a parameter of that same command. Otherwise raise `RuntimeError` with the message
  `Option '--alpha' lists unknown conflicting parameter 'nope'.`, where `'--alpha'` is the first entry of the
  declaring option's `opts` (written with `repr`). This check applies even if the option is not used on the
  command line and even with `resilient_parsing`.

### Detecting a conflict

Two options conflict when **both** received their value from the command line in the same invocation
(`ParameterSource.COMMANDLINE`) and **at least one of them** lists the other in `conflicts_with`. It is enough
to declare it on one side; the rule is symmetric. A value that comes from an environment variable, a default,
`default_map` or an interactive prompt never counts as given. An option that is repeated (`multiple=True`) counts
once. Flags and counted options count when they appear on the command line.

When a conflict is found, raise `click.UsageError` (so the command exits with code 2 and prints the usual usage
error) with exactly this message, where the options are named by the first entry of each option's `opts`
(written with `repr`):

`Option '--first' cannot be used together with '--second'.`

`--first` is the option of the conflicting pair that was processed **earlier**, i.e. appeared earlier on the
command line, and `--second` is the one that appeared later. Parameters are checked in command-line order, so
if several pairs conflict only the first pair found (when its later option is processed) is reported.
For a boolean flag declared like `--shout/--no-shout`, `opts[0]` is `--shout` whichever form was typed.
Conflicts are never raised when the context uses `resilient_parsing` (for example during shell completion).

### Help output

An option that has `conflicts_with` shows the conflicting options in its help text, as the **last** item of the
usual square-bracket list, after `required`, in the form `conflicts with: --beta, --gamma`. It lists the first
entry of `opts` of each named option, in the order the names were given to `conflicts_with`. Hidden options and
names that do not match an option of the command are left out of this list; if nothing is left, no such item is
added. Examples: `[conflicts with: --beta]`, `[default: 5; conflicts with: --beta]`,
`[required; conflicts with: --beta, --gamma]`. Only the option that declares `conflicts_with` shows this text;
the options it names do not.

### `to_info_dict()`

`Option.to_info_dict()` gets an extra key `"conflicts_with"` holding the names as a `list`, but **only** when the
option has at least one conflict name. Options without conflicts keep exactly the same dictionary as before.
