from httpx import ASGITransport, AsyncClient

from app.api.routes import get_service
from app.main import app
from app.repositories.memory import InMemoryBatchRepository
from app.services.bulk import BulkService
from tests.fakes import FakeGateway


async def test_bulk_upload_end_to_end() -> None:
    service = BulkService(
        FakeGateway(), InMemoryBatchRepository(), max_concurrency=2, max_retries=1
    )
    app.dependency_overrides[get_service] = lambda: service
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            files = {"file": ("h.csv", b"name,address\nA,X\n", "text/csv")}
            response = await client.post("/hospitals/bulk", files=files)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["batch_activated"] is True
