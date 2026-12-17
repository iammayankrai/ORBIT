import json

import pytest

from app.services import arena as arena_mod
from app.services.arena import Arena, ArenaError, Contestant, check_numbers, parse_models
from app.services.arena_store import ArenaStore
from app.services.providers.base import AIProvider, ProviderError, build_prompt


class Fake(AIProvider):
    def __init__(self, text=None, fail=False):
        self.text, self.fail, self.prompts = text, fail, []

    def explain(self, *, intent, question, context):
        self.prompts.append(build_prompt(question, context))
        if self.fail:
            raise ProviderError("down")
        return self.text


def _arena(*specs, ratings=None):
    """specs: (id, text | None for a failing model)."""
    contestants = []
    for cid, text in specs:
        c = Contestant(id=cid, provider="template", model=cid, label=cid.upper())
        c._instance = Fake(text, fail=text is None)
        contestants.append(c)
    return Arena(contestants, ratings)


BUILT = {"intent": "decline_reason", "context": {"change_pct": 17.045, "prior_value": 9.67, "current_value": 11.3, "share": 0.075}, "metrics": [{"label": "Sales, Jan 2025 – Dec 2025", "value": "₹11.3 Cr"}], "basis": "b"}


def test_parse_models():
    got = parse_models("gemini:gemini-1.5-flash, anthropic:claude-opus-5-5=Opus ,bogus:x,openai:,gemini:gemini-1.5-flash", True)
    assert [(c.id, c.label) for c in got] == [
        ("gemini:gemini-1.5-flash", "gemini-1.5-flash"),
        ("anthropic:claude-opus-5-5", "Opus"),
        ("template", "Orbit template (no AI)"),
    ]
    assert parse_models("", False) == []


def test_number_check():
    ctx, metrics = BUILT["context"], BUILT["metrics"]
    ok = check_numbers("Sales grew 17% (17.0%), from ₹9.67 Cr to ₹11.3 Cr in 2025; the top 3 hold 7.5%.", ctx, metrics)
    assert ok == {"checked": 6, "unknown": [], "grounded": True}
    bad = check_numbers("Sales grew 18.2% to ₹11.3 Cr, about 1,200 orders.", ctx, metrics)
    assert bad["unknown"] == ["18.2", "1200"] and bad["grounded"] is False
    assert check_numbers("Down 5.6%.", {"change": -5.6}, [])["grounded"] is True


def test_battle_is_blind_and_both_models_get_the_same_prompt():
    arena = _arena(("x", "Sales grew 17%."), ("y", "Sales rose 99%."))
    battle = arena.battle(BUILT, "Why did sales change?")
    # Everything shown before the vote, minus the random id.
    text = json.dumps({k: v for k, v in battle.items() if k != "battle_id"})
    assert '"X"' not in text and '"Y"' not in text and "latency" not in text and "check" not in text and "label\": \"X" not in text
    assert {battle["a"]["text"], battle["b"]["text"]} == {"Sales grew 17%.", "Sales rose 99%."}
    x, y = (arena.contestants[k]._instance.prompts for k in ("x", "y"))
    assert x == y and len(x) == 1


def test_vote_reveals_updates_ratings_and_is_single_use():
    arena = _arena(("x", "Sales grew 17%."), ("y", "Sales rose 99%."))
    battle = arena.battle(BUILT, "q")
    side_of_x = "a" if battle["a"]["text"] == "Sales grew 17%." else "b"
    result = arena.vote(battle["battle_id"], side_of_x)
    assert result["reveal"][side_of_x]["label"] == "X"
    assert result["reveal"][side_of_x]["check"]["grounded"] is True
    other = "b" if side_of_x == "a" else "a"
    assert result["reveal"][other]["check"]["unknown"] == ["99"]
    board = {c["id"]: c for c in result["leaderboard"]}
    assert (board["x"]["rating"], board["y"]["rating"]) == (1012, 988)
    assert (board["x"]["wins"], board["y"]["losses"], board["x"]["win_pct"], board["y"]["grounded_pct"]) == (1, 1, 100.0, 0.0)
    assert result["leaderboard"][0]["id"] == "x" and result["votes"] == 1
    with pytest.raises(ArenaError) as again:
        arena.vote(battle["battle_id"], "a")
    assert again.value.status_code == 410


