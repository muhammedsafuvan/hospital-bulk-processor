import pytest

from app.domain.exceptions import IdempotencyConflictError
from app.domain.models import HospitalRow
from app.repositories.memory import InMemoryBatchRepository
from app.services.bulk import BulkService
from app.services.idempotency import IdempotencyGuard
from tests.fakes import FakeGateway


def make() -> tuple[IdempotencyGuard, BulkService]:
    service = BulkService(
        FakeGateway(), InMemoryBatchRepository(), max_concurrency=1, max_retries=0
    )
    return IdempotencyGuard(key_ttl=60, content_ttl=60), service


def test_double_submit_returns_same_batch() -> None:
    guard, service = make()
    rows = [HospitalRow(1, "A", "X")]

    first, first_is_new = guard.submit(service, rows, None)
    second, second_is_new = guard.submit(service, rows, None)

    assert first.id == second.id
    assert first_is_new and not second_is_new


def test_key_reused_with_other_content_conflicts() -> None:
    guard, service = make()
    guard.submit(service, [HospitalRow(1, "A", "X")], "abc")

    with pytest.raises(IdempotencyConflictError):
        guard.submit(service, [HospitalRow(1, "B", "Y")], "abc")
