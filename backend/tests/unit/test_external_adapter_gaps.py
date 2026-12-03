"""Offline adapter checks beyond the fixture tests (Stage 2 ingestion verification).

No test touches a network: responses are injected or served by ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from backend.data_engine.ingest.edgar import EdgarAdapter
from backend.data_engine.ingest.fred import FredAdapter
from backend.data_engine.ingest.stooq import StooqAdapter
from backend.data_engine.ingest.world_bank import WorldBankAdapter
from backend.data_engine.ingest.yahoo import MarketSeriesProvider, YahooAdapter

FIXTURES = Path(__file__).parents[1] / "fixtures"


def reply(payload: bytes, status: int = 200) -> Any:
    return lambda *args, **kwargs: httpx.Response(status, content=payload)


def stooq() -> StooqAdapter:
    return StooqAdapter(throttle_seconds=0)


def edgar() -> EdgarAdapter:
    return EdgarAdapter(enabled=True, throttle_seconds=0)


def yahoo() -> YahooAdapter:
    frame = pd.DataFrame({"Close": [1.0]}, index=pd.to_datetime(["2026-01-02"]))
    return YahooAdapter(throttle_seconds=0, download_fn=lambda *args, **kwargs: frame)


def test_offline_cache_miss_is_unavailable_for_every_adapter(tmp_path: Path) -> None:
    cache = str(tmp_path)
    fred = FredAdapter(api_key="", throttle_seconds=0)
    results: list[Any] = [
        fred.fetch_series("X", cache_dir=cache, offline=True),
        WorldBankAdapter(throttle_seconds=0).fetch_indicator("X", cache_dir=cache, offline=True),
        stooq().fetch_series("x", cache_dir=cache, offline=True),
        edgar().fetch_company("1", cache_dir=cache, offline=True),
        yahoo().fetch_series("x", cache_dir=cache, offline=True),
    ]
    assert [result.metadata.status.value for result in results] == ["unavailable"] * 5


def test_http_error_status_is_unavailable_and_not_cached(tmp_path: Path) -> None:
    adapter = FredAdapter(api_key="", throttle_seconds=0)
    failed = adapter.fetch_series("X", cache_dir=str(tmp_path), request=reply(b"busy", 503))
    again = adapter.fetch_series("X", cache_dir=str(tmp_path), offline=True)
    assert failed.metadata.status.value == "unavailable"
    assert again.metadata.status.value == "unavailable"


def test_default_transport_reads_a_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = httpx.Client
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=b"observation_date,X\n2026-01-01,1\n")
    )
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: client(transport=transport))
    series = FredAdapter(api_key="", throttle_seconds=0).fetch_series(
        "X", cache_dir=str(tmp_path)
    )
    assert [point.value for point in series.observations] == [1.0]


def test_stooq_duplicate_dates_are_unavailable(tmp_path: Path) -> None:
    payload = b"Date,Close\n2026-01-02,1\n2026-01-02,2\n"
    series = stooq().fetch_series("x", cache_dir=str(tmp_path), request=reply(payload))
    assert series.metadata.status.value == "unavailable"


def test_stooq_empty_series_is_unavailable(tmp_path: Path) -> None:
    series = stooq().fetch_series("x", cache_dir=str(tmp_path), request=reply(b"Date,Close\n"))
    assert series.metadata.status.value == "unavailable"


def test_stooq_enforces_date_bounds(tmp_path: Path) -> None:
    payload = b"Date,Close\n2026-01-02,1\n2026-01-05,2\n"
    series = stooq().fetch_series(
        "x", cache_dir=str(tmp_path), start=date(2026, 1, 3), request=reply(payload)
    )
    assert [point.date for point in series.observations] == [date(2026, 1, 5)]


def test_edgar_invalid_response_is_not_cached(tmp_path: Path) -> None:
    edgar().fetch_company("1", cache_dir=str(tmp_path), request=reply(b"<html></html>"))
    good = (FIXTURES / "edgar_companyfacts.json").read_bytes()
    result = edgar().fetch_company("1", cache_dir=str(tmp_path), request=reply(good))
    assert result.periods


def test_edgar_does_not_report_year_to_date_as_a_quarter(tmp_path: Path) -> None:
    rows = [
        {"start": start, "end": "2026-06-30", "val": value, "form": "10-Q", "filed": "2026-07-30"}
        for start, value in (("2026-04-01", 100), ("2026-01-01", 190))
    ]
    body = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}}}}}
    periods = edgar().fetch_company(
        "2", cache_dir=str(tmp_path), request=reply(json.dumps(body).encode())
    ).periods
    quarters = [p for p in periods if p.frequency.value == "quarterly"]
    assert [(p.period_start, p.revenue) for p in quarters] == [(date(2026, 4, 1), 100.0)]


def test_yahoo_records_retrieval_time(tmp_path: Path) -> None:
    assert yahoo().fetch_series("x", cache_dir=str(tmp_path)).metadata.retrieved_at is not None


def test_provider_falls_back_with_an_injected_request(tmp_path: Path) -> None:
    def fail(*args: object, **kwargs: object) -> httpx.Response:
        raise httpx.ConnectError("down")

    series = MarketSeriesProvider(stooq(), yahoo()).fetch_series(
        "x", cache_dir=str(tmp_path), request=fail
    )
    assert series.metadata.source == "yahoo"


def facts(*rows: tuple[str | None, str, float, str]) -> bytes:
    """Company facts with revenue durations and total-assets instants (``start`` is None)."""

    def row(start: str | None, end: str, value: float, form: str) -> dict[str, Any]:
        base = {"end": end, "val": value, "form": form, "filed": "2026-08-01"}
        return {**base, "start": start} if start else base

    body = {
        "Revenues": {"units": {"USD": [row(*r) for r in rows if r[0]]}},
        "Assets": {"units": {"USD": [row(*r) for r in rows if not r[0]]}},
    }
    return json.dumps({"facts": {"us-gaap": body}}).encode()


def test_edgar_annual_report_keeps_the_year_not_its_last_quarter(tmp_path: Path) -> None:
    payload = facts(
        ("2025-01-01", "2025-12-31", 400.0, "10-K"),
        ("2025-10-01", "2025-12-31", 110.0, "10-K"),
        (None, "2025-12-31", 900.0, "10-K"),
    )
    periods = edgar().fetch_company("4", cache_dir=str(tmp_path), request=reply(payload)).periods
    assert [(p.frequency.value, p.revenue, p.total_assets) for p in periods] == [
        ("annual", 400.0, 900.0)
    ]


def test_edgar_year_to_date_alone_leaves_the_flow_missing(tmp_path: Path) -> None:
    payload = facts(
        ("2026-01-01", "2026-06-30", 190.0, "10-Q"), (None, "2026-06-30", 900.0, "10-Q")
    )
    periods = edgar().fetch_company("5", cache_dir=str(tmp_path), request=reply(payload)).periods
    assert [(p.period_start, p.revenue, p.total_assets) for p in periods] == [
        (date(2026, 4, 1), None, 900.0)
    ]


def test_unusable_cached_entry_is_replaced_by_the_next_good_response(tmp_path: Path) -> None:
    key_args: dict[str, Any] = {"cache_dir": str(tmp_path)}
    stooq().fetch_series("x", request=reply(b"Date,Close\n"), **key_args)
    series = stooq().fetch_series("x", request=reply(b"Date,Close\n2026-01-02,1\n"), **key_args)
    assert (series.metadata.status.value, len(series.observations)) == ("fetched", 1)


def test_edgar_empty_company_facts_are_unavailable(tmp_path: Path) -> None:
    result = edgar().fetch_company("6", cache_dir=str(tmp_path), request=reply(b"{}"))
    assert result.metadata.status.value == "unavailable"
