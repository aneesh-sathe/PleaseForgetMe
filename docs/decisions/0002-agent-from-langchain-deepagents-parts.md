# 0002 Agent built from LangChain + deepagents parts, not `create_deep_agent`

Status: superseded by 0011 (2026-10-13)

## Context
The study must control exactly what the model sees after compaction. Off-the-shelf CLIs (Codex CLI,
Claude Code) compact internally. deepagents 0.7.23 `create_deep_agent` always adds
`SummarizationMiddleware` (auto-compacts at 85% of the window and writes the full transcript to a file
the agent can read), requires `SubAgentMiddleware` (separate contexts), and `FilesystemMiddleware`
offloads large tool results and large human messages to readable files by default.

## Decision
Use LangChain `create_agent` with: deepagents `FilesystemMiddleware` (eviction of tool results and
human messages disabled), a deepagents `BaseSandbox` subclass over Harbor's environment (async-native),
LangChain `ModelCallLimitMiddleware` for the per-turn cap, and a pfm tool-output truncation middleware.
No summarization, subagents, or todo list. The `TurnDriver` owns the message list; compaction is a pure
list transformation. Versions pinned: langchain 1.4.3, deepagents 0.7.23, harbor 0.24.0.

## Alternatives
- `create_deep_agent` with `HarnessProfile.excluded_middleware`: fights defaults and silently changes
  across fast releases.
- Fully custom loop: more code (tools, edit logic, file transfer) with no research benefit.

## Consequences
Reuses tested tool implementations; all arm differences live in `pfm.agent.policies`. Vendored
LangChain skills in `.claude/skills/` and the LangChain docs MCP (`.mcp.json`) help agents use these APIs.
