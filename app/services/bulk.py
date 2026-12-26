import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from app.domain.batch import Batch, BatchStatus, Item, RowStatus
from app.domain.exceptions import (
    BatchBusyError,
    BatchCompletedError,
    BatchNotFoundError,
    GatewayError,
)
from app.domain.models import HospitalRow
from app.domain.ports import BatchRepository, DirectoryGateway

T = TypeVar("T")
log = logging.getLogger(__name__)


class BulkService:
    def __init__(
        self,
        gateway: DirectoryGateway,
        repository: BatchRepository,
        *,
        max_concurrency: int,
        max_retries: int,
        backoff_seconds: float = 0.5,
    ) -> None:
        self._gateway = gateway
        self._repository = repository
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._max_retries = max_retries
        self._backoff = backoff_seconds

    def submit(self, rows: list[HospitalRow]) -> Batch:
        batch = Batch([Item(row) for row in rows])
        self._repository.save(batch)
        return batch

    def get(self, batch_id: UUID) -> Batch:
        batch = self._repository.get(batch_id)
        if batch is None:
            raise BatchNotFoundError
        return batch

    def prepare_resume(self, batch_id: UUID) -> Batch:
        batch = self.get(batch_id)
        if batch.status is BatchStatus.PROCESSING:
            raise BatchBusyError
        if batch.status is BatchStatus.FAILED:
            batch.status, batch.error = BatchStatus.PROCESSING, None
            for item in batch.items:
                item.retryable = True
        return batch

    async def rollback(self, batch_id: UUID) -> Batch:
        batch = self.get(batch_id)
        if batch.status is BatchStatus.ROLLED_BACK:
            return batch
        if batch.status is BatchStatus.PROCESSING:
            raise BatchBusyError
        if batch.status is BatchStatus.COMPLETED:
            raise BatchCompletedError
        batch.status = BatchStatus.PROCESSING  # blocks a concurrent resume or rollback
        try:
            await self._retry(lambda: self._gateway.delete_batch(batch.id))
        except BaseException:
            batch.status = BatchStatus.FAILED
            raise
        for item in batch.items:
            item.status, item.hospital_id, item.error = RowStatus.ROLLED_BACK, None, None
        batch.status, batch.error = BatchStatus.ROLLED_BACK, None
        log.info("batch rolled back", extra={"batch_id": batch.id})
        return batch

    async def process(self, batch: Batch) -> Batch:
        if batch.status is not BatchStatus.PROCESSING:
            return batch
        started = time.perf_counter()
        try:
            await self._create_all(batch)
            await self._activate(batch)
        except GatewayError as exc:
            batch.error = str(exc)
        except Exception:
            batch.error = "Internal processing error"
            log.exception("batch crashed", extra={"batch_id": batch.id})
            raise
        finally:
            batch.seconds += time.perf_counter() - started
            done = all(item.status is RowStatus.ACTIVATED for item in batch.items)
            batch.status = BatchStatus.COMPLETED if done else BatchStatus.FAILED
            log.info(
                "batch finished",
                extra={
                    "batch_id": batch.id,
                    "status": batch.status.value,
                    "duration_ms": round(batch.seconds * 1000),
                    "error": batch.error,
                },
            )
        return batch

    async def _create_all(self, batch: Batch) -> None:
        for attempt in range(self._max_retries + 1):
            if batch.attempted:
                await self._reconcile(batch)
            todo = [i for i in batch.items if i.status is not RowStatus.CREATED and i.retryable]
            if not todo:
                return
            if attempt:
                log.warning("retrying rows", extra={"batch_id": batch.id, "attempt": attempt})
                await asyncio.sleep(random.uniform(0, self._backoff * 2 ** (attempt - 1)))
            batch.attempted = True
            await asyncio.gather(*(self._create(item, batch.id) for item in todo))
        await self._reconcile(batch)

    async def _create(self, item: Item, batch_id: UUID) -> None:
        async with self._semaphore:
            try:
                item.hospital_id = await self._gateway.create(item.data, batch_id)
                item.status, item.error = RowStatus.CREATED, None
            except GatewayError as exc:
                item.status, item.error = RowStatus.FAILED, str(exc)
                item.retryable = exc.retryable
                log.warning(
                    "row failed",
                    extra={"batch_id": batch_id, "row": item.data.row, "error": str(exc)},
                )

    async def _reconcile(self, batch: Batch) -> None:
        missing = [i for i in batch.items if i.status is not RowStatus.CREATED]
        if not missing:
            return
        records = await self._retry(lambda: self._gateway.list_batch(batch.id))
        claimed = {item.hospital_id for item in batch.items}
        free = [record for record in records if record.id not in claimed]
        for item in missing:
            wanted = (item.data.name, item.data.address, item.data.phone)
            match = next((r for r in free if (r.name, r.address, r.phone or None) == wanted), None)
            if match:
                free.remove(match)
                item.hospital_id, item.status, item.error = match.id, RowStatus.CREATED, None

    async def _activate(self, batch: Batch) -> None:
        if any(item.status is not RowStatus.CREATED for item in batch.items):
            batch.error = "Some rows failed, batch left inactive"
            return
        records = await self._retry(lambda: self._gateway.list_batch(batch.id))
        if len(records) != len(batch.items):
            batch.error = f"Expected {len(batch.items)} records, found {len(records)}"
            return
        try:
            await self._retry(lambda: self._gateway.activate(batch.id))
        except GatewayError:
            # The response may have been lost after activation succeeded
            records = await self._retry(lambda: self._gateway.list_batch(batch.id))
            if not records or not all(record.active for record in records):
                raise
        for item in batch.items:
            item.status = RowStatus.ACTIVATED

    async def _retry(self, call: Callable[[], Awaitable[T]]) -> T:
        for attempt in range(self._max_retries):
            try:
                return await call()
            except GatewayError as exc:
                if not exc.retryable:
                    raise
                log.warning("retrying call", extra={"attempt": attempt + 1, "error": str(exc)})
                await asyncio.sleep(random.uniform(0, self._backoff * 2**attempt))
        return await call()