def test_ties_and_both_bad():
    arena = _arena(("x", "one"), ("y", "two"))
    arena.vote(arena.battle(BUILT, "q")["battle_id"], "tie")
    result = arena.vote(arena.battle(BUILT, "q")["battle_id"], "both_bad")
    for c in result["leaderboard"]:
        assert (c["rating"], c["ties"], c["both_bad"], c["battles"], c["win_pct"]) == (1000, 1, 1, 2, 50.0)
    with pytest.raises(ArenaError):
        arena.vote("nope", "a")
    with pytest.raises(ArenaError):
        arena.vote(arena.battle(BUILT, "q")["battle_id"], "c")


def test_a_failing_model_is_replaced_never_faked():
    arena = _arena(("down", None), ("x", "one"), ("y", "two"))
    for _ in range(4):
        battle = arena.battle(BUILT, "q")
        assert {battle["a"]["text"], battle["b"]["text"]} == {"one", "two"}
    assert arena.contestants["down"].errors >= 1 and arena.contestants["down"].battles == 0

    with pytest.raises(ArenaError) as failed:
        _arena(("down", None), ("x", "one")).battle(BUILT, "q")
    assert failed.value.status_code == 502
    with pytest.raises(ArenaError) as lonely:
        _arena(("x", "one")).battle(BUILT, "q")
    assert lonely.value.status_code == 503


def test_leaderboard_survives_a_restart(tmp_path):
    path = tmp_path / "state" / "arena.sqlite3"
    models = (("x", "Sales grew 17%."), ("y", "Sales rose 99%."))

    arena = _arena(*models, ratings=ArenaStore(path))
    battle = arena.battle(BUILT, "q")
    arena.vote(battle["battle_id"], "a" if battle["a"]["text"] == "Sales grew 17%." else "b")
    arena.vote(arena.battle(BUILT, "q")["battle_id"], "tie")
    before = arena.status()
    assert before["votes"] == 2 and before["leaderboard"][0]["id"] == "x"

    # A new process: same file, fresh objects.
    restarted = _arena(*models, ratings=ArenaStore(path))
    assert restarted.status() == before
    x = restarted.contestants["x"]
    assert (x.wins, x.ties, x.battles, x.answers) == (1, 1, 2, 2) and isinstance(x.battles, int)
    assert x.rating == arena.contestants["x"].rating

    # A model dropped from the configuration is ignored, a new one starts
    # fresh, and the dropped one's record is still there if it comes back.
    changed = _arena(("x", "one"), ("z", "two"), ratings=ArenaStore(path))
    board = {c["id"]: c for c in changed.status()["leaderboard"]}
    assert set(board) == {"x", "z"} and board["z"]["rating"] == 1000 and board["z"]["battles"] == 0
    assert _arena(*models, ratings=ArenaStore(path)).contestants["y"].losses == 1


def test_a_failing_models_errors_are_saved(tmp_path):
    path = tmp_path / "arena.sqlite3"
    # With only two models both are always asked, so the failure is certain.
    with pytest.raises(ArenaError):
        _arena(("down", None), ("x", "one"), ratings=ArenaStore(path)).battle(BUILT, "q")
    assert _arena(("down", None), ("x", "one"), ratings=ArenaStore(path)).contestants["down"].errors == 1


