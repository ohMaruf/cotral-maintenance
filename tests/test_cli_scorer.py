import io
import json
import subprocess

import pytest
from PIL import Image

from cotral_maintenance.explorer import agent
from cotral_maintenance.explorer.agent import CodexClient
from cotral_maintenance.pipeline import score as score_module
from cotral_maintenance.scorer import questions as Q
from cotral_maintenance.scorer.backends import ScorerError
from cotral_maintenance.scorer.cli import CliScorer, answer, parse, prompt
from cotral_maintenance.settings import Paths, load_profile

STOP = Q.questions(lamp=False)
LAMP = Q.questions(others=False)
STATE = Q.state("LATINA | Via Roma", "cotral_sign", ["Photo 1: close view"])


def photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), "grey").save(out, format="JPEG")
    return out.getvalue()


class Client:
    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.fatal = None
        self.seen = []

    def complete(self, messages, tools, slot, seed, template=None):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, tuple):
            return reply
        return 200, {"choices": [{"message": {"content": reply}}]}, 1.0


def test_the_prompt_asks_every_question_with_its_options_and_a_json_reply():
    text = prompt(STOP, STATE)
    assert '"stop_name": "LATINA | Via Roma"' in text
    for q in STOP:
        assert f"{q.name}: {q.instructions}" in text
    assert "  0 — Broken, damaged so that it cannot be used" in text and "  unknown — cannot be determined" in text
    assert '"has_shelter": "yes|no|unknown"' in text and '"shelter": "0|1|2|3|4|unknown"' in text
    assert "  yes — a street lamp is near the stop" in prompt(LAMP, STATE)


def test_replies_are_read_leniently_but_only_listed_options_count():
    reply = ('Here you go:\n```json\n{"has_shelter": "No", "shelter": "unknown", "has_seating": false, '
             '"seating": "unknown", "waiting_area": 3, "accessibility": "2 — partial", "stop_visible": "yes"}\n```')
    assert parse(STOP, reply) == {"has_shelter": "no", "shelter": "unknown", "has_seating": "no",
                                  "seating": "unknown", "waiting_area": "3", "accessibility": "2",
                                  "stop_visible": "yes"}
    with pytest.raises(ScorerError, match="waiting_area"):
        parse(STOP, reply.replace('"waiting_area": 3', '"waiting_area": 7'))
    with pytest.raises(ScorerError, match="no JSON"):
        parse(STOP, "I cannot tell.")


def test_discrete_answers_keep_the_stored_value_shape():
    by_name = {q.name: q for q in Q.questions()}
    yes, no, unsure = (answer(by_name["has_lamp"], c) for c in ("yes", "no", "unknown"))
    assert (yes["type"], yes["noul"], no["noul"], unsure["noul"]) == ("noul", 1.0, 0.0, 0.5)
    assert unsure["abstained"] and not yes["abstained"]
    good = answer(by_name["waiting_area"], "4")
    assert good["score"] == 4.0 and good["probabilities"]["4"] == 1.0 and good["confidence"] == 1.0
    v = Q.values({"has_shelter": answer(by_name["has_shelter"], "yes"), "shelter": answer(by_name["shelter"], "1"),
                  "has_seating": answer(by_name["has_seating"], "no"),
                  "seating": answer(by_name["seating"], "unknown"),
                  "waiting_area": good, "accessibility": answer(by_name["accessibility"], "unknown"),
                  "has_lamp": yes, "stop_visible": answer(by_name["stop_visible"], "yes")})
    assert (v["has_shelter"], v["shelter"], v["has_seating"], v["seating"]) == (1.0, 0.25, 0.0, None)
    assert v["accessibility"] is None and v["condition"] == pytest.approx((0.25 + 1.0) / 2)


def test_the_scorer_sends_the_photos_in_order_and_retries_a_bad_reply():
    good = json.dumps({"has_lamp": "yes"})
    client = Client((0, "claude -p failed", 2.0), "not json", good)
    answers = CliScorer(client, {"model": "sonnet"}).answer(LAMP, STATE, [photo(), photo()])
    assert answers["has_lamp"]["noul"] == 1.0 and answers["has_lamp"]["reply"] == "yes" and len(client.seen) == 3
    system, user = client.seen[0]
    assert system["role"] == "system"
    kinds = [p["type"] if p["type"] == "image_url" else p["text"][:8] for p in user["content"]]
    assert kinds == ["PHOTO 1:", "image_url", "PHOTO 2:", "image_url", "State: {"]


