from uuid import UUID

from app.domain.batch import RemoteHospital
from app.domain.exceptions import GatewayError
from app.domain.models import HospitalRow


class FakeGateway:
    def __init__(self) -> None:
        self.records: list[RemoteHospital] = []
        self.lose_response: set[str] = set()
        self.reject: set[str] = set()

    async def create(self, row: HospitalRow, batch_id: UUID) -> int:
        if row.name in self.reject:
            raise GatewayError("rejected", retryable=False)
        record = RemoteHospital(len(self.records) + 1, row.name, row.address, row.phone, False)
        self.records.append(record)
        if row.name in self.lose_response:
            self.lose_response.remove(row.name)
            raise GatewayError("timeout", retryable=True)
        return record.id

    async def list_batch(self, batch_id: UUID) -> list[RemoteHospital]:
        return list(self.records)

    async def activate(self, batch_id: UUID) -> None:
        return None

    async def delete_batch(self, batch_id: UUID) -> None:
        self.records.clear()
