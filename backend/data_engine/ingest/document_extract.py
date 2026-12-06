"""Read monthly financial figures from an uploaded CSV or Excel (.xlsx) file.

The extractor only *proposes* values. Nothing is stored here: the user reviews and corrects the
proposal, and the existing financials endpoint validates and stores it.

Rules: a blank or unreadable cell stays missing (never zero); amounts are never rescaled (a stated
unit such as "lakhs" only produces a warning); labels are matched to canonical fields by an exact,
normalised synonym table, anything else is returned as unmapped.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, datetime
from typing import Any

MAX_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 100
MAX_MONTHS = 120

_FIELDS: dict[str, list[str]] = {
    "revenue": ["revenue", "sales", "net sales", "total revenue", "turnover", "revenue from operations"],
    "cogs": ["cogs", "cost of goods sold", "cost of sales", "cost of revenue"],
    "gross_profit": ["gross profit", "gross margin"],
    "opex": ["opex", "operating expenses", "operating expense"],
    "ebitda": ["ebitda"],
    "da": ["da", "depreciation", "depreciation and amortisation", "depreciation and amortization"],
    "ebit": ["ebit", "operating profit", "operating income"],
    "interest_expense": ["interest expense", "interest", "finance costs", "finance cost"],
    "tax": ["tax", "income tax", "tax expense"],
    "net_income": ["net income", "net profit", "profit after tax", "pat"],
    "cash": ["cash", "cash and cash equivalents", "cash and bank"],
    "receivables": ["receivables", "accounts receivable", "trade receivables"],
    "inventory": ["inventory", "inventories", "stock"],
    "payables": ["payables", "accounts payable", "trade payables"],
    "current_assets": ["current assets", "total current assets"],
    "current_liabilities": ["current liabilities", "total current liabilities"],
    "total_assets": ["total assets"],
    "total_liabilities": ["total liabilities"],
    "equity": ["equity", "total equity", "shareholders equity", "shareholders funds", "net worth"],
    "total_debt": ["total debt", "debt", "borrowings", "total borrowings"],
    "st_debt": ["short term debt", "st debt", "short term borrowings"],
    "lt_debt": ["long term debt", "lt debt", "long term borrowings"],
    "capex": ["capex", "capital expenditure"],
    "ocf": ["ocf", "operating cash flow", "cash from operations", "net cash from operating activities"],
    "fcf": ["fcf", "free cash flow"],
    "dividends": ["dividends", "dividends paid"],
}
_SYNONYMS = {syn: key for key, syns in _FIELDS.items() for syn in syns}
FIELD_KEYS = list(_FIELDS)

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_UNIT_WORDS = re.compile(r"\b(lakhs?|lacs?|crores?|thousands?|millions?|billions?|in 000s?|'000)\b", re.I)


class ExtractionError(ValueError):
    """The file cannot be read; the message is safe to show to the user."""


def _norm(text: Any) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", str(text).lower().replace("&", " and "))
    return re.sub(r"\s+", " ", s).strip()


def _month_of(cell: Any) -> str | None:
    """'YYYY-MM' for a date or a month-like text, else None."""
    if isinstance(cell, (datetime, date)):
        return f"{cell.year:04d}-{cell.month:02d}"
    if not isinstance(cell, str):
        return None
    t = cell.strip()
    if m := re.fullmatch(r"(\d{4})[-/](\d{1,2})(?:[-/]\d{1,2})?(?:[ T].*)?", t):
        y, mo = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"(\d{1,2})[-/](\d{4})", t):
        mo, y = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"([A-Za-z]{3})[a-z]*[ \-,]+(\d{2}|\d{4})", t):
        mo = _MONTHS.get(m[1].lower(), 0)
        y = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
    else:
        return None
    return f"{y:04d}-{mo:02d}" if 1 <= mo <= 12 and 1900 <= y <= 2200 else None


def _number(cell: Any) -> float | None:
    """A numeric value, or None when blank or not a number. Never guesses."""
    if cell is None or isinstance(cell, bool):
        return None
    if isinstance(cell, (int, float)):
        return float(cell) if cell == cell and abs(cell) != float("inf") else None
    t = str(cell).strip()
    if t in ("", "-", "--", "—", "n/a", "N/A", "NA", "null", "None"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = re.sub(r"[()\s,$€₹]|INR|USD|EUR|Rs\.?", "", t.strip("()") if neg else t)
    try:
        v = float(t)
    except ValueError:
        return None
    if v != v or abs(v) == float("inf"):
        return None
    return -v if neg else v


def _read_csv(data: bytes) -> list[list[Any]]:
    if b"\x00" in data[:4096]:
        raise ExtractionError("this is not a text CSV file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows: list[list[Any]] = []
    for row in csv.reader(io.StringIO(text), dialect):
        rows.append([c.strip() for c in row][:MAX_COLS])
        if len(rows) > MAX_ROWS:
            raise ExtractionError(f"too many rows (limit {MAX_ROWS})")
    return rows


def _read_xlsx(data: bytes) -> tuple[list[list[Any]], list[str]]:
    if not data.startswith(b"PK"):
        raise ExtractionError("this is not a valid .xlsx file (encrypted, legacy .xls or corrupt)")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            if "xl/workbook.xml" not in names:
                raise ExtractionError("this is not an Excel workbook")
            if any(n.endswith("vbaProject.bin") for n in names):
                raise ExtractionError("workbooks with macros are not accepted")
            if sum(i.file_size for i in zf.infolist()) > MAX_UNCOMPRESSED:
                raise ExtractionError("the workbook is too large when unpacked")
    except zipfile.BadZipFile:
        raise ExtractionError("the file is corrupt") from None
    from openpyxl import load_workbook  # imported late: only needed for .xlsx

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ExtractionError("the workbook could not be read") from None
    warnings: list[str] = []
    try:
        names = wb.sheetnames
        for name in names:
            rows: list[list[Any]] = []
            for row in wb[name].iter_rows(values_only=True, max_col=MAX_COLS):
                if any(c not in (None, "") for c in row):
                    rows.append(list(row))
                if len(rows) > MAX_ROWS:
                    raise ExtractionError(f"too many rows (limit {MAX_ROWS})")
            if rows:
                if len(names) > 1:
                    warnings.append(f"Only the first sheet with data ('{name}') was read.")
                return rows, warnings
    finally:
        wb.close()
    raise ExtractionError("the workbook has no data")


def _by_columns(rows: list[list[Any]], values: dict, matched: list, unmapped: list) -> bool:
    """Layout A: first column = line item, a header row holds the months."""
    for hi, header in enumerate(rows[:15]):
        cols = {ci: _month_of(c) for ci, c in enumerate(header) if ci > 0 and _month_of(c)}
        if len(cols) < 1:
            continue
        for row in rows[hi + 1 :]:
            if not row or row[0] in (None, ""):
                continue
            key = _SYNONYMS.get(_norm(row[0]))
            if key is None:
                unmapped.append(str(row[0]).strip())
                continue
            matched.append({"label": str(row[0]).strip(), "field": key})
            for ci, month in cols.items():
                v = _number(row[ci]) if ci < len(row) else None
                if v is not None:
                    values.setdefault(month, {})[key] = v
        values.setdefault("__months__", {}).update({m: 1 for m in cols.values()})
        return True
    return False


def _by_rows(rows: list[list[Any]], values: dict, matched: list, unmapped: list) -> bool:
    """Layout B: one row per month, a column per field (the template layout)."""
    for hi, header in enumerate(rows[:15]):
        fields = {ci: _SYNONYMS.get(_norm(c)) for ci, c in enumerate(header) if c not in (None, "")}
        mapped = {ci: k for ci, k in fields.items() if k}
        if not mapped:
            continue
        pcol = next((ci for ci in range(len(header)) if ci not in mapped), None)
        if pcol is None:
            continue
        for ci, c in enumerate(header):
            if ci not in mapped and ci != pcol and c not in (None, ""):
                unmapped.append(str(c).strip())
        for ci, k in mapped.items():
            matched.append({"label": str(header[ci]).strip(), "field": k})
        months: dict[str, int] = {}
        for row in rows[hi + 1 :]:
            month = _month_of(row[pcol]) if pcol < len(row) else None
            if month is None:
                continue
            months[month] = 1
            for ci, k in mapped.items():
                v = _number(row[ci]) if ci < len(row) else None
                if v is not None:
                    values.setdefault(month, {})[k] = v
        if months:
            values.setdefault("__months__", {}).update(months)
            return True
    return False


def extract(data: bytes, filename: str) -> dict[str, Any]:
    """Return the proposed monthly figures of a CSV or .xlsx file (``ExtractionError`` if unreadable)."""
    if not data:
        raise ExtractionError("the file is empty")
    if len(data) > MAX_BYTES:
        raise ExtractionError(f"the file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    warnings: list[str] = []
    if ext == "csv":
        file_type, rows = "csv", _read_csv(data)
    elif ext == "xlsx":
        file_type = "xlsx"
        rows, warnings = _read_xlsx(data)
    else:
        raise ExtractionError("only .csv and .xlsx files are supported (save an old .xls as .xlsx)")

    values: dict[str, Any] = {}
    matched: list[dict[str, str]] = []
    unmapped: list[str] = []
    if not (_by_columns(rows, values, matched, unmapped) or _by_rows(rows, values, matched, unmapped)):
        raise ExtractionError(
            "no months were found. Put months (for example 2025-01) in the header row, "
            "or one month per row; use the template"
        )
    months = sorted(values.pop("__months__"))
    if len(months) > MAX_MONTHS:
        raise ExtractionError(f"more than {MAX_MONTHS} months")
    first, last = months[0], months[-1]
    y, m = int(first[:4]), int(first[5:])
    span: list[str] = []
    while f"{y:04d}-{m:02d}" <= last:
        span.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    if len(span) > MAX_MONTHS:
        raise ExtractionError(f"the months span more than {MAX_MONTHS} months")
    if len(span) != len(months):
        warnings.append("Some months between the first and last are missing; they are left empty.")

    sample = " ".join(str(c) for r in rows[:8] for c in r if isinstance(c, str))
    if unit := _UNIT_WORDS.search(sample):
        warnings.append(
            f"The file mentions '{unit.group(0)}'. Amounts must be whole currency units; nothing "
            "was converted. Fix the figures before saving."
        )
    if not any(values.values()):
        warnings.append("No numeric values were found for the recognised line items.")
    if unmapped:
        warnings.append(f"{len(unmapped)} label(s) were not recognised and were ignored.")
    return {
        "file_type": file_type,
        "months": span,
        "values": {m: values.get(m, {}) for m in span},
        "matched": matched,
        "unmapped": unmapped[:50],
        "warnings": warnings,
    }
