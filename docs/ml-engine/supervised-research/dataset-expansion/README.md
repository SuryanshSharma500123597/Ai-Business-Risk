# Supervised ML dataset expansion: research summary

Date: 2026-12-05. Research and audit only. **No model was trained, no protocol is frozen, no dataset
is approved, and nothing is integrated.**

## Bottom line

**No source examined adds usable new companies to OpenFundex.** The best candidate is built from the
same SEC filings and every one of its 3,873 companies is already in OpenFundex. Its value is a second,
largely independent list of bankruptcy petitions: it improves label quality, not size.

| Candidate | Verdict |
|---|---|
| [US Bankruptcy Dataset](https://github.com/NathanZane/us-bankruptcy-dataset) (CC0) | Use as a label cross-check; possible label source |
| [sowide American bankruptcy dataset](https://github.com/sowide/bankruptcy_dataset) (CC BY 4.0) | **Reject**: labels and columns contradict the documentation |
| SEC EDGAR / Company Facts | Authoritative source; could add companies, needs a build of our own |
| UK Companies House + The Gazette | Promising new population; licence, history and linkage unproven |
| Estonia and Denmark registers | Unassessed leads |
| LoPucki BRD, SEC Chapter 11 list | Label cross-checks only |
| UCI Taiwanese, UCI Polish, Kaggle files | Keep separate, as before |
| V4FinBench | Excluded, unchanged |

## Numbers

| Measure | Now | With the new event list |
|---|---|---|
| Companies with usable annual statements | 8,581 | about 8,516 |
| Bankrupt companies (annual, point in time) | 331 | 334 (new list alone), 339 (both lists) |
| New unique companies | - | 0 |

## Correction to earlier work

Comparing the lists showed that **three companies my SEC review marked "confirmed" are wrong**:
FirstEnergy Corp (1031296), Atlas Energy Group (1623595) and Town Sports International Holdings
(1281774). In each, subsidiaries or an affiliate filed, not the company (re-read on SEC EDGAR on
2026-12-05). Four others are foreign-law proceedings rather than US Bankruptcy Code petitions
(Vantage Drilling, Mad Catz, Aralez, Li-Cycle).

Effect on the finished experiment: of the three wrong labels, one row was in train (Atlas), one in
validation (Town Sports) and one in a gap year (FirstEnergy). None was a test positive. The
experiment and its reports are left unchanged.

## Documents

- [Dataset comparison](dataset-comparison.md)
- [Feature compatibility](feature-compatibility.md)
- [Data quality and leakage](data-quality-and-leakage.md)
- [Healthy-company analysis](healthy-company-analysis.md)
- [Recommended strategy](recommended-dataset-strategy.md)
- [Next experiment protocol, draft](next-experiment-protocol-draft.md)
- [Sources and licensing](sources-and-licensing.md)

Scripts: [`compare_sources.py`](compare_sources.py), [`expansion_counts.py`](expansion_counts.py).
Results: `comparison-results.json`, `expansion-counts.json`. Downloaded files are in
`candidate-data/`, which a local `.gitignore` keeps out of Git.
