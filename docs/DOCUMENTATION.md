# M4A Macro ABM: User Documentation

An agent-based model of the macroeconomic effects of US Medicare for All (M4A). It reports:
- employment, wages and output, both economy-wide and in health care;
- health spending and prices;
- the federal fiscal accounts;
- the disruption of health-related income streams.

It was built to test one prior: M4A need not cut provider employment much, yet it heavily disrupts health income and, through it, the macroeconomy.

Modeling decisions and their dates are in `DECISIONS.md`; data sources and licensing in `DATA.md`; FRB/US setup in `FRBUS_SETUP.md`.

---

## 1. Quick start

```
python -m m4a.data.meps                 # once: download the MEPS survey file (see DATA.md)
python run.py calibrate                 # base-year calibration report      -> output/calibration/
python run.py sim                       # central run (quarterly, 2027-2036)  -> output/sim/central/
python run.py mc --draws 200            # Monte Carlo                         -> output/mc/central/
python run.py frbus [--policy fixed]    # FRB/US soft link                    -> output/frbus/central_intay/
python run.py scenarios [--frbus]       # all presets side by side            -> output/scenarios/
python run.py tornado                   # one-at-a-time sensitivity           -> output/tornado/central/
python run.py grid                      # dashboard grid (2,520 runs, ~5 min) -> output/grid/dashboard/
python -m m4a.outputs.dashboard         # dashboard data files                -> output/dashboard/
```

Any command takes `--config <yaml>` to run a single scenario. All runs are deterministic given `mc.seed`.

### Requirements
- **Main environment:** Python 3.11 or later and `requirements.txt`.
- **FRB/US (optional):** not included here; see `FRBUS_SETUP.md`. Commands and tests that need it are skipped or fail with a clear message if it is absent.

---

## 2. What the model does

All amounts are in $bn per year and all jobs in thousands. Every result is reported as **policy minus baseline**: each run simulates the no-M4A baseline and the policy on the same draws. The baseline is an exact equilibrium, and a test checks this.

### Data (base year 2025)

| Source | Used for |
|---|---|
| CMS National Health Expenditure (history + projections) | spending by service × payer |
| MEPS 2024 (18,683 persons) | household agents: coverage, use, spending by payer, income |
| HCRIS FY2023 (4,362 hospitals) | hospital agents: payer mix, revenue, cost, margins, beds |
| BLS CES/QCEW/OEWS | health, insurer, broker and pharma employment and pay |
| Literature (`data/processed/literature_params.yaml`, 61 cited keys) | behavioral parameters |

### Agents and blocks

| Component | What it does |
|---|---|
| **Service blocks** (10 services) | demand, capacity, waits, price/volume, clinical staffing, billing (BIR) staff and vendors, wages, cost adjustment |
| **Hospital agents** (4,362) | payer-mix-specific revenue and margins, distress cost-cutting, heterogeneous exit, public backstop |
| **Households** (MEPS deciles) | premium/OOP savings, new taxes, wage pass-through → disposable income and consumption |
| **Employers** | premium savings passed to wages with a lag (rest retained) |
| **Insurers, brokers, TPAs** | wind-down; some staff absorbed by single-payer administration |
| **Labor market** | three clinical pools (acute, LTC, retail) with cross-pool mobility; displaced-worker pools with a re-employment hazard |
| **Government** | single-payer outlays, admin, financing package, state maintenance-of-effort, deficit |
| **Macro closure** | internal block or FRB/US soft link (section 5) |

### Quarterly loop
1. Policy state: covered shares by payer and service (phase-in), payment rates.
2. Billing-admin restructuring frees clinician time.
3. Demand moves toward full-coverage use, with a lag.
4. Market clearing: realized volume = min(demand, capacity); unmet demand shows up as waits.
5. Providers set target staffing from price vs unit cost, hire from the clinical pool, set wages (sticky, rent-sharing) and adjust costs.
6. Hospital agents update margins, cut costs under distress, and may exit.
7. Insurer wind-down, single-payer admin hiring, pharma response.
8. Displaced workers.
9. Pass-through, taxes and the deficit.
10. Households.
11. Macro closure.

