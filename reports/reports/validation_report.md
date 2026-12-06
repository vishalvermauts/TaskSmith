# Harbor v0.25.x Validation & Mutation Testing Report

| Task ID | Lint | NOP Reward | Oracle Reward | Mutation Test | Status |
|---|---|---|---|---|---|
| `click-choice-allow-prefix` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 28: if self.allow_prefix:) | **PASS** |
| `click-formatting-col-min` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 19: if col_min < 0:) | **PASS** |
| `click-group-prefix-matching` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 25: if cmd is None and self.prefix_matching and not _split_opt(cmd_name)[0]:) | **PASS** |
| `click-parameter-envvar-strip` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 25: if rv is not None and self.envvar_strip:) | **PASS** |
| `click-termui-confirm-max-retries` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 17: if max_retries is not None and max_retries < 1:) | **PASS** |
