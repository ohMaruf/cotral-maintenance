import threading

import pytest

from cotral_maintenance.caches import BudgetExhausted, MetadataCache, UsageLedger, key_id
from cotral_maintenance.errors import ConfigError, NoImageryError
from cotral_maintenance.models import PanoMetadata
from cotral_maintenance.settings import (CLI_DIALECTS, DEFAULT_SETTINGS, MODELS, ROOT, AgentSettings, Paths,
                                         SettingsStore, recommended)


def test_the_catalogue_offers_three_tiers_per_cli_and_recommends_them_by_role():
    for cli in CLI_DIALECTS:
        assert sorted(m.tier for m in MODELS if m.cli == cli) == ["light", "strong", "top"]
    assert [recommended("explorer", c).id for c in CLI_DIALECTS] == ["haiku", "gpt-6-luna", "gemini-4-hydrogen-low"]
    assert [recommended("scorer", c).id for c in CLI_DIALECTS] == ["sonnet", "gpt-6.1-terra", "gemini-4-neon-low"]
    assert [m.id for m in MODELS if m.tier == "top"] == ["opus", "gpt-6.1-sol", "gemini-4-argon-low"]
    assert DEFAULT_SETTINGS == AgentSettings("claude-code", "haiku", "sonnet", 10)


def test_settings_are_validated():
    mixed = AgentSettings("codex", "gpt-6-luna", "gpt-6.1-sol", 30)
    assert mixed.validated() == mixed and mixed.spec("scorer").describe() == {
        "role": "scorer", "dialect": "codex", "model": "gpt-6.1-sol", "effort": "low"}
    for bad, match in ((AgentSettings("llamacpp", "q", "q", 10), "CLI must be one of"),
                       (AgentSettings("codex", "haiku", "gpt-6.1-terra", 10), "does not run on"),
                       (AgentSettings("codex", "gpt-6-luna", "sonnet", 10), "scorer: 'sonnet' does not run on"),
                       (AgentSettings("claude-code", "haiku", "gpt-5", 10), "unknown model")):
        with pytest.raises(ConfigError, match=match):
            bad.validated()
    for turns in (4, 31, 10.5, True):
        with pytest.raises(ConfigError, match="max_turns"):
            AgentSettings("claude-code", "haiku", "sonnet", turns).validated()


def test_the_store_remembers_the_last_settings_and_starts_from_the_defaults(tmp_path):
    store = SettingsStore(tmp_path / "runs" / "settings.json")
    assert store.saved() is None and store.load() == DEFAULT_SETTINGS
    chosen = AgentSettings("codex", "gpt-6-luna", "gpt-6.1-terra", 15)
    store.save(chosen)
    assert SettingsStore(store.path).load() == chosen
    store.path.write_text('{"cli": "codex"}')
    with pytest.raises(ConfigError, match="settings.json"):
        store.load()


def test_the_settings_file_belongs_to_the_run(tmp_path):
    paths = Paths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path / "runs")
    assert paths.settings_file("default") == tmp_path / "runs" / "default" / "settings.json"
    assert paths.settings_file("other") != paths.settings_file("default")


