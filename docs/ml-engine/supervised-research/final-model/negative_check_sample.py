"""Which negative companies get the SEC 8-K Item 1.03 check. Trains nothing; writes once.

    python -B <this folder>/negative_check_sample.py     (project .venv, repository root)

targeted: no bankruptcy claim from any source, no filing after 2024, last annual statement with two
          or more warning signs and total assets of at least USD 10 million.
random:   150 drawn (seed 42) from the other no-claim companies that stopped filing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "event-table"))
from build_table import load  # noqa: E402

SEED = 42


def main() -> None:
    out = HERE / "negative-check-sample.csv"
    if out.exists():
        raise SystemExit("output exists; not overwritten")
    a, _, _ = load()
    claimed = set(pd.read_csv(HERE.parent / "event-table" / "bankruptcy-events.csv").cik)
    lag = (a.filing_date - a.period_end_date).dt.days
    u = a[(a.fiscal_quarter == "FY") & lag.between(0, 183) & a.sic.notna()
          & ~a.sic.between(6000, 6999) & (a.total_assets > 0)]
    last = u.sort_values("filing_date").drop_duplicates("cik", keep="last").set_index("cik")
    signs = ((last.net_income < 0).astype(int) + (last.stockholders_equity < 0).astype(int)
             + (last.current_liabilities > last.current_assets).astype(int)
             + (last.operating_cash_flow < 0).astype(int))
    stopped = a.groupby("cik").filing_date.max().reindex(last.index) < "2025-01-01"
    pool = last[stopped & ~last.index.isin(claimed)]
    targeted = pool.index[(signs.reindex(pool.index) >= 2) & (pool.total_assets >= 1e7)]
    rest = np.sort(pool.index.difference(targeted).to_numpy())
    drawn = np.random.default_rng(SEED).choice(rest, 150, replace=False)
    table = pd.DataFrame(
        [(int(c), "targeted") for c in targeted] + [(int(c), "random") for c in drawn],
        columns=["cik", "group"]).sort_values("cik")
    table.to_csv(out, index=False)
    print(table.group.value_counts().to_dict(), "rest pool", len(rest))


if __name__ == "__main__":
    main()