### Key behavioral assumptions (with sources)
- **Sticky wages.** Relative clinical wages move 25% a year toward a rent-sharing target, with elasticity 0.10 (Card, Cardoso, Heining & Kline 2018). Relative cuts are at most 1% a year (Grigsby, Hurst & Yildirmaz 2021).
- **Cost adjustment.** Providers close 50% a year of a margin gap: 67% through staffing intensity and 33% through non-labor costs (White & Wu 2014).
- **Staffing cap.** Clinical staff per patient can fall at most **8% in total** across all channels. Analogs: BBA 1997 −6% (Lindrooth et al. 2006); German DRGs −6.8%; Ontario −6.2%. MC range 5–12%.
  - **This is a choice.** The evidence covers hospital nursing staff. We apply the same 8% to every service (physician offices, dental, pharmacies, long-term care) as one transparent rule. For nursing homes, one study found larger cuts in nurse hours (17–33%) but none in aide hours (Konetzka et al. 2004). Our review has no evidence on the other settings. A lower cap outside hospitals would mean smaller job losses: at 4% there, the central provider-jobs loss is about 0.5pp smaller.
- **Supply elasticities.** From CBO (2020, WP 2020-08).
- **Demand uplift** (`structure.uplift_by_cov`). Uninsured +25% (Oregon experiment, RAND 2019). Already insured: scaled by the share of spending each group pays out of pocket today (MEPS), because free care raises use by removing that cost: individual market +22%, employer +18%, Medicare +16%, Medicaid and dual eligibles +3%. The level is set so the total matches CBO's 2020 estimate (about +11.5% with no cost-sharing).
  - **Why a RAND case.** RAND (2019) has only +2–3% for people already insured. The studies disagree and provider jobs are sensitive to it, so `variants/central_rand_demand.yaml` runs the central design with RAND's response.
- **Phase-in by payer** (`m4a/coverage.py`). Each payer's dollars move when its own enrollees are covered. Existing Medicare enrollees and children move in year 1.
- **Labor supply.** CBO (2012) elasticities: substitution 0.27, income −0.05.

---

## 3. Policy knobs (`configs/default.yaml`, `m4a/config.py` → `PolicyConfig`)

| Knob | Default | Meaning |
|---|---|---|
| `hospital_rate`, `physician_rate`, `other_rate` | 1.10, 1.00, 1.00 | single-payer rates as multiples of Medicare |
| `drug_discount` | 0.25 | cut in net drug prices |
| `payment_model` | `ffs` | `global_budget` gives hospitals lump-sum budgets: cost-based, +2% markup, 50% volume adjustment (Maryland-style) |
| `bir_reduction` | 0.33 | cut in provider billing and insurance-related admin (literature: about 1/3; CBO 33–40%) |
| `sp_admin_share` | 0.04 | single-payer admin cost, share of benefits (literature range 1.5–6%) |
| `cost_sharing` | 0.0 | effective coinsurance |
| `ltc`, `ltc_institutional` | true, true | home and community care; nursing facilities |
| `cover_undocumented` | false | |
| `private_role` | `supplemental` | `prohibited`, `supplemental` or `duplicative` |
| `phase_in_years`, `phase_in_mode` | 4, `age_stepdown` | Sanders age step-down, `linear` or `immediate` |
| `transition_fund_bn`, `_years` | 0, 0 | hospital support; restores loss-makers to min(own baseline, breakeven) |
| `worker_assistance_share`, `_years` | 0.01, 5 | displaced-worker assistance |
| `rate_rule` | false | raises hospital rates 0.05× each time closed beds pass another 3% |
| `financing.*` | 40/10/20/10/20 | shares of net new federal cost: employer payroll, employee payroll, income surtax, high-income taxes, deficit (must sum to 1) |

Behavioral, macro and structural parameters are in `BehaviorConfig`, `MacroConfig` and `StructureConfig`. Each field has a unit comment; `[lit]` marks a field taken from the literature.

### Scenario presets (`configs/scenarios/`)
- **Presets:** `sanders_s1129`, `jayapal_global_budget`, `optimistic_peri`, `skeptic_mercatus`.
- **Variants** (`variants/`): financing (`fin_payroll`, `fin_progressive`, `fin_deficit`); design (`central_global_budget`, `central_transition_fund`, `central_rate_rule`, `central_no_ltc`, `central_cost_sharing`); family care (`central_family_low`, `central_family_middle`, `central_family_high`; see below).
- **CBO benchmarks** (`cbo/`): CBO 2020 options 1–5, as validation benchmarks.
- **Writing your own:** start the YAML with `extends: default.yaml` and set only what differs. Unknown keys raise an error.

The bill mappings are stylized: see each YAML's header. The public option is not modeled.

