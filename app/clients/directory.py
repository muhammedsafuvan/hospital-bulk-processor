import logging
import time
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.domain.batch import RemoteHospital
from app.domain.exceptions import GatewayError
from app.domain.models import HospitalRow

log = logging.getLogger(__name__)


class _Created(BaseModel):
    id: int


class _Record(BaseModel):
    id: int
    name: str
    address: str
    phone: str | None = None
    active: bool


_RECORDS = TypeAdapter(list[_Record])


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
            return _Created.model_validate_json(response.content).id
        except ValidationError as exc:
            raise GatewayError("Unexpected create response", retryable=True) from exc

    async def list_batch(self, batch_id: UUID) -> list[RemoteHospital]:
        response = await self._send("GET", f"/hospitals/batch/{batch_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            return []
        try:
            records = _RECORDS.validate_json(self._check(response).content)
        except ValidationError as exc:
            raise GatewayError("Unexpected batch response", retryable=True) from exc
        return [RemoteHospital(r.id, r.name, r.address, r.phone, r.active) for r in records]

    async def activate(self, batch_id: UUID) -> None:
        self._check(await self._send("PATCH", f"/hospitals/batch/{batch_id}/activate"))

    async def delete_batch(self, batch_id: UUID) -> None:
        response = await self._send("DELETE", f"/hospitals/batch/{batch_id}")
        if response.status_code != httpx.codes.NOT_FOUND:
            self._check(response)

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        started = time.perf_counter()
        context: dict[str, Any] = {"method": method, "path": url}
        try:
            response = await self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            context["error"] = type(exc).__name__
            log.warning("upstream request failed", extra=context)
            raise GatewayError(f"Directory API: {type(exc).__name__}", retryable=True) from exc
        context["status"] = response.status_code
        context["duration_ms"] = round((time.perf_counter() - started) * 1000)
        log.info("upstream request", extra=context)
        return response

    @staticmethod
    def _check(response: httpx.Response) -> httpx.Response:
        if response.is_success:
            return response
        code = response.status_code
        raise GatewayError(f"Directory API returned {code}", retryable=code >= 500 or code == 429)
