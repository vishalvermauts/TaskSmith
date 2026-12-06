Add a `resolve_choice` method to `click.Choice` and ensure `Choice.to_info_dict` returns `choices` as a `list` in `src/click/types.py`.

### Motivation
`click.Choice.convert` validates and converts CLI parameter values, but raises `click.BadParameter` upon mismatch and requires a `Context` and `Parameter`. Library consumers and CLI developers often need a lightweight way to look up the canonical choice matching an input value (respecting `case_sensitive`) or determine if an input is valid without catching exceptions. Additionally, `Choice.to_info_dict()` currently returns `self.choices` as-is, which may be a tuple or other sequence; returning a concrete `list` ensures consistent serialization.

### Specification

1. **`Choice.resolve_choice`**:
   Add method `resolve_choice(self, value: t.Any) -> t.Optional[_ValueT_co]` to `click.Choice`:
   - If `value` is `None`, return `None`.
   - Convert `value` to string representation `val_str = str(value)`.
   - When `self.case_sensitive` is `True`:
     - Iterate through `self.choices`. Return the first choice `c` where `c == value` or `str(c) == val_str`.
   - When `self.case_sensitive` is `False`:
     - Compare case-insensitively using `val_lower = val_str.lower()`. Return the first choice `c` where `str(c).lower() == val_lower`.
   - If no choice matches, return `None`.

2. **`Choice.to_info_dict`**:
   - Update `to_info_dict()` so that the returned dictionary has `"choices": list(self.choices)`, along with `"case_sensitive": self.case_sensitive` and `**super().to_info_dict()`.
