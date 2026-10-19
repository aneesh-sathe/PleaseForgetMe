"""Harbor agent: stock mini-swe-agent with a scripted user (SPEC §4-§5, ADR-0011).

    harbor run -a pfm.agent.harbor_agent:PfmAgent --ak arm=<arm> -m <openrouter model id>

Everything comes from the stock `mini.yaml` config: system and instance templates, observation and
format-error templates, environment variables, and the stock LiteLLM model class (stock retries).
pfm adds only: `mode: yolo` (no human confirmations), provider pinning and usage reporting in
`model_kwargs`, a step limit, the compaction hook (the experimental manipulation), and metering.
"""

import asyncio
import hashlib
import json
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import minisweagent
import yaml
from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.environment_type import EnvironmentType
from minisweagent.agents import interactive
from minisweagent.config import get_config_path
from minisweagent.models.litellm_model import LitellmModel
from pydantic import Field

from pfm import __version__
from pfm.agent.agent import ScriptedUserAgent
from pfm.agent.environment import HarborMiniEnvironment
from pfm.agent.isolation import NetworkIsolation
from pfm.agent.model import MeteredMiniModel, extraction_completer, summarize
from pfm.agent.policies import (
    SUMMARIZER_PROMPT_VERSION,
    CompactionContext,
    RequirementView,
    SlotEntry,
    get_policy,
    gold_slot_entries,
)
from pfm.agent.workspace import SCRATCH_LIST, SNAPSHOT_CAP_CHARS, SNAPSHOT_SCRIPT, scrub_script
from pfm.config import RunConfig
from pfm.extract import EXTRACTOR_PROMPT_VERSION, CacheKey, ExtractionCache
from pfm.llm import BudgetGuard, UsageLedger
from pfm.schemas import CompactionPoint, Gold, TurnScript

STOCK_CONFIG = "mini"


def fake_model_key(extractions: list[str]) -> str:
    """Extraction cache model key for $0 scripted extractions: never a real model's key, and a new
    key whenever the scripted replies change."""
    return "fake-" + hashlib.sha256(json.dumps(extractions).encode()).hexdigest()[:12]


RUN_FILE = "pfm_run.json"
TRAJECTORY_FILE = "mini_trajectory.json"
STATUS = {
    "Submitted": "completed",
    "ContextOverflow": "context_overflow",
    "BudgetExceeded": "budget_exceeded",
    "LimitsExceeded": "limits_exceeded",
    "RepeatedFormatError": "format_errors",
}

interactive.console.quiet = True  # stock agent prints every message; Harbor keeps the logs


class PfmAgentOptions(AgentOptions):
    arm: str = Field(default="full", description="full | summary | pin_all | living_spec | oracle")
    config: str | None = Field(default=None, description="YAML/JSON file of RunConfig overrides")
    provider: str | None = Field(default=None, description="Comma-separated OpenRouter providers")
    reasoning_effort: str | None = Field(default=None, description="Override reasoning effort")
    ledger_path: str | None = Field(default=None, description="Override the usage ledger path")
    seed: int | None = Field(default=None, description="Noise-seed index (extraction cache key)")
    gold_path: str | None = Field(
        default=None, description="Host path of the task's gold.yaml (oracle arm only)"
    )
    workdir: str = Field(default="/app", description="Repository path inside the container")
    allow_network: bool = Field(
        default=False, description="Debug only: leave the container online during the agent run"
    )
    fake_model_script: str | None = Field(
        default=None,
        description='JSON {"outputs": [...], "summaries": [...], "extractions": [...]} for '
        "stock DeterministicToolcallModel ($0 tests; no API calls)",
    )


def build_config(opts: PfmAgentOptions, model_name: str | None) -> RunConfig:
    overrides: dict[str, Any] = {}
    if opts.config:
        overrides.update(yaml.safe_load(Path(opts.config).read_text()) or {})
    if model_name:
        overrides["model"] = model_name.removeprefix("openrouter/")
    if opts.provider:
        overrides["provider_order"] = [p.strip() for p in opts.provider.split(",") if p.strip()]
    if opts.reasoning_effort:
        overrides["reasoning_effort"] = opts.reasoning_effort
    if opts.ledger_path:
        overrides["ledger_path"] = opts.ledger_path
    if opts.seed is not None:
        overrides["seed"] = opts.seed
    return RunConfig.model_validate(overrides)


def stock_config() -> dict[str, Any]:
    return yaml.safe_load(get_config_path(STOCK_CONFIG).read_text())


