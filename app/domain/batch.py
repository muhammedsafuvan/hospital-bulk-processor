from dataclasses import dataclass, field
from enum import Enum
from uuid import UUID, uuid4

from app.domain.models import HospitalRow


class RowStatus(str, Enum):
    PENDING = "pending"
    CREATED = "created"
    ACTIVATED = "created_and_activated"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class BatchStatus(str, Enum):
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


@dataclass(slots=True)
class Item:
    data: HospitalRow
    status: RowStatus = RowStatus.PENDING
    hospital_id: int | None = None
    error: str | None = None
    retryable: bool = True


@dataclass(slots=True)
class Batch:
    items: list[Item]
    id: UUID = field(default_factory=uuid4)
    status: BatchStatus = BatchStatus.PROCESSING
    error: str | None = None
    seconds: float = 0.0
    attempted: bool = False


@dataclass(frozen=True, slots=True)
class RemoteHospital:
    id: int
    name: str
    address: str
    phone: str | None
    active: bool
