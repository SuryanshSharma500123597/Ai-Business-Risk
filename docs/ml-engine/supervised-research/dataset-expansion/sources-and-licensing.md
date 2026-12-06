# Sources, provenance and licensing

All pages were read on 2026-12-05. This is not legal advice.

| Source | URL | Licence or terms found | Status |
|---|---|---|---|
| US Bankruptcy Dataset (NathanZane), commit `ac48632` | https://github.com/NathanZane/us-bankruptcy-dataset | Data and documentation CC0 1.0 ([notice](https://github.com/NathanZane/us-bankruptcy-dataset/blob/main/LICENSE-DATA.md)); code MIT | downloaded |
| sowide dataset, commit `8bcd8db` | https://github.com/sowide/bankruptcy_dataset | CC BY 4.0 on the repository; underlying data from a licensed provider it says cannot be shared | downloaded, rejected |
| its paper | https://www.mdpi.com/1999-5903/14/8/244 | article | read for definitions |
| OpenFundex | local `data/raw/openfundex/README.md` | CC BY 4.0 per card, unverified | held |
| SEC website and EDGAR | https://www.sec.gov/about/privacy-information | the CC0 notice above quotes the SEC as allowing copying with sec.gov cited; the page also limits automated access to 10 requests per second | read |
| SEC data APIs and datasets | https://www.sec.gov/search-filings/edgar-application-programming-interfaces and https://www.sec.gov/data/financial-statement-data-sets | no key; SEC does not guarantee accuracy | not downloaded |
| SEC bankruptcy case list | https://catalog.data.gov/dataset/public-company-bankruptcy-cases-opened-and-monitored | US government work | not downloaded |
| Florida-UCLA-LoPucki BRD | https://lopucki.law.ufl.edu/conditions_of_use.php | copyright claimed; attribution required; updates ended December 2022; commercial terms not established | not downloaded |
| Companies House data products | https://www.gov.uk/guidance/companies-house-data-products and https://download.companieshouse.gov.uk/en_accountsdata.html | free download; **no licence named on the pages read**; third-party accounts disagree about the Open Government Licence | not downloaded; historic page was unavailable |
| The Gazette | https://www.thegazette.co.uk/data | Open Government Licence unless stated; personal data excluded | not downloaded |
| Estonia e-Business Register | https://avaandmed.ariregister.rik.ee/en | licence acceptance required; terms not read | search result only |
| Denmark CVR | https://datacvr.virk.dk | terms not read | search result only |
| UCI Taiwanese / Polish | UCI 572 / 365 | CC BY 4.0 | held |
| V4FinBench | Kaggle | unresolved | excluded |

## Downloads made for this task

Under `dataset-expansion/candidate-data/` (ignored by Git), after the licence review above:

| Files | Size | SHA-256 |
|---|---|---|
| `company_months.parquet` | 6.95 MB | `2ccd92eb…22d94e9` |
| `companies.parquet` | 0.16 MB | `75bbd13a…a6729e` |
| `bankruptcy_events.parquet` | 0.10 MB | `cbd6d6a0…e436ae2` |
| `american_bankruptcy_dataset.csv` | 12.4 MB | `d64ed85a…c7b04a` |

Plus their licence, readme, dictionary and summary files. Full hashes are in
`comparison-results.json`. No code from either repository was run. Delete the folder if you do not
want these kept.
