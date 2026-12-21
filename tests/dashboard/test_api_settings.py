from cotral_maintenance.explorer import agent
from cotral_maintenance.explorer.agent import CliStatus
from cotral_maintenance.settings import DEFAULT_SETTINGS

from .conftest import wait_for

GEMINI = {"cli": "agy", "explorer_model": "gemini-4-hydrogen-low", "scorer_model": "gemini-4-neon-low",
          "max_turns": 20}


def test_a_fresh_install_shows_the_defaults_and_the_catalogue(view_client):
    view = view_client.get("/api/settings").json()
    assert view["configured"] is False and view["live"] is False
    assert view["current"] == view["defaults"] == DEFAULT_SETTINGS.to_json()
    turns = view["turns"]
    assert {k: turns[k] for k in ("min", "max", "default", "search_limit_m")} == {
        "min": 5, "max": 30, "default": 10, "search_limit_m": 600}
    assert list(turns["reach_m"]) == [str(n) for n in range(5, 31)]
    assert turns["reach_m"]["5"] == 100 and turns["reach_m"]["10"] == 220 and turns["reach_m"]["30"] == 600
    assert list(turns["reach_m"].values()) == sorted(turns["reach_m"].values())
    assert [c["label"] for c in view["clis"]] == ["Claude, via Claude Code", "ChatGPT, via Codex",
                                                   "Gemini, via Antigravity"]
    recommended = {role: [m["id"] for m in view["models"] if role in m["recommended_for"]]
                   for role in ("explorer", "scorer")}
    tiers = {m["id"]: m["tier"] for m in view["models"]}
    assert [i for i, t in tiers.items() if t == "top"] == ["opus", "gpt-6.1-sol", "gemini-4-argon-low"]
    assert not any(m["recommended_for"] for m in view["models"] if m["tier"] == "top")
    assert recommended == {"explorer": ["haiku", "gpt-6-luna", "gemini-4-hydrogen-low"],
                           "scorer": ["sonnet", "gpt-6.1-terra", "gemini-4-neon-low"]}


def test_put_saves_the_settings_as_the_last_used(view_client, settings_store):
    view = view_client.put("/api/settings", json=GEMINI).json()
    assert view["configured"] is True and view["current"] == GEMINI
    assert settings_store.load().to_json() == GEMINI
    assert view_client.get("/api/settings").json()["current"] == GEMINI


def test_put_refuses_what_the_catalogue_does_not_offer(view_client, settings_store):
    for body, words in (({**GEMINI, "max_turns": 31}, "max_turns"),
                        ({**GEMINI, "cli": "codex"}, "does not run on codex"),
                        ({**GEMINI, "scorer_model": "gpt-5"}, "unknown model"),
                        ({**GEMINI, "scorer_model": "sonnet"}, "scorer: 'sonnet' does not run on agy")):
        response = view_client.put("/api/settings", json=body)
        assert response.status_code == 422 and words in response.json()["detail"]
    assert view_client.put("/api/settings", json={**GEMINI, "cli": "x"}).status_code == 422
    assert settings_store.saved() is None


def test_a_change_mid_run_applies_to_the_next_stops(router_client, router_service, gate):
    router_client.post("/api/queue", json={"text": "s0", "again": False})
    router_client.post("/api/control/resume")
    wait_for(lambda: [r["stop_id"] for r in router_client.get("/api/running").json()] == ["s0"])
    view = router_client.put("/api/settings", json=GEMINI).json()
    assert view["live"] is True and view["current"] == GEMINI and view["running_with_other_settings"] == 1
    assert router_service.router.agents.to_json() == GEMINI
    assert router_client.get("/api/running").json()[0]["agents"] == DEFAULT_SETTINGS.to_json()
    gate.set()
    wait_for(lambda: router_client.get("/api/running").json() == [])
    assert router_client.get("/api/settings").json()["running_with_other_settings"] == 0


def test_cli_status_is_cached_until_refreshed(view_client, monkeypatch):
    calls = []

    def statuses():
        calls.append(1)
        return [CliStatus("claude-code", True, True, "logged in (claude.ai)"),
                CliStatus("codex", True, False, "Not logged in"),
                CliStatus("agy", False, None, "Antigravity is not installed")]
    monkeypatch.setattr("cotral_dashboard.service.cli_statuses", statuses)
    first = view_client.get("/api/settings/clis").json()
    assert [(s["cli"], s["installed"], s["logged_in"]) for s in first] == [
        ("claude-code", True, True), ("codex", True, False), ("agy", False, None)]
    assert view_client.get("/api/settings/clis").json() == first and len(calls) == 1
    view_client.get("/api/settings/clis", params={"refresh": True})
    assert len(calls) == 2


def test_the_login_checks_read_each_cli(monkeypatch):
    import subprocess

    outputs = {"claude": '{"loggedIn": false}', "codex": "Not logged in",
               "agy": "Fetching available models...\ngemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\n"}

    def run(argv, **kwargs):
        name = argv[0].rsplit("/", 1)[-1]
        return subprocess.CompletedProcess(argv, 1 if name == "codex" else 0, outputs[name], "")
    monkeypatch.setattr(agent.subprocess, "run", run)
    monkeypatch.setattr(agent.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(agent, "agy_binary", lambda: "/bin/agy")
    claude, codex, agy = agent.cli_statuses()
    assert (claude.logged_in, codex.logged_in, agy.logged_in) == (False, False, True)
    assert agy.models == ["gemini-4-hydrogen-low"]


def test_the_view_names_the_extension_folder(view_client):
    from cotral_dashboard.config import REPO_ROOT

    folder = view_client.get("/api/settings").json()["extension_dir"]
    assert folder == str(REPO_ROOT / "capture-extension" / "dist")
