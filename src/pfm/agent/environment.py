"""Stock mini-swe-agent DockerEnvironment, with commands sent through a Harbor environment.

Only the transport changes: instead of `docker exec` on a container mini-swe-agent started, commands
go to the Harbor trial container. Command semantics are stock: `bash -lc <command>`, stderr merged
into stdout, the stock env vars, the stock timeout, and the stock `_check_finished` submit check.

One documented difference: stock `get_template_vars` reports the *host* OS (`platform.uname()`).
On a macOS host that makes the stock prompt tell the model to use BSD `sed -i ''` even though
commands run in Linux. We report the container's OS instead, which is what stock mini-swe-agent
shows on a Linux host.
"""

import asyncio
import logging
import shlex
from typing import Any, Protocol

from minisweagent.environments.docker import DockerEnvironment, DockerEnvironmentConfig
from minisweagent.utils.serialize import recursive_merge


class _ExecResult(Protocol):
    stdout: str | None
    stderr: str | None
    return_code: int


class AsyncExecEnvironment(Protocol):
    """The subset of `harbor.environments.base.BaseEnvironment` used here."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> _ExecResult: ...


class HarborMiniEnvironment(DockerEnvironment):
    def __init__(
        self,
        harbor_env: AsyncExecEnvironment,
        loop: asyncio.AbstractEventLoop,
        *,
        config_class: type = DockerEnvironmentConfig,
        **kwargs: Any,
    ) -> None:
        # Deliberately not calling DockerEnvironment.__init__: Harbor owns the container.
        self.logger = logging.getLogger("minisweagent.environment")
        self.container_id = "harbor"
        self.config = config_class(image="harbor-managed", **kwargs)
        self._harbor_env = harbor_env
        self._loop = loop
        self._uname: dict[str, str] | None = None

    def _run(self, command: str, timeout: int) -> _ExecResult:
        """Run a coroutine on Harbor's event loop from the agent's worker thread."""
        future = asyncio.run_coroutine_threadsafe(
            self._harbor_env.exec(
                command, cwd=self.config.cwd, env=self.config.env or None, timeout_sec=timeout
            ),
            self._loop,
        )
        return future.result()

    def harness_exec(self, command: str, timeout: int = 120) -> str:
        """Run a harness-side command in the task container (never shown to the model, never
        checked for the submit marker). Returns stdout and stderr together."""
        result = self._run(f"bash -c {shlex.quote(command)} 2>&1", timeout)
        return (result.stdout or "") + (result.stderr or "")

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        command = action.get("command", "")
        if cwd and cwd != self.config.cwd:
            command = f"cd {shlex.quote(cwd)} && {command}"
        wrapped = f"{shlex.join(self.config.interpreter)} {shlex.quote(command)} 2>&1"
        try:
            result = self._run(wrapped, timeout or self.config.timeout)
            output = {
                "output": (result.stdout or "") + (result.stderr or ""),
                "returncode": result.return_code,
                "exception_info": "",
            }
        except Exception as e:
            output = {
                "output": "",
                "returncode": -1,
                "exception_info": f"An error occurred while executing the command: {e}",
                "extra": {"exception_type": type(e).__name__, "exception": str(e)},
            }
        self._check_finished(output)
        return output

    def get_template_vars(self, **kwargs: Any) -> dict[str, Any]:
        if self._uname is None:
            fields = self._run("uname -s; uname -n; uname -r; uname -v; uname -m", 30)
            values = (fields.stdout or "").splitlines()
            keys = ["system", "node", "release", "version", "machine"]
            self._uname = dict(zip(keys, [*values, *[""] * 5], strict=False))
        return recursive_merge(self.config.model_dump(), self._uname, kwargs)

    def cleanup(self) -> None:
        """Harbor tears the container down; nothing to do."""