def test_the_old_two_agent_file_is_read(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.path.write_text('{"explorer": {"cli": "codex", "model": "gpt-6-luna"}, '
                          '"scorer": {"cli": "codex", "model": "gpt-6.1-terra"}, "max_turns": 12}')
    assert store.load() == AgentSettings("codex", "gpt-6-luna", "gpt-6.1-terra", 12)
    store.path.write_text('{"explorer": {"cli": "codex", "model": "gpt-6-luna"}, '
                          '"scorer": {"cli": "claude-code", "model": "sonnet"}, "max_turns": 12}')
    assert store.load() == AgentSettings("codex", "gpt-6-luna", "gpt-6.1-terra", 12)
    store.path.write_text('{"explorer": {"cli": "nope", "model": "x"}, "scorer": {"cli": "x", "model": "x"}, '
                          '"max_turns": 12}')
    with pytest.raises(ConfigError, match="CLI must be one of"):
        store.load()


def test_the_cli_flags_change_only_what_they_name(tmp_path):
    from cotral_maintenance.cli import agent_settings, build_parser

    store = SettingsStore(tmp_path / "settings.json")
    store.save(AgentSettings("codex", "gpt-6-luna", "gpt-6.1-terra", 12))

    def parse(*flags):
        return build_parser().parse_args(["run", "--resume", *flags])

    assert parse().run_id == "default" and agent_settings(parse(), store) == store.load()
    assert agent_settings(parse("--scorer", "gpt-6.1-sol"), store) == AgentSettings(
        "codex", "gpt-6-luna", "gpt-6.1-sol", 12)
    assert agent_settings(parse("--cli", "agy"), store) == AgentSettings(
        "agy", "gemini-4-hydrogen-low", "gemini-4-neon-low", 12)
    assert agent_settings(parse("--explorer", "haiku"), store) == AgentSettings("claude-code", "haiku", "sonnet", 12)
    with pytest.raises(ConfigError, match="does not run on"):
        agent_settings(parse("--cli", "codex", "--scorer", "sonnet"), store)
    with pytest.raises(ConfigError, match="max_turns"):
        agent_settings(parse("--max-turns", "99"), store)


def test_ledger_reserves_the_worst_case_and_settles_the_real_cost(tmp_path):
    ledger = UsageLedger(tmp_path / "u.sqlite", {"places": 30})
    k = key_id("secret")
    assert "secret" not in k
    r1 = ledger.reserve(k, {"places": 22})
    with pytest.raises(BudgetExhausted):
        ledger.reserve(k, {"places": 22})
    ledger.settle(r1, {"places": 5})
    assert ledger.used(k)["places"] == 5
    assert ledger.remaining(k)["places"] == 25
    ledger.reserve(k, {"places": 22})


def test_metadata_cache_remembers_misses_and_is_thread_safe(tmp_path):
    calls = []

    def lookup(lat, lon, radius):
        calls.append((lat, lon))
        if lat > 50:
            raise NoImageryError("none")
        return PanoMetadata("p1", lat, lon, "2025-01", "Google")

    cache = MetadataCache(tmp_path / "m.sqlite", lookup)
    threads = [threading.Thread(target=cache.get, args=(41.9, 12.5, 15)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert cache.get(41.9, 12.5, 15).pano_id == "p1"
    assert cache.get(60.0, 12.5, 15) is None and cache.get(60.0, 12.5, 15) is None
    assert calls.count((60.0, 12.5)) == 1


def test_explorer_prompt_ships_with_the_package():
    assert (ROOT / "cotral_maintenance" / "explorer" / "prompt.md").is_file()


def test_explorations_mix_versions_and_scores_dont(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from cotral_maintenance.pipeline import run as R
    from cotral_maintenance.runstore import RunStore

    store = RunStore(tmp_path / "r", create=True)
    store.add_stops([{"stop_id": "f1", "position": 0, "name": "A", "gtfs_lat": 0.0, "gtfs_lon": 0.0,
                      "services": []}, {"stop_id": "f2", "position": 1, "name": "B", "gtfs_lat": 0.0,
                                        "gtfs_lon": 0.0, "services": []}])
    store.stamp["ingest"] = ("old", 1)
    store.put_start({"stop_id": "f1", "source": "gtfs", "lat": 0.0, "lon": 0.0})
    detail = {"phase": "ingest", "ingest_version": 99}
    monkeypatch.setattr(R, "phase_versions", lambda *a: {"ingest": detail, "explore": {"phase": "explore"},
                                                         "score": {"phase": "score"}})
    monkeypatch.setattr(R, "sha256_file", lambda p: "sha")
    paths = SimpleNamespace(gtfs=tmp_path, dataset=SimpleNamespace(identity=lambda: {"name": "t"}))
    req = SimpleNamespace(phases=("ingest",), allow_mixed=False)
    R._stamp_versions(store, 2, req, paths, None, "0.2.0", ["f1", "f2"])
    assert store.stamp["ingest"][1] == 2
    monkeypatch.setattr(R, "scorable", lambda *a: ["f1"])
    monkeypatch.setattr(store, "versions_in", lambda phase, ids=None: {"old": 1})
    score = SimpleNamespace(phases=("score",), allow_mixed=False)
    with pytest.raises(R.MixedVersions, match="score: this code is version"):
        R._stamp_versions(store, 3, score, paths, None, "0.2.0", ["f1", "f2"])
    R._stamp_versions(store, 3, SimpleNamespace(phases=("score",), allow_mixed=True), paths, None, "0.2.0", ["f1", "f2"])
    assert store.stamp["score"][1] == 3
    store.close()
