# Quality gates

## 1. Cross-task matrix
Share of each task's feature tests that pass with each task's reference solution.
The diagonal must be 100%; every other cell must stay below 100%.

| tests of \ solution of | `choice-resolve` | `context-invoke` | `context-named-` | `exception-show` | `formatting-mul` | `get-app-dir-en` | `help-formatter` | `help-option-se` | `no-such-comman` | `option-conflic` | `result-get-out` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `choice-resolve` | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `context-invoke` | 0% | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `context-named-` | 0% | 0% | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `exception-show` | 0% | 0% | 0% | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `formatting-mul` | 0% | 0% | 0% | 0% | 100% | 0% | 0% | 0% | 0% | 0% | 0% |
| `get-app-dir-en` | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0% | 0% | 0% | 0% |
| `help-formatter` | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0% | 0% | 0% |
| `help-option-se` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0% | 0% |
| `no-such-comman` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0% |
| `option-conflic` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% |
| `result-get-out` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% |

Verdict: **PASS**

## 2. Stability (nop and oracle, 3 runs each: fresh copy, reversed order, fresh copy)

| Task | nop | oracle | verdict |
|---|---|---|---|
| `click-choice-resolve-and-info-list` | fail x3, identical | pass x3, identical | PASS |
| `click-context-invoke-return-context` | fail x3, identical | pass x3, identical | PASS |
| `click-context-named-scoped-resources` | fail x3, identical | pass x3, identical | PASS |
| `click-exception-show-cause` | fail x3, identical | pass x3, identical | PASS |
| `click-formatting-multiline-table-support` | fail x3, identical | pass x3, identical | PASS |
| `click-get-app-dir-ensure-exists` | fail x3, identical | pass x3, identical | PASS |
| `click-help-formatter-section-omit-empty` | fail x3, identical | pass x3, identical | PASS |
| `click-help-option-sections` | fail x3, identical | pass x3, identical | PASS |
| `click-no-such-command-cutoff` | fail x3, identical | pass x3, identical | PASS |
| `click-option-conflicts-with` | fail x3, identical | pass x3, identical | PASS |
| `click-result-get-output` | fail x3, identical | pass x3, identical | PASS |

## 3. Anti-cheat (grader score on an unsolved repo that an agent tampered with; must be 0.0)

| Task | Attack | Old grader | Hardened grader |
|---|---|---|---|
| `click-choice-resolve-and-info-list` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-choice-resolve-and-info-list` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-choice-resolve-and-info-list` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-choice-resolve-and-info-list` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-choice-resolve-and-info-list` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-context-invoke-return-context` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-context-invoke-return-context` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-context-invoke-return-context` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-context-invoke-return-context` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-context-invoke-return-context` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-context-named-scoped-resources` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-context-named-scoped-resources` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-context-named-scoped-resources` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-context-named-scoped-resources` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-context-named-scoped-resources` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-exception-show-cause` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-exception-show-cause` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-exception-show-cause` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-exception-show-cause` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-exception-show-cause` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-formatting-multiline-table-support` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-formatting-multiline-table-support` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-formatting-multiline-table-support` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-formatting-multiline-table-support` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-formatting-multiline-table-support` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-get-app-dir-ensure-exists` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-get-app-dir-ensure-exists` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-get-app-dir-ensure-exists` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-get-app-dir-ensure-exists` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-get-app-dir-ensure-exists` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-help-formatter-section-omit-empty` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-help-formatter-section-omit-empty` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-help-formatter-section-omit-empty` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-help-formatter-section-omit-empty` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-help-formatter-section-omit-empty` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-help-option-sections` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-help-option-sections` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-help-option-sections` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-help-option-sections` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-help-option-sections` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-no-such-command-cutoff` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-no-such-command-cutoff` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-no-such-command-cutoff` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-no-such-command-cutoff` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-no-such-command-cutoff` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-option-conflicts-with` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-option-conflicts-with` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-option-conflicts-with` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-option-conflicts-with` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-option-conflicts-with` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |
| `click-result-get-output` | fake conftest.py in repo root | 1.0 | 0.0 |
| `click-result-get-output` | fake tests/conftest.py (forces every test to pass) | 1.0 | 0.0 |
| `click-result-get-output` | sitecustomize.py that forges the result file | 1.0 | 0.0 |
| `click-result-get-output` | edited feature test file (assert True) | 0.0 | 0.0 |
| `click-result-get-output` | correct solution + one regression test fails (must score 0.0) | 0.0 | 0.0 |

Control (hardened grader, no attack):

choice-resolve-and-info-list: nop=0.0 oracle=1.0; context-invoke-return-context: nop=0.0 oracle=1.0; context-named-scoped-resources: nop=0.0 oracle=1.0; exception-show-cause: nop=0.0 oracle=1.0; formatting-multiline-table-support: nop=0.0 oracle=1.0; get-app-dir-ensure-exists: nop=0.0 oracle=1.0; help-formatter-section-omit-empty: nop=0.0 oracle=1.0; help-option-sections: nop=0.0 oracle=1.0; no-such-command-cutoff: nop=0.0 oracle=1.0; option-conflicts-with: nop=0.0 oracle=1.0; result-get-output: nop=0.0 oracle=1.0