def test_arena_works_in_memory_when_ratings_cannot_be_saved(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x")
    ratings = ArenaStore(blocker / "arena.sqlite3")
    assert ratings.enabled is False and ratings.load() == ({}, 0)
    arena = _arena(("x", "one"), ("y", "two"), ratings=ratings)
    assert arena.vote(arena.battle(BUILT, "q")["battle_id"], "tie")["votes"] == 1


def test_api_flow(client, monkeypatch):
    # Out of the box only the template is configured: the arena is off.
    assert client.get("/api/arena").json()["enabled"] is False
    assert client.post("/api/arena/battle", data={"use_sample": "true", "question": "Which region performs best?"}).status_code == 503

    monkeypatch.setattr(arena_mod.arena, "contestants", _arena(("x", "North leads."), ("y", "North is best.")).contestants)
    assert client.get("/api/arena").json()["enabled"] is True
    res = client.post("/api/arena/battle", data={"use_sample": "true", "sample_id": "sales", "question": "Which region performs best?"})
    assert res.status_code == 200, res.text
    battle = res.json()
    assert battle["metrics"] and {battle["a"]["text"], battle["b"]["text"]} == {"North leads.", "North is best."}
    voted = client.post("/api/arena/vote", data={"battle_id": battle["battle_id"], "choice": "a"}).json()
    assert voted["reveal"]["a"]["label"] in ("X", "Y") and len(voted["leaderboard"]) == 2
    assert client.post("/api/arena/vote", data={"battle_id": battle["battle_id"], "choice": "a"}).status_code == 410


def test_claude_provider_is_strict(monkeypatch):
    import anthropic
    from types import SimpleNamespace

    from app.services.providers.anthropic_provider import AnthropicProvider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    provider = AnthropicProvider("claude-opus-5-5")
    sent = {}

    def reply(stop_reason, blocks):
        def create(**kwargs):
            sent.update(kwargs)
            return SimpleNamespace(stop_reason=stop_reason, content=blocks)

        return create

    text = SimpleNamespace(type="text", text=" Sales grew 17%. ")
    thinking = SimpleNamespace(type="thinking", thinking="")
    monkeypatch.setattr(provider._client.messages, "create", reply("end_turn", [thinking, text]))
    assert provider.explain(intent="i", question="q", context={"a": 1}) == "Sales grew 17%."
    assert sent["model"] == "claude-opus-5-5" and set(sent) == {"model", "max_tokens", "messages"}

    monkeypatch.setattr(provider._client.messages, "create", reply("refusal", []))
    with pytest.raises(ProviderError):
        provider.explain(intent="i", question="q", context={})

    def unreachable(**kwargs):
        raise anthropic.APIConnectionError(request=None)

    monkeypatch.setattr(provider._client.messages, "create", unreachable)
    with pytest.raises(ProviderError):
        provider.explain(intent="i", question="q", context={})


def test_live_mode_picks_its_provider_and_falls_back_to_the_template(monkeypatch):
    from app.config import settings
    from app.services import ai_service, providers

    for name, value in {"AI_MODE": "demo", "AI_PROVIDER": "gemini", "AI_MODEL": "", "GEMINI_API_KEY": "", "ANTHROPIC_API_KEY": ""}.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert providers.live() is None and not settings.is_live_ai
    monkeypatch.setattr(settings, "AI_MODE", "live")
    assert providers.live() is None  # live, but no key
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    assert providers.live() == ("gemini", settings.GEMINI_MODEL) and settings.is_live_ai

    monkeypatch.setattr(settings, "AI_PROVIDER", "anthropic")
    assert providers.live() is None
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "k")
    assert providers.live() is None  # no model named
    monkeypatch.setattr(settings, "AI_MODEL", "claude-opus-5-5")
    assert providers.live() == ("anthropic", "claude-opus-5-5")
    monkeypatch.setattr(settings, "AI_PROVIDER", "nonsense")
    assert providers.live() is None
    with pytest.raises(ValueError):
        providers.create("nonsense")

    # A live provider that cannot answer never breaks Ask AI.
    monkeypatch.setattr(ai_service, "_get_provider", lambda: Fake(fail=True))
    built = {"intent": "fallback", "context": {"rows": 10, "columns": 2, "span_label": None, "measures": [], "dimensions": []}, "metrics": [], "chart": None, "recommendation": None, "basis": "b"}
    assert ai_service.answer(built, "anything")["answer"]