### Optional: family care (`m4a/family_care.py`, `family.*`; off by default)
Adds unpaid childcare and elder care. With it off, results do not change.
- **Childcare:** when women aged 50–66 work less, some daughters with a child under 13 work more.
- **Elder care** (only if `ltc` is on): some people with only unpaid care switch to paid care. Some relatives are paid for that care; hired aides do the rest, and some of the relatives they replace take jobs.
- **Demand is counted once.** The base model already raises home-care demand (`structure.ltc_demand_uplift`) and leaves part of it undelivered. The module can only deliver that undelivered part. In the middle and high presets the cap binds, so `switch_share` has almost no effect there. Raise `ltc_demand_uplift` to study a larger switch.
- **Aides.** The base model leaves this care undelivered because staff are short. The module assumes aides can be hired to deliver it, as CBO does. `kin_paid: 1.0` is the case where they cannot and relatives do all of it.
- **Financing.** Tax rates are fixed on a projection that delivers all home-care demand, so by default the module raises no new taxes and its cost adds to the deficit. `tax_full_cost: true` finances the whole cost at the policy's normal mix. Read the GDP gain both ways.
- **Time.** `compare(off, on)` reports GDP plus the value of freed time for both runs, valued the same way.
- **Provider jobs.** The prior test's headline leaves out hired aides, because the module adds them outside the model's labor limits. `provider_jobs_pct_end_with_aides`, `provider_clinical_pct_end_with_aides` and `prior_holds_with_aides` count them, which turns the verdict from "fails" to "holds" in the middle and high presets. About 206,000 aides are enough to do that in 2036. The module also uses more staff per dollar than the base model: about $91,000 per aide, against about $223,000 of revenue per job in the wider category that includes home care (2036). At the base ratio, middle-preset provider jobs with aides counted would be about −1.4%, not +0.8%.
- **Waits.** Home-care waits and vacancies are the base model's and do not fall when the module delivers the missing care.
- **Monte Carlo.** With the module on, its settings are drawn over `RANGES` from a separate random stream, so every other parameter keeps the draw it has with the module off. `ltc_demand_uplift`, which sets the cap, is not drawn, so the spread understates uncertainty about elder care. The middle and high presets hit the same cap and cost the same.
- **Limits.** Many settings are `[assumed]`; `family_care.py` gives the basis for each. Health, financial protection and waiting are left out, and the module charges no cost sharing. In FRB/US, hired aides' pay enters as a transfer with nothing taken out for the jobs they left. Two rough offsets lower the 2036 middle-preset GDP gain from 0.23 to 0.21 and 0.18 points.

2036, central case:

| | Off | Low | Middle | High |
|---|---|---|---|---|
| GDP, internal block | −1.85% | −1.78% | −1.67% | −1.45% |
| – full cost taxed | | −1.82% | −1.76% | −1.53% |
| GDP, FRB/US (Fed data of 2026-11-04) | −2.30% | −2.22% | −2.07% | −1.76% |
| – full cost taxed | | −2.27% | −2.21% | −1.88% |
| Deficit before macro feedback, % of GDP | 0.89 | 0.99 | 1.13 | 1.13 |
| – full cost taxed | | 0.91 | 0.94 | 0.94 |
| Provider jobs (headline, without hired aides) | −2.8% | −2.8% | −2.8% | −2.8% |
| – hired aides counted | | −2.0% | +0.8% | +1.5% |
| Clinical jobs (headline, without hired aides) | −1.6% | −1.6% | −1.6% | −1.6% |
| – hired aides counted | | −0.7% | +2.3% | +3.0% |

---

## 4. Outputs and how to read them

### The prior test (`m4a/metrics.py: prior_test`)
- **Part A:** provider employment stays within **±2%** of baseline in *every* quarter after enactment. Provider employment is NAICS 621–623 plus home care, including in-house billing staff.
- **Part B:** gross reallocation of income streams exceeds **2% of GDP** in its peak year. Gross reallocation is Σ|Δ stream| over clinical labor, billing staff, vendors, other purchases, provider margins, insurer labor and profit, public and single-payer admin, wage pass-through and employer retained savings.
- The prior holds when both parts pass.
- **With the family-care module on,** the headline leaves out its hired aides; the `with_aides` results count them (section 3).
- **Clinical-only reading.** `provider_clinical_pct_end` excludes billing staff. A smaller billing cut flatters the provider total, so check this number too.

### Files
- `output/sim/<name>/summary.md` gives the prior test, jobs table, annual summary, closures and macro paths. CSVs hold the full quarterly state.
- `output/mc/<name>/` holds draws, quantiles and the Spearman sensitivity ranking.
- `output/frbus/<name>_<policy>/closure_comparison.csv` holds internal vs FRB/US annual paths.
- `output/scenarios/scenarios.csv` has one row per preset, with FRB/US columns if `--frbus` was used.
- `output/tornado/central/tornado_<outcome>.csv` holds one-at-a-time swings.
- `output/grid/dashboard/{points,paths}.csv` holds the factorial grid.
- `results/` in this repository holds the published tables as CSV, from the 2026-12-24 build.