def build_model(cfg: RunConfig, stock: dict[str, Any], fake_outputs: list[dict] | None) -> Any:
    if fake_outputs is not None:
        from minisweagent.models.test_models import DeterministicToolcallModel

        return DeterministicToolcallModel(
            outputs=fake_outputs, observation_template=stock["model"]["observation_template"]
        )
    model_cfg = dict(stock["model"])
    model_cfg["model_name"] = f"openrouter/{cfg.model}"
    model_cfg["cost_tracking"] = "ignore_errors"  # pfm's ledger tracks OpenRouter-reported cost
    model_cfg["model_kwargs"] = {
        **model_cfg.get("model_kwargs", {}),
        # Effort goes in OpenRouter's own `reasoning` field: LiteLLM rejects a top-level
        # reasoning_effort for this model, and stock drop_params would silently drop it.
        "extra_body": {
            "provider": {"order": cfg.provider_order, "allow_fallbacks": False},
            "usage": {"include": True},
            "reasoning": {"effort": cfg.reasoning_effort},
        },
        "timeout": cfg.request_timeout_sec,
    }
    return LitellmModel(**model_cfg)


def build_agent(
    harbor_env: Any,
    loop: asyncio.AbstractEventLoop,
    cfg: RunConfig,
    arm: str,
    script: TurnScript,
    ledger: UsageLedger,
    workdir: str = "/app",
    fake_outputs: list[dict] | None = None,
    fake_summaries: list[str] | None = None,
    fake_extractions: list[str] | None = None,
    gold: Gold | None = None,
    snapshot_dir: Path | None = None,
    scratch_baseline: list[str] | None = None,
) -> tuple[ScriptedUserAgent, MeteredMiniModel]:
    stock = stock_config()
    guard = BudgetGuard(ledger, cfg.budget_per_run_usd, cfg.budget_total_usd)
    model = MeteredMiniModel(build_model(cfg, stock, fake_outputs), ledger, guard)
    env_cfg: dict[str, Any] = {**stock.get("environment", {}), "cwd": workdir}
    if cfg.exec_timeout_sec is not None:
        env_cfg["timeout"] = cfg.exec_timeout_sec
    env = HarborMiniEnvironment(harbor_env, loop, **env_cfg)
    agent_cfg = {
        **stock["agent"],
        "mode": "yolo",
        "confirm_exit": True,
        "step_limit": cfg.max_model_calls_per_turn * len(script.user_turns),
        "cost_limit": 0,  # disabled: pfm's BudgetGuard (OpenRouter-reported cost) enforces it
    }
    agent = ScriptedUserAgent(model, env, context_ceiling=cfg.max_context_tokens, **agent_cfg)
    policy = get_policy(arm)
    if arm == "oracle" and gold is None:
        raise ValueError("the oracle arm needs the task's gold labels (gold_path)")

    def summarize_fn(messages: list[dict], cap: int) -> str:
        if fake_summaries is not None:
            return fake_summaries.pop(0)
        return summarize(model, messages, cap)

    cache = ExtractionCache(cfg.extract_cache_dir)
    model_key = cfg.model
    if fake_extractions is not None:
        model_key = fake_model_key(fake_extractions)
    elif fake_outputs is not None:
        model_key = ""  # a fake agent with a real extractor is never what a $0 run wants

    def complete_fn(messages: list[dict]) -> str:
        if fake_extractions is not None:
            return fake_extractions.pop(0)
        return extraction_completer(model)(messages)

    def requirements_at(point: CompactionPoint, view: RequirementView) -> list[SlotEntry]:
        if view == "gold":
            assert gold is not None  # checked above
            return gold_slot_entries(script, gold, point.after_turn)
        if not model_key:
            raise RuntimeError("fake model run needs 'extractions' for slot arms")
        key = CacheKey(script.task_id, point.name, cfg.seed, model_key)
        turns = script.user_turns[: point.n_before]  # user turns only (ADR-0006)
        return cache.get_or_extract(key, turns, complete_fn).slot_entries(view)

    def compact(messages: list[dict], point: CompactionPoint) -> tuple[list[dict], dict]:
        ctx = CompactionContext(
            point,
            summarize_fn,
            agent.render_instance,
            cfg,
            lambda view: requirements_at(point, view),
        )
        return policy.compact(messages, ctx), ctx.log

    agent.compactor = compact if policy.compacts else None

    def at_point(point: CompactionPoint) -> dict[str, Any]:
        log: dict[str, Any] = {}
        if cfg.snapshot_workspace and snapshot_dir is not None:
            snapshot_dir.mkdir(parents=True, exist_ok=True)
            text = env.harness_exec(SNAPSHOT_SCRIPT)[:SNAPSHOT_CAP_CHARS]
            (snapshot_dir / f"{point.name}.txt").write_text(text)
            log["snapshot"] = f"{snapshot_dir.name}/{point.name}.txt"
        if cfg.scrub_workspace:
            scrub = scrub_script(scratch_baseline)
            log["scrubbed"] = [x for x in env.harness_exec(scrub).splitlines() if x]
        return log

    if cfg.scrub_workspace or (cfg.snapshot_workspace and snapshot_dir is not None):
        agent.point_hook = at_point
    return agent, model


