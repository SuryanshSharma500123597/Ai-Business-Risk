# Viva preparation

*Short answers to study. Understand them; do not memorise them word for word. Details are in the
[project report](FINAL_PROJECT_REPORT.md) and the [project guide](../PROJECT_GUIDE.md).*

## One-minute summary

The project scores a company's business risk from its financial statements using 40 metrics in 7 dimensions,
explains the score, and stress-tests the company with a monthly simulation. All numbers come from deterministic
code. LangGraph organises the steps, Isolation Forest optionally flags unusual months, and a language model
only translates scenarios and explains computed results, with checks and a fallback.

## Architecture

**Why React and FastAPI?** React gives a component-based single-page interface. FastAPI gives typed request
validation through Pydantic and an automatic API document, and Python has the data and ML libraries.

**What happens when I press Start analysis?** The API checks the token and ownership, stores a `pending`
analysis, returns 202, and a background thread runs the graph. Progress events are streamed with server-sent
events, with polling as a fallback.

**Why not make the request wait for the result?** An analysis can take long, especially with a model call or a
pause for confirmation. An immediate reply keeps the page responsive.

**Why a database journal for progress?** A reconnecting browser can resume from the last event number.

**Why must the backend be a single process?** A paused run is held in memory.

## Algorithms and formulas

**How is a metric turned into a score?** Linear interpolation between fixed anchor points, clamped at the ends.

**How is the composite calculated?** Σ w_d·S_d over the dimensions that have data, weights re-scaled to sum
to 1. Default weights are 1/7 each.

**Why do the listed weights sometimes not multiply out to the contribution?** A dimension had no data, so the
others were re-scaled (for example 1/7 becomes 1/6). The page says so.

**Why mean aggregation and equal weights?** Simple, transparent and exactly decomposable. They are not learned
or validated weights; the ±20% sensitivity check shows how much they matter.

| Formula | Meaning |
|---|---|
| Current ratio = current assets / current liabilities | Ability to pay short-term bills |
| Quick ratio = (current assets − inventory) / current liabilities | The same without stock |
| Debt/EBITDA = total debt / EBITDA | Years of earnings needed to repay debt |
| Interest coverage = EBIT / interest | Room to pay interest |
| DSCR = EBITDA / (interest + short-term debt) | Ability to service debt |
| DSO = receivables / revenue × 365 | Days to collect from customers |
| CCC = DSO + DIO − DPO | Days cash is tied up |
| HHI = Σ share² | Concentration of customers or suppliers |
| Altman Z | A weighted sum of five (or four) ratios indicating distress |

**How does Isolation Forest work?** It builds random trees; an unusual point is isolated after fewer splits.
`s = 2^(−E[h(x)]/c(n))`. It needs no labels, which suits data with no ground truth.

**What is a Shapley value, and is yours exact?** A feature's average contribution over feature orderings. Ours
is **approximate**: a seeded permutation sampling estimate. Additivity is exact within 1e-6, which is not the
same as exact attribution.

**What are precision, recall, F1 and PR-AUC?** Precision: share of flags that are right. Recall: share of true
anomalies found. F1: their harmonic mean. PR-AUC: area under the precision-recall curve, useful when anomalies
are rare.

**How does the digital twin work?** Month by month: revenue, costs, EBITDA, interest, tax, working capital,
cash and debt. A stress test runs it with and without the shock.

**How does minimum intervention work?** A search over a fixed grid of four bounded changes, fewest changes
first. It is not a mathematical optimisation.

## Design decisions

**Why not let the language model compute the score?** It can produce wrong or different numbers each time.
Financial figures must be reproducible and traceable.

**What if Gemini is down or there is no key?** Scores, stress tests and history work unchanged. Translation
says it is unavailable; the explanation is written by the application and labelled.

**How do you stop the model inventing numbers?** Only computed facts are sent, and a reply containing a figure
not in the facts is rejected. Limit: it does not prove the figure is attached to the right indicator.

**Why ask the user to confirm a translated scenario?** The model proposes; only a person approves it, after
code has checked the bounds.

**Why is this "multi-agent"?** A supervisor, four specialists with separate dimensions and findings, and
further nodes share a typed state in a graph, with a gate, a pause and verification. Be honest: the order is
fixed, the specialists read the engine directly, and model commentary is off by default.

**Why is the tool layer not connected?** The model interface has no tool calling and only 5 of 15 tools exist.
Wiring it would add indirection without changing results. It is recorded as open.

**Why Isolation Forest and not XGBoost or HGB?** There are no labels for the application's data. XGBoost is out
of scope. HGB was studied on a Taiwanese dataset with 94 features that cannot be mapped to the application's
27, so integrating it would mean inventing inputs.

**Why SQLite for the demonstration?** Zero setup and disposable. PostgreSQL is the intended deployment
database and has not been verified for the current code.

## Difficult questions, answered honestly

**How accurate is your risk score?** It is not a prediction and has no measured accuracy. It is a transparent
index based on engineering thresholds.

**Did you validate on real companies?** No. Detection results are from synthetic data.

**Isn't a DSO of 438 days absurd?** Yes. The formula uses one month's revenue with 365 days. Eleven indicators
share this problem on monthly data. We measured its effect on 810 synthetic companies (18.5% changed risk
category) and show a warning. We did not change the frozen formulas without approval.

**Then why not simply multiply by 12?** It is not uniform: DSCR mixes a flow and a balance, Altman Z changes in
three terms, and seasonal or partial months break it. The alternative is not validated.

**The risk page says DSCR is critical, but the stress test shows no baseline breach. Why?** Different
definitions: the risk engine compares one month's EBITDA with interest plus all short-term debt; the twin
compares monthly earnings with monthly debt service at a 6% base rate.

**Why does a −15% revenue scenario destroy the company?** The shock applies every month and compounds.

**Did all your verification pass?** Not the first time. The first independent SHAP check was marked FAIL (all
compared months were within limits, but one series was skipped); a second check on new synthetic companies,
with rules written first, passed, and Stage 3 passed on re-audit. `alembic check` still reports one schema
difference.

**Is it production ready?** No. It is not deployed, has no HTTPS setup, backups, monitoring or CI.

**Why does a flag appear even for a healthy company?** Isolation Forest is set to flag about one month in six.

**What did you test?** 1,943 backend tests, 126 frontend tests, type and lint checks, and a browser
walk-through. PostgreSQL and Postman were not re-verified.

## Security questions

- **Passwords:** salted scrypt hashes, never plain text.
- **Sessions:** signed JWT, 60 minutes, kept in `sessionStorage`; no server-side logout.
- **Access control:** every record is checked against its owner; others get 404.
- **Brute force:** login attempts are limited, in memory.
- **SQL injection:** queries go through SQLAlchemy; request bodies are validated.
- **Secrets:** environment variables; none is committed.

## If you do not know

Say what you know, say what you have not verified, and name the file where you would check.
