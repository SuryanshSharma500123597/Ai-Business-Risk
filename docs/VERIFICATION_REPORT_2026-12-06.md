# Verification of the published work, 2026-12-06

Local report, not committed. The work was committed and pushed by the session "AI Business Risk
final integration" (see `docs/FINAL_INTEGRATION_REPORT.md` on the branch). This is a second,
independent check of that result. No new commit or push was made.

## What is on GitHub

| Branch | Commit | Note |
|---|---|---|
| `feature/final-integration` | `cdc74dfc8720ebe4857c72de938444f24fe0fda4` | remote equals local |
| `feature/android-app` | `1338c2f58579b9aa8ec8043ff0abcaf8e3c837dd` | unchanged |
| `main` | `b7872c86a8c6801e3332423201f1281dcd8c8b68` | unchanged, nothing merged |

Commits after `feature/android-app`:

| Commit | Content | Files |
|---|---|---|
| `87c8b55` | experimental bankruptcy models and research code | 20 |
| `baadca3` | period annualisation, score ranges, digital twin | 24 |
| `6db1e41` | manual data, explanations, what-if, specialist evidence | 52 |
| `ef3e2ba` | website redesign and new outputs | 54 |
| `8d6b551` | Android bankruptcy-model screen | 8 |
| `e88081d` | ML research, audits, engine evidence | 130 |
| `88d779e` | README, screenshots, guides | 24 |
| `bc4a479` | note on unpublished documents | 1 |
| `cdc74df` | final integration report | 1 |

No co-author lines. 390 files added or changed against remote `main`. To list them:
`git diff --name-only origin/main..origin/feature/final-integration`

## Exclusions checked (branch tip and every new commit)

None found: the 10 held files; frozen V4FinBench documents; `.env` or key files; databases and
backups; model binaries; model metadata or any other `data/` file; company-level research CSVs;
APKs and build output; `.claude/` or `.tmp/`. A pattern scan of the added text files found no
secrets, Windows user name or personal email. This was an automated scan, not a line-by-line review.

## Local files not published (23)

- 10 held files.
- Company-level research CSVs (5) and verdict modules (3).
- Internal notes: `TEAM_STATUS`, `RESEARCH_DATASETS`, `WEBSITE_FRONTEND_UPDATE`,
  `DOCUMENT_UPLOAD_FEASIBILITY`.
- `design-resources/.gitignore`.

The other 368 local changes are byte-identical to the branch. They still appear as uncommitted on
local `main` because the commits were built without touching that checkout.

## Checks on the final state

| Check | Result |
|---|---|
| Backend tests | 2183 passed, 2 skipped (LightGBM not installed; one V4FinBench test needs its own interpreter), 2 deselected (they rewrite a tracked file) |
| Ruff; mypy | clean; no issues in 294 files |
| Website type check, lint, tests, build | clean; clean; 156 passed; built, one chunk-size warning |
| `flutter analyze`; `flutter test` with live backend | no issues; 24 passed |
| Working tree changed by the checks | no |

## Supervised ML integration

- Backend: `GET /api/v1/analyses/{id}/bankruptcy-models` returned a labelled experimental result,
  401 without sign-in, and left the composite score unchanged (scratch database).
- Android: release APK (`d870ba79...`, matches the published report) shows the "Bankruptcy models"
  screen with warnings and per-model results on an emulator. The old "unavailable" screen is gone.
- Website: covered by its automated tests and the other session's screenshot check only. The local
  page would not open in the in-app browser during this check.

## Licensing and open items

- Models trained on OpenFundex data are not distributed; its licence is unverified. Another machine
  reports the models as unavailable.
- The repository is **public**. Files committed earlier include raw values derived from Kaggle data
  with an unknown or unreviewed licence. Owner decision needed; removal would need a history rewrite.
- `fx-month-end.csv` is from the Federal Reserve H.10 release (US government data).
- Not tested: physical phone, PostgreSQL, Docker, from-scratch install.
- Pending from the other session: profile README, repository description and topics, pull request.
  The front page still shows the old README until `main` is updated.
- Laptop not shut down.
