"""F8: the built bundles are complete, host-correct, and their MCP server boots over stdio."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("dist")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build-plugin.py"),
                    "--host", "all", "--dist-dir", str(out)],
                   check=True, capture_output=True, text=True)
    return out


def _plugin(dist, host):
    return dist / host / "plugins" / "slr-search-agents"


def test_host_specific_layout(dist):
    claude, codex = _plugin(dist, "claude"), _plugin(dist, "codex")
    assert (claude / "commands" / "search.md").is_file()
    assert not (codex / "commands").exists()                    # codex ships without commands
    for plugin in (claude, codex):
        assert (plugin / ".mcp.json").is_file()
        assert (plugin / "shared" / "scripts" / "_vendor" / "pypdf" / "__init__.py").is_file()
        assert len(list((plugin / "agents").glob("*.md"))) == 6
    assert (dist / "claude" / ".claude-plugin" / "marketplace.json").is_file()
    assert (dist / "codex" / ".agents" / "plugins" / "marketplace.json").is_file()
    assert (claude / ".claude-plugin" / "plugin.json").is_file()
    assert (codex / ".codex-plugin" / "plugin.json").is_file()


def test_vendored_core_present_and_importable_in_both_bundles(dist):
    core_files = {"__init__.py", "artifacts.py", "contracts.py", "event_log.py", "gate.py",
                  "graph_check.py", "graphs.py", "handoff.py", "locators.py", "paths.py",
                  "state.py", "VENDORED.md"}
    for host in ("claude", "codex"):
        core_dir = _plugin(dist, host) / "shared" / "scripts" / "core"
        assert core_dir.is_dir()
        assert core_files <= {p.name for p in core_dir.iterdir()}

        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "from core import artifacts, contracts, event_log, gate, graph_check, graphs, "
            "handoff, locators, paths, state\n"
        ) % str(core_dir.parent)
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        assert result.returncode == 0, f"{host}: shared/scripts/core not importable: {result.stderr}"


def test_adapters_rendered_no_placeholders(dist):
    for host in ("claude", "codex"):
        plugin = _plugin(dist, host)
        rendered = [plugin / "skills" / "sr-orchestrate-search" / "SKILL.md"]
        rendered += list((plugin / "commands").glob("*.md")) if host == "claude" else []
        for path in rendered:
            text = path.read_text(encoding="utf-8")
            assert "{{HOST_ADAPTER}}" not in text, path
            assert f"BEGIN HOST ADAPTER: {host.upper()}" in text, path
        assert not (plugin / "skills" / "sr-orchestrate-search" / "adapters").exists()


def test_claude_agents_have_models_baked(dist):
    for path in (_plugin(dist, "claude") / "agents").glob("*.md"):
        head = path.read_text(encoding="utf-8").split("---")[1]
        assert "model:" in head, f"{path.name} missing baked model"


def test_graph_check_passes_on_both_bundles(dist):
    sys.path.insert(0, str(ROOT / "shared" / "scripts"))
    from core import contracts, graph_check, graphs
    from mcp import search_server
    contracts.load_contracts()
    manifest = graphs.load("search")
    for host in ("claude", "codex"):
        problems = graph_check.check(manifest,
                                     registered_contracts=contracts.registered_names(),
                                     mcp_tools=search_server.tool_names(),
                                     plugin_root=_plugin(dist, host))
        assert problems == [], f"{host}: {problems}"


def test_mcp_server_boots_from_bundle(dist, sragents_tmp):
    for host in ("claude", "codex"):
        server = _plugin(dist, host) / "shared" / "scripts" / "mcp" / "search_server.py"
        proc = subprocess.Popen([sys.executable, str(server)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        try:
            def rpc(payload):
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
                return json.loads(proc.stdout.readline())

            init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            assert init["result"]["serverInfo"]["name"] == "sr-search"
            tools = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            assert len(tools["result"]["tools"]) == 39
            call = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                "name": "search_front_door",
                "arguments": {"payload": {"task_id": "t-f8",
                                          "questions": [{"id": "q1", "text": "test?"}]}}}})
            body = json.loads(call["result"]["content"][0]["text"])
            assert body["task_id"] == "t-f8"
            assert body["ref"].startswith("artifact://")
        finally:
            proc.stdin.close()
            proc.terminate()
            proc.wait(timeout=10)
