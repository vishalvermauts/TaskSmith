### Multiline Table Support in `src/click/formatting.py`

Enhance table formatting utilities in `src/click/formatting.py` by adding an opt-in `multiline` parameter to `measure_table` and introducing a new `expand_table_rows` helper function.

#### 1. `measure_table`

Update `measure_table` with the following signature:

```python
def measure_table(
    rows: cabc.Iterable[tuple[str, ...]], multiline: bool = False
) -> tuple[int, ...]:
```

- If `multiline` is not an instance of `bool`, raise `TypeError("'multiline' must be a boolean.")`.
- When `multiline=False` (default), preserve existing behavior: measure each cell's terminal length directly with `term_len(col)`.
- When `multiline=True`, measure each cell's width as the maximum terminal length of its constituent lines (`col.splitlines() if col else [""]`). Empty cells (`""`) have a width of `0`. If `col.splitlines()` returns no lines for a non-empty cell, that cell also has a width of `0`.
- Return a tuple containing the maximum width for each column index in ascending order. If `rows` is empty, return an empty tuple `()`.

#### 2. `expand_table_rows`

Add the `expand_table_rows` generator function to `src/click/formatting.py` with the following signature:

```python
def expand_table_rows(
    rows: cabc.Iterable[tuple[str, ...]],
    col_count: int,
    multiline: bool = False,
) -> cabc.Iterator[tuple[str, ...]]:
```

- If `multiline` is not an instance of `bool`, raise `TypeError("'multiline' must be a boolean.")`.
- Each row is first padded with empty strings `""` up to `col_count` if `len(row) < col_count`. If `len(row) >= col_count`, the row is not truncated.
- When `multiline=False` (default): yield each padded row as a tuple of strings.
- When `multiline=True`:
  - Split each cell into lines using `col.splitlines() if col else [""]`.
  - Determine `num_subrows = max((len(lines) for lines in cell_lines), default=1)`.
  - Yield `num_subrows` separate tuples. For sub-row index `sub_idx` (`0 <= sub_idx < num_subrows`), the value for column index `col_idx` is `cell_lines[col_idx][sub_idx]` if `sub_idx < len(cell_lines[col_idx])`, otherwise `""`.
- If `rows` is empty, yield nothing.
