from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HospitalRow:
    row: int
    name: str
    address: str
    phone: str | None = None


@dataclass(frozen=True, slots=True)
class RowError:
    row: int | None  # None means the error applies to the whole file
    message: str
