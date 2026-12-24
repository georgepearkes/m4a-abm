# MEPS loader notes (m4a/data/meps.py)

**File**: HC-256, 2024 Full-Year Consolidated (Stata zip, https://meps.ahrq.gov/mepsweb/data_files/pufs/h256/h256dta.zip), released Oct 2025. Raw: data/raw/meps/h256.dta. Fallbacks in `CANDIDATES`: HC-251 (2023), HC-243 (2022). HC-257 is a different file (not FYC). Update `CANDIDATES` when a newer FYC appears.
**Output**: data/processed/meps_persons.parquet, 19,140 rows (18,683 with perwt>0; zero-weight rows kept, filter on perwt>0 for estimation), 98 columns.

## Variable mapping
Dollar columns = per-event-type, per-source consolidated variables (suffix 24). Component sums match TOTEXP24 exactly (weighted $2,836B).

| service | MEPS variables |
|---|---|
| hospital | IPF*, OPF*, ERF* (facility only) |
| physician_clinical | OBD* + IPD* + OPD* + ERD* (separately billed doctor portions) |
| other_professional | OBV* minus OBD* (office-based non-physician: PT, chiropractor, optometrist, etc.) |
| dental | DVT* |
| home_health | HHA* + HHN* (agency + non-agency) |
| rx | RX* |
| dme_other | VIS* (glasses) + OTH* (other equipment/supplies); not split into dme vs other_nondurable |

| payer | source suffixes |
|---|---|
| oop | SLF |
| phi | PRV |
| medicare | MCR |
| medicaid | MCD (includes CHIP) |
| other_public | OFD + STL + TRI + VA (also memo columns exp_<svc>_dod, exp_<svc>_va, which are SUBSETS of other_public) |
| other_third_party | WCP + OSR (OPR/OPU not in consolidated file) |
| total | sum of the six payers above (do not add dod/va) |

Other columns: `exp_total_all`, `totexp_meps` (TOTEXP24 check), `n_visits_*` (hospital = IP discharges + ER + OP dept visits; physician_clinical = OBDRV; other_professional = OBTOTV-OBDRV; dental; home_health = provider days; rx = fills; no dme count).

## Coverage `cov` precedence (applied low to high priority, later overrides)
1. Default other_public (TRICARE/VA/other public only).
2. Any private during year (PRVEV24): `esi` if any month PEG (employer/union) or PRIEU24 at 12/31, else `nongroup`. Note "other group"/unknown-type private lands in nongroup.
3. Any Medicaid/CHIP (MCDEV24) beats private if Medicaid months >= private months.
4. Any Medicare (MCREV24) -> medicare.
5. Medicare and Medicaid both ever -> medicare_medicaid (ever-in-year, so includes people transitioning at 65).
6. INSCOV24==3 (uninsured all year) -> uninsured. Part-year uninsured are classified by their covered months; use `cov_months_insured` (months with any PRI or PUB coverage) to identify them (about 58M have <12 months).

## Other fields
- health_status: RTHLTH53/42/31, latest valid 1-5. employed: EMPST*H (1 or 2 = employed), latest round. hourly_wage: HRWG*H. firm_size_cat from NMEMP*H: 1 <10, 2 10-49, 3 50-99, 4 100-499, 5 500+ (MEPS top-codes at 500). offered_esi: OFFER*H==1. industry_cat: INDCAT*_17 (Census 2017 groups, raw codes). All "latest round" = rounds 5/3, then 4/2, then 3/1 (current main job). Missing for non-workers (hourly_wage 57% NaN, firm/offer/industry about 50% NaN).
- region from REGION24 (fallback REGION31). famid = DUID + "_" + FAMIDYR. faminc FAMINC24, povcat/povlev POVCAT24/POVLEV24 (family). Extras: person_income, wage_income, famsize, union_member, n_employees, ever_tricare.
- age -1 (inapplicable) -> NaN (about 1%).

## Gaps / caveats
- premium_contrib: all NaN. Not in the consolidated file (it is in the Insurance Plan/Jobs files; not wired up).
- other_professional is a residual (OBV - OBD); may include some non-visit items in OBV. All OB "doctor" expenditure is assumed to be physician_clinical.
- NHE categories not in MEPS (nursing_ccrc, other_hpc, net_cost_insurance, etc.) are absent by design.
- Home health ($157B) looks high versus NHE; includes non-agency paid care (largely Medicaid/OOP). Review before calibrating.
- MEPS is civilian noninstitutional; weighted pop 339.8M. Coverage-year uninsured (22.0M) is the all-year-uninsured definition; point-in-time uninsured is higher.
- Run with `python -m m4a.data.meps` from the project root.
