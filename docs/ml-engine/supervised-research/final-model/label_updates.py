"""Version 2 of the bankruptcy label register: what changed after the reconciled event table.

Definition (unchanged): a US Bankruptcy Code chapter 7 or 11 petition by or against the company
itself. Everything below was read on SEC EDGAR on 2026-12-05, as excerpts around the filing
sentence. Each entry carries the filing it rests on.
"""

from __future__ import annotations

EDGAR = "https://www.sec.gov/Archives/edgar/data/"

#: company -> (petition date, source document, what the document says)
NEW_PETITIONS: dict[int, tuple[str, str, str]] = {
    1400000: ("2015-11-05", EDGAR + "1400000/000121152415000161/f8kbankruptcy.htm",
              "creditors filed an involuntary chapter 11 petition against the company; the earlier "
              "review had rejected this company as a receivership only"),
    813920: ("2020-06-25", EDGAR + "813920/000081392020000047/0000813920-20-000047-index.htm",
             "company announced it had filed under chapter 11 (date is the 8-K date; the petition "
             "is on or just before it)"),
    1547638: ("2019-04-01", EDGAR + "1547638/000119312519102654/0001193125-19-102654-index.htm",
              "the partnership and its general partner filed chapter 11 petitions"),
}

#: SEC 8-K item 1.03 filings checked and found not to be a petition by the company
CHECKED_NOT_A_PETITION: dict[int, str] = {
    1518909: "8-K tagged 1.03 reports an officer resignation",
    1738177: "an indirect UK subsidiary's insolvency",
}
