from typing import Any
from uuid import UUID

import httpx

from app.domain.batch import RemoteHospital
from app.domain.exceptions import GatewayError
from app.domain.models import HospitalRow


class HttpDirectoryGateway:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def create(self, row: HospitalRow, batch_id: UUID) -> int:
        payload = {
            "name": row.name,
            "address": row.address,
            "phone": row.phone,
            "creation_batch_id": str(batch_id),
        }
        response = self._check(await self._send("POST", "/hospitals/", json=payload))
        try:
            return int(response.json()["id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError("Unexpected create response", retryable=True) from exc

    async def list_batch(self, batch_id: UUID) -> list[RemoteHospital]:
        response = await self._send("GET", f"/hospitals/batch/{batch_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            return []
        return [
            RemoteHospital(h["id"], h["name"], h["address"], h.get("phone"), h["active"])
            for h in self._check(response).json()
        ]

    async def activate(self, batch_id: UUID) -> None:
        self._check(await self._send("PATCH", f"/hospitals/batch/{batch_id}/activate"))

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise GatewayError(f"Directory API: {type(exc).__name__}", retryable=True) from exc

    @staticmethod
    def _check(response: httpx.Response) -> httpx.Response:
        if response.is_success:
            return response
        code = response.status_code
        raise GatewayError(f"Directory API returned {code}", retryable=code >= 500 or code == 429)
