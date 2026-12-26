from app.domain.batch import BatchStatus
from app.domain.models import HospitalRow
from app.repositories.memory import InMemoryBatchRepository
from app.services.bulk import BulkService
from tests.fakes import FakeGateway

ROWS = [HospitalRow(1, "A", "X"), HospitalRow(2, "B", "Y")]


def make_service(gateway: FakeGateway) -> BulkService:
    return BulkService(
        gateway, InMemoryBatchRepository(), max_concurrency=2, max_retries=2, backoff_seconds=0
    )


async def test_lost_response_does_not_duplicate() -> None:
    gateway = FakeGateway()
    gateway.lose_response = {"A"}
    service = make_service(gateway)

    batch = await service.process(service.submit(ROWS))

    assert batch.status is BatchStatus.COMPLETED
    assert len(gateway.records) == 2


async def test_failed_batch_can_be_resumed() -> None:
    gateway = FakeGateway()
    gateway.reject = {"B"}
    service = make_service(gateway)
    batch = await service.process(service.submit(ROWS))
    assert batch.status is BatchStatus.FAILED

    gateway.reject.clear()
    await service.process(service.prepare_resume(batch.id))

    assert batch.status is BatchStatus.COMPLETED
    assert len(gateway.records) == 2


async def test_rollback_removes_partial_batch() -> None:
    gateway = FakeGateway()
    gateway.reject = {"B"}
    service = make_service(gateway)
    batch = await service.process(service.submit(ROWS))

    await service.rollback(batch.id)

    assert batch.status is BatchStatus.ROLLED_BACK
    assert gateway.records == []
