# Processed data contract

Every loader writes to `data/processed/` as parquet, and keeps raw downloads under `data/raw/<source>/`.
Each loader is one module in `m4a/data/` that exposes `build(force=False) -> pathlib.Path`. It re-downloads only if the raw file is missing or `force=True`.
Dollar units: **$ billions** in aggregate tables, **$** in person and agent tables. Nominal unless the column name says otherwise.

## Shared taxonomies (use these exact codes)

**service**
| code | NHE line | MEPS event types |
|---|---|---|
| hospital | Hospital care | IP, OP, ER (facility + separately billed doctor portions go to physician_clinical if separable; otherwise hospital) |
| physician_clinical | Physician and clinical services | OB (physician visits) |
| other_professional | Other professional services | OB (non-physician providers) |
| dental | Dental services | DV |
| home_health | Home health care | HH |
| nursing_ccrc | Nursing care facilities and CCRCs | (not in MEPS: community population) |
| other_hpc | Other health, residential, and personal care | (not in MEPS) |
| rx | Prescription drugs | RX |
| dme | Durable medical equipment | OM (part) |
| other_nondurable | Other non-durable medical products | OM (part) |
| net_cost_insurance | Net cost of health insurance (admin + profit) | n/a |
| govt_admin | Government administration | n/a |
| public_health | Government public health activities | n/a |
| investment | Research + structures and equipment | n/a |

**payer**
| code | meaning | MEPS source suffixes |
|---|---|---|
| oop | out of pocket | SLF |
| phi | private health insurance (incl. employer, nongroup) | PRV |
| medicare | Medicare | MCR |
| medicaid | Medicaid (federal + state) | MCD |
| chip | CHIP | (inside MCD/STL in MEPS) |
| dod | Dept. of Defense / TRICARE | TRI |
| va | Veterans Affairs | VA |
| other_public | other federal + state/local programs | OFD, STL |
| other_third_party | worksite, other private, Indian Health, workers' comp, etc. | WCP, OPR, OPU, OSR |

## Tables

### nhe.parquet  (CMS National Health Expenditure, historical + projections)
`year:int, service:str, payer:str, value_bn:float, kind:str ('hist'|'proj')`.
Also `nhe_sponsor.parquet`: `year, sponsor (households|private_business|federal|state_local|other_private), value_bn, kind`.
Also `nhe_macro.parquet`: `year, gdp_bn, nhe_total_bn, population_m`, where available.

`nhe_phi_sponsor.parquet`: `year, source, value_bn`: private insurance premiums by who pays (NHE Table 5-6).
`nhe_public_sponsor.parquet`: `year, source, value_bn`: Medicaid federal/state payments and Medicare premiums (Tables 5-3 to 5-5).

### meps_persons.parquet  (MEPS HC full-year consolidated, latest available year)
Person level. Required columns:
`dupersid, year, perwt (person weight), varpsu, varstr, age, sex, region (1-4), famid/hh key, faminc, povcat, povlev,
cov (one of: esi, nongroup, medicare, medicare_medicaid, medicaid, other_public, uninsured), cov_months_insured,
health_status (1-5), employed (bool), hourly_wage, firm_size_cat, offered_esi (bool if available), industry_cat (if available),
exp_<service>_<payer>` for each service in {hospital, physician_clinical, other_professional, dental, home_health, rx, dme_other}
and payer in {oop, phi, medicare, medicaid, other_public, other_third_party, total}. Also `premium_contrib` (employee premium if available), `n_visits_<service>` (counts) where available.

### bls_employment.parquet
`date (month or year), series_id, sector_code, sector_name, measure ('employment_k'|'avg_hourly_earnings'|'avg_weekly_earnings'|'annual_mean_wage'), value, source ('CES'|'QCEW'|'OEWS')`.
Sectors at minimum: 621 ambulatory, 6211 physician offices, 6212 dentists, 6213 other practitioners, 6214 outpatient centers, 6215 labs, 6216 home health, 622 hospitals, 623 nursing/residential, 524114 direct health & medical insurance carriers, 524210 agencies/brokers (and the health share if available), 5242 related activities (TPAs/claims), 3254 pharma manufacturing, 4461 pharmacies, total nonfarm.
Also `oews_occupations.parquet`: `year, occ_code, occ_title, naics_scope, employment, mean_wage` for health-related occupations (29-xxxx clinical, 31-xxxx support, 43-3021 billing clerks, 43-9041 claims clerks, 29-2072 medical records, 13-1031 claims adjusters, 11-9111 medical/health services managers, 41-3021 insurance sales agents) in total economy and in NAICS 62/524114.

### hospitals.parquet  (HCRIS cost reports, latest full fiscal year; or flagged synthetic)
`prvdr_num, fy, state, region (1-4), rural (bool), ownership ('nonprofit'|'forprofit'|'government'), beds, total_days, medicare_days, medicaid_days,
net_patient_revenue, total_operating_expense, operating_margin, fte_total, (fte_admin if derivable), uncompensated_care,
medicare_share_days, medicaid_share_days, other_share_days, synthetic (bool)`.

### literature_params.yaml  (hand-entered, every value cited)
Each entry: `{value, low, high, unit, source, note}`. See the loader prompt for keys.
