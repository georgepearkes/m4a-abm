"""Model configuration: nested dataclasses with YAML overrides.

Pattern adapted from passive-modeling/passive_sim/config.py:
- every field carries its unit in a comment
- YAML files override any subset; unknown keys raise
- set_dotted() changes one field for grid runs

Values marked [lit] are entered here by hand; their sources are in data/processed/literature_params.yaml. Values marked
[assumed] are modeling judgments. tests/test_accounting.py checks that the key [lit] defaults match the literature file.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA_PROCESSED = ROOT / "data" / "processed"

SERVICES = (
    "hospital", "physician_clinical", "other_professional", "dental", "home_health",
    "nursing_ccrc", "other_hpc", "rx", "dme", "other_nondurable",
)
PAYERS = ("oop", "phi", "medicare", "medicaid", "chip", "dod", "va", "other_public", "other_third_party")
COVERAGE = ("esi", "nongroup", "medicare", "medicare_medicaid", "medicaid", "other_public", "uninsured")


# --------------------------------------------------------------------------- time
@dataclass
class TimeConfig:
    base_year: int = 2025            # calendar year of calibration data (NHE/HCRIS/MEPS scaled to it)
    start_year: int = 2027           # first year of the simulation (enactment year = start)
    quarters: int = 40               # simulation horizon in quarters (40 = CBO 10-yr window)


# --------------------------------------------------------------------------- policy
@dataclass
class FinancingConfig:
    """Shares of the *net new federal cost* covered by each instrument; must sum to 1."""
    employer_payroll: float = 0.40   # share via employer payroll tax
    employee_payroll: float = 0.10   # share via employee payroll tax
    income_surtax: float = 0.20      # share via flat surtax on household AGI
    high_income: float = 0.10        # share via taxes concentrated on the top decile
    deficit: float = 0.20            # share left as federal borrowing
    state_moe: bool = True           # states pay a maintenance-of-effort transfer = baseline Medicaid/CHIP state share


@dataclass
class PolicyConfig:
    enabled: bool = True                     # False = baseline run (no M4A)
    # --- coverage
    cover_undocumented: bool = False         # include undocumented residents
    dental_vision_hearing: bool = True       # adult dental/vision/hearing covered
    ltc: bool = True                         # long-term services and supports covered (HCBS, NHE 'other HPC')
    ltc_institutional: bool = True           # also nursing facilities / CCRCs (needs ltc); S.1129 (2019) left these to Medicaid
    cost_sharing: float = 0.0                # effective coinsurance faced by patients (0 = none; ~0.12 = Medicare-like)
    private_role: str = "supplemental"       # 'prohibited' | 'supplemental' | 'duplicative'
    # --- provider payment (multiples of the Medicare rate)
    hospital_rate: float = 1.10              # hospital payment / Medicare rate
    physician_rate: float = 1.00             # physician and clinical / Medicare rate
    other_rate: float = 1.00                 # other professional, home health, nursing / Medicare-equivalent rate
    drug_discount: float = 0.25              # reduction in net Rx prices vs the baseline path (fraction)
    payment_model: str = "ffs"               # 'ffs' | 'global_budget' (hospitals)
    global_budget_growth_gap: float = 0.0    # hospital global-budget growth minus baseline hospital spending growth (per yr)
    global_budget_markup: float = 0.02       # budget = replaced-patient share of baseline operating cost x (1 + markup),
                                             #   net of the BIR savings; capital budgets are not modeled separately
    global_budget_volume_adj: float = 0.5    # [lit] share of a volume change recognized in the budget (Maryland HSCRC
                                             #   variable-cost factor 50%; GBR revenue base adjusted for volume at 50%)
    # --- administration
    sp_admin_share: float = 0.04             # [lit] single-payer admin cost, fraction of benefit spending (range 0.015-0.06:
                                             #   CBO 1.6%, Thorpe/Blahous 4.7%, RAND 5.3%, Urban 6%)
    bir_reduction: float = 0.33              # [lit] cut in provider billing & insurance-related admin labor: about 1/3
                                             #   (CBO 2020: 35/40/33% hospital/physician/other; PERI 65%)
    # --- transition
    phase_in_years: int = 4                  # years to full coverage
    phase_in_mode: str = "age_stepdown"      # 'age_stepdown' | 'linear' | 'immediate'
    transition_fund_bn: float = 0.0          # $bn/yr cap on hospital transition support: pays each hospital's margin
                                             #   shortfall vs its own baseline, pro rata if the cap binds
    transition_fund_years: int = 0           # years the fund runs
    worker_assistance_share: float = 0.01    # fraction of SP budget for displaced-worker assistance
    worker_assistance_years: int = 5
    rate_rule: bool = False                  # raise rates if hospital closures exceed rate_rule_closure_trigger
    rate_rule_closure_trigger: float = 0.03  # cumulative share of hospital beds closed that triggers rate increases
    rate_rule_step: float = 0.05             # rate increase per trigger (multiple of Medicare)
    financing: FinancingConfig = field(default_factory=FinancingConfig)


# --------------------------------------------------------------------------- behavior
@dataclass
class BehaviorConfig:
    # health demand
    price_elasticity: dict = field(default_factory=lambda: {   # [lit] arc elasticity of use w.r.t. patient price
        "hospital": -0.10, "physician_clinical": -0.20, "other_professional": -0.25, "dental": -0.35,
        "home_health": -0.20, "nursing_ccrc": -0.10, "other_hpc": -0.10, "rx": -0.20, "dme": -0.25,
        "other_nondurable": -0.20,
    })
    demand_adjust_q: float = 4.0             # quarters (mean lag) for use to adjust toward the new desired level
    # health supply
    capacity_slack: float = 0.03             # initial spare capacity (fraction of baseline volume)
    clinical_hire_speed: float = 0.15        # fraction of the staffing gap closed per quarter
    clinical_supply_elasticity: float = 0.3  # extra pool growth per 1% relative clinical wage gain (annual)
    wait_elasticity: float = 0.5             # % fall in desired use per 1% excess demand rationed by waits
    rent_sharing_elasticity: float = 0.10    # [lit-pending] long-run elasticity of relative clinical wage to revenue per worker
    rent_sharing_up_ratio: float = 1.0       # response to revenue-per-worker gains relative to losses
    provider_wage_tightness_response: float = 0.5  # long-run relative-wage response to the clinical vacancy rate
    wage_adjust_speed_annual: float = 0.25   # [lit-pending] share of the gap to the target wage closed per year
    closure_margin: float = -0.08            # operating margin below which a hospital is at risk of exit
    closure_quarters: int = 8                # consecutive quarters below closure_margin before exit
    closure_drop: float = 0.05               # exit also requires margin >= this far below the hospital's own baseline
    closure_patience_sd: float = 0.4         # lognormal dispersion of hospitals' tolerance for sustained losses
    closure_public_backstop: float = 0.05    # extra loss tolerance for government hospitals and CAHs (margin points)
    labor_segments: dict = field(default_factory=lambda: {   # clinical labor pools; services in the same pool compete
        "hospital": "acute", "physician_clinical": "acute", "other_professional": "acute", "dental": "acute",
        "home_health": "ltc", "nursing_ccrc": "ltc", "other_hpc": "ltc", "rx": "retail", "dme": "retail",
    })
    cross_segment_mobility: float = 0.30     # share of clinical workers released in one pool who join another pool
    closure_capacity_transfer: float = 0.6   # share of a closed hospital's volume/staff absorbed by others
    hospital_headroom: float = 0.05          # survivors' facility headroom for extra staff/volume (share of baseline)
    hospital_expansion_annual: float = 0.02  # annual growth of hospital facility capacity beyond baseline
    # employers and workers
    passthrough: float = 0.80                # [lit] long-run share of employer premium savings passed to wages
    passthrough_lag_q: float = 6.0           # mean lag (quarters) of wage pass-through
    insurer_staff_absorption: float = 0.25   # share of displaced insurer staff hired by SP admin/contractors
    sector_matching_rate: float = 0.12       # quarterly re-employment hazard for displaced health/insurance workers
    # households
    # [lit] annual MPC by family-income decile: 0.65 / 0.45 / 0.25 for quintiles 1 / 3 / 5, interpolated for 2 and 4
    mpc_by_decile: tuple = (0.65, 0.65, 0.55, 0.55, 0.45, 0.45, 0.35, 0.35, 0.25, 0.25)
    mpc_adjust_q: float = 2.0                # mean lag of consumption response
    # provider supply (CBO 2020 WP 2020-08: elasticity of supply w.r.t. payment rate; providers also close a share
    # of the remaining demand gap). LTC/home health are [assumed]; Rx is effectively unconstrained (CBO).
    supply_elasticity: dict = field(default_factory=lambda: {
        "hospital": 0.20, "physician_clinical": 0.45, "other_professional": 0.45, "dental": 0.45,
        "home_health": 0.50, "nursing_ccrc": 0.50, "other_hpc": 0.50, "rx": 5.0, "dme": 2.0,
    })
    gap_close: dict = field(default_factory=lambda: {
        "hospital": 0.15, "physician_clinical": 0.20, "other_professional": 0.20, "dental": 0.20,
        "home_health": 0.30, "nursing_ccrc": 0.30, "other_hpc": 0.30, "rx": 1.0, "dme": 1.0,
    })
    admin_layoff_speed: float = 0.25         # fraction of the BIR/vendor staffing gap closed per quarter
    insurer_winddown_lag_q: int = 2          # quarters by which insurer staffing lags lost enrollment
    cost_adjust_speed_annual: float = 0.5    # [lit] share of a margin gap closed per year by cost changes (White & Wu 2014:
                                             #   nonprofit hospitals offset ~100% of Medicare revenue cuts via costs)
    cost_adjust_labor_share: float = 0.67    # [lit] FTE (staffing-intensity) share of the non-wage cost response; rest
                                             #   non-labor (White & Wu: personnel 0.74, non-personnel 0.28 per $1)
    cost_windfall_ratio: float = 0.5         # [lit-qual] costs rise when margins exceed baseline (MedPAC / Stensland,
                                             #   Gaumer & Miller 2010: low financial pressure -> higher costs)
    # MODELING CHOICE: one 8% cap for every service. The evidence is for hospital nursing staff; applying it to physician
    # offices, dental, pharmacies and long-term care is our extension. Nursing homes after the 1998 Medicare payment change
    # cut nurse hours 17-33% but not aide hours (Konetzka et al. 2004); our review has no evidence on the other settings.
    max_intensity_change: float = 0.08       # [lit for hospitals; extended by assumption elsewhere] bound on the TOTAL fall in clinical staff per patient (all channels)
                                             #   and on non-labor cost per patient: large-shock analogs show ~6-8%
                                             #   (Lindrooth et al. 2006 BBA; German DRG 2003-07; Ontario 1990s); range 5-12%
    max_wage_rise_annual: float = 0.04       # cap on annual relative-wage gains
    max_wage_cut_annual: float = 0.01        # [lit-pending] floor: relative wages fall only via slower raises
    distress_cost_cut_q: float = 0.005       # hospital cost cut per quarter while margin < 0 (share of opex)
    distress_cost_cut_max: float = 0.06      # cumulative cap on distress cost cuts (share of opex)
    baseline_health_emp_growth: float = 0.015  # annual growth of baseline health employment (health sector only)
    # pharma
    pharma_emp_lag_q: float = 8.0            # mean lag of pharma employment response
    pharma_rd_elasticity: float = 0.5        # % change in R&D per 1% change in US revenue


# --------------------------------------------------------------------------- macro
from .family_care import FamilyCareConfig  # noqa: E402  (optional, off by default)


@dataclass
class MacroConfig:
    closure: str = "internal"                # 'none' (ABM only) | 'internal' | 'frbus' (Phase 4)
    frbus_paths: str = ""                    # CSV path of FRB/US output paths (closure='frbus')
    is_persistence: float = 0.75             # AR coefficient on the output gap
    impulse_multiplier: float = 0.9          # impact multiplier on demand impulse (% of GDP)
    real_rate_sensitivity: float = 0.12      # gap response to the real rate gap (pp per pp)
    okun: float = 0.5                        # unemployment response to the gap (pp per pp)
    wage_phillips: float = 0.25              # wage inflation response to the unemployment gap (annualized)
    price_phillips: float = 0.10             # core inflation response to the gap (annualized)
    taylor_inertia: float = 0.85
    taylor_pi: float = 1.5
    taylor_gap: float = 0.5
    elb: float = 0.125                       # effective lower bound (%)
    baseline_ffr: float = 3.25               # %
    inflation_persistence: float = 0.9       # near-accelerationist core Phillips curve (long-run slope = phillips/(1-0.9))
    # labor supply [lit] CBO (2012) 'How the Supply of Labor Responds to Changes in Fiscal Policy': substitution
    # elasticity 0.27 (range 0.10-0.40), income elasticity -0.05 (range -0.10-0.00)
    labor_supply_subst: float = 0.27
    labor_supply_income: float = -0.05
    labor_supply_speed_q: float = 0.15       # share of the gap to the target hours closed per quarter
    labor_share: float = 0.60                # labor elasticity of output (marginal product = share x average)
    avg_tax_labor: float = 0.30              # average tax rate on labor income (after-tax compensation base)
    capital_adjust_speed: float = 0.10       # annual share of the capital adjustment to reallocated labor completed
    import_share: float = 0.15               # import leakage of consumption and investment demand
    mpc_permanent: float = 0.9               # MPC out of permanent after-tax income changes from the supply side
    mpc_health_income: float = 0.4           # MPC out of health-sector labor and profit income changes (blend)
    capital_output_ratio: float = 2.5        # business capital / GDP (investment accelerator)
    invest_smooth: float = 0.75              # smoothing of the accelerator (quarterly AR)
    profit_spend: float = 0.3                # share of retained employer savings spent (investment, dividends)
    pharma_rd_us_share: float = 0.6          # share of pharma R&D/SG&A cuts that are US demand
    surtax_labor_share: float = 0.7          # share of the income surtax that falls on labor income
    high_income_labor_share: float = 0.4     # share of high-income taxes that fall on labor income
    health_va_share: float = 0.11            # health-sector share of GDP value added (for non-health productivity)
    health_pce_share: float = 0.17           # health share of PCE (headline price effect)
    baseline_lf_growth: float = 0.003        # [lit] annual growth of baseline employment and labor force: BLS Employment
                                             #   Projections 2024-34 (0.3%/yr for both)
    emp0_k: float = 163000.0                 # baseline employment (thousands, base year)
    lf0_k: float = 170000.0                  # baseline labor force (thousands, base year)
    marginal_revenue_rate: float = 0.25      # federal revenue per $ of nominal GDP deviation
    debt_to_gdp0: float = 1.0                # federal debt held by the public / GDP
    debt_maturity_q: float = 24.0            # average maturity of federal debt (quarters): rate changes reprice gradually
    hazard_u_semi: float = 0.15              # re-employment hazard semi-elasticity to cyclical unemployment (per pp)


# --------------------------------------------------------------------------- Monte Carlo
@dataclass
class MCConfig:
    n_draws: int = 200                       # Monte Carlo draws (common random numbers across scenarios)
    seed: int = 20261223
    # dotted key -> [low, mode, high] triangular distribution; filled from literature ranges at calibration
    uncertain: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- structure (calibration assumptions)
def _rel_price_default() -> dict:
    """Payer price relative to the Medicare (or Medicare-equivalent) rate, by service.
    'oop' is not a price: OOP dollars are priced at the payer of the person's primary coverage.
    'uninsured' prices care bought by the uninsured. Sources: [lit] RAND 2022 hospital 2.54,
    physician 1.43, physician Medicaid 0.72. Hospital Medicaid 0.80 (range 0.70-1.00):
    base rates run ~0.7-0.8 of Medicare; DSH/UPL/directed payments, which sit inside NHE Medicaid hospital spending,
    push the effective ratio toward 0.9-1.0.
    Others are [assumed] placeholders, flagged in the calibration report."""
    return {
        "hospital":           {"phi": 2.54, "medicaid": 0.80, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.5},
        "physician_clinical": {"phi": 1.43, "medicaid": 0.72, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.2},
        "other_professional": {"phi": 1.25, "medicaid": 0.70, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.1},
        "dental":             {"phi": 1.00, "medicaid": 0.60, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
        "home_health":        {"phi": 1.10, "medicaid": 0.80, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
        "nursing_ccrc":       {"phi": 1.00, "medicaid": 0.70, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
        "other_hpc":          {"phi": 1.00, "medicaid": 1.00, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
        "rx":                 {"phi": 1.00, "medicaid": 1.00, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
        "dme":                {"phi": 1.20, "medicaid": 0.80, "medicare": 1.0, "uninsured": 1.0, "other_third_party": 1.0},
    }


@dataclass
class StructureConfig:
    """Calibration assumptions about the baseline economy, not policy choices.
    [lit] = source in literature_params.yaml; [assumed] = modeling judgment; [data] = derived from loaders."""
    rel_price: dict = field(default_factory=_rel_price_default)
    # static utilization uplift by baseline coverage when moving to zero cost-sharing full coverage
    # (proportional change in use at the physician elasticity; services scale by elasticity ratio).
    # Why these values:
    #   uninsured 0.25   [lit] Oregon Medicaid experiment (Finkelstein et al. 2012); also RAND 2019. Range 0.20-0.40.
    #   already insured  [calibrated] Free care raises use by removing out-of-pocket costs, so each group is scaled by the
    #                    share of its spending it pays out of pocket today (MEPS 2024: nongroup 16%, ESI 14%, Medicare 12%,
    #                    Medicaid and dual eligibles 2%). The level matches CBO's 2020 total demand response, about +11.5%
    #                    with no cost-sharing. Other public pays 42% but is capped at the uninsured value.
    # RAND 2019 has a far smaller response from the insured (+2-3%): configs/scenarios/variants/central_rand_demand.yaml.
    uplift_by_cov: dict = field(default_factory=lambda: {
        "uninsured": 0.25, "nongroup": 0.217, "esi": 0.182, "medicare": 0.162,
        "medicare_medicaid": 0.032, "medicaid": 0.028, "other_public": 0.25,
    })
    # insurance industry
    broker_health_share: float = 0.124       # [data] Census 2022 Economic Census NAPCS: health/medical brokerage = 12.4%
                                             #  of 524210 revenue (range 0.10-0.19); see data/processed/broker_params.yaml
    broker_job_loss_per_commission: float = 0.8  # [judgment, 0.5-1.1] job-loss share per unit share of commissions lost
    tpa_health_share: float = 0.60           # [assumed] share of 524292 (TPAs incl. pension) that is health
    supplemental_residual_share: float = 0.05  # share of private net-cost-of-insurance surviving as supplemental coverage
    # premiums and sponsors
    # (who pays premiums, Medicaid and Medicare is data, not an assumption: CMS NHE Tables 5-3 to 5-6, see calibrate.py)
    # providers
    federal_hospital_emp_k: float = 450.0    # [assumed] VA/DoD/IHS hospital employment inside QCEW 622 all-ownership
    nursing_share_of_623: float = 0.65       # [assumed] share of 623 employment in nursing/CCRC (rest -> other_hpc)
    hcbs_emp_k: float = 1500.0               # [assumed] HCBS workers (624120 etc.) attached to other_hpc
    pharmacy_emp_k: float = 1000.0           # [assumed] 4461 pharmacy employment (QCEW not retrieved)
    benefits_load: float = 0.30              # [assumed] employer benefits+payroll taxes on top of QCEW wages
    bir_share: dict = field(default_factory=lambda: {   # billing & insurance-related cost, share of provider revenue
        "hospital": 0.08, "physician_clinical": 0.13,     # [lit]
        "other_professional": 0.10, "dental": 0.10, "home_health": 0.08,   # [assumed]
        "nursing_ccrc": 0.05, "other_hpc": 0.04, "rx": 0.03, "dme": 0.05,
    })
    # BIR cost splits three ways: dedicated provider staff, clinician time, vendors/non-labor (remainder)
    bir_staff_target_k: float = 900.0        # [assumed from OEWS 621-623: billing 169k, records 123k, ~1/3 of 869k
                                             #  medical secretaries, claims clerks, share of managers] dedicated BIR staff
    admin_comp_k: float = 65.0               # [assumed] compensation per dedicated BIR worker ($k, wage ~50k + load)
    bir_clinician_frac: float = 0.25         # [assumed] share of BIR cost that is clinician (MD/RN) time
    bir_vendor_labor_frac: float = 0.20      # [assumed] share of vendor/non-labor BIR spend paid as US labor (RCM firms, clearinghouses)
    bir_vendor_comp_k: float = 85.0          # [assumed] compensation per vendor worker ($k)
    hospital_variable_cost_share: float = 0.60  # [assumed] share of hospital opex that scales with volume
    hospital_medicare_margin: float = -0.121    # [lit MedPAC] used to price uncompensated care at Medicare
    sp_admin_labor_share: float = 0.50       # [assumed] share of SP admin cost that is staff
    sp_admin_comp_k: float = 95.0            # [assumed] compensation per SP admin worker ($k, base year; grows with GDP per worker)
    marginal_tax_rate_wages: float = 0.25    # [assumed] avg federal income + payroll rate on pass-through wages
    base_margin: dict = field(default_factory=lambda: {   # [assumed] baseline operating margin, share of revenue
        "hospital": 0.05, "physician_clinical": 0.08, "other_professional": 0.06, "dental": 0.10,
        "home_health": 0.05, "nursing_ccrc": 0.02, "other_hpc": 0.04, "rx": 0.15, "dme": 0.08,
    })
    uplift_scale: float = 1.0                # multiplier on uplift_by_cov for sensitivity runs (1 = values as listed)
    delivered_share: float = 0.50            # [lit/CBO: 46-62% of new demand met] used by static 'delivered' mode
    price_cut_margin_share: dict = field(default_factory=lambda: {"rx": 0.5})  # share of a price cut borne by margin
                                             # (rest by R&D/SG&A); services not listed: margin bears it all (static)
    ltc_demand_uplift: float = 0.30          # [assumed; check vs CBO Opt 5] use increase in nursing/HCBS with an LTC benefit
    corp_tax_rate: float = 0.21              # federal tax on employer-retained premium savings
    employer_payroll_incidence: float = 1.0  # long-run share of the employer payroll tax borne by workers via wages
    undocumented_m: float = 11.0             # [lit DHS ~11M; Pew 14M] undocumented residents (imputed in MEPS)
    undocumented_in_frame: float = 0.8       # [assumed] share of undocumented captured in the MEPS frame


@dataclass
class Config:
    name: str = "default"
    time: TimeConfig = field(default_factory=TimeConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    structure: StructureConfig = field(default_factory=StructureConfig)
    macro: MacroConfig = field(default_factory=MacroConfig)
    mc: MCConfig = field(default_factory=MCConfig)
    family: FamilyCareConfig = field(default_factory=FamilyCareConfig)

    def to_dict(self) -> dict:
        return asdict(self)

    def copy(self) -> "Config":
        return copy.deepcopy(self)

    def baseline(self) -> "Config":
        """Same config with M4A switched off."""
        c = self.copy()
        c.policy.enabled = False
        return c


# --------------------------------------------------------------------------- loading
_OPEN_DICTS = {"price_elasticity", "uncertain", "rel_price", "uplift_by_cov", "bir_share", "base_margin", "price_cut_margin_share",
              "supply_elasticity", "gap_close", "labor_segments"}  # merged, not replaced


def _apply(obj: Any, updates: dict, path: str = "") -> None:
    """Recursively apply a nested dict of updates onto a dataclass instance (strict keys)."""
    names = {f.name for f in fields(obj)}
    for key, val in updates.items():
        if key not in names:
            raise KeyError(f"Unknown config key: {path}{key}")
        cur = getattr(obj, key)
        if is_dataclass(cur) and isinstance(val, dict):
            _apply(cur, val, path + key + ".")
        elif key in _OPEN_DICTS and isinstance(cur, dict) and isinstance(val, dict):
            if key == "price_elasticity":
                unknown = set(val) - set(SERVICES)
                if unknown:
                    raise KeyError(f"Unknown service in {path}{key}: {sorted(unknown)}")
            for k2, v2 in val.items():   # one level deeper merge for nested dicts (rel_price.hospital.phi)
                if isinstance(v2, dict) and isinstance(cur.get(k2), dict):
                    cur[k2].update(v2)
                else:
                    cur[k2] = v2
        else:
            if isinstance(cur, tuple) and isinstance(val, list):
                val = tuple(val)
            setattr(obj, key, val)


def validate(cfg: Config) -> None:
    f = cfg.policy.financing
    s = f.employer_payroll + f.employee_payroll + f.income_surtax + f.high_income + f.deficit
    if abs(s - 1.0) > 1e-6:
        raise ValueError(f"financing shares must sum to 1 (got {s:.4f})")
    if cfg.policy.private_role not in ("prohibited", "supplemental", "duplicative"):
        raise ValueError(f"bad private_role {cfg.policy.private_role!r}")
    if cfg.policy.payment_model not in ("ffs", "global_budget"):
        raise ValueError(f"bad payment_model {cfg.policy.payment_model!r}")
    if cfg.policy.phase_in_mode not in ("age_stepdown", "linear", "immediate"):
        raise ValueError(f"bad phase_in_mode {cfg.policy.phase_in_mode!r}")
    if cfg.macro.closure not in ("internal", "frbus", "none"):
        raise ValueError(f"bad macro.closure {cfg.macro.closure!r}")
    if len(cfg.behavior.mpc_by_decile) != 10:
        raise ValueError("mpc_by_decile needs 10 values")


def from_dict(d: dict | None) -> Config:
    cfg = Config()
    if d:
        base = d.pop("extends", None) if isinstance(d, dict) else None
        if base:
            cfg = load_yaml(ROOT / "configs" / base)
        _apply(cfg, d)
    validate(cfg)
    return cfg


def load_yaml(path: str | Path) -> Config:
    with open(path, "r", encoding="utf-8") as fh:
        d = yaml.safe_load(fh) or {}
    return from_dict(d)


def set_dotted(cfg: Config, key: str, value: Any) -> None:
    """Set a field by dotted path, e.g. ``policy.hospital_rate`` or ``behavior.price_elasticity.rx``."""
    parts = key.split(".")
    nested: dict = {}
    cur = nested
    for p in parts[:-1]:
        cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value
    _apply(cfg, nested)


def get_dotted(cfg: Config, key: str) -> Any:
    obj: Any = cfg
    for p in key.split("."):
        obj = obj[p] if isinstance(obj, dict) else getattr(obj, p)
    return obj
