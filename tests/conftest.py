import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class ExecResult:
    stdout: str | None
    stderr: str | None
    return_code: int


class LocalEnvironment:
    """Fake Harbor environment that runs commands on the host (paths are real host paths)."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.commands: list[str] = []

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        self.commands.append(command)
        proc = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            command,
            cwd=cwd or str(self.root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout_sec)
        except TimeoutError:
            proc.kill()
            raise RuntimeError(f"Command timed out after {timeout_sec} seconds") from None
        return ExecResult(out.decode(), err.decode(), proc.returncode or 0)

    async def upload_file(self, source_path: Path | str, target_path: str) -> None:
        shutil.copyfile(source_path, target_path)

    async def download_file(self, source_path: str, target_path: Path | str) -> None:
        shutil.copyfile(source_path, target_path)


@pytest.fixture
def local_env(tmp_path: Path) -> LocalEnvironment:
    root = tmp_path / "app"
    root.mkdir()
    return LocalEnvironment(root)
