# Generalization and data-readiness audit

Rules were [fixed before running](audit-protocol.md). Diagnostic only: every period used had been
examined before, nothing was re-tuned, and both earlier experiments are unchanged. Walk-forward models
were first checked to reproduce their saved scores.

| Question | Finding | Detail |
|---|---|---|
| Which application fields are sufficient? | The 14 used inputs plus a previous year give a weak signal. None is "sufficient" for dependable prediction | below |
| Which additional fields would help? | Company size in US dollars most visibly; retained earnings next | [currency](currency-normalization.md) |
| Which missing inputs are tolerable? | Inventory and payables only | [missing inputs](missing-input-robustness.md) |
| Does currency normalization help? | Not established under the fixed rule; promising on unseen companies | [currency](currency-normalization.md) |
| Are monthly inputs suitable? | No | [periods](period-compatibility.md) |
| Which companies can it cover? | US public non-financial, USD 10m to 10bn, as research only | [groups](industry-and-company-generalization.md) |

## Fields

| Field | Status for this model |
|---|---|
| total_assets, current_assets, current_liabilities, cash, equity, revenue | core; stored and mostly required by the application |
| total_liabilities, interest_expense | required by the application; losing either drops recall by 7 to 10 points |
| ocf, capex, receivables, lt_debt | **optional in the application**, yet removing them changes many alerts |
| inventory, payables | can be omitted with little effect |
| previous annual period | material; needs two annual periods |
| sector | three values only; 23% of training rows fit none |
| size (would need a statement-date exchange rate) | likely helpful, not established |
| retained earnings, fixed assets, goodwill, share count, SIC code, filing date | not stored; the first drives the full model's strongest inputs |
| net_income, ebit | stored, unused: the research source is defective for them, so their value is untested |

The audit does not recommend adding fields to the application on this evidence alone.
