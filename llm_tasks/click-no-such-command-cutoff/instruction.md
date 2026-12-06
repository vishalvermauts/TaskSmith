In `src/click/exceptions.py`, update `NoSuchCommand.__init__` to allow configuring the similarity threshold used when matching unknown command names against possibilities.

### Requirements

1. Update the `NoSuchCommand.__init__` method signature to accept a new parameter `cutoff: float = 0.6`:
   ```python
   def __init__(
       self,
       command_name: str,
       message: str | None = None,
       possibilities: cabc.Iterable[str] | None = None,
       ctx: Context | None = None,
       cutoff: float = 0.6,
   ) -> None:
   ```

2. Validate `cutoff`: if `not 0.0 <= cutoff <= 1.0`, raise a `ValueError` with the message `"cutoff must be in [0.0, 1.0]"`. This validation must occur regardless of whether `possibilities` is provided or `None`.

3. Store `cutoff` on the instance as `self.cutoff: float`.

4. When `possibilities` is truthy and `difflib.get_close_matches` is invoked, pass `cutoff=cutoff` to `get_close_matches` so that only candidate commands meeting or exceeding the specified similarity ratio are considered suggestions.
