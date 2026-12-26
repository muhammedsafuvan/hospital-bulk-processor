from app.domain.models import RowError


class CsvValidationError(Exception):
    def __init__(self, errors: list[RowError]) -> None:
        super().__init__("; ".join(error.message for error in errors))
        self.errors = errors


class GatewayError(Exception):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class BatchNotFoundError(Exception):
    pass


class BatchBusyError(Exception):
    pass


class IdempotencyConflictError(Exception):
    pass


class BatchCompletedError(Exception):
    pass
