from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.clients.directory import HttpDirectoryGateway
from app.core.config import get_settings
from app.domain.exceptions import BatchBusyError, BatchNotFoundError, CsvValidationError
from app.repositories.memory import InMemoryBatchRepository
from app.services.bulk import BulkService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    async with httpx.AsyncClient(
        base_url=settings.directory_api_base_url, timeout=settings.request_timeout_seconds
    ) as client:
        app.state.bulk_service = BulkService(
            HttpDirectoryGateway(client),
            InMemoryBatchRepository(),
            max_concurrency=settings.max_concurrency,
            max_retries=settings.max_retries,
        )
        yield


app = FastAPI(title="Hospital Bulk Processing Service", version="1.0.0", lifespan=lifespan)
app.include_router(router)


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
