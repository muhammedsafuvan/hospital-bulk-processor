import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from app.domain.batch import Batch, BatchStatus, Item, RowStatus
from app.domain.exceptions import BatchBusyError, BatchNotFoundError, GatewayError
from app.domain.models import HospitalRow
from app.domain.ports import BatchRepository, DirectoryGateway

T = TypeVar("T")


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

    async def process(self, batch: Batch) -> Batch:
        if batch.status is not BatchStatus.PROCESSING:
            return batch
        started = time.perf_counter()
        try:
            await self._create_all(batch)
            await self._activate(batch)
        except GatewayError as exc:
            batch.error = str(exc)
        finally:
            batch.seconds += time.perf_counter() - started
            done = all(item.status is RowStatus.ACTIVATED for item in batch.items)
            batch.status = BatchStatus.COMPLETED if done else BatchStatus.FAILED
        return batch

    async def _create_all(self, batch: Batch) -> None:
        for attempt in range(self._max_retries + 1):
            if batch.attempted:
                await self._reconcile(batch)
            todo = [i for i in batch.items if i.status is not RowStatus.CREATED and i.retryable]
            if not todo:
                return
            if attempt:
                await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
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
                await asyncio.sleep(self._backoff * 2**attempt)
        return await call()
