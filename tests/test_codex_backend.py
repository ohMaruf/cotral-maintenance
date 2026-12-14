import json
import subprocess
from pathlib import Path

from cotral_maintenance.explorer import agent
from cotral_maintenance.explorer.agent import CodexBackend, CodexClient

URL = "http://127.0.0.1:5555/mcp"


def events(*entries: dict) -> str:
    return "\n".join(json.dumps(e) for e in entries) + "\n"


def test_the_explorer_runs_codex_exec_with_the_prompt_as_instructions_and_the_harness_as_its_only_server(tmp_path):
    command, cwd = CodexBackend().prepare("gpt-6-luna", "You are a surveyor.", "Find bus stop f1.", URL, 12,
                                          tmp_path, Path("/elsewhere"))
    assert command[:3] == ["codex", "exec", "--json"] and "--ignore-user-config" in command and cwd == tmp_path
    assert command[command.index("-m") + 1] == "gpt-6-luna" and command[-1] == "Find bus stop f1."
    settings = [command[i + 1] for i, a in enumerate(command) if a == "-c"]
    assert f'mcp_servers.explorer.url="{URL}"' in settings
    assert 'developer_instructions="You are a surveyor."' in settings
    assert "mcp_servers.explorer.tool_timeout_sec=900" in settings


def test_codex_events_become_transcript_lines():
    b = CodexBackend()
    call = {"type": "item.started", "item": {"id": "1", "type": "mcp_tool_call", "server": "explorer", "tool": "sweep",
                                             "arguments": {"at_m": 30}, "status": "in_progress"}}
    said = {"type": "item.completed", "item": {"id": "2", "type": "agent_message", "text": "Blue panel at +30 m."}}
    thought = {"type": "item.completed", "item": {"id": "3", "type": "reasoning", "text": "Look ahead."}}
    other = {"type": "item.started", "item": {"id": "4", "type": "mcp_tool_call", "server": "pycharm", "tool": "x"}}
    assert b.lines(call, 3) == [{"turn": 3, "finish": "tool_calls",
                                 "tool_calls": [{"name": "sweep", "arguments": '{"at_m": 30}'}]}]
    assert b.lines(said, 3) == [{"turn": 3, "finish": "stop", "content": "Blue panel at +30 m."}]
    assert b.lines(thought, 3)[0]["reasoning"] == "Look ahead."
    assert b.lines(other, 3) == [] and b.lines({"type": "turn.started"}, 3) == []


def test_a_finished_turn_is_success_and_a_failed_one_says_why():
    b = CodexBackend()
    assert b.is_result({"type": "turn.completed", "usage": {}}) and b.failure({"type": "turn.completed"}) is None
    failed = {"type": "turn.failed", "error": {"message": "You've hit your usage limit."}}
    assert b.is_result(failed) and b.failure(failed) == "You've hit your usage limit."
    assert b.failure(None) == "no result"


def test_the_vision_client_attaches_each_image_and_reads_the_last_message(monkeypatch):
    seen = {}

    def run(command, input, **kwargs):
        seen["command"], seen["input"] = command, input
        seen["images"] = [Path(a.split("=", 1)[1]).is_file() for a in command if a.startswith("--image=")]
        return subprocess.CompletedProcess(command, 0, events(
            {"type": "thread.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": '{"signs": []}'}},
            {"type": "turn.completed"}), "")

    monkeypatch.setattr(agent.subprocess, "run", run)
    client = CodexClient("gpt-6-luna")
    pixel = "data:image/jpeg;base64,/9j/"
    status, data, _ = client.complete([{"role": "system", "content": "Find signs."},
                                       {"role": "user", "content": [{"type": "text", "text": "REFERENCE"},
                                                                    {"type": "image_url", "image_url": {"url": pixel}},
                                                                    {"type": "text", "text": "PHOTO"},
                                                                    {"type": "image_url", "image_url": {"url": pixel}}]}],
                                      [], None, 0)
    client.close()
    assert status == 200 and data["choices"][0]["message"]["content"] == '{"signs": []}'
    assert seen["images"] == [True, True] and seen["input"] == "REFERENCE\n[image 1]\nPHOTO\n[image 2]"
    assert 'developer_instructions="Find signs."' in seen["command"]


def test_a_usage_limit_stops_the_vision_client_for_good(monkeypatch):
    calls = []

    def run(command, input, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, events(
            {"type": "turn.failed", "error": {"message": "You've hit your usage limit. Try again at Dec 19th."}}), "")

    monkeypatch.setattr(agent.subprocess, "run", run)
    client = CodexClient("gpt-6-luna")
    first = client.complete([{"role": "user", "content": "hi"}], [], None, 0)
    second = client.complete([{"role": "user", "content": "hi"}], [], None, 0)
    client.close()
    assert first[0] == 0 and "usage limit" in first[1] and second[1] == client.fatal and len(calls) == 1


def test_claude_code_waits_15_minutes_for_a_silent_tool_call(tmp_path):
    from cotral_maintenance.explorer.agent import ClaudeCodeBackend
    ClaudeCodeBackend().prepare("haiku", "prompt", "task", URL, 12, tmp_path, tmp_path)
    config = json.loads((tmp_path / "mcp.json").read_text())
    assert config["mcpServers"]["explorer"]["timeout"] == 900_000
