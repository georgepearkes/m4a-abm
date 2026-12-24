# Data

The MIT license covers this project's code. The data below keep their own terms.

| File in `data/processed/` | Source | Rebuild |
|---|---|---|
| `meps_persons.parquet` (**not included**) | AHRQ, Medical Expenditure Panel Survey, 2024 full-year file HC-256 | `python -m m4a.data.meps` |
| `hospitals.parquet` | CMS hospital cost reports (HCRIS), FY2023 | `python -m m4a.data.hcris` |
| `nhe*.parquet` | CMS National Health Expenditure Accounts | `python -m m4a.data.nhe` |
| `bls_employment.parquet`, `oews_occupations.parquet` | BLS CES, QCEW and OEWS | `python -m m4a.data.bls` |
| `literature_params.yaml`, `broker_params.yaml`, `cbo_benchmarks.yaml` | entered by hand from published studies | notes in this folder |

**MEPS.** These are de-identified records of individual people, so we do not redistribute them. Running the command downloads
the file from AHRQ, and using it means accepting AHRQ's data use agreement: statistical use only, and no attempt to identify
anyone or link the records to other identifiable data. https://meps.ahrq.gov/data_stats/data_use.jsp

**Rebuilding** the other files is optional. Agencies revise data and move links, so a rebuild may not match exactly.
Column definitions are in `m4a/data/SCHEMA.md`.

**Citations still to check.** Entries tagged `[M]` in `literature_params.yaml` were not re-verified against the original source,
and `[S]` entries rely on a secondary summary. Treat both as provisional. Corrections are welcome as GitHub issues.
