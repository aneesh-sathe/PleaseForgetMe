# Architecture Decision Records

One file per decision: Context, Decision, Alternatives, Consequences. Status is `accepted`,
`superseded by NNNN`, or `proposed`. Add a new ADR rather than rewriting an accepted one.

| # | Title | Status |
|---|---|---|
| 0001 | Single-step tasks driven by a scripted turn driver | accepted |
| 0002 | Agent built from LangChain + deepagents parts, not `create_deep_agent` | superseded by 0011 |
| 0003 | Task pool: unit-test-verified Python tasks | accepted |
| 0004 | Model: DeepSeek-V4.1-Flash on a pinned provider | accepted |
| 0005 | Compacted context = shared summary + arm slot, equal caps | accepted |
| 0006 | Requirement extraction from user turns only, shared cache | accepted |
| 0007 | Scripts built from cross-cutting rules with phased units | accepted |
| 0008 | Symmetric probes and conditional scoring | accepted |
| 0009 | Context ceiling is a safety limit, not the compaction trigger | accepted |
| 0010 | Local Docker on Apple Silicon as the only compute | accepted |
| 0011 | Stock mini-swe-agent with a scripted user | accepted |
| 0012 | Alt patches: probes detect their events; core tests rule-neutral | accepted |
| 0013 | No-revision control replaces the between-turn manipulation check | accepted |
| 0014 | Extractor accuracy via a judge mapping to gold | accepted |
| 0015 | Pivot: compression design, stale instructions, and the project as memory | accepted (amended) |
| 0016 | No internet for the agent; the verifier keeps its network | accepted |
| 0017 | Cut-off conditions: keep-first, recent-only, keep-first + list | accepted |
| 0018 | Rule location: workspace snapshots and a judge, checked by hand | accepted |
| 0019 | Scope after the pivot: tasks, conditions, run sets, budget | accepted |
| 0020 | Model snapshot: pin the dated DeepSeek id; check the served model | accepted |
| 0021 | Follow-up conditions: causal check-the-code nudge and summary with pinned first message | accepted |
| 0022 | Third model family: OpenAI GPT-5.6 Luna on pinned-summary and keep-first conditions | accepted |
