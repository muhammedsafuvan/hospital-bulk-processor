from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import asdict

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.middleware import BodySizeLimitMiddleware
from app.api.routes import router
from app.clients.directory import HttpDirectoryGateway
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.exceptions import (
    BatchBusyError,
    BatchCompletedError,
    BatchNotFoundError,
    CsvValidationError,
    GatewayError,
    IdempotencyConflictError,
)
from app.repositories.memory import InMemoryBatchRepository
from app.services.bulk import BulkService
from app.services.idempotency import IdempotencyGuard


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.directory_api_base_url, timeout=settings.request_timeout_seconds
    ) as client:
        app.state.bulk_service = BulkService(
            HttpDirectoryGateway(client),
            InMemoryBatchRepository(settings.max_batches),
            max_concurrency=settings.max_concurrency,
            max_retries=settings.max_retries,
        )
        yield


app = FastAPI(title="Hospital Bulk Processing Service", version="1.0.0", lifespan=lifespan)
app.include_router(router)
app.state.guard = IdempotencyGuard(
    key_ttl=get_settings().idempotency_key_ttl_seconds,
    content_ttl=get_settings().duplicate_window_seconds,
)


@app.exception_handler(IdempotencyConflictError)
async def key_conflict(_: Request, __: IdempotencyConflictError) -> JSONResponse:
    detail = "Idempotency-Key was already used with a different file"
    return JSONResponse({"detail": detail}, status_code=409)


@app.exception_handler(CsvValidationError)
async def invalid_csv(_: Request, exc: CsvValidationError) -> JSONResponse:
    return JSONResponse({"detail": [asdict(e) for e in exc.errors]}, status_code=422)


@app.exception_handler(BatchNotFoundError)
async def not_found(_: Request, __: BatchNotFoundError) -> JSONResponse:
    return JSONResponse({"detail": "Batch not found"}, status_code=404)


@app.exception_handler(BatchBusyError)
async def busy(_: Request, __: BatchBusyError) -> JSONResponse:
    return JSONResponse({"detail": "Batch is still processing"}, status_code=409)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


configure_logging()


@app.exception_handler(BatchCompletedError)
async def completed(_: Request, __: BatchCompletedError) -> JSONResponse:
    return JSONResponse({"detail": "Completed batches cannot be rolled back"}, status_code=409)


@app.exception_handler(GatewayError)
async def upstream_error(_: Request, exc: GatewayError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=502)


app.add_middleware(BodySizeLimitMiddleware, max_bytes=get_settings().max_csv_bytes + 16_384)
