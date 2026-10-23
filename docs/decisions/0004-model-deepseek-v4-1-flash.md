# 0004 Model: DeepSeek-V4.1-Flash on a pinned provider

Status: accepted (2026-10-07), amended by ADR-0020 (dated snapshot). Deviation from the proposal (GPT-5.6 Sol).

## Context
Budget is about $150 total. Cost is dominated by re-sending context each agent step, so cached-input
and output prices matter most. The team wants open weights served without post-hoc quantization.

## Decision
`deepseek/deepseek-v4.1-flash` via OpenRouter (LangChain `ChatOpenRouter`, no LiteLLM), provider pinned
to `DeepSeek` with `allow_fallbacks=false`, one fixed reasoning effort for all arms and for the
summarizer and extractor calls. Native release precision is FP8 (HF safetensors), served first-party.

Evidence (2026-10-07): OpenRouter DeepSeek endpoint $0.15/M in, $0.60/M out, $0.003/M cached.
Vendor-reported DeepSWE 1.1 74.2, Terminal-Bench 2.1 90.6 (V4-Pro-0813: 62.7 / 87.9; Qwen3.8-27B:
42.2 / 73.0). Cost model: about $0.24/run medium, $0.55 heavy; full plan about $51 (heavy $118).

## Alternatives
- Qwen3.8-27B (BF16 native; only DeepInfra serves bf16 with tools): about 3x cost, weaker on DeepSWE.
  Kept as fallback (lean plan only).
- DeepSeek-V4-Pro-0813: 4x cost, weaker on agentic benchmarks per vendor cards.
- Kimi K3: about $500 for the study. GLM-5.3: weights not public.
- Local inference: 27B BF16 needs about 55GB; machine has 24GB.

## Consequences
The week-2 pilot is the real capability check. Optional stretch: Qwen3.8-27B replication on 6 tasks.
Never route to third-party fp4 endpoints; always pin the provider.
