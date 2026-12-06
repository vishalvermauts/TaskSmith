In `src/click/testing.py`, add a new method `get_output` to the `Result` class to allow callers to retrieve the combined terminal output with configurable decoding error handling and optional ANSI escape code stripping.

### Specification

Add `Result.get_output` with the following signature:

```python
def get_output(self, *, strip_ansi: bool = False, errors: str = "replace") -> str:
```

- **Decoding**: Decodes `self.output_bytes` using `self.runner.charset` and the `errors` error handler passed into the method (defaulting to `"replace"`, matching existing behavior).
  - If `errors="strict"` is passed and `output_bytes` contains byte sequences invalid for `self.runner.charset`, it must raise `UnicodeDecodeError`.
  - Standard error handling options supported by Python's `bytes.decode` (e.g., `"ignore"`, `"replace"`, `"strict"`) should work as standard.
- **Newline normalization**: Normalizes carriage returns by replacing `"\r\n"` with `"\n"` in the decoded text.
- **ANSI stripping**: When `strip_ansi=True`, strips ANSI escape sequences from the decoded, newline-normalized text using Click's internal `strip_ansi` utility (`from .utils import strip_ansi`). When `strip_ansi=False` (default), ANSI sequences are preserved intact.
- **Existing `Result.output` property**: Refactor `Result.output` to delegate directly to `self.get_output()` without changing its behavior or return type.
