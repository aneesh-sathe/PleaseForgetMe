"""No internet for the agent; network back for the verifier (ADR-0016).

The upstream spec and solution of every task are public (SWE-Interact), so an agent that searches
the web can learn the final behavior X without remembering it. Harbor's own per-phase network
policy needs nftables support that Docker Desktop's kernel lacks, so pfm enforces isolation from
the host: the task container is disconnected from every Docker network for the agent run and
reconnected (same networks, same aliases) before Harbor runs the verifier. Commands inside the
container cannot undo a host-side disconnect; model calls are made from the host and unaffected.

Fails closed: if the container cannot be found or still has a network after disconnecting, the
run stops before the agent's first step.
"""

import asyncio
import json
from dataclasses import dataclass, field

from harbor.environments.docker.docker import _sanitize_docker_compose_project_name


class IsolationError(RuntimeError):
    pass


async def _docker(*args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "docker",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode != 0:
        raise IsolationError(f"docker {' '.join(args)}: {err.decode().strip()}")
    return out.decode()


@dataclass
class NetworkIsolation:
    """Async context manager: the trial's `main` container has no network inside the block."""

    session_id: str
    service: str = "main"
    container: str = ""
    networks: dict[str, list[str]] = field(default_factory=dict)
    """network name -> aliases, as found before disconnecting."""

    async def _find_container(self) -> str:
        project = _sanitize_docker_compose_project_name(self.session_id)
        ids = (
            await _docker(
                "ps",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
                "--filter",
                f"label=com.docker.compose.service={self.service}",
            )
        ).split()
        if len(ids) != 1:
            raise IsolationError(f"expected one {self.service} container for {project}, got {ids}")
        return ids[0]

    async def _attached(self) -> dict[str, list[str]]:
        raw = await _docker(
            "inspect", "--format", "{{json .NetworkSettings.Networks}}", self.container
        )
        nets = json.loads(raw) or {}
        return {name: list(info.get("Aliases") or []) for name, info in nets.items()}

    async def __aenter__(self) -> "NetworkIsolation":
        self.container = await self._find_container()
        self.networks = await self._attached()
        for name in self.networks:
            await _docker("network", "disconnect", "--force", name, self.container)
        left = await self._attached()
        if left:
            raise IsolationError(f"container still attached to {sorted(left)}")
        return self

    async def __aexit__(self, *exc: object) -> None:
        for name, aliases in self.networks.items():
            args = ["network", "connect"]
            for alias in aliases:
                args += ["--alias", alias]
            await _docker(*args, name, self.container)