def test_the_scorer_gives_up_after_three_bad_replies_or_on_a_spent_subscription():
    with pytest.raises(ScorerError, match="is not one of"):
        CliScorer(Client(*['{"has_lamp": "maybe"}'] * 3), {}).answer(LAMP, STATE, [photo()])
    spent = Client()
    spent.fatal = "claude: You've hit your usage limit"
    with pytest.raises(ScorerError, match="usage limit"):
        CliScorer(spent, {}).answer(LAMP, STATE, [photo()])
    with pytest.raises(ScorerError, match="at most 2"):
        CliScorer(Client(), {}).answer(LAMP, STATE, [photo()] * 3)


def test_subscription_profiles_score_one_tier_above_their_explorer():
    paths = Paths.from_env()
    expected = {"claude-haiku": ("claude-code", "sonnet"), "claude-sonnet": ("claude-code", "sonnet"),
                "gemini-hydrogen": ("agy", "gemini-4-neon-low"), "codex-luna": ("codex", "gpt-5.6-terra")}
    for name, (dialect, model) in expected.items():
        scorer = load_profile(paths, name).scorer
        assert (scorer.dialect, scorer.model, scorer.server.kind) == (dialect, model, "none")


def test_the_codex_scorer_runs_terra_at_low_effort_through_the_explorer_client(monkeypatch):
    seen = {}

    def run(command, input, **kwargs):
        seen["command"], seen["input"] = command, input
        reply = json.dumps({"has_lamp": "no"})
        return subprocess.CompletedProcess(command, 0, "\n".join(json.dumps(e) for e in (
            {"type": "item.completed", "item": {"type": "agent_message", "text": reply}},
            {"type": "turn.completed"})), "")

    monkeypatch.setattr(agent.subprocess, "run", run)
    monkeypatch.setattr(score_module, "cli_version", lambda dialect: "codex-cli 0.170.0")
    scorer = score_module.make_scorer(load_profile(Paths.from_env(), "codex-luna").scorer, Paths.from_env())
    assert isinstance(scorer, CliScorer) and isinstance(scorer.client, CodexClient)
    assert scorer.describe()["model"] == "gpt-5.6-terra" and scorer.describe()["effort"] == "low"
    answers = scorer.answer(LAMP, STATE, [photo()])
    assert answers["has_lamp"]["noul"] == 0.0
    command = seen["command"]
    assert command[command.index("-m") + 1] == "gpt-5.6-terra" and 'model_reasoning_effort="low"' in command
    assert sum(a.startswith("--image=") for a in command) == 1 and "has_lamp:" in seen["input"]


def test_the_cli_prompt_is_part_of_the_score_version(monkeypatch):
    from cotral_maintenance import versions as V
    from cotral_maintenance.scorer import cli

    sonnet = load_profile(Paths.from_env(), "claude-haiku").scorer.describe()
    imajev = load_profile(Paths.from_env(), "local-smoke").scorer.describe()
    before = V.fingerprint(V.score_detail(sonnet)), V.fingerprint(V.score_detail(imajev))
    monkeypatch.setattr(cli, "INSTRUCTIONS", cli.INSTRUCTIONS + " Be brief.")
    assert "cli_prompt_sha256" not in V.score_detail(imajev)
    assert V.fingerprint(V.score_detail(sonnet)) != before[0]
    assert V.fingerprint(V.score_detail(imajev)) == before[1]


def test_scores_of_another_version_are_scored_again(tmp_path):
    from cotral_maintenance.runstore import SCORE_COLUMNS, RunStore

    store = RunStore(tmp_path / "r", create=True)
    store.add_stops([{"stop_id": s, "position": i, "name": s, "gtfs_lat": 0.0, "gtfs_lon": 0.0, "services": []}
                     for i, s in enumerate(("f1", "f2", "f3", "f4"))])
    with store.transaction() as c:
        for s in ("f1", "f2", "f3", "f4"):
            c.execute("INSERT INTO explorations (stop_id, status, stop_photos, explorer, harness, billed_static, "
                      "billed_tiles, turns, seconds, started_at, finished_at, record) "
                      "VALUES (?, 'found', '[\"a\"]', '{}', '{}', 0, 0, 0, 0, '', '', '{}')", (s,))
    for s, version in (("f1", "old"), ("f2", "new"), ("f3", None)):
        store.put_score({"stop_id": s, "photos": [], "scorer": {}, **{k: None for k in SCORE_COLUMNS},
                         "answers": {}, "seconds": 1.0, "version": version, "invocation": 1})
    assert score_module.scorable(store, ["f1", "f2", "f3", "f4"], "new") == ["f1", "f4"]
    store.close()
