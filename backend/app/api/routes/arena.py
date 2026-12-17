"""Model arena endpoints. A battle names its dataset exactly like /data/ask
(file, dataset_id or use_sample) and counts against the same daily question
limit; see services/arena.py for what the arena does."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.routes.data import _check_upload, _parse_cleaning, _resolve, _run
from app.config import settings
from app.services import ai_service, rate_limiter
from app.services.arena import ArenaError, arena
from app.utils.security import client_identifier

router = APIRouter(prefix="/arena", tags=["arena"])
_LIMIT_MESSAGE = "You've reached today's free question limit ({}/day). Try again tomorrow."


@router.get("")
async def status() -> dict[str, Any]:
    """Whether the arena is on, and the leaderboard."""
    return arena.status()


@router.post("/battle")
async def battle(
    request: Request,
    question: str = Form(...),
    file: UploadFile | None = File(None),
    use_sample: bool = Form(False),
    sample_id: str | None = Form(None),
    dataset_id: str | None = Form(None),
    cleaning_options: str | None = Form(None, alias="cleaning"),
    sheet: str | None = Form(None),
) -> dict[str, Any]:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if len(question) > settings.AI_MAX_PROMPT_LENGTH:
        raise HTTPException(status_code=400, detail=f"Questions are limited to {settings.AI_MAX_PROMPT_LENGTH} characters.")
    if not arena.enabled:
        raise HTTPException(status_code=503, detail="The model arena needs at least two models to be configured.")
    _check_upload(file, use_sample, dataset_id)
    options = _parse_cleaning(cleaning_options)
    client_key = rate_limiter.hash_client(client_identifier(request))
    if rate_limiter.is_rate_limited(client_key):  # fail fast, before loading anything
        raise HTTPException(status_code=429, detail=_LIMIT_MESSAGE.format(settings.AI_DAILY_LIMIT))

    # The numbers are computed inside the analysis gate; the two model calls
    # happen outside it, so slow models never hold a slot uploads need.
    def prepare() -> tuple[dict[str, Any], str | None]:
        prepared, token, _ = _resolve(file, use_sample, sample_id, dataset_id, options, sheet)
        return ai_service.build(prepared.df.copy(deep=False), prepared.schema, question), token

    built, token = await _run(request, prepare)
    reservation = rate_limiter.reserve_hit(client_key)
    if reservation is None:
        raise HTTPException(status_code=429, detail=_LIMIT_MESSAGE.format(settings.AI_DAILY_LIMIT))
    try:
        result = await run_in_threadpool(arena.battle, built, question)
    except ArenaError as exc:
        rate_limiter.release_hit(client_key, reservation)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        rate_limiter.release_hit(client_key, reservation)
        raise
    if token and token != dataset_id:
        result["dataset_id"] = token
    return result


@router.post("/vote")
async def vote(battle_id: str = Form(...), choice: str = Form(...)) -> dict[str, Any]:
    try:
        return arena.vote(battle_id, choice)
    except ArenaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
