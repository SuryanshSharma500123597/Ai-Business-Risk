# Integration decision

## **Do not integrate.** No application code, database, API or interface was changed.

## The gate

All four were needed. The criteria come from the existing frozen rules and the brief; no threshold was
set or moved to decide this.

| # | Requirement | State |
|---|---|---|
| 1 | Independent test passed | **not met:** pending, from June 2027 |
| 2 | Model passed its experiment's frozen rules | **not met:** full model "research-only"; app model "some signal, not reliable enough" |
| 3 | The application can supply the inputs | **partly:** annual periods through the API only; the manual form is monthly; no filing date |
| 4 | Evidence for the application's users | **not met:** US public companies only; weakest below USD 10m |

Also against it: about 20 false alerts per bankruptcy found; probabilities barely better than a
constant; alerts that vanish when optional fields are left empty.

## Passing the 2027 test would not be enough

It would address requirement 1 only, on the same kind of companies. Requirements 3 and 4 would remain,
and the app model's own experiment would still have failed its rules. A pass supports at most a
clearly labelled trial, after those are settled.

## What stays as it is

Deterministic financial risk scoring, Isolation Forest anomaly detection, the explanations, the API
and the interface. No supervised probability is shown, combined with a score, or turned into low,
medium or high labels.

## Readiness: what exists and what is missing

| Item | State |
|---|---|
| Saved model with preprocessing and feature schema, versioned and hashed | exists |
| Reproduction and reload tests | exist |
| Currency handling | not needed by the app models (ratios); research helper exists for a size model |
| Annual-period validation, 12-month aggregation | research helper only; not in the app |
| Input completeness guard | **missing**, and no safe rule is established |
| Feature switch, load-failure handling, monitoring | designed only ([monitoring](monitoring-and-maintenance.md)) |
| API, interface, user wording | not built |

## What would change this decision

A passed independent test; annual inputs with a known date; evidence on companies like the users', with
labels that follow their insolvency law; and an accepted cost for false alerts. These are conditions,
not a plan of further experiments. No further model development is planned.
