# Multi-turn instruction following, requirement revisions, and stale-instruction adherence in LLMs and coding agents

Scope note: compiled 2026-10-16. "Peer-reviewed" means a named conference/journal acceptance that I saw in a primary or proceedings page; everything else is marked preprint or blog. Our setup, for comparison: scripted developer messages state rules, later revise some and withdraw one, then ask for new code after the history is compacted; hidden per-rule tests check which rule version the new code follows. Our pivot finding: coding agents keep requirements in the workspace (code, their own tests, notes), so compaction rarely causes errors; errors appear only when the revision is lost from context AND not recorded in files.

## Q1. Key prior work: setting, what is measured, main finding, compaction?, can the agent write files?

### Takeaway
Multi-turn degradation is well established in chat settings (Laban et al.: -39% on average; Multi-IF; MultiChallenge <50%; MemoryCode: GPT-4o -67% with long histories), and 2026 coding-agent work shows the same in agentic, file-writing settings (SWE-Interact halves resolve rates, about one third of failures are "forgotten requirement"; SLUMP, EvoClaw, SlopCodeBench). Only one found paper (Governance Decay / ConstraintRot, 2026 preprint) isolates compaction as the cause of instruction loss, and none combines revised + stable + retracted requirements, compaction, real repos, and per-rule hidden tests.

### Cited Findings

**A. Chat-level multi-turn instruction following (no agent, no files, no compaction)**

