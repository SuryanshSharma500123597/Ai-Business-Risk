# HGB Feature Compatibility Analysis

**Document scope:** M7-C — HistGradientBoosting (HGB) feature compatibility between the UCI Taiwanese Bankruptcy Prediction benchmark and the production Phase 5 feature pipeline.

**Status:** HGB remains a research/benchmark-only model; no production integration. Updated in Phase C with measured facts (see `docs/ml-engine/model-comparison.md`).

Why it is not integrated, and what would be needed to reconsider: [HGB integration blocker](hgb-integration-blocker.md) (accepted by the owner on 2026-12-03).

---

## 1. UCI Benchmark Schema (94 features)

**Source:** UCI Taiwanese Bankruptcy Prediction dataset (dataset id 572, DOI 10.24432/C5004D, CC BY 4.0)

| Property | Value |
|----------|-------|
| Rows | 6,819 |
| Columns | 96 (target `Bankrupt?` + 95 feature columns) |
| Features used by the model | **94** (95 minus the constant ` Net Income Flag`) |
| Positive class (`Bankrupt?==1`) | 220 (3.2263%) |
| Constant columns dropped | ` Net Income Flag` |
| Missing cells | 0 |
| Non-finite values | 0 |

**Feature names:** The 94 names are the CSV header of `data/raw/uci/data.csv` (SHA-256 pinned) and are listed in `data/processed/uci-bankruptcy/phase_c_model_comparison.json`; the saved artifact stores them with surrounding whitespace stripped. **Definitions, units and scaling are not documented**, and the data shows the ratio columns are rescaled (only 70 of 94 lie entirely in [0,1]; Current Ratio has median 0.0106; 24 columns reach 1e6 to 1e10). A name-to-name mapping to the application's raw ratios is therefore not valid.

**Reference:** `docs/external-evaluation/uci-bankruptcy-benchmark-report.md`, `data/processed/uci-bankruptcy/benchmark_results.json`

---

## 2. Production Phase 5 Schema (27 features)

**Source:** `backend/ml_engine/features.py` — `_ordered_columns()`

| Category | Count | Features |
|----------|-------|----------|
| Base ratios | 14 | gross_margin, operating_margin, net_margin, roa, roe, debt_to_equity, debt_to_ebitda, current_ratio, quick_ratio, cash_ratio, st_obligation_coverage, dso, dio, dpo |
| Cash Conversion Cycle | 1 | ccc |
| Period-over-period deltas | 6 | gross_margin_delta, operating_margin_delta, net_margin_delta, roa_delta, current_ratio_delta, dso_delta |
| Rolling volatility | 6 | gross_margin_rollvol, operating_margin_rollvol, net_margin_rollvol, roa_rollvol, current_ratio_rollvol, dso_rollvol |
| **Total** | **27** | |

**Feature names:** Fully documented in `backend/ml_engine/features.py:121-130`.

---

## 3. Feature Compatibility Matrix

| # | UCI Feature | Production Feature | Classification | Reason |
|---|-------------|-------------------|----------------|--------|
| 1–94 | *(94 UCI features — names in the CSV header, definitions and scaling undocumented)* | *(27 production features — see Section 2)* | **NOT ESTABLISHED** | Names alone do not give equivalent definitions or units, and the columns are visibly rescaled. No mapping can be verified. |

**Summary:**

| Classification | Count |
|----------------|-------|
| Exact compatible | 0 |
| Mathematically derivable with valid inputs | 0 |
| Partially compatible | 0 |
| Incompatible | 0 |
| Not established | 94 (UCI) vs 27 (production) |

**Feature gap:** the two schemas are not comparable one-to-one; at most a few dozen UCI columns even resemble quantities in `PeriodFinancials`, and the 27 production features include deltas and rolling volatilities with no UCI counterpart.

---

## 4. Compatibility Decision

**Decision:** HGB is **INCOMPATIBLE** with the production application for direct inference.

**Reasoning:**

1. **Feature mismatch:** The UCI-trained HGB model expects 94 specific columns. The production Phase 5 pipeline generates 27 different features. The gap cannot be bridged without documented definitions and scaling for the UCI columns.

2. **Undocumented UCI definitions and scaling:** The names are available but their definitions and scaling are not. Even if some production features share similar names (e.g., `current_ratio`), their mathematical definitions, units, and time periods may differ from the UCI counterparts. Similar names do not imply equivalence.

3. **No synthetic feature generation:** Per M7 requirements, synthetic features must not be generated from unrelated ratios, and zeros/arbitrary defaults must not be used for missing features.

4. **No arbitrary imputation:** Missing features cannot be silently zero-filled to force predictions.

---

## 5. Production Behavior

When the production application requests HGB inference:

| Condition | Response |
|-----------|----------|
| All 94 UCI features available (cleaned names) | Run HGB inference (not currently possible from application data) |
| Some or all UCI features missing | Return `status: "insufficient_features"`, `probability: None`, `unavailable: true` |
| No UCI features available | Return `status: "unavailable"`, `probability: None`, `unavailable: true` |

HGB is **optional and non-blocking**. The rest of the business risk analysis (Phase 4 financial risk score, Phase 5 anomaly score) continues normally regardless of HGB availability.

---

## 6. What Would Be Needed for Production Integration

To integrate HGB into production, the following would be required:

1. **Obtain the UCI feature definitions** — The mathematical definition and scaling of each of the 94 features from the UCI 572 / TEJ documentation.

2. **Implement feature mapping** — For each UCI feature, determine whether the production application collects the required raw financial data and can compute the feature using the same formula and units.

3. **Validate the mapping** — Unit tests for every feature formula, unit conversion, edge case (zero denominators, negative values), and exact feature ordering.

4. **Retrain or map** — Either retrain HGB on the 27 production features (losing UCI benchmark comparability) or implement the full 94-feature pipeline.

Until these steps are completed, HGB remains a **research/benchmark-only model**.

---

## 7. References

- `backend/ml_engine/features.py` — Production Phase 5 feature builder (27 features)
- `backend/ml_engine/models.py` — HGB config (`HIST_GRADIENT_BOOSTING_CONFIG`, `HIST_GRADIENT_BOOSTING_N_FEATURES = 94`, corrected from 95 in Phase C)
- `backend/ml_engine/hist_gradient_boosting.py` — HGB inference implementation
- `data/processed/uci-bankruptcy/benchmark_results.json` — UCI benchmark results
- `docs/external-evaluation/uci-bankruptcy-benchmark-report.md` — UCI benchmark report
- `docs/external-evaluation/uci-bankruptcy-benchmark-plan.md` — UCI benchmark plan