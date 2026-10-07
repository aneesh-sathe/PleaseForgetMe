from pathlib import Path

from deepagents.middleware.filesystem import FilesystemMiddleware
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from pfm.agent.sandbox import HarborSandbox
from pfm.fakes import ScriptedChatModel


async def test_execute_combines_output_and_exit_code(local_env) -> None:
    sb = HarborSandbox(local_env, cwd=str(local_env.root))
    result = await sb.aexecute("echo out; echo err >&2; exit 3")
    assert result.exit_code == 3
    assert result.output == "out\nerr\n"


async def test_execute_reports_timeout(local_env) -> None:
    sb = HarborSandbox(local_env, cwd=str(local_env.root))
    result = await sb.aexecute("sleep 5", timeout=1)
    assert result.exit_code == 124
    assert "timed out" in result.output


async def test_upload_and_download_round_trip(local_env) -> None:
    sb = HarborSandbox(local_env, cwd=str(local_env.root))
    target = str(local_env.root / "nested" / "a.txt")
    up = await sb.aupload_files([(target, b"hello"), ("relative.txt", b"x")])
    assert [r.error for r in up] == [None, "invalid_path"]
    down = await sb.adownload_files([target, str(local_env.root / "missing"), str(local_env.root)])
    assert down[0].content == b"hello"
    assert [r.error for r in down] == [None, "file_not_found", "is_directory"]


async def test_filesystem_tools_work_through_sandbox(local_env) -> None:
    root: Path = local_env.root
    path = str(root / "mod.py")
    calls = [
        {"name": "write_file", "args": {"file_path": path, "content": "x = 1\n"}},
        {
            "name": "edit_file",
            "args": {"file_path": path, "old_string": "x = 1", "new_string": "x = 2"},
        },
        {"name": "read_file", "args": {"file_path": path}},
        {
            "name": "execute",
            "args": {
                "command": f'python3 -c \'import runpy; print(runpy.run_path("{path}")["x"])\''
            },
        },
    ]
    model = ScriptedChatModel.from_specs(
        [{"tool_calls": [c]} for c in calls] + [{"content": "done"}]
    )
    fs = FilesystemMiddleware(
        backend=HarborSandbox(local_env, cwd=str(root)),
        tool_token_limit_before_evict=None,
        human_message_token_limit_before_evict=None,
    )
    agent = create_agent(model=model, tools=[], middleware=[fs])
    result = await agent.ainvoke({"messages": [HumanMessage("go")]})
    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert (root / "mod.py").read_text() == "x = 2\n"
    assert "x = 2" in str(tool_msgs[2].content)
    assert str(tool_msgs[3].content).strip().startswith("2")
    assert isinstance(result["messages"][-1], AIMessage)
