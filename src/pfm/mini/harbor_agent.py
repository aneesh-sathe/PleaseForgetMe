"""Harbor agent running stock mini-swe-agent with a scripted user (spike for ADR-0011).

    harbor run -a pfm.mini.harbor_agent:MiniPfmAgent --ak arm=<full|summary> -m <openrouter model>

Everything comes from the stock `mini.yaml` config: system and instance templates, observation and
format-error templates, environment variables, and the stock LiteLLM model class. pfm adds only:
`mode: yolo` (no human confirmations), provider pinning and usage reporting in `model_kwargs`,
step and cost limits, and the compaction hook (the experimental manipulation).
"""

import asyncio
import json
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import yaml
from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from minisweagent.agents import interactive
from minisweagent.config import get_config_path
from minisweagent.models.litellm_model import LitellmModel

from pfm import __version__
from pfm.agent.harbor_agent import PfmAgentOptions, build_config
from pfm.agent.policies import SUMMARIZER_PROMPT_VERSION
from pfm.config import RunConfig
from pfm.llm import BudgetGuard, UsageLedger
from pfm.mini.agent import ScriptedUserAgent
from pfm.mini.environment import HarborMiniEnvironment
from pfm.mini.model import MeteredMiniModel, compacted_task, summarize
from pfm.schemas import CompactionPoint, TurnScript

STOCK_CONFIG = "mini"
STATUS = {
    "Submitted": "completed",
    "ContextOverflow": "context_overflow",
    "BudgetExceeded": "budget_exceeded",
    "LimitsExceeded": "limits_exceeded",
    "RepeatedFormatError": "format_errors",
}

interactive.console.quiet = True  # stock agent prints every message; Harbor keeps the logs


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
    model_cfg["cost_tracking"] = "ignore_errors"  # pfm's ledger tracks cost (OpenRouter-reported)
    model_cfg["model_kwargs"] = {
        **model_cfg.get("model_kwargs", {}),
        "extra_body": {
            "provider": {"order": cfg.provider_order, "allow_fallbacks": False},
            "usage": {"include": True},
        },
        "reasoning_effort": cfg.reasoning_effort,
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
) -> tuple[ScriptedUserAgent, MeteredMiniModel]:
    stock = stock_config()
    guard = BudgetGuard(ledger, cfg.budget_per_run_usd, cfg.budget_total_usd)
    model = MeteredMiniModel(build_model(cfg, stock, fake_outputs), ledger, guard)
    env = HarborMiniEnvironment(harbor_env, loop, cwd=workdir, **stock.get("environment", {}))
    agent_cfg = {
        **stock["agent"],
        "mode": "yolo",
        "confirm_exit": True,
        "step_limit": cfg.max_model_calls_per_turn * len(script.user_turns),
        "cost_limit": 0,  # disabled: pfm's BudgetGuard (OpenRouter-reported cost) enforces it
    }
    agent = ScriptedUserAgent(model, env, **agent_cfg)
    if arm == "summary":
        cap = cfg.b_sum + cfg.b_slot

        def compact(messages: list[dict], point: CompactionPoint) -> list[dict]:
            if fake_summaries is not None:
                summary = fake_summaries.pop(0)
            else:
                summary = summarize(model, messages, cap)
            return [messages[0], agent.render_instance(compacted_task(summary))]

        agent.compactor = compact
    elif arm != "full":
        raise ValueError(f"arm '{arm}' not available in the spike")
    return agent, model


class MiniPfmAgent(BaseAgent):
    options_model = PfmAgentOptions

    @staticmethod
    def name() -> str:
        return "pfm-mini"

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
        fake = (
            json.loads(await asyncio.to_thread(Path(opts.fake_model_script).read_text))
            if (opts.fake_model_script)
            else {}
        )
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
        )
        error = None
        try:
            exit_info = await asyncio.to_thread(agent.run_script, script)
        except Exception as e:  # stock run() re-raises after recording the exit message
            exit_info, error = {"exit_status": type(e).__name__}, f"{type(e).__name__}: {e}"
        exit_status = exit_info.get("exit_status", "")
        status = "error" if error else STATUS.get(exit_status, "error")
        state = agent.script_state
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        agent.save(self.logs_dir / "mini_trajectory.json")
        record = {
            "run_id": run_id,
            "arm": opts.arm,
            "task_id": script.task_id,
            "status": status,
            "exit_status": exit_status,
            "error": error,
            "agent": "mini-swe-agent (stock InteractiveAgent, scripted user)",
            "mini_version": __import__("minisweagent").__version__,
            "pfm_version": __version__,
            "summarizer_prompt_version": SUMMARIZER_PROMPT_VERSION,
            "config": cfg.model_dump(mode="json"),
            "turns": [asdict(t) for t in state.turns] if state else [],
            "compactions": state.compactions if state else [],
            "model_calls": agent.n_calls,
            "peak_prompt_tokens": model.peak_prompt_tokens,
            "usage": asdict(ledger.run_usage),
            "usage_by_purpose": {k: asdict(v) for k, v in ledger.by_purpose.items()},
        }
        (self.logs_dir / "pfm_run.json").write_text(json.dumps(record, indent=2, default=str))
        context.n_input_tokens = ledger.run_usage.input_tokens
        context.n_cache_tokens = ledger.run_usage.cached_tokens
        context.n_output_tokens = ledger.run_usage.output_tokens
        context.cost_usd = ledger.run_usage.cost_usd
        context.metadata = {"arm": opts.arm, "status": status, "run_id": run_id}
        if status == "error":
            raise RuntimeError(f"pfm-mini run failed: {error or exit_status}")
