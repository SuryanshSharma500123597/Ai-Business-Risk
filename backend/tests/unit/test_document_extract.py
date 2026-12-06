"""CSV/XLSX extraction: values are proposed, never invented or rescaled."""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from backend.data_engine.ingest.document_extract import ExtractionError, extract

WIDE = (
    "Line item,2025-01,Feb 2025,2025-03\n"
    "Revenue,\"1,000\",2000,(300)\n"
    "Cost of sales,-,500,\n"
    "Finance costs,10,abc,30\n"
    "Mystery row,1,2,3\n"
).encode()


def test_wide_layout_blank_stays_missing_and_negative_brackets() -> None:
    out = extract(WIDE, "a.csv")
    assert out["months"] == ["2025-01", "2025-02", "2025-03"]
    assert out["values"]["2025-01"] == {"revenue": 1000.0, "interest_expense": 10.0}
    assert out["values"]["2025-02"] == {"revenue": 2000.0, "cogs": 500.0}
    assert out["values"]["2025-03"]["revenue"] == -300.0
    assert "cogs" not in out["values"]["2025-03"]
    assert out["unmapped"] == ["Mystery row"]


def test_row_layout() -> None:
    data = b"Month,Revenue,Cash\n2025-01,100,5\n2025-02,200,\n"
    out = extract(data, "a.csv")
    assert out["values"] == {"2025-01": {"revenue": 100.0, "cash": 5.0}, "2025-02": {"revenue": 200.0}}


def test_unit_words_warn_but_do_not_convert() -> None:
    data = b"Amounts in lakhs,2025-01\nRevenue,5\n"
    out = extract(data, "a.csv")
    assert out["values"]["2025-01"]["revenue"] == 5.0
    assert any("lakhs" in w for w in out["warnings"])


def test_xlsx_and_macro_and_corrupt() -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(["Item", "2025-01", "2025-02"])
    ws.append(["Total assets", 10, 20])
    buf = io.BytesIO()
    wb.save(buf)
    out = extract(buf.getvalue(), "a.xlsx")
    assert out["values"]["2025-02"] == {"total_assets": 20.0}
    with pytest.raises(ExtractionError):
        extract(b"not a zip", "a.xlsx")
    with pytest.raises(ExtractionError):
        extract(b"x", "a.pdf")
    with pytest.raises(ExtractionError):
        extract(b"", "a.csv")
    with pytest.raises(ExtractionError):
        extract(b"\x00\x01\x02" * 10, "a.csv")
    with pytest.raises(ExtractionError):
        extract(b"hello,world\n1,2\n", "a.csv")
