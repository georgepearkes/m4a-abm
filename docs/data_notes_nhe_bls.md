# NHE and BLS data notes

Built by `m4a/data/nhe.py` and `m4a/data/bls.py` (run `python -m m4a.data.nhe`, `python -m m4a.data.bls` from the project root).

## NHE (CMS National Health Expenditure Accounts)

Downloaded 2026-12 from `https://www.cms.gov/files/zip/<name>.zip` into `data/raw/nhe/` (zips plus extracted folders):
- `national-health-expenditures-type-service-source-funds-cy-1960-2025` (NHE2025.csv): historical service x payer matrix, 1960-2025. 2025 is CMS's latest historical estimate. Base year = 2025.
- `nhe-historical-projections-data` (NHE60-34.csv): older-vintage matrix with projections to 2034. Only years after 2025 are used (kind='proj').
- `nhe-tables` Table 05 (sponsor, 1987-2025) and `nhe-projections-tables` Table16 (sponsor projections, to 2034, whole $bn).
- `nhe-summary-including-share-gdp-cy-1960-2025` (GDP, population, hist) and projections Table01 (GDP, population, proj).

Mapping (service): Hospital, Physician and Clinical, Dental, Other Professional, Home Health, Other Non-Durable, Rx, DME, Nursing/CCRC, Other HRPC map 1:1.
- `net_cost_insurance` = "Non-Medical Insurance Expenditures" (all payers, incl. Medicare/Medicaid managed-care net cost).
- `govt_admin` = Federal + State/Local "Administration Expenditures". Their sum with net_cost_insurance equals the CMS "Government Administration and Non-Medical Insurance" line.
- `public_health` = Public Health Activity (federal + state/local funds), payer other_public.
- `investment` = Research + Structures and Equipment. Private part -> payer other_third_party, federal and state/local part -> other_public (a convention; the NHE has no payer split for investment).

Mapping (payer), hist: oop; phi; medicare; medicaid = Medicaid Title XIX only; chip; dod; va.
- other_third_party = Worksite Health Care + Other Private Revenues + Indian Health Services + Workers' Comp.
- other_public = General Assistance + Maternal/Child Health + Vocational Rehab + Other Federal Programs + SAMHSA + Other State/Local Programs + School Health.

Projection file only has "Other Health Insurance" (CHIP+DoD+VA) and "Other Third Party Payers and Programs". These are split into chip/dod/va and other_third_party/other_public using 2025 within-service shares. Fallback is the all-service share where a service has no 2025 amount.

Residuals: service x payer matrix minus published NHE total is at most $0.01bn (hist, rounding) and $0.005bn (proj) for every year.

Known gaps and caveats:
- Vintage break at 2025/2026. The projection file is an older vintage (its 2025 total was $5,661.7bn vs the revised historical $5,711.6bn; its 2024 was $5,278.6bn vs $5,307.6bn). Projected levels are raw and not rebased, so growth 2025->2026 (+5.3%) understates what the projection growth rate would give off the new base. Rebase by growth rates if needed.
- Projected Medicaid probably excludes CHIP (CMS puts CHIP in "Other Health Insurance"). Not verified against documentation.
- Sponsor projections are rounded to whole $bn. Sponsor total for 2025 differs from the matrix by $0.1bn (rounding).
- `nhe_macro`: population is the CMS series (rounded to whole millions in the CSV for 2023+, one decimal from the summary file). GDP is BEA via CMS.

## BLS

Raw: `data/raw/bls/` holds `api_*.json` (API v1 responses, cached) and `qcew_<year>_<a|q>_<naics>.csv.gz` (unmodified QCEW API CSVs, gzipped).
- CES via BLS public API v1, NSA series `CEU...`: employment (000s), average hourly earnings (all employees) and average weekly earnings. Annual = mean of 12 monthly values, full years only (2015-2025 for employment, 2017-2025 for earnings), plus the last 24 months (freq 'M'). Latest month: 2026-11.
- QCEW via the open-data CSV API, national (US000), size_code 0. Annual 2015-2025 and latest quarter 2026Q2 (monthly employment; the weekly-earnings row dated 2026-06 is the 2026Q2 quarterly average).
  - Ownership: own_code 0 where present, otherwise sum of federal/state/local/private. The `.priv` series_id suffix gives private-only employment (the CES-comparable basis). Own_code 3 is suppressed for 524114.
  - avg_weekly_earnings = total wages / avg employment / 52; annual_mean_wage = total wages / avg employment.
- OEWS via API v1 series `OEUN...`: only the latest vintage is served (May 2025). Scopes: all industries, NAICS 621, 622, 623, 524114, 524210 (5 insurance-relevant occupations only), plus a derived 621-623 (employment sum, employment-weighted mean wage). No NAICS 62 (620000) series exists in the API. 624 social assistance is not included. Occupation cells with no data (suppressed or empty) are absent.
- Extra column `freq` ('A' annual / 'M' monthly) was added to bls_employment.parquet. Annual rows are dated Jan 1 of the year.
- Not available: CES has no 524114/524210/4461 (QCEW only). CES 62 = health care AND social assistance (private). The "health share" of 524210 is not published. CES covers private industry only for 621-623, so government hospitals are missing there; QCEW all-ownership 622 is 7.1m vs 5.65m private.
- API v1 quotas: 25 queries/day, 25 series/query, 10 years/query. A full `force=True` rebuild uses about 15 queries. Use `bls.rebuild()` to re-parse from cache without hitting the API.

## Blocked (HTTP 403 to automated clients, even with browser UA)

`download.bls.gov` (CES flat files) and `www.bls.gov` (OEWS zips and tables pages). Not needed for the current outputs, but if a full OEWS or multi-year history is wanted, download manually into `data/raw/bls/`:
- OEWS national industry-specific: https://www.bls.gov/oes/special-requests/oesm25in4.zip (May 2025; use oesm24in4.zip for 2024, etc.)
- OEWS national cross-industry: https://www.bls.gov/oes/special-requests/oesm25nat.zip
