# Document upload and extraction: backend feasibility audit

Date: 2026-12-05. Status: **approved 2026-12-05; CSV and .xlsx implemented 2026-12-06** (extract endpoints, website and Android screens, tests). PDF, .xls and OCR are not implemented. The audit text below is the original design.
Audited: the working tree (including uncommitted changes), Python 3.12.10.

## Verdict

Feasible, with additive changes only. Existing API contracts, database tables, risk engine and ML
models stay as they are. CSV and Excel are low risk. Text-based PDF is medium risk. Scanned PDF
(OCR) is high risk and should come last.

The design: **upload -> extract candidates -> user reviews and corrects -> existing endpoints**.
The new code only proposes values; nothing is stored until the user submits them.

## 1. Current architecture and operations

`app/api` (FastAPI routers) -> `app/services` (ownership, audit) -> `data_engine`
(contracts, validation, storage), `risk_engine`, `ml_engine`, `agents`, `simulation`.

The running app has **44 operations** (counted from its OpenAPI document), by first path segment:
`analyses` 19, `companies` 8, `breach-policies` 5, `auth` 3, `scenarios` 3, `weights` 3, `audit` 1,
`stress-tests` 1, `health` 1. The full table is in `docs/01_architecture/api.md` section 5.
None accepts a file, and I found no request body-size limit in the app. `python-multipart`, `openpyxl`, `xlrd`, `pdfplumber`, `pytesseract` and
`defusedxml` are not installed; no Tesseract program was found.

The route that matters already exists: `POST /api/v1/companies/{id}/financials`
-> `CompanyService.add_financials` -> `check_manual_periods` -> `append_periods`
(identity checks and 70% coverage gate) -> `financial_periods` and `financials`.

## 2. Where the new APIs go

| Piece | Location (new files) |
|---|---|
| Router | `backend/app/api/documents.py` |
| Response schemas | `backend/app/schemas/documents.py` |
| Orchestration, limits, audit | `backend/app/services/documents.py` |
| Parsers and label mapping | `backend/data_engine/ingest/documents/` |

Proposed operations (44 -> 46):

- `POST /api/v1/companies/{company_id}/documents/extract` (multipart: `file`, optional `sheet`
  or `pages`). Owner only, `data_origin = manual` only, writes no financial data. Returns `200`.
- `GET /api/v1/documents/template` returns the CSV template with the canonical column names.

Proposed response (draft, to be agreed):

```text
{ file_type, currency_detected|null, unit_detected|null,
  periods: [ { period_start|null, period_end|null, frequency|null,
               fields: { <canonical_name>: { value|null, raw_text, source_label,
                         location (sheet+cell or page+row), method: "direct"|"derived",
                         needs_review, note } } } ],
  unmapped_rows: [...], warnings: [...] }
```

Existing files touched: `app/main.py` (register router), `pyproject.toml` and
`requirements-lock.txt`, the OpenAPI operation test, `api.md`; `Dockerfile` only for OCR.

## 3. Compatibility with the feature schema

The production input schema is `PeriodFinancials` (`data_engine/contracts.py`): dates, frequency,
source and 26 numeric fields, plus optional concentration and exposure blocks. Extraction targets
these names. ML features are ratios derived from stored periods (`ml_engine/features.py`), so the
anomaly model needs **no change**. The supervised research models use different public-dataset
features and are not part of this path.

Required for the coverage gate (latest period, at least 70% of nine): `revenue, cogs, cash,
current_assets, current_liabilities, total_assets, total_liabilities, equity, interest_expense`.

Constraints that real documents will hit:

| Constraint | Effect | Handling |
|---|---|---|
| Statements often say "in lakhs / crores / thousands" | the API stores whole units and converts nothing | detect the stated unit, show original and converted value, convert only after explicit user confirmation (**needs your decision**) |
| Some fields are not single lines (for example `cogs`, `total_liabilities` in Indian statements) | would need summing | mark `derived`, show the parts and formula, require confirmation; never fill a gap silently |
| Balance sheet must balance within 0.5%; other identities checked | one wrong cell rejects the submission | run the same checks at review time and show them |
| One frequency per company; no overlapping periods | annual PDF cannot join a monthly series | tell the user before submitting; use a separate company |
| An annual report usually gives 2 periods | anomaly model needs 8; stress testing needs 12 monthly | scores still run; show what is unavailable and why |
| Monthly flows are not annualised by frozen formulas | known caveat (`docs/research/period-length-impact-study.md`) | keep the existing reading warnings |
| `currency` limited to INR, USD, EUR | others rejected | reject with a clear message |

## 4. Parsing libraries

| Format | Library | Licence (confirm when installing) | Notes |
|---|---|---|---|
| CSV | standard `csv` | PSF | read as text; parse numbers explicitly (Indian grouping, brackets as negative; blank stays null) |
| XLSX | `openpyxl` 3.1.5 + `defusedxml` 0.7.1 | MIT; PSF | `read_only`, `data_only`; a formula with no cached value is "not found" |
| XLS | `xlrd` 2.0.2 | BSD | reads legacy `.xls` only |
| PDF (text) | `pdfplumber` 0.11.11 | MIT | text and tables; layouts vary |
| Upload form | `python-multipart` 0.0.34 | Apache-2.0 | required by FastAPI for files |
| OCR | `pytesseract` 0.3.13 + `pypdfium2` + Tesseract | Apache-2.0 / BSD or Apache | optional phase |

