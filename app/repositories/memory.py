from uuid import UUID

from app.domain.batch import Batch


class InMemoryBatchRepository:
    def __init__(self) -> None:
        self._batches: dict[UUID, Batch] = {}

    def save(self, batch: Batch) -> None:
        self._batches[batch.id] = batch

    def get(self, batch_id: UUID) -> Batch | None:
        return self._batches.get(batch_id)
