# Harbor v0.25.x Validation & Mutation Testing Report

| Task ID | Lint | NOP Reward | Oracle Reward | Mutation Test | Status |
|---|---|---|---|---|---|
| `click-context-invoke-return-context` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 26: if return_context:) | **PASS** |
| `click-get-app-dir-ensure-exists` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 45: if ensure_exists:) | **PASS** |
| `click-help-formatter-section-omit-empty` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 29: if omit_empty and len(self.buffer) == heading_len:) | **PASS** |
| `click-no-such-command-cutoff` | PASS | `0.0` | `1.0` | KILLED (Negated condition at line 11: if not 0.0 <= cutoff <= 1.0:) | **PASS** |
| `click-result-get-output` | PASS | `0.0` | `1.0` | KILLED (Replaced return value with None at line 10: return self.get_output()) | **PASS** |
