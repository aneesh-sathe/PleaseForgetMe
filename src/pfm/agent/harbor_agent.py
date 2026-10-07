"""Harbor integration: `harbor run -a pfm.agent.harbor_agent:PfmAgent --ak arm=<arm>` (SPEC §4)."""

import json
import uuid
from pathlib import Path
from typing import Any, cast

import yaml
from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from pydantic import Field

from pfm import __version__
from pfm.agent.driver import RunRecord, TurnDriver
from pfm.agent.policies import SUMMARIZER_PROMPT_VERSION, get_policy
from pfm.agent.sandbox import HarborSandbox
from pfm.config import RunConfig
from pfm.fakes import ScriptedChatModel
from pfm.llm import BudgetGuard, MeteredModel, UsageLedger, make_chat_model
from pfm.schemas import TurnScript

RUN_FILE = "pfm_run.json"
TRANSCRIPT_FILE = "pfm_transcript.json"


class PfmAgentOptions(AgentOptions):
    arm: str = Field(
        default="full", description="full | summary (P2: pin_all, living_spec, oracle)"
    )
    config: str | None = Field(default=None, description="YAML/JSON file of RunConfig overrides")
    provider: str | None = Field(default=None, description="Comma-separated OpenRouter providers")
    reasoning_effort: str | None = Field(default=None, description="Override reasoning effort")
    ledger_path: str | None = Field(default=None, description="Override the usage ledger path")
    workdir: str = Field(default="/app", description="Repository path inside the container")
    fake_model_script: str | None = Field(
        default=None, description="JSON file of scripted AI messages ($0 tests; no API calls)"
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
    return RunConfig.model_validate(overrides)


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
        model = (
            ScriptedChatModel.from_file(Path(opts.fake_model_script))
            if opts.fake_model_script
            else make_chat_model(cfg)
        )
        metered = MeteredModel(
            model, ledger, BudgetGuard(ledger, cfg.budget_per_run_usd, cfg.budget_total_usd)
        )
        driver = TurnDriver(
            metered=metered,
            backend=HarborSandbox(environment, cwd=opts.workdir, timeout_sec=cfg.exec_timeout_sec),
            policy=get_policy(opts.arm),
            cfg=cfg,
            workdir=opts.workdir,
        )
        record = await driver.run(script)
        self._write_logs(record, cfg, run_id)
        context.n_input_tokens = record.usage.input_tokens
        context.n_cache_tokens = record.usage.cached_tokens
        context.n_output_tokens = record.usage.output_tokens
        context.cost_usd = record.usage.cost_usd
        context.metadata = {"arm": record.arm, "status": record.status, "run_id": run_id}
        if record.status == "error":
            raise RuntimeError(f"pfm run failed: {record.error}")

    def _write_logs(self, record: RunRecord, cfg: RunConfig, run_id: str) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "run_id": run_id,
            "pfm_version": __version__,
            "summarizer_prompt_version": SUMMARIZER_PROMPT_VERSION,
            "config": cfg.model_dump(mode="json"),
            **record.summary(),
        }
        (self.logs_dir / RUN_FILE).write_text(json.dumps(meta, indent=2, default=str))
        (self.logs_dir / TRANSCRIPT_FILE).write_text(json.dumps(record.transcript, indent=1))