- *LLMs Get Lost In Multi-Turn Conversation* (Laban, Hayashi, Zhou, Neville; arXiv 2505.06120, May 2025; reported as ICLR 2026, OpenReview PDF exists). Setting: fully specified instructions are split into "shards" revealed one per turn by an LLM user simulator; six tasks including Code, Database, Actions, Math, Data-to-text, Summary; 15 LLMs, 600 sharded instructions, >200,000 simulated conversations. Finding: average 39% drop from single-turn Full to multi-turn Sharded; aptitude falls only about 16% but unreliability (90th minus 10th percentile) rises about 112% — [arXiv HTML](https://arxiv.org/html/2505.06120v1); venue per [OpenReview PDF](https://openreview.net/pdf/7161cfb10c26ee4c0318bd8d0c4fcb18faf47dda.pdf) and search summaries (I did not see the acceptance notice myself).
  - CONCAT (all shards in one turn) recovers 95.1% of Full, so the loss is caused by the multi-turn interaction, not by information lost in sharding — [arXiv HTML](https://arxiv.org/html/2505.06120v1)
  - RECAP (restate all shards at the last turn) and SNOWBALL (repeat all prior shards each turn) partly recover: GPT-4o Full 93.0 / Sharded 59.1 / Recap 76.6 / Snowball 65.3; GPT-4o-mini 86.8 / 50.4 / 66.5 / 61.8 — [arXiv HTML](https://arxiv.org/html/2505.06120v1). This is the nearest chat-level analogue of our `pin_all`/`living_spec` arms (re-injecting requirement state).
  - Root causes: premature answers built on early assumptions, answer bloat from relying on earlier wrong attempts, "loss-of-middle-turns" (over-weighting first and last turns), verbosity — [arXiv HTML](https://arxiv.org/html/2505.06120v1)
  - No requirement is ever revised or contradicted; shards only add information. No compaction, no files — [arXiv HTML](https://arxiv.org/html/2505.06120v1)
  - Follow-up critique: *Intent Mismatch Causes LLMs to Get Lost in Multi-Turn Conversation* (Liu et al., arXiv 2602.07338, 2026, preprint) argues the cause is an intent-alignment gap rather than a reliability deficit — [arXiv](https://arxiv.org/html/2602.07338v1)

- *MultiChallenge* (Sirdeshmukh et al., Scale AI; arXiv 2501.17399, Jan 2025, revised Mar 2025; also appears in ACL Findings 2025 per [ACL Anthology PDF](https://aclanthology.org/2025.findings-acl.958.pdf)). Setting: up to 10-turn conversations ending in a final user request; four categories: Instruction Retention (a first-turn instruction must hold throughout; later turns do not contradict it), Inference Memory (implicit use of earlier user facts), Reliable Versioned Editing (users refer back to or revert to earlier versions), Self-Coherence (no sycophantic self-contradiction). Finding: all frontier models <50%; Claude 3.5 Sonnet about 41.4%, o1-preview about 37.2%, GPT-4o about 12.5% (human eval; paper text is internally inconsistent on some numbers) — [arXiv HTML](https://arxiv.org/html/2501.17399v2)
  - Per category: Claude best at Instruction Retention (about 59%); Inference Memory hardest for most models (GPT-4o about 5%); Versioned Editing also hard (Claude about 24%) — [arXiv HTML](https://arxiv.org/html/2501.17399v2)
  - Scale updated the judge to Gemini 2.5 Pro and revised about 54 tasks in March 2026 — [Scale Labs blog](https://labs.scale.com/blog/multichallenge-update)

- *Multi-IF* (Meta GenAI; arXiv 2410.15553, Oct 2024, preprint). Extends IFEval to 3-turn, 8-language conversations (4,501 conversations, 14 LLMs). All models fail more as turns accumulate; o1-preview averages 0.877 at turn 1 vs 0.707 at turn 3. Constraints are mostly format constraints — [arXiv](https://arxiv.org/html/2410.15553v2); [HF dataset card](https://huggingface.co/datasets/facebook/Multi-IF/blob/main/README.md)

- *MT-Bench-101* (Bai et al., ACL 2024 long paper). 1,388 dialogues, 4,208 turns, 13 tasks, three-tier taxonomy, 21 LLMs; alignment techniques and chat-specific designs gave no obvious multi-turn gains — [ACL Anthology](https://aclanthology.org/2024.acl-long.401); [arXiv 2402.14762](https://arxiv.org/abs/2402.14762v1)

- *Measuring and Controlling Instruction (In)Stability in Language Model Dialogs* (Li et al., arXiv 2402.10962, COLM 2024). Self-chats between two system-prompted chatbots; persona/instruction drift appears within about eight rounds (LLaMA2-chat-70B, GPT-3.5); attributed partly to attention decay over the system prompt; proposes split-softmax — [arXiv](https://arxiv.org/abs/2402.10962v3); [Harvard VCG page](https://vcg.seas.harvard.edu/publications/20240710-https-arxiv-org-pdf-2402-10962). A 2026 follow-up compares prompting interventions against persona drift — [arXiv 2609.24532](https://arxiv.org/pdf/2609.24532) (preprint, not read in detail).

- *MultiTurnInstruct / Can Language Models Follow Multiple Turns of Entangled Instructions?* (Chi Han, UIUC; arXiv 2503.13222, Mar 2025, preprint). About 1.1K dialogues, nine capabilities including Dynamic Instruction/Environment and Prioritization (follow a command only if it does not conflict with a higher-priority one). GPT-4o declines with turns on 5 of 9 tasks; memorization is high (0.821 BLEU) so failures are in tracking/applying instructions, not recall; in Llama-3.2 failures attention concentrates on the latest turn, under-weighting earlier "keep secret" instructions and earlier state changes — [arXiv HTML](https://arxiv.org/html/2503.13222v1)

- *StructFlowBench* (ACL Findings 2025). Includes a "refinement" structure where some constraints change and others from earlier turns must persist; reports a high error rate there, attributed to models failing to distinguish refinement from ordinary follow-ups — [ACL Anthology PDF](https://aclanthology.org/2025.findings-acl.486.pdf) (finding taken from a search summary; I did not read the paper's tables)

- *IFScale / How Many Instructions Can LLMs Follow at Once?* (Jaroslawicz et al., arXiv 2507.11538, 2025, preprint). Single prompt with up to 500 keyword instructions; accuracy degrades with instruction density and shows a bias toward earlier instructions — [arXiv](https://arxiv.org/pdf/2507.11538). Relevant because our scripts carry several concurrent rules.

- *The Instruction Hierarchy* (Wallace et al., OpenAI; arXiv 2404.13208, Apr 2024, preprint). Trains models to defer to higher-privilege instructions under conflict (system > user > tool) — [arXiv](https://arxiv.org/pdf/2404.13208). Extended to many tiers in agents in 2026 — [arXiv 2604.09443](https://arxiv.org/pdf/2604.09443). IH-Benchmark (2026 preprint) notes it covers single-task scenarios, not multi-turn settings where new instructions and memory updates accumulate — [arXiv 2607.25987](https://arxiv.org/html/2607.25987v2). Note: this line studies conflicts *across privilege levels*, not same-speaker temporal revision ("the latest user rule wins"), which is our case.

**B. Instruction updates in coding conversations (no agent, no files)**

- *MemoryCode / From Tools to Teammates: Evaluating LLMs in Multi-Session Coding Interactions* (Rakotonirina et al., ACL 2025 long, pp. 19609-19642). Closest prior design to ours at the chat level. Synthetic mentor-mentee multi-session histories (up to 100 sessions, max 63k tokens) with 51 coding conventions (e.g., "start function names with g_"), 16 of which are updated (up to 7 times; "only the last update" counts), interleaved with fillers (some instruction-like distractors that are also updated). Scored by deterministic checks (regex/AST-style: score 1 only if the rule is applied to every relevant object with no syntax errors) — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf); code at [GitHub](https://github.com/Cohere-Labs-Community/MemoryCode)
  - INSTRUCTION-only: large models about 0.9+, DeepSeek-V3 perfect; HISTORY 'long' (16-100 sessions): GPT-4o 0.30 (67% relative drop); Llama-3.1-405B -78%, Command R+ -87%; all models converge to about 0.1 near 100 sessions — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
  - Feeding only the chain of relevant instructions (no fillers) gives a similar curve, so the main problem is compositional application of many rules, not retrieval; RAG did not help — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
  - **Update rank does not matter:** GPT-4o scores are "stable across different update ranks" (0-7 updates), so "poor performance ... is primarily due to the model's difficulty in jointly following multiple rules, rather than its ability to update a single instruction" — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
  - Less common rules (e.g., digits in names) score lower than common ones (docstrings, annotations) — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
  - No retractions ("deprecated" rules are mentioned in the motivation but the evaluated manipulation is replacement), no compaction, no agent, no repository, no files.

- *ConvCodeWorld* (Han et al., ICLR 2025). Conversational code generation with compilation, execution, and simulated verbal feedback (9 scenarios); weaker models with multi-turn feedback can beat stronger single-turn models. Feedback corrects the same fixed spec; requirements do not change — [ICLR proceedings PDF](https://proceedings.iclr.cc/paper_files/paper/2025/file/6091f2bb355e960600f62566ac0e2862-Paper-Conference.pdf); [arXiv 2502.19852](https://arxiv.org/pdf/2502.19852). MINT (Wang et al., ICLR 2024) and InterCode are earlier feedback-loop benchmarks of the same kind — [MINT PDF](https://zihanwang314.github.io/pdf/mint.pdf)

- *CodeAssistBench (CAB)* (Kim et al., AWS; NeurIPS 2025 Datasets and Benchmarks). Multi-turn, project-grounded Q&A built from GitHub "question" issues with containerized repos; measures assistance quality, not requirement changes — [NeurIPS](https://papers.neurips.cc/paper_files/paper/2025/hash/ba9d95c583a154bb77b5f5900691430e-Abstract-Datasets_and_Benchmarks_Track.html); [arXiv 2507.10646](https://arxiv.org/html/2507.10646v5)

**C. Agentic coding with interaction or evolving specs (agents write files)**

- *SWE-Interact* (Raghavendra, Gunjal, Sabharwal, He; Scale AI; arXiv 2606.30573, 29 Jun 2026, preprint). Our upstream. 75 tasks (25 each from SWE-bench Pro, SWE Atlas Refactoring, DeepSWE). Persona-conditioned simulator ("Expert Nitpicker", from SWE-chat sessions; GPT 5.5 or Opus 4.7) opens vague, reveals requirements one at a time, inspects the workspace with git/grep/sed/find, gives critiques and revisions; agent talks via an MCP `ask_user` tool; run in Harbor on Modal with native scaffolds (Codex CLI, Claude Code, Kimi CLI, OpenCode). Scored by the original task verifier (not per requirement) — [arXiv HTML](https://arxiv.org/html/2606.30573); [Scale Labs](https://labs.scale.com/papers/swe-interact)
  - Resolve rates single-turn to interactive: GPT 5.5 48.0% to 24.7%; Opus 4.8 50.7% to 26.7%; Kimi K2.6 25.3% to 14.7%; Gemini 3.5 Flash 29.3% to 17.3%; Sonnet 4.6 21.3% to 18.8% — [arXiv HTML](https://arxiv.org/html/2606.30573)
  - Failure labels on 287 failed trajectories (GPT 5.5 judge, not mutually exclusive): technical bug about one third, **forgotten requirement about one third**, misinterpretation about 14%, missing user requirement about 12% — [arXiv HTML](https://arxiv.org/html/2606.30573)
  - Compaction is not mentioned; whether requirements are ever reversed is not stated (corrections to earlier implementations are described) — [arXiv HTML](https://arxiv.org/html/2606.30573)

- *SLUMP / When the Specification Emerges: Benchmarking Faithfulness Loss in Long-Horizon Coding Agents* (Yan, Chen, Zhang; Purdue; arXiv 2603.17104, 17 Mar 2026, preprint). 20 ML papers, 371 verifiable components, about 57 scripted requests per paper following 10-20 project versions from vague to canonical (includes module replacements, so later requests revise earlier design). Claude Code and Codex; the live conversation is periodically condensed into a summary (native compaction). Single-shot control beats emergent spec on 16/20 papers (Claude Code, mean IF50 gap +0.116, p=0.0003) and 14/20 (Codex, +0.071, p=0.012); agent test pass rate correlates poorly with faithfulness — [arXiv HTML](https://arxiv.org/html/2603.17104v1)
  - **ProjectGuard**, an external project-state layer (committed design facts/decisions + structural state of files/symbols), forecasts a task brief and restarts sessions with it; recovers 90% of the semantic gap on Claude Code (fully faithful components 118 to 181 of 371) — [arXiv HTML](https://arxiv.org/html/2603.17104v1). This is direct prior evidence that externalized requirement state helps, i.e. close to our `living_spec` arm and to our "workspace as memory" pivot.
  - Does not isolate compaction as a cause and does not count reversals — [arXiv HTML](https://arxiv.org/html/2603.17104v1)

- *SlopCodeBench* (Orlanski et al.; arXiv 2603.24755, Mar 2026; reported accepted to NeurIPS 2026 per [Snorkel page](https://snorkel.ai/?p=19959), unverified). 20 problems, 93 checkpoints; agent extends its own code as the spec evolves; each checkpoint is a fresh container with **no prior conversation**, only the working directory carries over. No agent solves any problem end to end; best strict checkpoint solve 17.2% (Opus 4.6); erosion rises in 80% of trajectories — [arXiv HTML](https://arxiv.org/html/2603.24755v1). Notable as a design where the workspace is the *only* memory.
  - Related work it cites: SR-Eval (stepwise requirement refinement, steps evaluated independently), CodeFlowBench (gold code for prior turns), MaintainCoder (single modifications), ReCode-H, SWE-EVO — [arXiv HTML](https://arxiv.org/html/2603.24755v1)

- *EvoClaw* (Deng et al.; arXiv 2603.13428, Mar 2026, preprint). 98 milestones in 7 milestone DAGs reconstructed from commit history; 12 models, 4 frameworks; >80% on isolated tasks vs at most 38% in continuous settings — [arXiv](https://arxiv.org/abs/2603.13428); [OpenHands blog](https://openhands.dev/blog/evoclaw-benchmark)

- *Ambig-SWE* (Vijayvargiya, Zhou, Yerukola, Sap, Neubig; ICLR 2026). Underspecified SWE-bench Verified; agents rarely detect underspecification unprompted, but interaction yields up to 74% improvement over non-interactive — [mlanthology](https://mlanthology.org/iclr/2026/vijayvargiya2026iclr-ambigswe/); [arXiv 2502.13069](https://arxiv.org/abs/2502.13069v3). Follow-up *Ask or Assume?* (arXiv 2603.26233, 2026, preprint) reports interactive OpenHands agents reach resolve rates comparable to fully specified issues — [alphaXiv](https://www.alphaxiv.org/abs/2603.26233). Requirements are hidden, not revised.

**D. Compaction specifically**

- *Governance Decay: How Context Compaction Silently Erases Safety Constraints in Long-Horizon LLM Agents* (Shiyang Chen; arXiv 2606.22528, Jun 2026, single-author preprint). ConstraintRot: long-horizon agent scenarios with deterministic grading of prohibited tool calls; 1,323 episodes, seven model families. Violations 0% with the policy in full context vs 30% after compaction (up to 59% for some models); **0% when the constraint survives the summary, 38% when it is dropped**; "Constraint Pinning" (keep constraints out of lossy compaction) restores 0% — [arXiv](https://arxiv.org/abs/2606.22528); per-model example (DeepSeek 0% to 59%, GLM 0%) from [arXiv HTML v2](https://arxiv.org/html/2606.22528v2) via search summary. Revisions/retractions and file-based memory are not studied.
- *compaction-stress-lab* (GitHub, individual, not peer-reviewed): after one native compaction, exact values from tool output fall to about 19-20% recall vs 99-100% with full history; facts the agent stated survive at 79-91% vs 24-31% for tool-output-only facts — [GitHub](https://github.com/imyash2004/compaction-stress-lab). Caution: it names models I could not verify; treat as anecdotal.
- Vendor blog claims (Morph: JetBrains observation masking matched LLM summarization on SWE-bench; Factory.ai structured summaries 3.70/5 vs OpenAI compression 3.35/5) are secondary and I did not find the primaries — [Morph blog](https://www.morphllm.com/context-compaction)

### Inferences
- Our `summary` arm (Codex-style compaction) is the condition Governance Decay shows can erase constraints; our `pin_all`/`living_spec` arms are analogues of Constraint Pinning, Laban's SNOWBALL/RECAP, and SLUMP's ProjectGuard. Prior work therefore predicts a gap between `summary` and pinning arms in chat-like or tool-call-only settings, which makes our null-ish result (compaction rarely hurts because the workspace carries rules) a substantive, not trivial, finding.
- SWE-Interact's "forgotten requirement" share (about one third) is measured without compaction and without per-requirement tests; our per-rule probes can attribute those failures to specific rule versions.
- SlopCodeBench is an existence proof that a coding agent can be run with the workspace as its only memory; it does not measure whether conventions/rules stated only in conversation survive.

### Gaps
- **TEPA:** not found. Searches for "TEPA" with benchmark/agent/requirement terms returned nothing matching; I cannot confirm it exists under that name.
- **MemStrata:** not found. Closest were MemBench (ACL Findings 2025) and MemoryBench (arXiv 2510.17281), which are general agent-memory benchmarks, not requirement revision — [MemBench](https://arxiv.org/html/2506.21605v1); [MemoryBench](https://arxiv.org/html/2510.17281v1). Treat both names as unverified unless the user has a link.
- I did not find ClarifyGPT details in this pass (it is single-turn clarification for code generation, 2023, per my background knowledge; not verified here).
- Laban et al.'s ICLR 2026 acceptance and SlopCodeBench's NeurIPS 2026 acceptance are from secondary sources; I did not see the official acceptance pages.
- SWE-Interact does not say whether the simulator ever retracts a requirement or whether native scaffolds compacted during runs.

## Q2. Is there prior evidence that explicit revisions are followed well while implicit ones fail, or that errors concentrate in specific conditions?

### Takeaway
Yes, indirectly. Several studies find that errors concentrate when the governing information is absent from the model's effective context (dropped by a summary, buried in middle turns, or one among many concurrent rules), while the act of revising a single explicit rule is not itself the hard part. No study directly contrasts explicit vs implicit revisions under compaction in a repo.

### Cited Findings
- MemoryCode: performance is stable across 0-7 updates of a rule; failures come from jointly applying many rules over long histories, not from updating one rule — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
- Governance Decay: violations are 0% when the constraint survives the compaction summary and 38% when it is dropped, i.e. errors concentrate exactly where the rule is lost from context — [arXiv](https://arxiv.org/abs/2606.22528)
- MultiChallenge: explicit Instruction Retention is the easiest category for the best model (about 59%), while implicit Inference Memory is hardest (GPT-4o about 5%); versioned editing (tracking which version is current) is also hard (Claude about 24%). The paper does not frame this as explicit vs implicit — [arXiv HTML](https://arxiv.org/html/2501.17399v2)
- MultiTurnInstruct: attention concentrates on the latest turn; models under-weight earlier constraints and earlier state changes. A recency bias favors following the latest revision but hurts persistence of stable early rules — [arXiv HTML](https://arxiv.org/html/2503.13222v1)
- Laban et al.: "loss-of-middle-turns" (first and last turns over-weighted) and lock-in of premature assumptions; CONCAT (everything explicit in one turn) recovers 95.1% — [arXiv HTML](https://arxiv.org/html/2505.06120v1)
- StructFlowBench: high error on "refinement" turns, where models fail to tell which constraints changed and which persist — [ACL Anthology PDF](https://aclanthology.org/2025.findings-acl.486.pdf)
- IFScale: with many concurrent instructions, earlier-listed instructions are favored — [arXiv](https://arxiv.org/pdf/2507.11538)
- SLUMP: an external state layer that re-supplies committed design facts recovers 90% of the faithfulness gap, implying failures concentrate where committed facts are absent from live context — [arXiv HTML](https://arxiv.org/html/2603.17104v1)
- Ambig-SWE: agents rarely notice missing information unprompted; when the information is explicitly obtained, performance rises up to 74% — [mlanthology](https://mlanthology.org/iclr/2026/vijayvargiya2026iclr-ambigswe/)

### Inferences
- Together these support our pivot mechanism: rule following fails mainly when the current rule version is not present in what the model reads at decision time. In a coding agent, the workspace (code that already implements the rule, its own tests, notes) is an extra channel the model reads, so a rule lost from the conversation can still be recovered unless the revision never reached the files. Prior chat benchmarks have no such channel, which may explain why they show larger degradation than we observe.
- The recency bias reported by MultiTurnInstruct predicts that revisions (late) are followed better than stable early rules in uncompacted contexts; after compaction this advantage depends on whether the summary keeps the revision.
- A retraction is a special case with no positive artifact: if the earlier rule is already implemented in code, the workspace actively points to the *stale* version. Prior work does not test this.

### Gaps
- No found study measures stale-rule adherence (following a superseded or withdrawn instruction) as a separate outcome from forgetting an active rule.
- No found study compares explicit revision ("change X to Y") with implicit revision (new requirement that conflicts with an old one) under controlled conditions.
- No found study varies whether the revision was recorded in files.

## Q3. What is genuinely unmeasured by prior work that our study measures?

### Takeaway
The combination is new: (1) three requirement states (stable, revised, retracted) scored separately as active-requirement forgetting vs stale-requirement adherence; (2) a controlled compaction intervention with arms that differ only in context policy; (3) real-repo tasks executed by a file-writing coding agent; (4) per-rule, per-version hidden tests validated against gold and alternative (X') patches; and (5) the workspace-as-memory moderator. Each piece exists somewhere, never together.

### Cited Findings
- Revisions with deterministic per-rule checks exist only in chat-level, single-function code (MemoryCode), with no agent, files, compaction, or retractions — [ACL Anthology PDF](https://aclanthology.org/2025.acl-long.964.pdf)
- Compaction-caused constraint loss is measured for prohibited tool calls (ConstraintRot), not for code requirements, revisions, or retractions, and without workspace memory — [arXiv](https://arxiv.org/abs/2606.22528)
- SWE-Interact uses real repos, a simulator, and revisions, but scores only the original verifier (single pass/fail) and labels "forgotten requirement" post hoc with an LLM judge; it does not mention compaction — [arXiv HTML](https://arxiv.org/html/2606.30573)
- SLUMP uses native compaction and revising requests and shows external state helps, but scores faithfulness with a partly LLM-judged rubric on ML-paper reimplementations, does not isolate compaction, and does not count reversals — [arXiv HTML](https://arxiv.org/html/2603.17104v1)
- SlopCodeBench and EvoClaw evolve specs in repos but measure pass rates and code quality, not which rule version is followed — [SlopCodeBench](https://arxiv.org/html/2603.24755v1); [EvoClaw](https://arxiv.org/abs/2603.13428)
- IH-Benchmark authors note multi-turn settings with accumulating instructions and memory updates are not covered by instruction-hierarchy benchmarks — [arXiv](https://arxiv.org/html/2607.25987v2)
- The tau-tau-Bench authors list "requirements that shift" as future work — [arXiv 2609.04611](https://arxiv.org/pdf/2609.04611)

### Inferences
- Novel measurements: (a) stale-requirement adherence rate after a revision/withdrawal, as distinct from active-requirement forgetting; (b) whether compaction moves either rate when the agent can write files; (c) whether a harness-maintained requirement state (`living_spec`) beats summarization and pinning in a file-writing agent; (d) the interaction "revision lost from context x revision not recorded in files" as the necessary condition for errors.
- Retractions are the cleanest unmeasured case: none of the found benchmarks withdraws a rule and then tests that new code does not apply it.
- Our null-for-compaction / positive-for-unrecorded-revision result reframes prior chat-level degradation findings: they may overstate risk for coding agents whose workspace persists, while SLUMP's ProjectGuard and ConstraintRot's pinning suggest the risk is real when state is not externalized.

### Gaps
- I did not search exhaustively for 2026 workshop papers on agent memory files (AGENTS.md/CLAUDE.md, notes) and their effect on rule persistence; another researcher may cover this.
- I could not check whether SWE-Interact's released transcripts contain retractions, which would be a cheap way to measure stale adherence in existing data.
