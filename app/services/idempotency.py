import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import astuple, dataclass
from uuid import UUID

from app.domain.batch import Batch, BatchStatus
from app.domain.exceptions import BatchNotFoundError, IdempotencyConflictError
from app.domain.models import HospitalRow
from app.services.bulk import BulkService


@dataclass(frozen=True, slots=True)
class _Entry:
    fingerprint: str
    batch_id: UUID
    expires_at: float


class IdempotencyGuard:
    def __init__(
        self, *, key_ttl: float, content_ttl: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._key_ttl = key_ttl
        self._content_ttl = content_ttl
        self._clock = clock
        self._entries: dict[str, _Entry] = {}

    def submit(
        self, service: BulkService, rows: list[HospitalRow], key: str | None
    ) -> tuple[Batch, bool]:
        """Return (batch, is_new). No await here, so check and save are atomic."""
        data = json.dumps([astuple(row) for row in rows])
        fingerprint = hashlib.sha256(data.encode()).hexdigest()
        cache_key = f"key:{key}" if key else f"content:{fingerprint}"
        now = self._clock()
        self._prune(service, now)

        entry = self._entries.get(cache_key)
        if entry:
            if entry.fingerprint != fingerprint:
                raise IdempotencyConflictError
            return service.get(entry.batch_id), False

        batch = service.submit(rows)
        ttl = self._key_ttl if key else self._content_ttl
        self._entries[cache_key] = _Entry(fingerprint, batch.id, now + ttl)
        return batch, True

    def _prune(self, service: BulkService, now: float) -> None:
        self._entries = {
            key: entry for key, entry in self._entries.items() if self._is_live(service, entry, now)
        }

    @staticmethod
    def _is_live(service: BulkService, entry: _Entry, now: float) -> bool:
        try:
            status = service.get(entry.batch_id).status
        except BatchNotFoundError:
            return False
        if status is BatchStatus.ROLLED_BACK:
            return False
        return entry.expires_at > now or status is BatchStatus.PROCESSING
