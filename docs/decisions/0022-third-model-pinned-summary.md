# 0022 Third model family: OpenAI GPT-5.6 Luna on pinned-summary and keep-first conditions

Status: accepted (2026-12-03). Extends ADR-0004, ADR-0019, and ADR-0021.

## Context
After PR #151, two major empirical questions remain for a rigorous cross-model paper:

1. Our follow-up headline condition `summary_pin` (62.3% stale adherence vs. 3.2% for `summary`,
   +59.1 points) ran only on DeepSeek-V4.1-Flash-1017—the model that our 12-task Qwen3.8-27B
   replication (PR #150: +12.0 points, CI [-0.6, 26.8]) showed is substantially more sensitive than
   Qwen.
2. Both evaluated models so far are open-weights models (DeepSeek, Qwen). Testing a third,
   proprietary frontier model family from a different lab (OpenAI, whose Codex CLI motivates our
   `SUMMARY_PREFIX`) tests whether pinned-instruction stale adherence under LLM summarization
   generalizes beyond DeepSeek.

## Decision
Run `openai/gpt-5.6-luna` via OpenRouter pinned to the first-party `OpenAI` provider
(`allow_fallbacks=false`, `reasoning_effort: medium`, 1,050,000-token context window,
`max_context_tokens: 900000`, automatic prefix caching verified at ~99.5% cache-read discount) on
six pre-selected reviewed DeepSWE tasks:

- `deepswe_bandit-structured-nosec-directives`
- `deepswe_fastapi-deprecation-response-headers`
- `deepswe_pwntools-tube-multiplexing`
- `deepswe_returns-validated-error-accumulation`
- `deepswe_sqlite-utils-safe-import-checkpoints`
- `deepswe_tomlkit-toml-table-converters`

This set includes all four original Qwen comparison tasks (`sqlite-utils`, `tomlkit`, `pwntools`,
`returns`) plus `bandit` and `fastapi-deprecation`, selected before any GPT-5.6 Luna runs.

- **Arms:** `{summary, summary_pin, truncate}` × 1 seed plus one no-revision `control` per task
  (24 trials total; `sweeps/third-model.yaml`), preceded by a 1-trial cost check
  (`sweeps/third-model-trial.yaml`, same sweep name so the trial counts).
- **Rule-location labels:** Run `analysis/rule_location.py` and `analysis/locate_consistency.py`
  with the same `deepseek/deepseek-v4.1-flash-1017` judge (`locate-v1`) so the three model families
  are directly comparable on context-vs-project deference (H3).

### Pre-stated decision rule (stated before running)
- If `summary_pin - summary` (or `truncate - summary`) stale adherence on `openai/gpt-5.6-luna` is
  at least 20 percentage points with task-cluster bootstrap 95% CI excluding 0, we report that the
  pinned-instruction failure generalizes beyond DeepSeek to a frontier OpenAI model.
- Otherwise, we report the exact magnitude across all three model families (DeepSeek-V4.1-Flash,
  Qwen3.8-27B, GPT-5.6 Luna) alongside their per-rule context-over-project deference rates (H3) to
  characterize cross-family sensitivity.

## Alternatives
- `anthropic/claude-haiku-5.5`: lower nominal input price ($0.10/M) but does not prefix-cache
  automatically without modifying stock `mini-swe-agent` to inject `cache_control` markers (which
  would violate ADR-0011), making multi-turn runs ~3–4× more expensive.
- Running `summary_pin` on Qwen3.8-27B instead: Qwen costs ~$1.00/run on DeepInfra (exceeding the
  remaining ~$6.92 OpenRouter credit for even 6 tasks) and does not add a third model family.

## Consequences
- Fits within the remaining OpenRouter credit (~$6.92) and well within the global $150 cap
  (~$101 spent across team machines so far).
- Gives three distinct model families (DeepSeek, Qwen, OpenAI) on a shared 6-task subset, with
  direct measurement of `summary_pin` beyond DeepSeek.
