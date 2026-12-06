Update `HelpFormatter.section` in `src/click/formatting.py` to support an `omit_empty` parameter.

### Motivation
When generating help output, sections (such as subcommands, options, or custom extensions) are often defined conditionally. If a section block ends up generating no content, a dangling heading and paragraph separator can be left behind. An opt-in parameter allows discarding empty sections automatically.

### Specification

1. Update the signature of `HelpFormatter.section` in `src/click/formatting.py` to:
   ```python
   def section(self, name: str, omit_empty: bool = False) -> cabc.Generator[None]:
   ```

2. **Default behavior (`omit_empty=False`)**:
   - Preserves existing behavior: writes a paragraph separator (via `self.write_paragraph()`), writes the heading (via `self.write_heading(name)`), indents, yields, and dedents upon exit.

3. **Opt-in behavior (`omit_empty=True`)**:
   - If no content has been appended to `self.buffer` while inside the context block (i.e. `len(self.buffer)` upon exit is the same as immediately after writing the heading), any buffer items added by this `section` call (the heading and any preceding paragraph separator added by `self.write_paragraph()`) must be removed from `self.buffer`.
   - If any content was written to `self.buffer` during the context, the heading and preceding paragraph are kept.
   - In nested sections where both specify `omit_empty=True`, if the inner section produces no content, its heading is omitted. If the outer section also has no other content written to `self.buffer`, the outer heading is omitted as well.