### Results site
**https://m4a.peark.es** has a design picker over the grid, a heatmap of where the prior holds, scenario and sensitivity charts, the macro closure comparison, and full results tables. To build it yourself:
1. Run `grid`, `scenarios --frbus`, `tornado`, `mc`, `sim`, `static`, `benchmark` and `frbus`. The site needs the FRB/US results.
2. Run `python -m m4a.outputs.dashboard`, then `python -m m4a.outputs.site`.
3. Serve `output/site/` with any static host, for example `python -m http.server -d output/site`.

---

## 5. Macro closures

| | Internal block (`m4a/macro/internal.py`) | FRB/US soft link (`m4a/macro/frbus_bridge.py`) |
|---|---|---|
| Speed | runs inside every simulation and MC draw | ~40 s per scenario |
| Demand | multiplier + permanent income + accelerator + transfer consumption + real rate | full FRB/US |
| Supply | production identity, CBO labor supply | ABM labor supply and reallocation fed in as shocks |
| Prices and rates | near-accelerationist Phillips curve; inertial Taylor rule with ELB | FRB/US; inertial Taylor or fixed rate |
| Known bias | slow gap closure and no r* shift, so it overstates inflation and rates | gtr scales with potential; hours mapped to participation |

How the ABM feeds FRB/US:

| ABM flow | FRB/US variable |
|---|---|
| net new federal outlays | `gtn_aerr` |
| new taxes | `trptx` (fiscal rule off) |
| employer savings not passed to wages | `yniln_aerr` |
| labor supply | `qlfpr_aerr` / `lfpr_aerr` |
| reallocation productivity | `mfpt_aerr` |

FRB/US unemployment feeds back into ABM re-employment, over two passes. The health price level is kept out of FRB/US to avoid double-counting real income gains, and is added to headline PCE afterwards.

**Rule of thumb:** use FRB/US for GDP, inflation, rates and the deficit. Use the internal block for MC distributions and relative comparisons.

---

## 6. Results summary (2026-12-24 build, after the pre-publication review)

| | Provider jobs | Clinical | Closures | Gross realloc. | FRB/US GDP 2036 |
|---|---|---|---|---|---|
| Central | −2.8% | −1.6% | 401 | 6.4% GDP | −2.2% |
| Central, RAND demand response | −3.7% | −2.4% | 409 | 6.8% | −2.6% |
| Sanders S.1129 | −4.4% | −3.2% | 636 | 7.0% | −2.4% |
| Jayapal (global budgets) | −2.0% | −0.7% | 7 | 6.5% | −2.7% |
| CBO option 1 (1.42× hospitals) | −0.6% | +0.8% | 193 | 8.1% | −2.7% |

- Part B (disruption) passes everywhere. Part A fails in the central case and holds in 19% of grid points, all with hospital rates of 1.2× Medicare or higher. The central design with global budgets lands almost exactly on the 2% line and narrowly fails.
- MC (200 draws, central): the prior holds in 0% of draws; clinical-only passes in 96%. The MC does not vary payer price ratios or policy settings, so these shares understate the uncertainty.
- **Tipping point.** At a hospital Medicaid price of 0.80× Medicare, hospital margins recover to baseline and cost-cutting stops before the staffing cap binds. At 0.90 they do not, and provider jobs fall 3.5% instead of 2.8%.
- The change in hours worked is equivalent to about 6.0 million fewer full-time workers by 2036. It comes mainly from lower labor supply (free coverage and the new taxes), not health-sector layoffs.
- CBO 2020 benchmark (static, delivered care): federal cost within about 0.8pp of GDP on all five options; national health spending 3–6pp above CBO.

---

## 7. Extending and testing

- **Tests:** `python -m pytest tests -q` runs 92 tests covering:
  - the FRB/US updater (old data kept, bad downloads rejected);
  - the accounting fixes from the pre-publication review, and inputs against the literature file and CMS;
  - config strictness;
  - the static score vs a hand calculation;
  - baseline exactness, reproducibility and monotonicity;
  - macro zero-shock;
  - common random numbers;
  - FRB/US zero shock and sign;
  - presets, global budget, transition fund, grid and tornado plumbing;
  - the family-care module: inert when off, hand calculations, demand counted once, financing, time valued alike, job metrics.
- **New policy knob:** add a field to `PolicyConfig`, use it in `simulation.run` (and in `static.score_full` if it changes the static score), add a test, and optionally add it to `POLICY_TORNADO` in `m4a/scenarios.py`.
- **New MC parameter:** add it to `DEFAULT_UNCERTAIN` in `m4a/montecarlo.py` as (low, mode, high).
