"""Model arena endpoints. A battle names its dataset exactly like /data/ask
(file, dataset_id or use_sample) and counts against the same daily question
limit; see services/arena.py for what the arena does."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.api.dataset_request import DatasetRequest, client_key, dataset_request, run_gated, validated_question
from app.config import settings
from app.services import ai_service, rate_limiter
from app.services.arena import ArenaError, arena

router = APIRouter(prefix="/arena", tags=["arena"])
_LIMIT_MESSAGE = "You've reached today's free question limit ({}/day). Try again tomorrow."


@router.get("")
async def status() -> dict[str, Any]:
    """Whether the arena is on, and the leaderboard."""
    return arena.status()


@router.post("/battle")
async def battle(request: Request, question: str = Form(...), req: DatasetRequest = Depends(dataset_request)) -> dict[str, Any]:
    question = validated_question(question)
    if not arena.enabled:
        raise HTTPException(status_code=503, detail="The model arena needs at least two models to be configured.")
    req.validate()
    client = client_key(request)
    if rate_limiter.is_rate_limited(client):  # fail fast, before loading anything
        raise HTTPException(status_code=429, detail=_LIMIT_MESSAGE.format(settings.AI_DAILY_LIMIT))

    # The numbers are computed inside the analysis gate; the two model calls
    # happen outside it, so slow models never hold a slot uploads need.
    def prepare() -> tuple[dict[str, Any], str | None]:
        prepared, token, _ = req.resolve()
        return ai_service.build(prepared.df.copy(deep=False), prepared.schema, question), token

    built, token = await run_gated(request, prepare)
    reservation = rate_limiter.reserve_hit(client)
    if reservation is None:
        raise HTTPException(status_code=429, detail=_LIMIT_MESSAGE.format(settings.AI_DAILY_LIMIT))
    try:
        result = await run_in_threadpool(arena.battle, built, question)
    except ArenaError as exc:
        rate_limiter.release_hit(client, reservation)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        rate_limiter.release_hit(client, reservation)
        raise
    fresh = req.fresh_id(token)
    if fresh:
        result["dataset_id"] = fresh
    return result


@router.post("/vote")
async def vote(battle_id: str = Form(...), choice: str = Form(...)) -> dict[str, Any]:
    try:
        return arena.vote(battle_id, choice)
    except ArenaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
