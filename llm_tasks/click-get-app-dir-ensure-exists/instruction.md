Update `src/click/utils.py` to add an `ensure_exists` parameter to `get_app_dir`.

### Requirements

1. Update the signature of `get_app_dir` in `src/click/utils.py` to:
   ```python
   def get_app_dir(
       app_name: str,
       roaming: bool = True,
       force_posix: bool = False,
       ensure_exists: bool = False,
   ) -> str:
   ```

2. Behavior of `ensure_exists`:
   - When `ensure_exists=False` (default), the function must preserve its existing behavior and return the computed directory path string without modifying the filesystem.
   - When `ensure_exists=True`, the function must ensure that the target directory exists by creating it (along with any missing parent directories) via `os.makedirs(rv, exist_ok=True)` before returning the path string.
   - If the target directory already exists, `ensure_exists=True` must succeed without error.
   - If a file (or other non-directory filesystem object) already exists at the target path, `ensure_exists=True` should let the underlying `OSError` (e.g. `FileExistsError`) propagate.
   - The function must return the computed directory path string as a `str`.
