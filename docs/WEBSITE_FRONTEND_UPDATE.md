# Website frontend update (2026-12-05)

Frontend only. No backend, database, ML, dependency or Git changes.

## Done, on existing APIs

| Area | Change | API |
|---|---|---|
| Dashboard | latest assessment with gauge; riskiest indicators of the highest-scoring company; link to history; degraded-server notice | companies, analyses, risks, explanations, health |
| Sign in and register | show/hide password; live password rules | auth |
| Company | edit name and description (sector and currency only before data exists); delete with confirmation | `PUT`, `DELETE /companies/{id}` |
| History (new) | filter by company and status; compare two runs of one company | analyses, risks |
| Results | score gauge | risks |
| Report tab (new) | stored scores, report, mitigations; browser print | risks, report, mitigations |
| Layout | History in navigation; stacked list tables and larger touch targets on phones; loading placeholder; short motion with reduced-motion support | |

New components: `CompanySettings`, `ScoreGauge`, `TopIndicators`, `ReportSection` (moved out of the
results page). New pages: `HistoryPage`, `ReportPage`. Design rules: `frontend/DESIGN_SYSTEM.md`.

## Needs backend support (not built)

- PDF or file export of a report (only browser printing).
- Showing or editing stored financial figures (the API returns period dates only).
- One summary or history request across companies (the site asks once per company, 50 runs each).
- Password reset, token refresh.
- Document upload (approved, on hold).

## Not verified

- Print output on paper or PDF.
- History comparison against the live backend (the demo data has no company with two runs; covered
  by a test with mocked responses).
- Company delete against the live backend (the confirmation and refusal path are tested).
- Browsers other than the built-in Chromium pane; screen readers.

## Dashboard redesign, phase 1 (2026-12-05)

Dashboard only, plus the sidebar's active state. Summary line instead of coloured blocks; latest assessment with dimension breakdown; sortable, filterable company table on the risk scale; expandable indicators; recent activity. New: `RiskBreakdown`, `CompanyRiskTable`, `dashboard.test.tsx`. `RiskOverview.tsx` (the old bar chart) is no longer used and was kept. Other pages await approval.

## Dashboard redesign V2 (2026-12-05)

Replaces phase 1's layout: navy sidebar with grouped navigation (shared by all signed-in pages), overview figures and severity mix, a deep assessment panel (new `RiskDial`; dimension chart with severity zones, composite line and contributions), filterable and expandable company table, indicator list and activity timeline. Styles in `pages/dashboard.css`. Checked in the demo at 1280 (light, dark), 768 and 375px. Other pages await approval.
