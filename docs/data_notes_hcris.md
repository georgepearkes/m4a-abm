# HCRIS hospital loader notes

File: `m4a/data/hcris.py` -> `data/processed/hospitals.parquet` (4,362 rows, `synthetic=False`).
Run: `python -m m4a.data.hcris` from project root (`--force` rebuilds).
Source: https://downloads.cms.gov/FILES/HCRIS/HOSP10FY2023.ZIP (primary) and HOSP10FY2022.ZIP (fallback), saved in `data/raw/hcris/`. No login needed. Files are headerless CSVs: `rpt` (RPT_REC_NUM, PRVDR_CTRL_TYPE_CD, PRVDR_NUM, ..., FY_BGN_DT, FY_END_DT, ...), `nmrc` and `alpha` (rec, worksheet, line, column, value).

## Fiscal year
CMS "FY2023" file = reports with FY beginning in federal FY2023 (ends Sep 2023 - mid 2024; mostly CY2023). 4,243 rows are from it. 119 providers with no usable full-year FY2023 report fall back to their FY2022 report (column `fy` = 2022). Many FY2023 reports are still "as submitted" (status 1), so settled-audit revisions could shift numbers a little.

## Cell map (form CMS-2552-10; line/col as 5-digit codes in the files)
| Field | Worksheet | Line | Col |
|---|---|---|---|
| state | S-2 Pt I (alpha) | 2 | 2 |
| rural (1 urban, 2 rural) | S-2 Pt I | 26 | 1 |
| ownership | RPT file PRVDR_CTRL_TYPE_CD (S-2 line 21 col 1 equivalent): 1-2 nonprofit, 3-6 for-profit, 7-13 government | | |
| STAC / CAH flag | CCN digits 3-6: 0001-0879 short-term acute, 1300-1399 CAH (`cah`) | | |
| beds | S-3 Pt I | 14 | 2 |
| Medicare (XVIII) / Medicaid (XIX) days, FFS | S-3 Pt I | 14 | 6 / 7 |
| managed-care days (MA / Medicaid MCO) | S-3 Pt I | 2 | 6 / 7 |
| total days (all patients) | S-3 Pt I | 14 | 8 |
| FTE interns & residents / employees on payroll | S-3 Pt I | 14 | 9 / 10 |
| NPR / operating expense / other income / other expense / net income | G-3 | 3 / 4 / 25 / 28 / 29 | 1 |
| uncompensated care (charity cost + non-Medicare bad debt cost) | S-10 (code S100001 in FY2023; S100000 in FY2022) | 30 | 1 |
| charity cost, bad debt cost | S-10 | 23 col 3, 29 col 1 | |
| A&G salaries, total salaries | Wkst A | 5 col 1, 118 col 1 | |

Checks done on a sample (UCSF): G-3 lines 3-4 and 25-29 reconcile to net income; S-10 line 30 = line 23 + line 29 and line 31 = line 19 + line 30; S-3 line 14 beds/days equal the sum of the unit lines.
`operating_margin = (NPR - opex)/NPR`; `total_margin = net income/(NPR + other income)`.

## Filters and drops (FY2023 + FY2022 files)
Reports in FY2023 file 6,109 -> STAC+CAH 4,621 -> 350-380 day reports 4,418 (FY2022: 4,488). One report per provider, latest FY end (FY2023 wins over FY2022). Then dropped: non-state/territory 57, missing urban/rural 2, NPR <= 0 or missing 59, missing beds/days 17, |operating margin| > 100% 49. Total 4,362 retained (1,328 CAH).

## Sanity numbers
Total NPR $1,292B = 0.86 of NHE hospital care (~$1.5T). The gap is expected: HCRIS here excludes children's, psychiatric, rehab, LTCH and federal hospitals, and G-3 NPR is net of contractual allowances. Operating margin median -3.4%, IQR -14.3% to +6.1% (CAHs pull the median down; total margin median +4.4%). Ownership: 2,703 nonprofit, 746 for-profit, 913 government. Rural 2,482 / urban 1,880 (rural includes CAH). Uncompensated care $38.9B.
Payer-day shares (aggregate): Medicare 48%, Medicaid 25% (hospital median 54% / 17%).

## Caveats
- Medicare/Medicaid days = line 14 (FFS) + line 2 (managed care) days. Line 2 is not a subset of line 14 in most reports (managed-care days exceed FFS days in many), so they are added; where adding would exceed total days (18 hospitals) the line-2 days are treated as already included. The additive aggregate (48% / 25%) runs above the 40-45% / 15-20% target; the FFS-only figures (`medicare_days_ffs`, `medicaid_days_ffs`) give about 24% / 8%. Reporting of managed-care days is inconsistent across hospitals. Total days exclude nursery.
- `fte_admin` is a PROXY: payroll FTEs x (Wkst A line 5 A&G salaries / line 118 total salaries); flag `fte_admin_is_proxy=True`. Non-null for 3,218 hospitals (A&G salaries missing or reported in non-salary columns elsewhere; share >60% rejected). Mean share about 11%. A&G in HCRIS includes billing/admitting/IT unless reclassified. Not a measure of billing and insurance-related staff specifically.
- `fte_interns` is 0 where not reported. `charity_cost`, `bad_debt_cost` NaN where S-10 lines are blank (349/220 hospitals).
- Ownership uses the report's control-type code; government = federal/state/county/city/district.
- Region is the Census region of the state (1 NE, 2 MW, 3 South, 4 West).
- No synthetic fallback was needed.
