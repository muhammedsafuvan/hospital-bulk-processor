from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, UploadFile

from app.api.schemas import BatchResponse, ValidationResponse
from app.core.config import Settings, get_settings
from app.domain.exceptions import CsvValidationError
from app.domain.models import HospitalRow
from app.services.bulk import BulkService
from app.services.csv_parser import parse_hospital_csv

router = APIRouter(prefix="/hospitals/bulk", tags=["bulk"])


def get_service(request: Request) -> BulkService:
    return cast(BulkService, request.app.state.bulk_service)


Service = Annotated[BulkService, Depends(get_service)]
Config = Annotated[Settings, Depends(get_settings)]


async def read_rows(file: UploadFile, settings: Settings) -> list[HospitalRow]:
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
    wait: bool = True,
) -> BatchResponse:
    """Process a CSV. Use wait=false to get the batch ID at once and poll for progress."""
    batch = service.submit(await read_rows(file, settings))
    if wait:
        await service.process(batch)
    else:
        response.status_code = 202
        tasks.add_task(service.process, batch)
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
