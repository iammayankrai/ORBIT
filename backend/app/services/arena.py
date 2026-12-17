"""Model arena: two models answer the same question from the same numbers,
unlabelled; the visitor votes; a leaderboard builds up.

Orbit computes every number itself and a model only phrases the
explanation, so the arena compares exactly that - how well each model
explains identical, already-computed facts. Because the facts are known,
each answer is also checked automatically: any number it mentions that is
not in the data it was given is flagged.

Open battles are in memory and per process: a restart ends them. Ratings
and vote counts are also written to disk (`arena_store`), so the
leaderboard carries on where it left off.
"""

from __future__ import annotations

import json
import os
import random
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.arena_store import STATS, ArenaStore
from app.services.providers.base import AIProvider, ProviderError
from app.services.providers.demo_provider import DemoProvider

START_RATING = 1000.0
K_FACTOR = 24.0
BATTLE_TTL_SECONDS = 3600
MAX_OPEN_BATTLES = 500
CHOICES = ("a", "b", "tie", "both_bad")
TEMPLATE_ID = "template"


class ArenaError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class Contestant:
    id: str
    provider: str  # gemini | anthropic | openai | template
    model: str
    label: str
    rating: float = START_RATING
    battles: int = 0
    wins: int = 0
    losses: int = 0
    ties: int = 0
    both_bad: int = 0
    answers: int = 0
    grounded: int = 0
    latency_ms: float = 0.0
    errors: int = 0
    _instance: AIProvider | None = field(default=None, repr=False)

    def available(self) -> bool:
        if self.provider == "template":
            return True
        if self.provider == "gemini":
            return bool(settings.GEMINI_API_KEY)
        if self.provider == "anthropic":
            return bool(settings.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_AUTH_TOKEN"))
        # An OpenAI-compatible server may be a local one that needs no key.
        return bool(settings.OPENAI_API_KEY) or "api.openai.com" not in settings.OPENAI_BASE_URL

    def instance(self) -> AIProvider:
        if self._instance is None:
            # Imported lazily so a provider's SDK is only needed when used.
            if self.provider == "template":
                self._instance = DemoProvider()
            elif self.provider == "gemini":
                from app.services.providers.gemini_provider import GeminiProvider

                self._instance = GeminiProvider(model=self.model, strict=True)
            elif self.provider == "anthropic":
                from app.services.providers.anthropic_provider import AnthropicProvider

                self._instance = AnthropicProvider(self.model)
            else:
                from app.services.providers.openai_compatible_provider import OpenAICompatibleProvider

                self._instance = OpenAICompatibleProvider(self.model)
        return self._instance

    def public(self) -> dict[str, Any]:
        decided = self.wins + self.losses + self.ties
        return {
            "id": self.id,
            "label": self.label,
            "provider": self.provider,
            "rating": round(self.rating),
            "battles": self.battles,
            "wins": self.wins,
            "losses": self.losses,
            "ties": self.ties,
            "both_bad": self.both_bad,
            "win_pct": round((self.wins + 0.5 * self.ties) / decided * 100, 1) if decided else None,
            "grounded_pct": round(self.grounded / self.answers * 100, 1) if self.answers else None,
            "avg_latency_ms": round(self.latency_ms / self.answers) if self.answers else None,
            "errors": self.errors,
        }


def parse_models(spec: str, include_template: bool) -> list[Contestant]:
    """'gemini:gemini-1.5-flash,anthropic:claude-opus-5-5=Opus' -> contestants.
    Unknown providers and malformed entries are skipped."""
    out: list[Contestant] = []
    seen: set[str] = set()
    for raw in spec.split(","):
        entry, _, label = raw.strip().partition("=")
        provider, _, model = entry.strip().partition(":")
        provider, model = provider.strip().lower(), model.strip()
        if provider not in ("gemini", "anthropic", "openai") or not model:
            continue
        cid = f"{provider}:{model}"
        if cid not in seen:
            seen.add(cid)
            out.append(Contestant(id=cid, provider=provider, model=model, label=label.strip() or model))
    if include_template:
        out.append(Contestant(id=TEMPLATE_ID, provider="template", model="template", label="Orbit template (no AI)"))
    return out


# --------------------------------------------------------------------------
# Number check
# --------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> list[tuple[float, int]]:
    """(value, decimals) for every number written in `text`."""
    out = []
    for token in _NUMBER.findall(text):
        token = token.replace(",", "")
        try:
            out.append((float(token), len(token.partition(".")[2])))
        except ValueError:
            continue
    return out


def check_numbers(answer: str, context: dict[str, Any], metrics: list[dict[str, str]], question: str = "") -> dict[str, Any]:
    """Which numbers in `answer` cannot be traced to the data the model was
    given. A number counts as traced if some given number rounds to it at
    the precision the answer used (17.045 -> "17%"), ignoring sign ("down
    5.6%" for -5.6) and allowing a fraction shown as a percentage. Single
    digits are ignored ("top 3", "the 2 halves").

    This is a flag, not a verdict: a model that correctly converts units
    ("₹96.7 million" for 9.67 Cr) is flagged too.
    """
    given = json.dumps(context, default=str) + " " + " ".join(f"{m.get('label', '')} {m.get('value', '')}" for m in metrics) + " " + question
    known = [abs(v) for v, _ in _numbers(given)]
    known += [v * 100 for v in known if v < 1]
    unknown: list[str] = []
    checked = 0
    for value, decimals in _numbers(answer):
        if decimals == 0 and value < 10:
            continue
        checked += 1
        if not any(abs(round(k, decimals) - value) < 10**-decimals / 2 for k in known):
            text = f"{value:.{decimals}f}"
            if text not in unknown:
                unknown.append(text)
    return {"checked": checked, "unknown": unknown, "grounded": not unknown}


# --------------------------------------------------------------------------
# The arena
# --------------------------------------------------------------------------


class Arena:
    def __init__(self, contestants: list[Contestant], ratings: ArenaStore | None = None) -> None:
        """`ratings`, when given, is where the leaderboard is kept between
        restarts; without it the arena is memory only."""
        self.contestants = {c.id: c for c in contestants}
        self._battles: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._ratings = ratings
        self.votes = 0
        if ratings is not None:
            saved, self.votes = ratings.load()
            # A model no longer configured keeps its row but is not loaded;
            # one configured for the first time starts fresh.
            for cid, stats in saved.items():
                contestant = self.contestants.get(cid)
                if contestant is not None:
                    for name in STATS:
                        setattr(contestant, name, stats[name])

    def _save(self, *changed: Contestant) -> None:
        """Call with `_lock` held, after changing these contestants."""
        if self._ratings is not None:
            self._ratings.save(changed, self.votes)

    def available(self) -> list[Contestant]:
        return [c for c in self.contestants.values() if c.available()]

    @property
    def enabled(self) -> bool:
        return len(self.available()) >= 2

    def status(self) -> dict[str, Any]:
        with self._lock:
            board = sorted((c.public() for c in self.available()), key=lambda c: (-c["rating"], -c["battles"], c["label"]))
            return {
                "enabled": len(board) >= 2,
                "contestants": len(board),
                "configured": len(self.contestants),
                "votes": self.votes,
                "leaderboard": board,
            }

    # ---- battle -------------------------------------------------------------

    def _answer(self, c: Contestant, built: dict[str, Any], question: str) -> dict[str, Any] | None:
        started = time.perf_counter()
        try:
            text = c.instance().explain(intent=built["intent"], question=question, context=built["context"])
        except Exception:  # noqa: BLE001 - ProviderError or anything else: a broken contestant must not sink the battle
            with self._lock:
                c.errors += 1
                self._save(c)
            return None
        return {
            "id": c.id,
            "text": text,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "check": check_numbers(text, built["context"], built["metrics"], question),
        }

    def battle(self, built: dict[str, Any], question: str) -> dict[str, Any]:
        """`built` is ai_service.build()'s result - the shared facts."""
        pool = self.available()
        if len(pool) < 2:
            raise ArenaError(503, "The model arena needs at least two models to be configured.")
        # Give the least-played contestant a turn, against a random opponent.
        random.shuffle(pool)
        pool.sort(key=lambda c: c.battles)
        queue = [pool[0], *random.sample(pool[1:], len(pool) - 1)]

        answers: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=2) as workers:
            while len(answers) < 2 and queue:
                batch, queue = queue[: 2 - len(answers)], queue[2 - len(answers) :]
                answers += [a for a in workers.map(lambda c: self._answer(c, built, question), batch) if a]
        if len(answers) < 2:
            raise ArenaError(502, "Couldn't get answers from two models just now. Please try again.")

        random.shuffle(answers)  # which side each model lands on is random
        battle_id = secrets.token_urlsafe(18)
        now = time.monotonic()
        with self._lock:
            for key in [k for k, b in self._battles.items() if now - b["at"] > BATTLE_TTL_SECONDS]:
                del self._battles[key]
            while len(self._battles) >= MAX_OPEN_BATTLES:
                del self._battles[next(iter(self._battles))]
            self._battles[battle_id] = {"at": now, "a": answers[0], "b": answers[1]}
        # Nothing here may identify a model: no names, no timings.
        return {
            "battle_id": battle_id,
            "question": question,
            "a": {"text": answers[0]["text"]},
            "b": {"text": answers[1]["text"]},
            "metrics": built["metrics"],
            "basis": built["basis"],
        }

    # ---- vote ---------------------------------------------------------------

    def vote(self, battle_id: str, choice: str) -> dict[str, Any]:
        if choice not in CHOICES:
            raise ArenaError(400, "Unknown vote.")
        with self._lock:
            battle = self._battles.pop(battle_id, None)  # one vote per battle
            if battle is None:
                raise ArenaError(410, "That comparison has expired or was already voted on.")
            a, b = self.contestants[battle["a"]["id"]], self.contestants[battle["b"]["id"]]
            for c, side in ((a, battle["a"]), (b, battle["b"])):
                c.battles += 1
                c.answers += 1
                c.grounded += int(side["check"]["grounded"])
                c.latency_ms += side["latency_ms"]
            if choice == "both_bad":
                a.both_bad += 1
                b.both_bad += 1
            else:
                score_a = {"a": 1.0, "b": 0.0, "tie": 0.5}[choice]
                expected_a = 1 / (1 + 10 ** ((b.rating - a.rating) / 400))
                a.rating += K_FACTOR * (score_a - expected_a)
                b.rating -= K_FACTOR * (score_a - expected_a)
                if choice == "tie":
                    a.ties += 1
                    b.ties += 1
                else:
                    winner, loser = (a, b) if choice == "a" else (b, a)
                    winner.wins += 1
                    loser.losses += 1
            self.votes += 1
            self._save(a, b)
            reveal = {
                side: {"label": c.label, "provider": c.provider, "latency_ms": battle[side]["latency_ms"], "check": battle[side]["check"]}
                for side, c in (("a", a), ("b", b))
            }
        return {"choice": choice, "reveal": reveal, **self.status()}


arena = Arena(
    parse_models(settings.ARENA_MODELS, settings.ARENA_INCLUDE_TEMPLATE),
    ArenaStore(Path(settings.DATASET_DIR) / "arena.sqlite3"),
)