Versions are the latest listed by pip on the audit date; none was installed or tried.
Avoid PyMuPDF (AGPL).

Mapping is a **reviewed synonym table** (for example "finance costs" -> `interest_expense`), with
exact or normalised matches only. Ambiguous or unmatched labels are returned for the user to
assign. An LLM extractor is **not recommended**: it can produce numbers that are not in the file
and would send financial documents to an outside provider.

## 5. Scanned PDFs and OCR

Detect scans (selected pages with little or no extractable text). Before OCR exists, return a
clear "scanned document not supported yet" error.

OCR needs the Tesseract program on the host (Windows installer; `apt-get install tesseract-ocr`
in Docker), page rendering at about 300 DPI, and a table reconstruction step, which is the hard
part. Expect errors such as misread digits and lost minus signs. So every OCR value is
`needs_review`, shown beside its page location. English only to start.

## 6. Temporary files and validation

- Accept `.csv .xlsx .xls .pdf` only; check the content signature too, not the name or MIME type.
- Reject `.xlsm`, encrypted or password-protected files, and CSV that is not text.
- Limits (proposed): 10 MB; XLSX uncompressed 50 MB (zip bomb); 5,000 rows, 100 columns,
  20 sheets; PDF 15 processed pages, chosen by the user from a longer report.
- **Enforce the size limit before the form is parsed.** FastAPI reads multipart bodies before the
  authentication dependency runs, so the route needs a streaming byte limit in middleware.
- Use a private temporary directory per request, a generated file name, never the user's name as
  a path; delete in `finally`. Starlette's own spool file is closed after the request. A crash can
  leave files, so clear the app's temp folder at startup.
- Run PDF and OCR parsing in a subprocess with a timeout so a bad file can be killed.
- Never execute macros or formulas, follow external links or open embedded files.
- Rate-limit per user (reuse `rate_limit.py`); limit concurrent extractions.
- Logs and audit hold type, size and counts, never values, file content or file names.
- Errors use the existing envelope and codes (`VALIDATION_ERROR` with a reason).

## 7. Website and Android sharing

Both clients call the same two operations with the same bearer token, then the existing
`/financials` and `/analyses`. All parsing and mapping stays on the server.

- Website: the API helper sends JSON only, so it needs a `FormData` variant and a review page,
  reusing checks from `lib/financials.ts`. The Vite proxy already forwards `/api`.
- Android: file picker plus multipart upload with progress; no CORS change.
- The web entry form assumes monthly periods; the review screen on both must also handle quarterly
  and annual ones.

The final body is the existing `{periods, currency, unit: "units"}`, with
`source` such as `"upload_pdf"` (allowed; mixing sources adds a `MIXED_SOURCES` warning).

## 8. Database changes

**None required.** Extraction is stateless, files are not kept, and the existing `audit_log` records
the event. Trade-off: the review draft is lost if the app closes, and there is no stored record of
which page a value came from. If the report or viva needs that traceability, one optional
`document_extractions` table (migration `0007`) can be added later.

## 9. Phases and tests

| Phase | Scope | Done when |
|---|---|---|
| 0 | Decisions below; response schema; sample files | agreed |
| 1 | Endpoint, limits, security, CSV and template | CSV -> review payload -> stored -> assessed through the API |
| 2 | XLSX and XLS | same, with multi-sheet selection |
| 3 | Text PDF, unit detection, derived fields | measured on sample statements |
| 4 | Web review page | works end to end in the browser |
| 5 | Android screens 7 and 8 | works on emulator and a phone |
| 6 (optional) | OCR | measured accuracy is acceptable to you |

Backend work (1-3) is useful by itself; stop after any phase if time is short.

Tests:

- Parsers: number formats, blanks, negatives, units, duplicate and unknown labels, merged cells,
  uncached formulas. **A missing value must come back null.**
- Security: wrong signature, oversize (including without a token), zip bomb, encrypted, corrupt,
  macro file, path-like name, another user's company, rate limit, temp files removed on failure.
- Integration: extract, submit and analyse; same numbers as manual entry give the same score;
  extraction alone writes no financial rows.
- Regression: existing 44 operations unchanged; full backend and frontend suites.
- Extraction accuracy: a small hand-labelled set (synthetic files plus a few public statements);
  report correct, wrong and missed fields per format. **Wrong values matter more than missed ones.**
  No accuracy figure is claimed until measured.

## Decisions needed

1. Unit conversion (lakhs, crores, thousands) with explicit confirmation: allow? (Recommended: yes.)
2. OCR: include later, or leave scanned PDFs unsupported? (Recommended: leave until 1-5 work.)
3. Approve new dependencies: `python-multipart, openpyxl, defusedxml, xlrd, pdfplumber`.
4. PDF scope: balance sheet, profit and loss and cash flow from typical English statements, not
   any layout. (Recommended: accept this limit.)
5. Stateless review with no new table? (Recommended: yes.)
