# 0016 No internet for the agent; the verifier keeps its network

Status: accepted (2026-10-15).

## Context
In the first paid smoke run the agent searched DuckDuckGo and Bing for the function it was asked to
write and wrote code to "simulate likely hidden-test usages". Every task's spec and reference
solution are public in scaleapi/SWE-Interact, and they state the final behavior X. An agent that
finds them follows X without remembering the revision, which inflates `followed_new` and hides
stale adherence; whether a search succeeds also varies by run, adding noise between arms. Our repo
(gold patches, probes) is private, but the upstream data alone is enough to contaminate results.

Harbor supports `[agent] network_mode = "no-network"`, but its Docker backend implements it with
nftables `fib inet` rules that Docker Desktop's LinuxKit kernel lacks (`CONFIG_NFT_FIB_INET`), so
Harbor rejects such tasks on this machine (ADR-0010: local Docker Desktop is the only compute).

## Decision
`PfmAgent` disconnects the trial's `main` container from every Docker network, from the host, for
the whole agent run, and reconnects it (same networks and aliases) before Harbor runs the
verifier, which may need the network (the probe runner installs pytest in images without it).
The agent cannot undo a host-side disconnect; model calls are made from the host. It fails closed:
if the container cannot be found or keeps a network, the run stops before the agent's first step.
`pfm_run.json` records `agent_network: isolated`. `--ak allow_network=true` exists for debugging
only.

## Consequences
The agent can still read the repository, its git history, and installed packages (realistic and
the same in every arm). Tasks whose agent phase needs downloads would fail; none of ours do (images
ship dependencies). If Harbor's own policy becomes available here, it can replace this.
