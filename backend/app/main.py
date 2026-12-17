import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.routes import arena, data, health
from app.config import settings
from app.services.dataset_store import store
from app.utils.security import client_identifier, general_limiter

logger = logging.getLogger("orbit")


async def _sweep_forever() -> None:
    while True:
        await asyncio.sleep(max(settings.DATASET_SWEEP_SECONDS, 5))
        try:
            await run_in_threadpool(store.sweep)
        except Exception:  # noqa: BLE001 - a failed sweep must not end the loop
            logger.exception("Dataset store sweep failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Recovery: whatever the previous process left on disk is checked before
    # the first request - expired files and the debris of an interrupted
    # upload go, every dataset still valid stays reachable by its id.
    removed = await run_in_threadpool(store.sweep)
    logger.info("Dataset store ready: %s; start-up sweep removed %s", store.stats(), removed)
    sweeper = asyncio.create_task(_sweep_forever())
    try:
        yield
    finally:
        sweeper.cancel()


app = FastAPI(title=f"{settings.BRAND_NAME} API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    expose_headers=["Content-Disposition", "Retry-After", "X-Dataset-Id"],
)


# The dashboard payload carries the dataset's rows as JSON, which compresses
# very well - this keeps it small over the wire.
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def enforce_request_limits(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > settings.MAX_REQUEST_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Request body too large."})

    if not general_limiter.allow(client_identifier(request)):
        return JSONResponse(status_code=429, content={"detail": "Too many requests. Please slow down."})

    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong while analysing your data. Please try again."},
    )


app.include_router(health.router)
app.include_router(data.router, prefix="/api")
app.include_router(arena.router, prefix="/api")
