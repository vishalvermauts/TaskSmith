# LLM Model Benchmark Report (Coding Task Factory)

| Rank | Model | Score (/100) | Latency (s) | JSON | Novelty | NOP | Oracle | Mutant Killed | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `global.amazon.ergo-1.0` | **97.92** | 24.94 | PASS | PASS | PASS | PASS | PASS | WINNER |
| 2 | `us.moonshotai.kimi-k3` | **97.41** | 31.09 | PASS | PASS | PASS | PASS | PASS | OK |
| 3 | `global.anthropic.claude-sonnet-4-6` | **20.0** | 12.07 | PASS | PASS | FAIL | FAIL | FAIL | [bench-global-anthropic-claude-write_heading_underline] These feature tests already PASS without the patch (every feature test must fail before the patch, e.g. pass the new keyword argument explicitly |
| 4 | `gemini-3.8-flash` | **10.0** | 22.9 | PASS | FAIL | FAIL | FAIL | FAIL | Non-novel symbols: ['initial_indent'] |

**Selected Best Model:** `global.amazon.ergo-1.0` (score `97.92/100`, latency `24.94s`).
