Extend `ClickException` and `UsageError` in `src/click/exceptions.py` to optionally format and display chained exception causes when calling `.show()`.

### Requirements

1. **Method Signatures**:
   Update `show` on both `ClickException` and `UsageError` to accept `show_cause`:
   ```python
   def show(
       self,
       file: t.IO[t.Any] | None = None,
       show_cause: bool = False,
   ) -> None:
   ```
   The default value `show_cause=False` preserves existing behaviour.

2. **Type Validation**:
   Validate that `show_cause` is strictly an instance of `bool` (e.g. reject integers like `0` or `1`, strings, `None`, etc.). If `not isinstance(show_cause, bool)`, raise `TypeError("'show_cause' must be a bool")`.

3. **Causal Chain Traversal**:
   When `show_cause=True`, traverse the exception's causal chain using standard Python exception chaining rules:
   - If the current exception has `__cause__` set (and not `None`), follow `__cause__`.
   - Otherwise, if `__suppress_context__` is `False` and `__context__` is set (and not `None`), follow `__context__`.
   - If `__cause__` is `None` and `__suppress_context__` is `True` (such as when raised via `raise ... from None`), context is suppressed and no further causes are traversed.
   - Cycle detection: Prevent infinite loops by tracking visited exception instances (by object ID). If an exception in the chain has already been visited, terminate traversal.
   - If there are no causes (or context is suppressed), no cause lines are displayed.

4. **Formatting and Output**:
   - Causes must be displayed in order starting from the immediate cause down to the root cause.
   - Each cause must be emitted on its own line using `echo`:
     - If the cause has a non-empty message: `f"Caused by: {type(cause).__name__}: {msg}"` where `msg` is `cause.format_message()` if the cause is an instance of `ClickException`, or `str(cause)` otherwise.
     - If `msg` is empty, format as: `f"Caused by: {type(cause).__name__}"`.
   - In `ClickException.show`, cause lines are emitted with `color=self.show_color` to `file`.
   - In `UsageError.show`, cause lines are emitted with `color=color` (matching the usage/error color) to `file`, appearing after the main `Error: {message}` line.
   - When `show_cause=False`, no cause lines are output.
