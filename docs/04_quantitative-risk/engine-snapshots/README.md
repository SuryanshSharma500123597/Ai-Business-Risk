# Preserved engine versions

| Version | How to reproduce |
|---|---|
| 1.2.0 | Git commit `d5f1057`: `git archive d5f1057 backend` into an empty folder |
| 2.0.0 | `registry-2.0.0.zip` (never committed; SHA-256 `172e630be958688ecf13d27eadd812cb080c1f55a35879d40f77479524791fa0`). Source of `risk_engine`, `data_engine`, `core`, `simulation`, `ml_engine` and the golden files as they were |
| 3.0.0 | The working tree |

Extract into a new empty folder and run a script with that folder as its first argument, for example
`python -B -P docs/research/stage4_defect_probe.py FOLDER OUTPUT.json`. Stored analyses are never
recalculated; these copies exist to reproduce a version's figures.

Digital twin: 1.0.0 is in `registry-2.0.0.zip` (`simulation`); 1.1.0 is in the working tree.
