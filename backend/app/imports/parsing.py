import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from datetime import date

from app.classification.normalize import normalize_text
from app.utils.dates import parse_iso_date
from app.utils.money import MoneyFormatError, parse_decimal_to_cents

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 10_000
FORMULA_PREFIXES = ("=", "+", "@")
TRANSFER_HINTS = ("transfer", "转账", "轉賬", "内部转账", "內部轉賬")


class CsvFileError(ValueError):
    pass


@dataclass
class ParsedCsvRow:
    row_no: int
    raw: dict[str, str]
    parsed_date: date | None = None
    parsed_amount_cents: int | None = None
    parsed_description: str | None = None
    parsed_merchant: str | None = None
    external_id: str | None = None
    kind_cell: str | None = None
    category_cell: str | None = None
    refund_reference: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def read_csv_bytes(content: bytes) -> str:
    if len(content) > MAX_UPLOAD_BYTES:
        raise CsvFileError("CSV files must be 5 MB or smaller")
    if not content.strip():
        raise CsvFileError("CSV file is empty")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvFileError("CSV files must be UTF-8") from exc


def file_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def inspect_csv(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = read_csv_bytes(content)
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise CsvFileError("CSV file has no header row")
    headers = [name.strip() for name in reader.fieldnames if name is not None and name.strip()]
    if not headers:
        raise CsvFileError("CSV file has no header row")
    samples: list[dict[str, str]] = []
    for index, row in enumerate(reader):
        if index >= 5:
            break
        samples.append({key: (row.get(key) or "") for key in reader.fieldnames if key})
    return headers, samples


def parse_mapped_csv(content: bytes, mapping: dict[str, str | None]) -> list[ParsedCsvRow]:
    text = read_csv_bytes(content)
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise CsvFileError("CSV file has no header row")
    headers = {name.strip(): name for name in reader.fieldnames if name}
    for required in ("date_column", "description_column", "amount_column"):
        column = mapping.get(required)
        if not column or column not in headers:
            raise CsvFileError(f"Required column is missing: {required}")
    rows: list[ParsedCsvRow] = []
    for offset, raw_row in enumerate(reader):
        if offset >= MAX_DATA_ROWS:
            raise CsvFileError("CSV files must contain at most 10000 data rows")
        raw = {key: (raw_row.get(key) or "").strip() for key in reader.fieldnames if key}
        parsed = ParsedCsvRow(row_no=offset + 2, raw=raw)
        _fill_row(parsed, raw, headers, mapping)
        rows.append(parsed)
    if not rows:
        raise CsvFileError("CSV file has no data rows")
    return rows


def _cell(raw: dict[str, str], headers: dict[str, str], column: str | None) -> str:
    if not column:
        return ""
    original = headers.get(column, column)
    return (raw.get(original) or raw.get(column) or "").strip()


def _fill_row(parsed: ParsedCsvRow, raw: dict[str, str], headers: dict[str, str], mapping: dict[str, str | None]) -> None:
    date_text = _cell(raw, headers, mapping.get("date_column"))
    description = _cell(raw, headers, mapping.get("description_column"))
    amount_text = _cell(raw, headers, mapping.get("amount_column"))
    merchant = _cell(raw, headers, mapping.get("merchant_column")) or None
    external = _cell(raw, headers, mapping.get("external_id_column"))
    kind = _cell(raw, headers, mapping.get("kind_column")) or None
    category = _cell(raw, headers, mapping.get("category_column")) or None
    refund_reference = _cell(raw, headers, mapping.get("refund_reference_column")) or None
    if description.startswith(FORMULA_PREFIXES) or (merchant or "").startswith(FORMULA_PREFIXES):
        parsed.warnings.append("FORMULA_TEXT")
    if not description:
        parsed.errors.append("DESCRIPTION_MISSING")
    else:
        parsed.parsed_description = description[:500]
    parsed.parsed_merchant = merchant[:120] if merchant else None
    parsed.external_id = external or None
    parsed.kind_cell = kind
    parsed.category_cell = category
    parsed.refund_reference = refund_reference
    if not date_text:
        parsed.errors.append("DATE_INVALID")
    else:
        try:
            parsed.parsed_date = parse_iso_date(date_text)
        except ValueError:
            parsed.errors.append("DATE_INVALID")
    if not amount_text:
        parsed.errors.append("AMOUNT_INVALID")
    else:
        try:
            parsed.parsed_amount_cents = parse_decimal_to_cents(amount_text)
            if parsed.parsed_amount_cents == 0:
                parsed.errors.append("AMOUNT_INVALID")
        except MoneyFormatError:
            parsed.errors.append("AMOUNT_INVALID")


def raw_json(raw: dict[str, str]) -> str:
    return json.dumps(raw, ensure_ascii=False, separators=(",", ":"))


def transfer_hint(description: str | None, merchant: str | None, kind_cell: str | None) -> bool:
    if (kind_cell or "").strip().casefold() == "transfer":
        return True
    blob = normalize_text(f"{merchant or ''} {description or ''}")
    return any(normalize_text(hint) in blob for hint in TRANSFER_HINTS)
