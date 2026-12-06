# Freeze record: Stage 3 M4 anomaly evaluation protocol

| Field | Value |
|---|---|
| Document | [m4-anomaly-evaluation-protocol.md](m4-anomaly-evaluation-protocol.md) |
| Frozen on | 2026-12-03 |
| Approved by | Project owner |
| SHA-256 | `af778026f82eaca9cff8b89b2acfcbc793eb928acdbcdd0d936262077881b23c` |
| Size | 9228 bytes |
| Hashed form | UTF-8 with LF line endings (the form Git stores) |
| Code commit at freeze | `76b74fb818bc3a78c729414be8540b2e9f95ea41` |
| Run status | Run once on 2026-12-03 with the owner's approval, at commit `bc3e9e7ffa261482901de17d535ffa98feea6fb4`; no series failed; no deviation |
| Outputs | [m4-evaluation-report.md](m4-evaluation-report.md) and `m4-results.json` |
| After the run | [m4-post-hoc-notes.md](m4-post-hoc-notes.md), not part of the protocol |

A Windows checkout may convert the line endings to CRLF. Convert them back to LF before checking the hash:

```powershell
.\.venv\Scripts\python.exe -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('docs/05_ml_engine/m4-anomaly-evaluation-protocol.md').read_bytes().replace(b'\r\n', b'\n')).hexdigest())"
```

The protocol file is not edited after this, so its status line still reads as it did when frozen. A change
in how the run is carried out is recorded here as a deviation, with its date and reason, and shown in the
evaluation report.

## Implementation clarifications

A **clarification** settles something the protocol does not specify and contradicts nothing it states. A
**deviation** does something differently from what the protocol states. The six below are clarifications.
They were recorded on 2026-12-03, before any run, and apply to `scripts/evaluate_anomaly_methods.py`.

1. **Fewer than 10 complete rows.** The application skips anomaly detection for such a series, so the script
   counts it as a failed series, handled as in protocol section 5. The protocol does not write this condition
   out. It cannot change a measured value; if it occurs, the series is reported and the verdict is withheld.
2. **Tied ranking scores in PR-AUC.** The existing `_pr_auc` sorts scores in descending order and keeps the
   given order within a tie. The script passes periods in time order, so the earlier period ranks first.
3. **A failed series at either length.** The verdict is withheld for a failure in the 24-month series as well
   as the 36-month one, following section 5: "If any series errors".
4. **A series with no false flags.** The share of false flags in the 2 months after the injection is then 0
   out of 0, which is not defined. The series is left out of that method's average, not counted as 0, and the
   number left out is reported beside the average. Counting it as 0 would say that none of its false flags
   came after the injection, and would pull down the figure of whichever method raises fewer false flags. The
   two methods' averages of this measure, and their difference, can therefore cover different series. This
   measure plays no part in the verdict.
5. **Share of flagged periods on clean series.** Each series' own share is averaged with equal weight, as
   section 6 does for injected series. This differs from pooling all periods only if clean series have
   different numbers of eligible periods. The figure is one of the verdict conditions in section 8.
6. **An injected series with no flags at all.** Its precision is strictly 0 out of 0. The script keeps the
   existing evaluation code's value, 0, and averages it with the other series, unlike item 4. This can lower
   the average precision of a method that flags nothing in some series. It does not affect the verdict: F1 is
   correctly 0 for such a series, and PR-AUC does not use flags. In the results file these series have a recall
   and a false-positive rate of 0.

The script also records the SHA-256 of `backend/ml_engine/evaluate.py` and
`backend/agents/nodes/orchestration.py`, in addition to the five files in protocol section 10, because it calls
code in both.

## Deviations

None.
