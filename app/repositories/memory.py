from uuid import UUID

from app.domain.batch import Batch, BatchStatus


class InMemoryBatchRepository:
    def __init__(self, max_batches: int = 1000) -> None:
        self._batches: dict[UUID, Batch] = {}
        self._max_batches = max_batches

    def save(self, batch: Batch) -> None:
        self._batches[batch.id] = batch
        excess = len(self._batches) - self._max_batches
        if excess > 0:
            finished = [
                key
                for key, value in self._batches.items()
                if value.status is not BatchStatus.PROCESSING
            ]
            for key in finished[:excess]:
                del self._batches[key]

    def get(self, batch_id: UUID) -> Batch | None:
        return self._batches.get(batch_id)
