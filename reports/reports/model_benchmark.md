# LLM Model Benchmark Report (Coding Task Factory)

| Rank | Model | Score (/100) | Latency (s) | JSON | Novelty | NOP | Oracle | Mutant Killed | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `gemini-3.8-flash` | **96.0** | 47.99 | PASS | PASS | PASS | PASS | PASS | WINNER |
| 2 | `qwen.qwen3-coder-next` | **20.0** | 8.73 | PASS | PASS | FAIL | FAIL | FAIL | [bench-qwen-qwen3-coder-next] Oracle feature tests failed: |
| 3 | `global.anthropic.claude-sonnet-4-6` | **20.0** | 14.72 | PASS | PASS | FAIL | FAIL | FAIL | [bench-global-anthropic-claude-write_heading_underline] Oracle feature tests failed: |
| 4 | `us.moonshotai.kimi-k3` | **0.0** | 0.89 | FAIL | FAIL | FAIL | FAIL | FAIL | HTTP Error 400: Bad Request |
| 5 | `global.amazon.ergo-1.0` | **0.0** | 0.9 | FAIL | FAIL | FAIL | FAIL | FAIL | HTTP Error 400: Bad Request |
| 6 | `global.anthropic.claude-opus-4-6-v1` | **0.0** | 12.94 | FAIL | FAIL | FAIL | FAIL | FAIL | Unterminated string starting at: line 7 column 21 (char 452) |

**Selected Best Model:** `gemini-3.8-flash` (score `96.0/100`, latency `47.99s`).
