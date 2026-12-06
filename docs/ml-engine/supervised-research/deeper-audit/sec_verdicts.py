"""Combine the SEC review into one table and count the corrected subset. Trains nothing.

Run from the repository root with the project .venv. The review itself was done on SEC EDGAR pages
on 2026-12-05; the verdicts below record it. Never overwrites an existing output.
"""

from __future__ import annotations

import pandas as pd
from audit_openfundex import CUTS, HERE, build, group_of

#: the company's own bankruptcy is not what the filing reports
NOT_REGISTRANT = {
    866439: "UK winding-up of a subsidiary", 104897: "8-K item mislabelled: agreement ended",
    732717: "8-K item mislabelled: credit agreement", 356590: "court receivership",
    758743: "subsidiary only", 799698: "assignment for creditors", 895665: "subsidiary only",
    1012477: "subsidiary only", 1013871: "subsidiaries only", 1029744: "state receivership",
    1045742: "subsidiary only", 1140310: "state receivership", 1379246: "assignment for creditors",
    1394872: "assignment for creditors", 1400000: "court receivership",
    1506928: "assignment for creditors", 1554594: "receivership of a subsidiary",
    1579010: "subsidiary only", 1640265: "court receivership", 1721741: "assignment for creditors",
    1770141: "subsidiary only", 1802749: "court receivership", 1855631: "subsidiary only",
    2178: "subsidiary only", 827809: "subsidiaries only", 830741: "subsidiary only",
    1350073: "subsidiary only", 1739426: "subsidiaries only",
}
WRONG_DATE = {
    2034: "petition 2019-02-19, months earlier", 1023291: "filed April 2014; date is confirmation",
    1045309: "filed 2001; date is plan effectiveness",
    844887: "involuntary petition 2024-06-12, over a year earlier",
}
UNRESOLVED = {
    920448: "support agreement; filing not seen", 1622244: "event unclear from the 8-K",
    1084577: "intended filing in Israel", 1720990: "subsidiary filed; parent not confirmed",
    1675634: "SEC page returned an error twice",
}
#: filings whose text was read (all others passed the automated screen only)
READ = """2034 28823 75208 104897 278130 314606 356590 708819 732717 758743 799698 844887 850261
869487 874499 886835 895665 920448 922475 945764 1004980 1012477 1013871 1023291 1029744 1036848
1045309 1045742 1058623 1060990 1067837 1084577 1120830 1136294 1140310 1220754 1265572 1275712
1326428 1335190 1343719 1349436 1368900 1379246 1379895 1387156 1394872 1396279 1400000 1411688
1421182 1434842 1436164 1459417 1486159 1505497 1506928 1534287 1537028 1549756 1549848 1554594
1561551 1573166 1579010 1587246 1592058 1603923 1622244 1640265 1660719 1675634 1721741 1770141
1800682 1802749 1807707 1828811 1828852 1839412 1855631 1086303 1168081 1437557 1443818 1579252
1586105 1643988 1659122 2178 753048 827809 830741 883943 930835 1013606 1064728 1211351 1282266
1282613 1292519 1350073 1367311 1399935 1402281 1424328 1489137 1593034 1651944 1720990 1739426
1776197 1817944 1385228 1575360 1023734 1166126 895419 1850838 1376912 1396033 1022646 805305
1296391 1013238 892986 1101396 798949 1634447 1398702 1669812 357108 837852 1722287 1301501
1311230 1293310 944739 6201"""


def main() -> None:
    out = HERE / "sec-verification-all.csv"
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    x = build()[1]
    first = pd.read_csv(HERE / "sec-verification.csv")
    read = {int(c) for c in READ.split()} | set(first.cik)
    pos = x[x.y].drop_duplicates("cik").sort_values("cik")
    groups = (("not_registrant_bankruptcy", NOT_REGISTRANT), ("wrong_date", WRONG_DATE),
              ("unresolved", UNRESOLVED))
    rows = []
    for r in pos.itertuples():
        verdict, note = next(
            ((name, d[r.cik]) for name, d in groups if r.cik in d), ("confirmed", ""))
        rows.append({"cik": r.cik, "company": r.company_name,
                     "dataset_bankruptcy_date": r.bankruptcy_date.date(), "verdict": verdict,
                     "method": "text read" if r.cik in read else "automated screen only",
                     "note": note})
    table = pd.DataFrame(rows)
    table.to_csv(out, index=False)
    print(table.verdict.value_counts().to_dict(), table.method.value_counts().to_dict())
    drop = set(table.cik[table.verdict != "confirmed"])
    y = x[~x.cik.isin(drop)]
    print("subset", len(y), y.cik.nunique(), int(y.y.sum()), "removed rows", len(x) - len(y))
    for label, grouped in (("temporal", False), ("grouped", True)):
        for split, (lo, hi) in zip(("train", "validation", "test"), CUTS["B"], strict=True):
            g = y[y.filing_date.between(lo, hi)]
            if grouped:
                g = g[g.cik.map(group_of) == split]
            print(label, split, len(g), int(g.y.sum()))
    t = [set(y[y.filing_date.between(lo, hi)].cik) for lo, hi in CUTS["B"]]
    print("train/test shared companies", len(t[0] & t[2]))


if __name__ == "__main__":
    main()
