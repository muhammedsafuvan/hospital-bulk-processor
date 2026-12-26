from app.domain.models import RowError


class CsvValidationError(Exception):
    def __init__(self, errors: list[RowError]) -> None:
        super().__init__("; ".join(error.message for error in errors))
        self.errors = errors
