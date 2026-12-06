"""What the SEC filings said, read on 2026-12-05. One entry per company; used by build_table.py.

PETITION   the company itself filed (or had filed against it) under US Bankruptcy Code chapter 7/11
NOT_OWN    the claimed event is not such a petition by this company
FOREIGN    insolvency proceeding under another country's law (US chapter 15 recognition included)
UNRESOLVED the filing read does not settle it
Filings were read as excerpts around the filing sentence, not in full.
"""

from __future__ import annotations


def _ids(text: str) -> list[int]:
    return [int(c) for c in text.split()]


#: company -> petition dates confirmed in the filing text during this task
PETITION: dict[int, list[str]] = {
    38984: ["2017-11-17"], 47129: ["2020-05-22"], 312065: ["2013-08-19"],
    704384: ["2008-11-10", "2013-03-06"], 720154: ["2026-06-03"], 726513: ["2008-12-08"],
    764897: ["2026-03-20"], 802481: ["2008-12-01"], 827187: ["2026-06-12"],
    834285: ["2024-08-27"], 844985: ["2015-08-28"], 859747: ["2008-06-02"],
    890547: ["2022-06-15"], 910612: ["2020-11-01"], 915140: ["2020-11-01"],
    920448: ["2020-03-30"], 933136: ["2008-09-26"], 1001233: ["2026-06-23"],
    1021096: ["2023-12-07"], 1023994: ["2015-10-15"], 1025953: ["2016-07-20", "2023-08-13"],
    1042642: ["2026-06-30"], 1095996: ["2011-12-19"], 1099132: ["2025-04-04"],
    1127993: ["2024-05-09"], 1135361: ["2016-12-09"], 1169055: ["2020-07-31"],
    1271833: ["2009-03-27"], 1276477: ["2010-01-19"], 1299966: ["2008-03-06"],
    1310094: ["2008-11-10"], 1329069: ["2011-09-07"], 1392902: ["2012-02-02"],
    1445049: ["2014-04-29"], 1445146: ["2014-04-29"], 1446687: ["2026-05-28"],
    1451951: ["2013-09-17"], 1465872: ["2015-12-03"], 1494448: ["2020-10-15"],
    1503813: ["2013-02-17"], 1516332: ["2021-01-14"], 1519061: ["2026-05-26"],
    1533758: ["2026-08-02"], 1540729: ["2020-03-10"], 1555082: ["2019-10-03"],
    1562733: ["2026-09-04"], 1582919: ["2021-01-14"], 1585644: ["2019-02-25"],
    1588242: ["2016-03-18"], 1593470: ["2021-01-14"], 1675634: ["2024-10-28"],
    1720893: ["2026-08-27"], 1720990: ["2024-06-19"], 1790625: ["2023-08-28"],
    1805024: ["2024-07-24"], 1808220: ["2026-06-07"], 1817511: ["2026-05-12"],
    1821806: ["2026-09-30"], 1901799: ["2026-05-17"],
    # later petitions that only the new list had, read in the SEC filing
    30419: ["2013-03-18"], 77281: ["2023-12-10"], 878726: ["2023-02-14"], 1022646: ["2020-05-14"],
    1040719: ["2019-02-11"], 1058623: ["2026-03-04"], 1096339: ["2015-06-18"],
    1109189: ["2021-08-17"], 1282648: ["2019-08-07"], 1293310: ["2024-01-03"],
    1330849: ["2016-06-05"], 1346980: ["2020-08-16"], 1367396: ["2013-03-18"],
    1384072: ["2019-03-31"], 1418100: ["2017-01-19"], 1498710: ["2025-08-29"],
    1567892: ["2023-08-28"],
    # filed months or years before the OpenFundex date (found in the earlier SEC review)
    2034: ["2019-02-19"], 844887: ["2024-06-12"], 757011: ["2001-06-01"],
    1023291: ["2014-04-29"], 1045309: ["2001-01-01"],
}

#: petitions whose day is not established; the date above is a placeholder at the start of it
IMPRECISE: dict[int, str] = {757011: "month known only", 1045309: "year known only"}

#: Atlas drilling partnerships: their sponsor filed, the partnerships did not
ATLAS = _ids("""1121745 1157516 1175028 1238289 1283810 1294208 1294476 1335236 1336339 1342514
1357361 1374985 1379763 1399541 1399542 1432985 1432987 1433833 1487561""")

NOT_OWN: dict[int, str] = {
    **{c: "sponsor partnership filed, not this partnership" for c in ATLAS},
    **{c: "subsidiary, parent or affiliate filed or was closed, not this company" for c in _ids(
        """49930 100716 355356 707855 711665 778164 835012 911631 1177070 1281922 1323033
        1334978 1359555 1375618 1377630 1434621 1437106 1475899 1488591 1496818 1514443 1536256
        1552845 1717556 1814974 1909152 1996210 75439 1140414 1144834 1494214 1561880 1602381
        1622244 1864448""")},
    **{c: "receivership, conservatorship or custodianship" for c in _ids(
        """72316 356870 727346 820380 867028 924095 1066719 1068084 1074458 1086411 1121783
        1282607 1409916 1410402 1418115 1423107 1464865 1465470 1500123 1563298 1574300 1576778
        1578742 1681941 1876945""")},
    **{c: "assignment for creditors" for c in _ids(
        "1129048 1413754 1438901 1699683")},
    **{c: "8-K item reports something else" for c in _ids("913144 1541354 1692144")},
    928375: "a subsidiary was liquidated",
    1538495: "receivership",
    1031296: "subsidiaries filed (corrects the earlier review)",
    1623595: "subsidiary or affiliate filed (corrects the earlier review)",
    1281774: "subsidiary or affiliate filed (corrects the earlier review)",
}

FOREIGN: dict[int, str] = {
    32621: "Hong Kong provisional liquidation of a parent", 72911: "Canada CCAA",
    764195: "Canada CCAA", 1084577: "Israel; US subsidiary only", 1088162: "Canada",
    1096791: "Canada CCAA", 1210618: "Cayman winding-up", 1404079: "Australia administration",
    1419428: "Cayman; US subsidiaries filed", 1506374: "Cayman liquidation",
    1659323: "Ireland winding-up", 1660719: "Canada CCAA", 1761510: "Canada CCAA",
    1776738: "Canada CCAA", 1783875: "Canada insolvency act", 1828811: "Canada; US chapter 15",
    1870129: "Cayman winding-up",
}

UNRESOLVED: dict[int, str] = {
    13156: "involuntary petition mentioned; whose is not settled",
    745543: "no petition shown", 896493: "excerpt did not show an event",
    1020448: "excerpt shows form text only", 1342643: "board decision to file; filing not seen",
    1389115: "no petition shown", 1406574: "no petition shown", 1410711: "no petition shown",
    1444310: "lawsuit; no petition shown", 1477472: "possible future filing",
    1586988: "authority to file; filing not seen",
}
