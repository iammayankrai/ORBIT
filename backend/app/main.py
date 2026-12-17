import asyncio
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.routes import arena, data, health
from app.config import settings
from app.services import rate_limiter
from app.services.dataset_store import store
from app.utils.security import client_identifier, general_limiter

# uvicorn only configures its own loggers; without this the app's INFO lines
# (start-up, sweeps) have no handler and are dropped.
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL, logging.INFO), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("orbit")


def _sweep() -> dict[str, int]:
    """Everything that expires: stored datasets, and rate-limit records of
    clients that have gone quiet."""
    removed = store.sweep()
    removed["rate_limit_clients"] = general_limiter.sweep()
    removed["ai_limit_entries"] = rate_limiter.sweep()
    return removed


async def _sweep_forever() -> None:
    while True:
        await asyncio.sleep(max(settings.DATASET_SWEEP_SECONDS, 5))
        try:
            await run_in_threadpool(_sweep)
        except Exception:  # noqa: BLE001 - a failed sweep must not end the loop
            logger.exception("Periodic sweep failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Recovery: whatever the previous process left on disk is checked before
    # the first request - expired files and the debris of an interrupted
    # upload go, every dataset still valid stays reachable by its id.
    removed = await run_in_threadpool(_sweep)
    logger.info("Dataset store ready: %s; start-up sweep removed %s", store.stats(), removed)
    sweeper = asyncio.create_task(_sweep_forever())
    try:
        yield
    finally:
        sweeper.cancel()


# The interactive API docs are a development aid; a public deployment does
# not advertise its schema.
_docs = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.is_production else {}
app = FastAPI(title=f"{settings.BRAND_NAME} API", version="0.1.0", lifespan=lifespan, **_docs)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    expose_headers=["Content-Disposition", "Retry-After", "X-Dataset-Id", "X-Request-ID"],
)


# The dashboard payload carries the dataset's rows as JSON, which compresses
# very well - this keeps it small over the wire.
app.add_middleware(GZipMiddleware, minimum_size=1024)


def _limit_response(request: Request) -> JSONResponse | None:
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > settings.MAX_REQUEST_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Request body too large."})
    if not general_limiter.allow(client_identifier(request)):
        return JSONResponse(status_code=429, content={"detail": "Too many requests. Please slow down."})
    return None


@app.middleware("http")
async def enforce_request_limits(request: Request, call_next):
    # A short id generated here (never taken from the caller) names this
    # request in the response and in the error log, so a visitor's "it
    # failed" can be matched to the line that says why.
    request.state.request_id = secrets.token_hex(6)
    response = _limit_response(request) or await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None) or secrets.token_hex(6)
    logger.exception("Unhandled error on %s %s [request %s]", request.method, request.url.path, request_id)
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong while analysing your data. Please try again.", "reference": request_id},
        headers={"X-Request-ID": request_id},
    )


app.include_router(health.router)
app.include_router(data.router, prefix="/api")
app.include_router(arena.router, prefix="/api")
