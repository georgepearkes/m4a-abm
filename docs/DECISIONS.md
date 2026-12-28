# Decision log

Modeling decisions in date order. Later entries replace earlier ones, so older numbers here are out of date; current results
are in `DOCUMENTATION.md` section 6 and `results/`. "Prior" means the hypothesis the model tests (`DOCUMENTATION.md` section 4).

- **2026-12-23 Phase 0.** Base year 2025 (NHE hist through 2025; MEPS 2024; HCRIS FY2023; QCEW 2025). NHE projections
  (older vintage) rebased by cell growth rates; 2035-36 extrapolated at trailing 4-yr growth.
- **2026-12-23 Phase 1.**
  - Person-attributable payers (OOP, PHI, Medicare, Medicaid+CHIP) carried on MEPS persons, scaled cell by cell to NHE;
    DoD/VA/other public/other third party stay aggregate and are not replaced by the single payer (VA/IHS/DoD retained).
  - Volume is measured in Medicare-price dollars; OOP dollars are priced at the person's primary-coverage payer.
  - Hospital Medicaid price = 1.00 x Medicare *effective* (NHE Medicaid hospital spending includes DSH/UPL/directed
    payments). With 0.80 the static federal cost overshot CBO by ~0.5-1pp GDP; with 1.00 it matches within ~0.5pp.
  - BIR cost split three ways: dedicated provider staff (calibrated to ~900k from OEWS), clinician time (25%; freed time
    becomes clinical capacity, CBO's channel), vendors/non-labor (20% of it US labor). Without the split, BIR staff came
    out at ~4M, far above OEWS.
  - Single-payer admin jobs are net of existing Medicare/Medicaid admin, which carries over.
  - Static scoring holds provider staffing fixed except for (a) BIR cuts and (b) extra clinical labor for *delivered*
    demand; price cuts fall on margins (Rx: 50% margin, 50% R&D/SG&A). Wage, staffing and exit responses are Phase 2.
  - Payment-side ledger keeps federal/state dollars on their original lines (they continue to the SP), so the
    disruption index counts only true changes in who pays.
  - Demand uplift by baseline coverage x service elasticity ratio, scaled by 1.95 to hit CBO's +11.5-11.8% demand
    (no cost-sharing); 7.5% coinsurance damps it to ~7.3% (CBO 6.9-7.3%) with no further tuning.
  - Hospitals: margins use total margin (incl. non-patient income); HCRIS patient operating margins (median -3.4%)
    understate solvency.
  - Residual CBO gap: static dNHE is 2-4pp above CBO for Options 1-4 (federal cost matches). Candidate causes: our newer,
    larger baseline; other-third-party hospital/physician revenue left unreplaced; CBO's DSH elimination.
- **2026-12-23 Phase 2 (behavioral simulation).**
  - State is held as ratios to the baseline path, so the no-policy run is an exact equilibrium (tested) and every effect is
    a paired difference. Dollar scaffolding comes from the static naive full-coverage scores by year, scaled by the
    quarterly covered share f_t.
  - Provider supply follows CBO: willingness = (price / unit cost)^eta, plus providers closing a share of the remaining demand
    gap. Unit cost includes BIR staff and vendors, clinician time freed (productivity) and relative wages. The first
    version used price alone; freed clinician time then only cut staff even with waits, contradicting CBO.
  - Clinical labor has three pools (acute, LTC/home, retail pharmacy/DME). A single pool let falling acute wages starve LTC
    hiring. Released workers move across pools at 30% mobility.
  - Hospitals exit after sustained losses with heterogeneous patience (lognormal) and a public backstop (government, CAH).
    Exit also requires the margin to fall at least 5pp below the hospital's own baseline, so already-unprofitable hospitals
    do not exit in the baseline. Uniform patience produced one 481-hospital wave.
  - Wages: vacancies raise relative clinical wages; margin pressure lowers them, capped at 0.5%/quarter (rigidity).
  - Tax rates are fixed in law from the static 'delivered' projection at full coverage; behavioral cost differences land
    on the deficit.
  - Calibration-time structure parameters (e.g. bir_clinician_frac) need `build_base(cfg)` rerun; runtime parameters
    (policy, behavior, uplift_scale) do not.
- **2026-12-23 Phase 2 review fixes.** An independent review found six bugs, all fixed:
  1. Hospitals already unprofitable at baseline took distress cost cuts in the no-policy run. Cuts now need margin < min(0, own baseline − 5pp).
  2. Volume from closed hospitals was lost twice, in the block cap and again in the agent reallocation. Survivors now carry the block volume through normalization.
  3. Layoffs in the first quarter were never recorded as separations. Separations are now measured from baseline levels, and the insurer lag starts at f = 0.
  4. The clinical pool compounded the wage elasticity every quarter. It is now a level: (1 + cross-pool transfers) × relative wage^ε.
  5. DME had negative clinical employment, and pharmacy employment double-counted pharma manufacturing. Both fixed.
  6. The dynamic demand uplift applied to all payers and billed f². Uplift now applies only to the replaced-payer volume share; extra volume is billed at the SP rate; a, θ are year-specific (replaced-payer growth).
  - The dynamic run now reproduces the static naive score exactly (test). With demand on, it is within 0.4% of static (uncompensated-care uplift).
  - Wages now also respond to margins above baseline (half strength, capped at 1%/q).
  - Unfilled SP admin openings carry over and draw on the displaced insurer/broker stock.
  - prior_test now also reports clinical-only provider employment.
- **2026-12-23 Wages made sticky; hospitals adjust through costs.**
  Research summary: `docs/wage_passthrough_notes.md`.
  - **Old rule (removed):** wage growth was proportional to the margin shortfall, i.e. integral control. A persistent 1.7pp gap compounded to −8% hospital wages over 10 years.
  - **Wages now:** partial adjustment toward a level target, log omega* = 0.10 × log(revenue per clinical worker) + vacancy term.
    - 0.10 is the rent-sharing elasticity from Card, Cardoso, Heining & Kline 2018 (0.05–0.15); Garin & Silvério 2024 is consistent.
    - 25% of the gap closes per year.
    - Relative cuts are capped at 1%/yr (cuts come via slower raises; Grigsby, Hurst & Yildirmaz 2021 find about 2%/yr of stayers get nominal cuts).
  - **New cost-adjustment channel:** each provider closes 50%/yr of its margin gap through staffing intensity (clinical staff per patient) and non-labor cost per patient, split 67/33.
    - Source: White & Wu 2014 (HSR). Per $1 Medicare revenue cut, nonprofit expenses fall $1.02: personnel $0.74, non-personnel $0.28; FTEs fall significantly; profit is unchanged.
    - Windfalls raise non-labor cost only, at half strength (MedPAC / Stensland et al. 2010 on financial pressure).
    - Intensity change is bounded at ±15% [assumed]. This bound and the extrapolation of White & Wu's marginal estimates to a ~13% price cut are the key open judgments.
  - **Result:** central provider employment goes from −1.7% to −4.8% (hospital clinical staff −11%), closures 499 → 380, and the hospital aggregate margin is restored to baseline by 2033. The prior fails in the central case.
- **2026-12-23 Phase 3 (internal macro + Monte Carlo).** The macro block is `m4a/macro/internal.py`; the docstring has the equations.
  - **Demand:** a multiplier on the ABM demand impulse, plus:
    - consumption out of permanent supply-side income;
    - an investment accelerator;
    - the provider and insurer income losses from price cuts, at MPC 0.4 (the payer savings are in household consumption);
    - a real-rate channel.
  - **Potential:** a production identity. Health real volume plus non-health employment × marginal product; capital adjusts at 10%/yr.
  - **Labor supply:** CBO 2012 elasticities (substitution 0.27, income −0.05) applied to the return to work (new labor taxes, employer coverage no longer tied to work, wage pass-through) and to unearned income (free coverage). This gives about −2.3% before financing (CBO −3.6%) and −2.3% from financing (CBO about −3%).
  - **Prices and policy:** near-accelerationist Phillips curve; inertial Taylor rule with ELB; interest on debt by vintage (24-quarter maturity); revenue on the nominal GDP deviation.
  - **Review fixes:** price level (not inflation rate) in nominal GDP; debt repricing by vintage; demand asymmetry from price transfers; no non-health income for displaced workers.
  - **Known simplification:** no r* shift, and a low IS slope (long-run 0.48 per pp). The gap closes slowly after a supply shock; both are sampled in the MC.
  - **MC:** 20 run-time parameters, triangular, common random numbers via `default_rng([seed, i])`. Calibration-time structure parameters are fixed.
- **2026-12-23** max_intensity_change: 0.15 -> 0.08 (based on large-shock staffing evidence); MC range 0.05-0.12.
- **2026-12-23** The 8% cap now applies to the TOTAL fall in clinical staff per patient across all channels (cost-cutting, freed billing time, use of capacity slack): capacity = min(n·pi·(1+slack), n/0.92) and n* >= 0.92·volume. This matches the evidence, which measures total FTE per patient.
  - Once the cap binds, further labor cost cuts are impossible. Remaining margin gaps go to non-labor costs (also capped at 8%), lower margins, closures, or rationed volume and longer waits.
  - Central run: provider jobs −4.0%, clinical −2.0%, closures 413, hospital volume about flat (wait 2.8%).
  - MC: clinical-only passes in 51% of draws; full prior 0%.
- **2026-12-23 Phase 4 (FRB/US soft link).** Files: `m4a/macro/frbus_bridge.py` (main env) and `frbus_side/run_m4a_shock.py` (frbus venv, pandas<3).
  - **Shock mapping** (flows as % of GDP, rescaled to FRB/US nominal GDP):
    - net new federal outlays -> `gtn_aerr` (transfers to persons);
    - new taxes -> `trptx` (exogenous personal tax rate; fiscal rule off: dfpex=1);
    - employer premiums not passed through -> `yniln_aerr` (comp down, profits up through the ynicpn identity);
    - labor supply -> `qlfpr_aerr` + `lfpr_aerr` (all hours mapped to participation);
    - reallocation potential -> `mfpt_aerr` (scaled by business share).
  - The health price level is kept out of FRB/US (it would double-count the real-income gain already in the premium savings) and added to headline PCE afterwards.
  - **Feedback:** FRB/US `lur` replaces the internal cyclical unemployment in the ABM re-employment hazard. Two passes.
  - **Checks (tests/test_frbus_bridge.py):** zero shock gives zero; the transfer shock has the same sign as the internal block.
  - **Known simplifications:**
    - FRB/US trend transfers (`gtr`) scale with potential GDP, so lower potential trims transfers automatically (about 0.6% of GDP by 2036).
    - Intensive-margin hours are mapped to participation.
    - Health-sector profit losses are treated as household income.
  - **Central result (inertial Taylor rule):** GDP −2.5% and potential −3.2% by 2036; core inflation about +0.1pp; FFR +0.85pp; deficit 2.6% of GDP. The internal block gives GDP −1.85%, inflation +1.35pp and FFR +2.4pp. The internal block's overheating is a closure artifact (slow gap closure, no r* shift).
  - **Fixed-rate variant:** unanchored overheating (GDP +0.9% against potential −2.3%); illustrative only.
- **2026-12-23 Phase 5 (scenarios, tornado, grid).** Code: `m4a/scenarios.py`; commands `run.py scenarios | tornado | grid`.
  - **New policy knobs:**
    - `payment_model: global_budget` (Jayapal sec. 611-614). Each hospital's budget is its replaced and uncompensated patients' share of baseline operating cost, net of BIR savings, × (1 + `global_budget_markup` 0.02). It grows at baseline + `global_budget_growth_gap` and recognizes 50% of lagged volume changes (`global_budget_volume_adj`, the Maryland HSCRC variable-cost factor). Static scaffolding and tax rates use the equivalent FFS rate (1.27× Medicare at central). Budgets follow surviving hospitals' patients.
    - `transition_fund_bn/years` now reach hospitals. Each quarter the fund restores loss-making hospitals to min(own baseline margin, 0), pro rata if the cap binds. It delays exit but does not stop cost-cutting: cost adjustment and distress cuts respond to the operating margin before support (the first version let support replace cost-cutting, so a larger fund produced more closures once it ended).
    - `ltc_institutional` (default true): `ltc` now covers HCBS (NHE other HPC), and nursing facilities need both flags. S.1129 (2019) leaves institutional LTC to Medicaid.
  - **Presets** (`configs/scenarios/`): sanders_s1129, jayapal_global_budget, optimistic_peri, skeptic_mercatus; `variants/` (financing: payroll, progressive, deficit; design: global budget, transition fund, rate rule, no LTC, cost-sharing); CBO options 1-5 as benchmarks. The bill mappings are stylized (see each YAML header).
  - **Not modeled: public option.** It needs payer-specific replacement (enrollees come from nongroup, uninsured and some ESI at commercial prices) and premium financing. Scaling f would misprice it.
  - **Tornado:** one knob at a time, low/high, for policy design ranges and the MC behavioral endpoints. It complements the MC Spearman ranking.
  - **Grid:** `configs/grids/dashboard.yaml`. Full factorial (hospital rate × BIR reduction × uplift × pass-through × LTC × financing = 2,520 points), with outcomes plus annual paths for the dashboard.
  - **Results:**
    - The prior fails in every preset. It holds only in CBO options 1, 4 and 5 (hospital rate 1.42×).
    - Grid: the prior holds in 13% of points, all with hospital rate ≥ 1.2×. Share by hospital rate: 3% at 1.2×, 17% at 1.3×, 40% at 1.5×. Low BIR reduction also helps, because in-house billing staff count as provider jobs.
    - Global budgets: clinical jobs −0.7%, closures about 0, at an equivalent rate of about 1.29×.
    - A $25bn/yr × 10 transition fund prevents almost all closures but does not change provider employment.
    - Financing drives GDP more than design does: GDP in 2036 ranges from −3.6% (payroll) to +0.9% (deficit) in FRB/US.
- **2026-12-24 Pre-publication review: functional fixes.** Tests in `tests/test_accounting.py`.
  1. **Payroll tax base loss.** An employer payroll tax shifted to wages lowers income and payroll tax receipts by 25% of the tax. Now counted in the static score, tax sizing, deficit, household income and the FRB/US link. Taxes are grossed up so each instrument still finances its share of the net cost.
  2. **Labor base.** Economy-wide employment and labor force grow at 0.3%/yr (BLS Employment Projections 2024-34), not at the 1.5% health-sector rate.
  3. **Phase-in by payer** (`m4a/coverage.py`). One all-payer covered share used to be applied to every stream. Coverage is now computed by payer, service and premium source; each sponsor also grows with its own payer, and only covered services' dollars move (without an LTC benefit, Medicaid LTC stays with Medicaid). New taxes phase in with the private payments they replace. Existing Medicare enrollees under 55 are now covered from year 1, as `policy.py` always described. MEPS has no institutional care, so LTC blocks use home-health users' shares.
  4. **Single-payer admin jobs** use compensation that grows with GDP per worker, not a fixed 2025 salary.
  5. **Transition-fund tornado bar** now runs the fund for 10 years (it was 0, so the bar was always zero).
  6. **Smaller:** closed hospitals are left out of the negative-margin shares; Monte Carlo centres on a scenario's own settings; permanent tax rates are set at the first full-coverage year (2030) without temporary programs, which are financed while they run; the hospital demand tilt is volume-weighted like the block uplift.
- **2026-12-24 Inputs matched to the literature file / CMS.** Hospital Medicaid price 1.00 -> 0.80; uninsured uplift 0.78 effective -> 0.25; `bir_reduction` 0.50 -> 0.33; `sp_admin_share` 0.03 -> 0.04; MPCs 0.65/0.45/0.25 for quintiles 1/3/5; who pays private premiums read from CMS NHE Table 5-6. `uplift_scale` is now 1.0 = values as listed (the old hidden 1.95 multiplier is folded into `uplift_by_cov`). This supersedes the Phase 1 entries on the Medicaid price and the 1.95 scaling.
  - **Result:** central provider jobs −4.0% -> −2.8%, clinical −2.0% -> −1.6%, closures 413 -> 399, NHE −9.0% -> −6.5%, FRB/US GDP 2036 −2.5% -> −2.3%. The functional fixes alone leave provider jobs at −4.0%; the Medicaid price does most of the rest and sits near a tipping point (`DOCUMENTATION.md` section 6).
  - **CBO check:** federal cost still within ~0.7pp of GDP; NHE gap widens to 3-6pp.
- **2026-12-24 Staffing cap kept at 8% for all services.** The evidence (BBA 1997, German DRGs, Ontario) is about hospital nursing staff (the one nursing-home study shows larger nurse cuts, no aide cuts); extending it to other services is an explicit modeling choice, stated in the docs and on the dashboard.
- **2026-12-24 Public program funding matched to CMS.** Federal share of Medicaid 0.69 -> 0.64 (Tables 5-3, 5-4); Medicare household premiums $171bn -> $141bn (Table 5-5). Read from data in `calibrate.public_program_shares`; the two config settings are gone.
- **2026-12-24 Demand uplift for the already insured re-based.** The old values were hand-set guesses times a 1.95 calibration factor, and after the uninsured value was cut to 0.25 they ranked the individual market (0.29) above the uninsured. They are now proportional to each group's out-of-pocket share in MEPS, with the level still set to CBO's total demand; other public is capped at the uninsured value. New variant `central_rand_demand` uses RAND 2019 (+2.6% commercial, +2.2% Medicare).
  - **Result:** central provider jobs −2.8% (unchanged), closures 401, 2036 deficit 2.0% of GDP, FRB/US GDP −2.2%. RAND demand: provider jobs −3.7%, clinical −2.4%.
- **2026-12-24 Full results tables on the public site** (`results.html`, built by `m4a/outputs/results_page.py`). Hospital results are shown by group only.
- **2026-12-28 Optional family-care module** (`m4a/family_care.py`, off by default). Tests in `tests/test_family_care.py`; description and results in `DOCUMENTATION.md` section 3.
  - **Demand counted once.** The module's care is capped at the home care the base model demands but does not deliver, priced at the single payer's rate. The first version added its switchers on top of the 30% uplift. Capping was chosen over replacing the uplift because it leaves the base model unchanged; the 30% does not say how much of it is people leaving unpaid care.
  - **Financing.** No new taxes by default: rates are fixed on a projection that delivers all home-care demand, so delivering more of it raises the deficit. `tax_full_cost` shows the alternative. In the middle preset (2036, internal block) it cuts the GDP gain from 0.18 to 0.09 points.
  - **Time.** Runs with and without the module are compared at the same value of time. `time_value` is 0.94, the midpoint between old after-tax pay and the new pay, which is 12.5% lower; the ceiling is 1.0.
  - **Provider jobs.** Hired aides count as home-care staff, because the prior test's definition includes home care. That turns the verdict from "fails" to "holds" in the middle and high presets, so results without aides are always reported too. Relatives paid for care they already gave are not counted.
  - **Households.** Relatives' after-tax pay is in household and decile income, spread evenly over adults aged 18–64 (CBO WP 2022-02, p. 15, uses the same rule). It is not passed to the macro block as consumption, which already counts it as demand.
  - **Rates.** Relatives cost $20.41 an hour (AARP) and hired aides $33.50 (CareScout 2024 agency prices, $33–34).
  - **Relatives who take jobs** are counted per 1,400 hours of care moved to aides, not per person, so the cap does not distort them.
- **2026-12-28 Prior test leaves out the family-care module's hired aides.** This reverses the "Provider jobs" choice above. The module hires aides outside the model's labor limits, and about 206,000 of them are enough to flip the verdict, so counting them would let an assumption decide the main hypothesis test. Results with aides counted, now including clinical jobs, are shown beside the headline in `sim`, `mc` and `scenarios`.
