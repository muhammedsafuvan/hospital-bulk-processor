from httpx import ASGITransport, AsyncClient

from app.domain.batch import Batch, BatchStatus
from app.main import app
from app.repositories.memory import InMemoryBatchRepository


def test_evicts_finished_but_keeps_processing_batches() -> None:
    repository = InMemoryBatchRepository(max_batches=1)
    done, running = Batch([], status=BatchStatus.COMPLETED), Batch([])

    repository.save(done)
    repository.save(running)

    assert repository.get(done.id) is None
    assert repository.get(running.id) is running


async def test_oversized_request_is_rejected() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/hospitals/bulk", content=b"x" * 200_000)

    assert response.status_code == 413
