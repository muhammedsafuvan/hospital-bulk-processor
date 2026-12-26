from uuid import UUID

from pydantic import BaseModel

from app.domain.batch import Batch, BatchStatus, RowStatus


class HospitalResult(BaseModel):
    row: int
    hospital_id: int | None
    name: str
    status: RowStatus
    error: str | None


class BatchResponse(BaseModel):
    batch_id: UUID
    status: BatchStatus
    total_hospitals: int
    processed_hospitals: int
    failed_hospitals: int
    processing_time_seconds: float
    batch_activated: bool
    error: str | None
    hospitals: list[HospitalResult]

    @classmethod
    def from_batch(cls, batch: Batch) -> "BatchResponse":
        return cls(
            batch_id=batch.id,
            status=batch.status,
            total_hospitals=len(batch.items),
            processed_hospitals=sum(i.hospital_id is not None for i in batch.items),
            failed_hospitals=sum(i.status is RowStatus.FAILED for i in batch.items),
            processing_time_seconds=round(batch.seconds, 2),
            batch_activated=batch.status is BatchStatus.COMPLETED,
            error=batch.error,
            hospitals=[
                HospitalResult(
                    row=i.data.row,
                    hospital_id=i.hospital_id,
                    name=i.data.name,
                    status=i.status,
                    error=i.error,
                )
                for i in batch.items
            ],
        )


class ValidationResponse(BaseModel):
    valid: bool
    total_hospitals: int
    errors: list[str]
