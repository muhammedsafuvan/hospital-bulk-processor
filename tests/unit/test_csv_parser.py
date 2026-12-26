import pytest

from app.domain.exceptions import CsvValidationError
from app.domain.models import HospitalRow
from app.services.csv_parser import parse_hospital_csv


def parse(content: bytes) -> list[HospitalRow]:
    return parse_hospital_csv(content, max_rows=20, max_bytes=65_536)


def test_parses_valid_file_with_bom_and_optional_phone() -> None:
    rows = parse(b'\xef\xbb\xbfname,address,phone\nCity,"1 Main St, Kochi",\n')

    assert rows == [HospitalRow(1, "City", "1 Main St, Kochi", None)]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"name,address\n",
        b"name,phone\nA,1\n",
        b"name,address\n,Street\n",
        b"name,address\nA,1 Main St, Kochi\n",
        b"\xff\xfe",
        b"name,address\n" + b"A,B\n" * 21,
    ],
)
def test_rejects_invalid_files(content: bytes) -> None:
    with pytest.raises(CsvValidationError):
        parse(content)
