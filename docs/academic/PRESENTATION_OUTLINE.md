# Presentation outline (college evaluation)

*About 12 minutes of slides and 8 minutes of live demonstration. This is an outline with talking points, not a
designed slide deck. Facts and figures come from the [project report](FINAL_PROJECT_REPORT.md).*

| # | Slide | On the slide | Say |
|---|---|---|---|
| 1 | Title | Project name, names, guide, institution | One sentence: explainable business risk and stress testing |
| 2 | Problem | Black-box scores; error-prone spreadsheets; language models can invent numbers | Why trust matters |
| 3 | Objectives | Reproducible score; explanations; stress tests; checked AI; audit trail | |
| 4 | Core principle | **Code decides, language models explain** | The most important design decision |
| 5 | Architecture | Browser → FastAPI → services → LangGraph → engines and database | Follow one request |
| 6 | Technology stack | React, FastAPI, SQLAlchemy, LangGraph, scikit-learn, SHAP, Gemini | One reason for each |
| 7 | Data | Synthetic and hand-entered in the app; external datasets for research only | Licensing is not cleared |
| 8 | Risk methodology | 40 metrics → anchor scores → 7 dimensions → composite → severity | Walk through one DSO or current-ratio example |
| 9 | Agents | Graph diagram; evidence and missing data per specialist | Tool layer is built but not connected |
| 10 | Anomaly detection | Isolation Forest and SHAP; optional and experimental | Never changes the score |
| 11 | ML evaluation | M4 table; verdict "Isolation Forest better" | Synthetic only; rule had higher recall; first SHAP check FAIL, second passed; Stage 3 passed on synthetic evidence |
| 12 | Language model | Translate, confirm, calculate; explain computed facts; fallback | Gemini never computes |
| 13 | Digital twin | Monthly recursion; baseline versus stressed | Shocks compound monthly |
| 14 | What-if and minimum change | Four bounded changes; smallest on a grid | Hypothetical; not an optimum |
| 15 | Testing | 1,943 backend and 126 frontend tests; browser walk-through | PostgreSQL and Postman not verified now |
| 16 | Finding: period length | Eleven indicators; 810 synthetic companies; 18.5% change category | We found it, measured it, and did not hide it |
| 17 | Limitations | Monthly distortion; no market data; synthetic evaluation; not deployed | Say these before being asked |
| 18 | Future scope | Period handling; real data; close SHAP; tools; deployment | |
| 19 | Live demonstration | Switch to the application | Follow the sequence below |
| 20 | Conclusion | What works, what is open | Invite questions |

## Live demonstration (about 8 minutes)

1. Sign in; show the dashboard.
2. Generate a synthetic company, or open one already prepared.
3. Start an analysis with the **Combined Stress** preset; show live progress.
4. Results: composite score, dimensions, top factors. **Point to the warning about monthly data.**
5. Explanations: specialist findings, then **Explain these results**.
6. Stress testing: baseline versus stressed, breaches, one what-if, one minimum change.
7. Scenario Lab: build a custom scenario. Treat the plain-English box as optional.
8. Trace and Audit.

**Keep as backup:** screenshots taken by you from your own rehearsal, and one completed analysis already in the
database. Setup commands are in the [startup guide](../STARTUP_GUIDE_WINDOWS.md).

## Do not claim

- that the application is deployed or production ready;
- that the models were validated on real companies;
- that SHAP verification or the Stage 3 gate passed;
- that the score is a probability of failure;
- that Gemini calculates or changes any number.
