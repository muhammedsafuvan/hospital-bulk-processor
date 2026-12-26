from uuid import uuid4

import httpx
import pytest
import respx

from app.clients.directory import HttpDirectoryGateway
from app.domain.exceptions import GatewayError
from app.domain.models import HospitalRow

BASE = "http://upstream.test"


@pytest.mark.parametrize(
    ("response", "retryable"),
    [
        (httpx.Response(400), False),
        (httpx.Response(429), True),
        (httpx.Response(500), True),
        (httpx.Response(200, text="not json"), True),
        (httpx.Response(200, json={}), True),
    ],
)
@respx.mock
async def test_create_errors(response: httpx.Response, retryable: bool) -> None:
    respx.post(f"{BASE}/hospitals/").mock(return_value=response)

    async with httpx.AsyncClient(base_url=BASE) as client:
        with pytest.raises(GatewayError) as error:
            await HttpDirectoryGateway(client).create(HospitalRow(1, "A", "X"), uuid4())

    assert error.value.retryable is retryable


@respx.mock
async def test_timeout_is_retryable() -> None:
    respx.post(f"{BASE}/hospitals/").mock(side_effect=httpx.ReadTimeout("slow"))

    async with httpx.AsyncClient(base_url=BASE) as client:
        with pytest.raises(GatewayError) as error:
            await HttpDirectoryGateway(client).create(HospitalRow(1, "A", "X"), uuid4())

    assert error.value.retryable is True