class PfmAgent(BaseAgent):
    options_model = PfmAgentOptions

    @staticmethod
    def name() -> str:
        return "pfm"

    def version(self) -> str:
        return __version__

    async def setup(self, environment: BaseEnvironment) -> None:
        return None

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        opts = cast(PfmAgentOptions, self.options or PfmAgentOptions())
        script = TurnScript.from_wire(instruction)
        cfg = build_config(opts, None if opts.fake_model_script else self.model_name)
        run_id = str(self.context_id or uuid.uuid4())
        ledger = UsageLedger(Path(cfg.ledger_path), run_id, cfg)
        fake: dict[str, Any] = {}
        if opts.fake_model_script:
            fake = json.loads(await asyncio.to_thread(Path(opts.fake_model_script).read_text))
        scratch_baseline = None
        if cfg.scrub_workspace:  # what /tmp held before the agent started is never cleaned
            listing = await environment.exec(SCRATCH_LIST)
            if listing.return_code == 0:
                scratch_baseline = (listing.stdout or "").splitlines()
        agent, model = build_agent(
            environment,
            asyncio.get_running_loop(),
            cfg,
            opts.arm,
            script,
            ledger,
            opts.workdir,
            fake.get("outputs"),
            fake.get("summaries"),
            fake.get("extractions"),
            Gold.load(Path(opts.gold_path)) if opts.gold_path else None,
            self.logs_dir / "workspace",
            scratch_baseline,
        )
        error = None
        isolate = not opts.allow_network and environment.type() == EnvironmentType.DOCKER
        network = "isolated" if isolate else "open"
        try:
            if isolate:  # ADR-0016: no internet for the agent, restored for the verifier
                async with NetworkIsolation(environment.session_id):
                    exit_info = await asyncio.to_thread(agent.run_script, script)
            else:
                exit_info = await asyncio.to_thread(agent.run_script, script)
        except Exception as e:  # stock run() re-raises after recording the exit message
            exit_info, error = {"exit_status": type(e).__name__}, f"{type(e).__name__}: {e}"
        exit_status = exit_info.get("exit_status", "")
        status = "error" if error else STATUS.get(exit_status, "error")
        state = agent.script_state
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        agent.save(self.logs_dir / TRAJECTORY_FILE)
        record = {
            "run_id": run_id,
            "arm": opts.arm,
            "variant": script.variant,
            "task_id": script.task_id,
            "agent_network": network,
            "status": status,
            "exit_status": exit_status,
            "error": error,
            "agent": "mini-swe-agent (stock InteractiveAgent + mini.yaml, scripted user)",
            "mini_version": minisweagent.__version__,
            "pfm_version": __version__,
            "summarizer_prompt_version": SUMMARIZER_PROMPT_VERSION,
            "extractor_prompt_version": EXTRACTOR_PROMPT_VERSION,
            "config": cfg.model_dump(mode="json"),
            "turns": [asdict(t) for t in state.turns] if state else [],
            "compactions": state.compactions if state else [],
            "workspace": state.workspace if state else [],
            "emergency_compactions": sum(c["emergency"] for c in state.compactions) if state else 0,
            "model_calls": agent.n_calls,
            "peak_prompt_tokens": model.peak_prompt_tokens,
            "usage": asdict(ledger.run_usage),
            "usage_by_purpose": {k: asdict(v) for k, v in ledger.by_purpose.items()},
        }
        (self.logs_dir / RUN_FILE).write_text(json.dumps(record, indent=2, default=str))
        context.n_input_tokens = ledger.run_usage.input_tokens
        context.n_cache_tokens = ledger.run_usage.cached_tokens
        context.n_output_tokens = ledger.run_usage.output_tokens
        context.cost_usd = ledger.run_usage.cost_usd
        context.metadata = {
            "arm": opts.arm,
            "variant": script.variant,
            "seed": cfg.seed,
            "status": status,
            "run_id": run_id,
        }
        if status == "error":
            raise RuntimeError(f"pfm run failed: {error or exit_status}")
