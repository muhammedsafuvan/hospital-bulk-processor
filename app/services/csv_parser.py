import csv
import io

from app.domain.exceptions import CsvValidationError
from app.domain.models import HospitalRow, RowError

REQUIRED_COLUMNS = frozenset({"name", "address"})
ALLOWED_COLUMNS = REQUIRED_COLUMNS | {"phone"}


def parse_hospital_csv(content: bytes, *, max_rows: int, max_bytes: int) -> list[HospitalRow]:
    """Parse and validate an upload, reporting every row error at once."""
    if len(content) > max_bytes:
        raise _file_error(f"File exceeds {max_bytes} bytes")

    if b"\x00" in content or content.startswith((b"%PDF-", b"PK\x03\x04")):
        raise _file_error("File is binary, please upload a UTF-8 CSV")

    header, *body = _read_records(content)
    columns = _parse_header(header)
    records = [cells for cells in body if any(cell.strip() for cell in cells)]

    if not records:
        raise _file_error("CSV has no data rows")
    if len(records) > max_rows:
        raise _file_error(f"CSV has {len(records)} rows, the maximum is {max_rows}")

    rows: list[HospitalRow] = []
    errors: list[RowError] = []
    for number, cells in enumerate(records, start=1):
        if len(cells) > len(columns):
            errors.append(RowError(number, "Too many values (quote fields containing commas)"))
            continue
        values = {col: cell.strip() for col, cell in zip(columns, cells, strict=False)}
        missing = sorted(col for col in REQUIRED_COLUMNS if not values.get(col))
        if missing:
            errors.append(RowError(number, f"Missing required value: {', '.join(missing)}"))
            continue
        rows.append(
            HospitalRow(number, values["name"], values["address"], values.get("phone") or None)
        )

    if errors:
        raise CsvValidationError(errors)
    return rows


def _read_records(content: bytes) -> list[list[str]]:
    try:
        text = content.decode("utf-8-sig")  # tolerates the BOM Excel adds
        records = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except UnicodeDecodeError as exc:
        raise _file_error("File must be UTF-8 encoded") from exc
    except csv.Error as exc:
        raise _file_error(f"Malformed CSV: {exc}") from exc
    if not records:
        raise _file_error("File is empty")
    return records


def _parse_header(header: list[str]) -> list[str]:
    columns = [cell.strip().lower() for cell in header]
    names = set(columns)
    if len(names) != len(columns) or not REQUIRED_COLUMNS <= names <= ALLOWED_COLUMNS:
        raise _file_error("Header must be name,address,phone (phone is optional)")
    return columns


def _file_error(message: str) -> CsvValidationError:
    return CsvValidationError([RowError(None, message)])
