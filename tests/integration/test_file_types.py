from collections.abc import Iterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.routes import get_service
from app.main import app

BAD_FILES = [
    ("report.pdf", b"%PDF-1.7\n"),
    ("data.txt", b"name,address\nA,X\n"),
    ("renamed.csv", b"%PDF-1.7\n"),
    ("archive.csv", b"PK\x03\x04\x00\x00"),
]


@pytest.fixture(autouse=True)
def no_service() -> Iterator[None]:
    app.dependency_overrides[get_service] = lambda: None
    yield
    app.dependency_overrides.clear()


@pytest.mark.parametrize(("name", "content"), BAD_FILES)
async def test_rejects_non_csv(name: str, content: bytes) -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        files = {"file": (name, content)}
        upload = await client.post("/hospitals/bulk", files=files)
        check = await client.post("/hospitals/bulk/validate", files=files)

    assert upload.status_code == 422
    assert check.json()["valid"] is False
