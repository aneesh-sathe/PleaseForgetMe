"""deepagents sandbox backend over a Harbor environment (SPEC §4.1, ADR-0002).

deepagents' `BaseSandbox` builds every file tool (ls, read, write, edit, grep, glob) on top of
`aexecute`, `aupload_files`, and `adownload_files`, so implementing those three natively over
Harbor's async environment gives the agent the full tool set inside the task container.
"""

import shlex
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Protocol

from deepagents.backends.protocol import (
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
)
from deepagents.backends.sandbox import BaseSandbox


class _ExecResult(Protocol):
    stdout: str | None
    stderr: str | None
    return_code: int


class ExecEnvironment(Protocol):
    """The subset of `harbor.environments.base.BaseEnvironment` the sandbox needs."""

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> _ExecResult: ...

    async def upload_file(self, source_path: Path | str, target_path: str) -> None: ...

    async def download_file(self, source_path: str, target_path: Path | str) -> None: ...


class HarborSandbox(BaseSandbox):
    """Async-only sandbox; the agent always runs under `ainvoke`."""

    def __init__(self, environment: ExecEnvironment, *, cwd: str = "/app", timeout_sec: int = 600):
        self._env = environment
        self._cwd = cwd
        self._timeout_sec = timeout_sec
        self._id = f"harbor-{uuid.uuid4().hex[:8]}"

    @property
    def id(self) -> str:
        return self._id

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        raise NotImplementedError("HarborSandbox is async-only; use aexecute")

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        raise NotImplementedError("HarborSandbox is async-only; use aupload_files")

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        raise NotImplementedError("HarborSandbox is async-only; use adownload_files")

    async def aexecute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:  # noqa: ASYNC109
        try:
            result = await self._env.exec(
                command, cwd=self._cwd, timeout_sec=timeout or self._timeout_sec
            )
        except RuntimeError as exc:  # Harbor raises RuntimeError on timeout
            return ExecuteResponse(output=f"Error: {exc}", exit_code=124)
        out, err = result.stdout or "", result.stderr or ""
        joiner = "\n" if out and err and not out.endswith("\n") else ""
        return ExecuteResponse(output=out + joiner + err, exit_code=result.return_code)

    async def aupload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        responses: list[FileUploadResponse] = []
        with tempfile.TemporaryDirectory() as tmp:
            for path, content in files:
                if not path.startswith("/"):
                    responses.append(FileUploadResponse(path=path, error="invalid_path"))
                    continue
                local = Path(tmp) / uuid.uuid4().hex
                local.write_bytes(content)
                parent = str(PurePosixPath(path).parent)
                mkdir = await self._env.exec(f"mkdir -p {shlex.quote(parent)}")
                if mkdir.return_code != 0:
                    responses.append(FileUploadResponse(path=path, error="permission_denied"))
                    continue
                try:
                    await self._env.upload_file(local, path)
                except Exception:
                    responses.append(FileUploadResponse(path=path, error="permission_denied"))
                else:
                    responses.append(FileUploadResponse(path=path, error=None))
        return responses

    async def adownload_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        responses: list[FileDownloadResponse] = []
        with tempfile.TemporaryDirectory() as tmp:
            for path in paths:
                kind = await self._env.exec(
                    f"if [ -d {shlex.quote(path)} ]; then echo dir; "
                    f"elif [ -e {shlex.quote(path)} ]; then echo file; else echo missing; fi"
                )
                state = (kind.stdout or "").strip()
                if state != "file":
                    error = "is_directory" if state == "dir" else "file_not_found"
                    responses.append(FileDownloadResponse(path=path, error=error))
                    continue
                local = Path(tmp) / uuid.uuid4().hex
                try:
                    await self._env.download_file(path, local)
                    content = local.read_bytes()
                except Exception:
                    responses.append(FileDownloadResponse(path=path, error="permission_denied"))
                else:
                    responses.append(FileDownloadResponse(path=path, content=content))
        return responses
