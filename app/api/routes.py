from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request, Response, UploadFile

from app.api.schemas import BatchResponse, ValidationResponse
from app.core.config import Settings, get_settings
from app.domain.batch import BatchStatus
from app.domain.exceptions import CsvValidationError
from app.domain.models import HospitalRow, RowError
from app.services.bulk import BulkService
from app.services.csv_parser import parse_hospital_csv
from app.services.idempotency import IdempotencyGuard

router = APIRouter(prefix="/hospitals/bulk", tags=["bulk"])


def get_service(request: Request) -> BulkService:
    return cast(BulkService, request.app.state.bulk_service)


def get_guard(request: Request) -> IdempotencyGuard:
    return cast(IdempotencyGuard, request.app.state.guard)


Guard = Annotated[IdempotencyGuard, Depends(get_guard)]
Service = Annotated[BulkService, Depends(get_service)]
Config = Annotated[Settings, Depends(get_settings)]


async def read_rows(file: UploadFile, settings: Settings) -> list[HospitalRow]:
    if not (file.filename or "").lower().endswith(".csv"):
        raise CsvValidationError([RowError(None, "Only .csv files are accepted")])
    content = await file.read(settings.max_csv_bytes + 1)
    return parse_hospital_csv(
        content, max_rows=settings.max_csv_rows, max_bytes=settings.max_csv_bytes
    )


@router.post("")
async def bulk_create(
    file: UploadFile,
    service: Service,
    settings: Config,
    tasks: BackgroundTasks,
    response: Response,
    guard: Guard,
    wait: bool = True,
    idempotency_key: Annotated[
        str | None,
        Header(
            max_length=128,
            description=(
                "Optional. Use a new UUID per upload and reuse it only when retrying "
                "that same upload."
            ),
        ),
    ] = None,
) -> BatchResponse:
    """Process a CSV. Use wait=false to get the batch ID at once and poll for progress."""
    rows = await read_rows(file, settings)
    batch, is_new = guard.submit(service, rows, idempotency_key)
    if not is_new:
        response.headers["Idempotent-Replayed"] = "true"
    elif wait:
        await service.process(batch)
    else:
        tasks.add_task(service.process, batch)
    if batch.status is BatchStatus.PROCESSING:
        response.status_code = 202
    return BatchResponse.from_batch(batch)


@router.post("/validate")
async def validate(file: UploadFile, settings: Config) -> ValidationResponse:
    try:
        rows = await read_rows(file, settings)
    except CsvValidationError as exc:
        errors = [f"Row {e.row}: {e.message}" if e.row else e.message for e in exc.errors]
        return ValidationResponse(valid=False, total_hospitals=0, errors=errors)
    return ValidationResponse(valid=True, total_hospitals=len(rows), errors=[])


@router.get("/{batch_id}")
async def get_batch(batch_id: UUID, service: Service) -> BatchResponse:
    return BatchResponse.from_batch(service.get(batch_id))


@router.post("/{batch_id}/resume")
async def resume(batch_id: UUID, service: Service) -> BatchResponse:
    batch = service.prepare_resume(batch_id)
    return BatchResponse.from_batch(await service.process(batch))


@router.delete("/{batch_id}")
async def rollback(batch_id: UUID, service: Service) -> BatchResponse:
    """Delete the upstream records of a failed batch."""
    return BatchResponse.from_batch(await service.rollback(batch_id))
