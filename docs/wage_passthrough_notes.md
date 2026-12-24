# Wage vs employment vs non-labor responses to revenue cuts (research notes, 2026-12-23)

Sources were checked by a research agent. Only White & Wu was read in full text; everything else comes from abstracts or secondary summaries.

## Hospital-specific
- **White & Wu 2014, HSR** (https://pmc.ncbi.nlm.nih.gov/articles/PMC3922464). 2SLS on 1996–2009 cost reports, Medicare inpatient revenue cuts.
  - Per $1 revenue cut, nonprofit hospitals: operating expenses −1.02, personnel −0.74, non-personnel −0.28, profit −0.02 (not significant).
  - For-profit hospitals: expenses −3.70, profit −1.03.
  - Per $100k cut, nonprofit FTEs: −1.62 total, −0.33 RNs.
  - Estimates are contemporaneous; no lag path is given.
- **Wu & Shen 2014, HSR** (NBER w16859). After the 1997 BBA cuts, staffing and costs fell and AMI mortality rose. The effects appeared 3–8 years later.
- **Prager & Schmitt 2021, AER.** Hospital mergers that raise concentration slowed wage growth for nurses and pharmacy workers by about 1–1.7 pp/yr over 4 years. Secondary sources only; unverified.
- **Staiger, Spetz & Phibbs 2010, JOLE.** Short-run nurse labor supply to an individual hospital has an elasticity of about 0.1 (monopsony).
- **Dranove, Garthwaite & Ody 2017, RAND.** After endowment losses, hospitals cut investment and unprofitable service lines. Labor results unverified.

## General labor-market evidence
- **Card, Cardoso, Heining & Kline 2018, JOLE.** Rent-sharing elasticity of wages to value added per worker: 0.05–0.15.
- **Garin & Silvério 2024, REStud.** 10–15% pass-through of firm demand shocks into wage growth.
- **Guiso, Pistaferri & Schivardi 2005, JPE.** Firms insure workers against transitory shocks; permanent shocks pass through partially.
- **Grigsby, Hurst & Yildirmaz 2021, AER.** About 2% of job-stayers get a nominal base-wage cut each year. Relative wage declines come mainly through smaller raises.

## Calibration adopted
| Parameter | Value | Range | Basis |
|---|---|---|---|
| rent_sharing_elasticity | 0.10 | 0.05–0.15 | CCHK; general evidence |
| wage_adjust_speed_annual | 0.25 | 0.15–0.40 | judgment, consistent with multi-year evidence |
| max_wage_cut_annual | 0.01 | — | Grigsby et al. (cuts are rare) |
| cost_adjust_speed_annual | 0.50 | 0.25–1.0 | White & Wu (contemporaneous ~1:1); Wu & Shen (multi-year) |
| cost_adjust_labor_share | 0.67 | 0.4–0.75 | White & Wu: 0.74 / (0.74 + 0.28), less the wage part |
| max_intensity_change | 0.15 | 0.05–0.25 | assumed; this bound is binding for hospitals |

**Caveat.** White & Wu estimate marginal responses to Medicare cuts of a few percent. Applying them to a roughly 13% average hospital price cut is an extrapolation outside their sample.
