"""Phase 1 static score: re-price the health system under single payer, with no dynamic behavior.

Modes
- 'naive':  utilization unchanged (pure re-pricing + admin + financing accounting).
- 'demand': one-shot utilization uplift by baseline coverage, fully met (no supply constraint).
            This is the 'demand' column CBO reports before supply constraints.
- 'delivered': demand uplift x structure.delivered_share for supply-constrained services (CBO-style
            shortcut for the supply limit; Phase 2 replaces it with capacity, waits and hiring).

All amounts in $bn for the given calendar year. The full-implementation score is computed for each year;
the phase-in path blends baseline and full policy by the covered share of replaced-payer volume.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .calibrate import (COV_PRICE_PAYER, MEPS_SERVICES, REPLACED_PAYERS, Base, rel_price)
from .config import Config
from .coverage import Coverage, coverage_quarterly

COVERED_ALWAYS = ("hospital", "physician_clinical", "other_professional", "home_health", "rx", "dme")
LTC_SERVICES = ("nursing_ccrc", "other_hpc")
NETCOST_PAYERS = ("phi", "medicare", "medicaid", "chip")


def covered_services(cfg: Config) -> list[str]:
    s = list(COVERED_ALWAYS)
    if cfg.policy.dental_vision_hearing:
        s.append("dental")
    if cfg.policy.ltc:
        s.append("other_hpc")
        if cfg.policy.ltc_institutional:
            s.append("nursing_ccrc")
    return s


def sp_rate(cfg: Config, svc: str) -> float:
    p = cfg.policy
    if svc == "hospital":
        return p.hospital_rate
    if svc == "physician_clinical":
        return p.physician_rate
    if svc == "rx":
        return 1.0 - p.drug_discount
    return p.other_rate


# --------------------------------------------------------------------------- utilization uplift
def service_uplift(base: Base, cfg: Config, mode: str) -> dict[str, float]:
    """Volume-weighted proportional change in use by service (0 in naive mode)."""
    if mode == "naive":
        return {s: 0.0 for s in base.blocks.index}
    st, beh = cfg.structure, cfg.behavior
    cs_damp = max(0.0, 1.0 - cfg.policy.cost_sharing / 0.20) * st.uplift_scale  # cost-sharing >= 20% removes it
    ref = beh.price_elasticity["physician_clinical"]
    p = base.persons
    u_cov = p["cov"].map(st.uplift_by_cov).fillna(0.0).values
    out = {}
    for svc in base.blocks.index:
        if svc in MEPS_SERVICES.values():
            q = p[f"q_{svc}"].values * p.w.values
            ratio = beh.price_elasticity.get(svc, ref) / ref
            out[svc] = float((q * u_cov).sum() / q.sum()) * ratio * cs_damp if q.sum() > 0 else 0.0
        elif svc in LTC_SERVICES:
            out[svc] = (st.ltc_demand_uplift * cs_damp / st.uplift_scale if st.uplift_scale else 0.0) if cfg.policy.ltc else 0.0
        else:
            out[svc] = 0.0
    if mode == "delivered":   # CBO-style supply constraint: only part of new demand is met (not Rx, not LTC)
        out = {k: (v if k in ("rx",) + LTC_SERVICES else v * st.delivered_share) for k, v in out.items()}
    return out


def uplift_by_group(base: Base, cfg: Config, svc: str, mode: str) -> dict[str, float]:
    """Uplift for hospital payer groups (medicare, medicaid, commercial, uninsured)."""
    if mode == "naive":
        return dict(medicare=0.0, medicaid=0.0, commercial=0.0, uninsured=0.0)
    st, beh = cfg.structure, cfg.behavior
    cs_damp = max(0.0, 1.0 - cfg.policy.cost_sharing / 0.20) * st.uplift_scale
    if mode == "delivered":
        cs_damp *= st.delivered_share
    ratio = beh.price_elasticity.get(svc, -0.2) / beh.price_elasticity["physician_clinical"]
    p = base.persons
    groups = {"medicare": ("medicare", "medicare_medicaid"), "medicaid": ("medicaid",),
              "commercial": ("esi", "nongroup"), "uninsured": ("uninsured",)}
    out = {}
    for g, covs in groups.items():
        m = p["cov"].isin(covs)
        q = (p.loc[m, f"q_{svc}"] * p.loc[m, "w"])
        u = p.loc[m, "cov"].map(st.uplift_by_cov).fillna(0.0)
        out[g] = float((q * u).sum() / q.sum()) * ratio * cs_damp if q.sum() > 0 else 0.0
    return out


# --------------------------------------------------------------------------- phase-in
def covered_share_path(base: Base, cfg: Config) -> pd.Series:
    """Covered share of replaced-payer volume by simulation year (quarterly average)."""
    return pd.Series({y: c.volume for y, c in coverage_path(base, cfg).items()})


def coverage_path(base: Base, cfg: Config) -> dict[int, Coverage]:
    """Payer-specific coverage by simulation year (quarterly average)."""
    cq = coverage_quarterly(base, cfg)
    return {cfg.time.start_year + i // 4: Coverage.mean(cq[i:i + 4]) for i in range(0, len(cq), 4)}


def undocumented_volume_share(base: Base) -> float:
    p = base.persons
    q = sum(p[f"q_{s}"] for s in MEPS_SERVICES.values()).values * p.w.values
    return float(q[p.undoc.values].sum() / q.sum())


# --------------------------------------------------------------------------- who stops paying, and new financing
SPONSOR_PAYER = {   # sponsor -> payer whose dollars it finances
    "households_oop": "oop", "households_esi_premiums": "phi", "employer_esi_premiums": "phi",
    "households_nongroup_premiums": "phi", "federal_nongroup_subsidies": "phi",
    "government_other_premium_support": "phi",
    "households_medicare_premiums": "medicare", "federal_medicare": "medicare",
    "federal_medicaid": "medicaid", "state_medicaid": "medicaid",
}
ESI_SPONSORS = ("households_esi_premiums", "employer_esi_premiums")
FEDERAL_SPONSORS = ("federal_medicare", "federal_medicaid", "federal_nongroup_subsidies",
                    "government_other_premium_support")      # these dollars keep flowing, now to the single payer
PRIVATE_SPONSORS = ("households_oop", "households_esi_premiums", "employer_esi_premiums",
                    "households_nongroup_premiums", "households_medicare_premiums")


def sponsor_takeover(base: Base, cfg: Config, nhe: pd.DataFrame, cov: Coverage) -> tuple[dict, dict]:
    """(baseline dollars, dollars the single payer takes over) by sponsor. Each sponsor grows with its own payer, and
    only the covered services' dollars (plus plan net cost and program admin) of covered people move."""
    def payer_total(p):
        return float(nhe[["medicaid", "chip"]].sum().sum()) if p == "medicaid" else float(nhe[p].sum())

    def moved(p):
        d = sum(cov.rev[s][p] * float(nhe.loc[s, p]) for s in covered_services(cfg))
        if p in NETCOST_PAYERS:
            d += cov.payer[p] * float(nhe.loc["net_cost_insurance", p])
        if p in ("medicare", "medicaid", "chip"):
            d += cov.payer[p] * float(nhe.loc["govt_admin", p])
        return d
    totals = {p: payer_total(p) for p in ("oop", "phi", "medicare", "medicaid")}
    take_p = {p: moved(p) + (moved("chip") if p == "medicaid" else 0.0) for p in totals}
    base_p = {p: sum(v for k, v in base.sponsors.items() if SPONSOR_PAYER[k] == p) for p in totals}
    sp0 = {k: v / base_p[SPONSOR_PAYER[k]] * totals[SPONSOR_PAYER[k]] for k, v in base.sponsors.items()}
    # within private insurance, employer plans and individual coverage phase in at different speeds
    wt = {k: v * (1.0 if SPONSOR_PAYER[k] != "phi" else cov.esi if k in ESI_SPONSORS else cov.nongroup)
          for k, v in sp0.items()}
    tot = {p: sum(v for k, v in wt.items() if SPONSOR_PAYER[k] == p) for p in totals}
    take = {k: (take_p[SPONSOR_PAYER[k]] * v / tot[SPONSOR_PAYER[k]] if tot[SPONSOR_PAYER[k]] > 0 else 0.0)
            for k, v in wt.items()}
    return sp0, take


def payroll_base_loss_rate(cfg: Config) -> float:
    """Federal revenue lost per $ of employer payroll tax: the part shifted to workers lowers taxable wages, the rest
    lowers profits (CBO and JCT apply a similar offset, about 25%)."""
    st = cfg.structure
    inc = st.employer_payroll_incidence
    return inc * st.marginal_tax_rate_wages + (1 - inc) * st.corp_tax_rate


def finance(cfg: Config, need_net: float) -> dict:
    """Gross taxes and borrowing by instrument that net `need_net` after the payroll-tax base loss."""
    fin = cfg.policy.financing
    need = need_net / (1 - fin.employer_payroll * payroll_base_loss_rate(cfg))
    return {"employer_payroll": need * fin.employer_payroll, "employee_payroll": need * fin.employee_payroll,
            "income_surtax": need * fin.income_surtax, "high_income": need * fin.high_income,
            "deficit": need * fin.deficit}


def worker_payroll_burden(cfg: Config, taxes: dict) -> float:
    """After-tax cost of payroll taxes to workers. The shifted employer tax is a cut in taxable wages, so workers also
    save the income and payroll tax on it."""
    st = cfg.structure
    return taxes["employee_payroll"] + (taxes["employer_payroll"] * st.employer_payroll_incidence
                                        * (1 - st.marginal_tax_rate_wages))


def comp_index(base: Base, cfg: Config, year: int) -> float:
    """Nominal compensation per worker relative to the base year (GDP per worker on the baseline path)."""
    n = year - base.year
    return float(base.gdp.loc[year] / base.gdp.loc[base.year]) / (1 + cfg.macro.baseline_lf_growth) ** n


# --------------------------------------------------------------------------- full-implementation score
@dataclass
class Score:
    year: int
    mode: str
    lines: dict = field(default_factory=dict)          # flat key -> (baseline, policy)
    blocks: pd.DataFrame | None = None                  # per-service provider accounts
    jobs: pd.DataFrame | None = None                    # employment effects (thousands)
    deciles: pd.DataFrame | None = None
    ledger: pd.DataFrame | None = None
    netcost: dict = field(default_factory=dict)         # plan net cost by payer, baseline $bn
    govadm: dict = field(default_factory=dict)          # program admin by payer, baseline $bn

    def delta(self, key: str) -> float:
        b, p = self.lines[key]
        return p - b


def score_full(base: Base, cfg: Config, year: int, mode: str = "naive", cover_share: float | Coverage = 1.0) -> Score:
    """Score one year. cover_share: payer-specific Coverage (phase-in, undocumented excluded), or one share for all."""
    st, pol = cfg.structure, cfg.policy
    nhe0 = base.nhe()
    nhe = base.nhe(year)
    cov_svc = covered_services(cfg)
    up = service_uplift(base, cfg, mode)
    cov = cover_share if isinstance(cover_share, Coverage) else Coverage.uniform(cover_share, base.blocks.index)
    sc = Score(year=year, mode=mode)
    L = sc.lines

    # ---- provider blocks
    rows = []
    for svc, b in base.blocks.iterrows():
        g = float(nhe.loc[svc].sum() / nhe0.loc[svc].sum())            # service growth since base year
        g_rep = float(nhe.loc[svc, list(REPLACED_PAYERS)].sum() / max(nhe0.loc[svc, list(REPLACED_PAYERS)].sum(), 1e-9))
        rev0 = b.revenue * g
        rep0 = float(nhe.loc[svc, list(REPLACED_PAYERS)].sum())
        covered = svc in cov_svc
        u = up.get(svc, 0.0) if covered else 0.0
        q = b.q_replaced * g_rep
        uc_add = 0.0
        uc_q = 0.0
        if covered and svc == "hospital":
            uc_q = base.hospitals.uc_cost.sum() * g / (1 - st.hospital_medicare_margin)  # UC priced at Medicare
            u_unins = uplift_by_group(base, cfg, "hospital", mode)["uninsured"]
            uc_add = uc_q * (1 + u_unins) * sp_rate(cfg, svc) * cov.uninsured
        fq, fu = cov.q[svc], cov.uplift[svc]                 # covered shares of volume and of the demand uplift
        moved = sum(cov.rev[svc][p] * float(nhe.loc[svc, p]) for p in REPLACED_PAYERS) if covered else 0.0
        rep1 = q * (fq + u * fu) * sp_rate(cfg, svc) + uc_add if covered else 0.0      # single-payer benefits
        rev1 = rev0 - moved + rep1

        comp0 = b.comp * g
        bir_staff0, bir_clin0, bir_vend0 = b.bir_staff_cost * g, b.bir_clin_cost * g, b.bir_vendor_cost * g
        clin_comp0 = comp0 - bir_staff0                       # all non-BIR-staff labor (clinical + other)
        red = pol.bir_reduction if covered else 0.0
        need = clin_comp0 * u * fu                            # extra clinical labor if demand is fully met
        freed = bir_clin0 * red * fq                          # clinician time freed from billing work
        clin_comp1 = clin_comp0 + max(0.0, need - freed)
        bir_staff1 = bir_staff0 * (1 - red * fq)
        bir_vend1 = bir_vend0 * (1 - red * fq)
        margin0 = st.base_margin.get(svc, 0.05) * rev0
        other0 = rev0 - comp0 - bir_vend0 - margin0           # supplies, capital, purchased services
        price_effect = fq * q * sp_rate(cfg, svc) - moved if covered else 0.0
        price_loss = max(0.0, -price_effect)
        absorb_other = 1.0 - st.price_cut_margin_share.get(svc, 1.0)   # share of a price cut absorbed by R&D/SG&A
        other1 = other0 * (1 + u * fu) - price_loss * absorb_other
        comp1 = clin_comp1 + bir_staff1
        margin1 = rev1 - comp1 - bir_vend1 - other1
        vol_effect = (rev1 - rev0) - price_effect
        rows.append(dict(service=svc, covered=covered, uplift=u, rev0=rev0, rev1=rev1,
                         price_effect=price_effect, volume_effect=vol_effect,
                         clin_comp0=clin_comp0, clin_comp1=clin_comp1, bir_staff0=bir_staff0, bir_staff1=bir_staff1,
                         bir_vendor0=bir_vend0, bir_vendor1=bir_vend1, other0=other0, other1=other1,
                         margin0=margin0, margin1=margin1, emp0_k=b.emp_k, bir_staff_emp_k=b.bir_staff_emp_k,
                         bir_vendor_emp_k=b.bir_vendor_emp_k, clin_need_k=(b.emp_k - b.bir_staff_emp_k) * u * fu,
                         clin_freed_k=(b.emp_k - b.bir_staff_emp_k) * b.bir_clin_time_share * red * fq, bir_cut=red * fq,
                         rep0=rep0, rep1=rep1, q_rep=q if covered else 0.0, q_uc=uc_q))
    blk = pd.DataFrame(rows).set_index("service")
    sc.blocks = blk

    # ---- intermediation
    gi = float(nhe.loc["net_cost_insurance", list(NETCOST_PAYERS)].sum()
               / nhe0.loc["net_cost_insurance", list(NETCOST_PAYERS)].sum())
    ins = base.insurance
    sc.netcost = {p: float(nhe.loc["net_cost_insurance", p]) for p in NETCOST_PAYERS}
    sc.govadm = {p: float(nhe.loc["govt_admin", p]) for p in ("medicare", "medicaid", "chip")}
    netcost0, govadm0 = sum(sc.netcost.values()), sum(sc.govadm.values())
    netcost_gone = sum(cov.payer[p] * v for p, v in sc.netcost.items())
    f_phi, f_plan = cov.payer["phi"], netcost_gone / netcost0       # private insurance; all plans (incl. MA, Medicaid MCO)
    resid_share = {"prohibited": 0.0, "supplemental": st.supplemental_residual_share,
                   "duplicative": 3 * st.supplemental_residual_share}[pol.private_role]
    phi_net = float(nhe.loc["net_cost_insurance", "phi"])
    sp_benefits = float(blk.loc[blk.covered, "rep1"].sum())
    cs = pol.cost_sharing
    sp_paid = sp_benefits * (1 - cs)
    sp_admin = pol.sp_admin_share * sp_paid
    residual = phi_net * resid_share * f_phi
    netcost1 = netcost0 - netcost_gone + residual
    govadm1 = govadm0 - sum(cov.payer[p] * v for p, v in sc.govadm.items())
    years_in = year - cfg.time.start_year
    wa = (pol.worker_assistance_share * (sp_paid + sp_admin)
          if (pol.enabled and 0 <= years_in < pol.worker_assistance_years) else 0.0)
    tf = pol.transition_fund_bn if (pol.enabled and 0 <= years_in < pol.transition_fund_years) else 0.0
    ins_comp0 = {k: v * gi for k, v in ins["comp_bn"].items()}
    keep = resid_share
    ins_comp1 = {k: v * (1 - (f_plan if k == "carriers" else f_phi) * (1 - keep)) for k, v in ins_comp0.items()}
    ins_comp1["brokers"] = ins_comp0["brokers"] * (1 - f_phi * (1 - keep) * st.broker_job_loss_per_commission)
    ins_profit0 = netcost0 - sum(ins_comp0.values())
    ins_profit1 = netcost1 - sum(ins_comp1.values())
    sp_admin_labor = sp_admin * st.sp_admin_labor_share

    # ---- national health expenditure
    nhe_tot0 = float(nhe.values.sum())
    nhe_tot1 = nhe_tot0 + float((blk.rev1 - blk.rev0).sum()) + (netcost1 - netcost0) + (govadm1 - govadm0) + sp_admin
    L["nhe"] = (nhe_tot0, nhe_tot1)
    L["sp_benefits"] = (0.0, sp_paid)
    L["sp_admin"] = (0.0, sp_admin)
    L["worker_assistance"] = (0.0, wa)
    L["transition_fund"] = (0.0, tf)
    L["intermediary_netcost"] = (netcost0, netcost1)
    L["govt_admin_replaced"] = (govadm0, govadm1)

    # ---- sponsors / financing
    sp0, take = sponsor_takeover(base, cfg, nhe, cov)
    hh_oop1 = sp0["households_oop"] - take["households_oop"] + cs * sp_benefits
    # households and employers stop paying; federal (and state under MOE) dollars keep flowing, now to the SP
    keep_keys = set(FEDERAL_SPONSORS)
    if pol.financing.state_moe:
        keep_keys.add("state_medicaid")
    sp1 = {k: (v if k in keep_keys else v - take[k]) for k, v in sp0.items()}
    sp1["households_oop"] = hh_oop1
    sp1["households_supplemental_premiums"] = residual
    sp0["households_supplemental_premiums"] = 0.0
    fed_existing = sum(take[k] for k in FEDERAL_SPONSORS)
    state_moe = take["state_medicaid"] if pol.financing.state_moe else 0.0
    sp_total = sp_paid + sp_admin + wa + tf
    new_fed_gross = sp_total - fed_existing - state_moe
    employer_saved = sp0["employer_esi_premiums"] - sp1["employer_esi_premiums"]
    passthrough_wages = employer_saved * cfg.behavior.passthrough
    retained = employer_saved - passthrough_wages
    offset = passthrough_wages * st.marginal_tax_rate_wages + retained * st.corp_tax_rate
    taxes = finance(cfg, new_fed_gross - offset)
    deficit = taxes.pop("deficit")
    base_loss = taxes["employer_payroll"] * payroll_base_loss_rate(cfg)
    offset -= base_loss                                     # net federal revenue feedback
    need = new_fed_gross - offset
    for k in sp0:
        L[f"src_{k}"] = (sp0[k], sp1[k])
    L["src_federal_existing_to_sp"] = (0.0, fed_existing)
    L["src_state_moe"] = (0.0, state_moe)
    L["new_federal_cost_gross"] = (0.0, new_fed_gross)
    L["federal_offset_passthrough_tax"] = (0.0, offset)
    L["payroll_tax_base_loss"] = (0.0, base_loss)
    L["financing_need"] = (0.0, need)
    for k, v in taxes.items():
        L[f"tax_{k}"] = (0.0, v)
    L["deficit_financing"] = (0.0, deficit)
    L["employer_premiums_saved"] = (0.0, employer_saved)
    L["wage_passthrough"] = (0.0, passthrough_wages)
    L["employer_retained"] = (0.0, retained)
    gdp = float(base.gdp.loc[year])
    L["gdp"] = (gdp, gdp)

    # ---- households (aggregate)
    hh_pay0 = sp0["households_oop"] + sp0["households_esi_premiums"] + sp0["households_nongroup_premiums"] + sp0["households_medicare_premiums"]
    hh_pay1 = (sp1["households_oop"] + sp1["households_esi_premiums"] + sp1["households_nongroup_premiums"]
               + sp1["households_medicare_premiums"] + sp1["households_supplemental_premiums"])
    L["household_health_payments"] = (hh_pay0, hh_pay1)
    worker_taxes = worker_payroll_burden(cfg, taxes)
    L["household_net_gain"] = (0.0, (hh_pay0 - hh_pay1) + passthrough_wages * (1 - st.marginal_tax_rate_wages)
                               - worker_taxes - taxes["income_surtax"] - taxes["high_income"])

    # ---- employment (thousands; static, no reallocation)
    jobs = []
    for k in ins_comp0:
        e0 = ins["jobs_k"][k]
        frac = (ins_comp0[k] - ins_comp1[k]) / ins_comp0[k] if ins_comp0[k] else 0.0
        jobs.append(dict(group=f"insurance_{k}", sector="insurance", kind="admin", delta_k=-e0 * frac))
    jobs.append(dict(group="single_payer_admin", sector="government", kind="admin",
                     delta_k=(sp_admin - (govadm0 - govadm1)) * st.sp_admin_labor_share * 1e9
                     / (st.sp_admin_comp_k * comp_index(base, cfg, year) * 1e3) / 1e3))   # existing Medicare/Medicaid admin staff carry over
    for svc, r in blk.iterrows():
        red = r.bir_cut
        jobs.append(dict(group=f"{svc}_bir_staff", sector=svc, kind="admin", delta_k=-r.bir_staff_emp_k * red))
        jobs.append(dict(group=f"{svc}_bir_vendor", sector="vendors", kind="admin", delta_k=-r.bir_vendor_emp_k * red))
        jobs.append(dict(group=f"{svc}_clinical", sector=svc, kind="clinical",
                         delta_k=max(0.0, r.clin_need_k - r.clin_freed_k)))
    # pharma employment responds only in the behavioral phase (R&D elasticity); static holds staffing fixed
    sc.jobs = pd.DataFrame(jobs)

    # ---- ledger (income streams)
    sc.ledger = build_ledger(sc, blk, ins_comp0, ins_comp1, ins_profit0, ins_profit1, sp_admin_labor, sp_admin,
                             govadm0, govadm1, L)
    sc.deciles = decile_incidence(base, cfg, sc, sp0, sp1, taxes, passthrough_wages)
    return sc


# --------------------------------------------------------------------------- ledger
def build_ledger(sc, blk, ic0, ic1, ip0, ip1, sp_lab, sp_admin, ga0, ga1, L) -> pd.DataFrame:
    r = []

    def add(side, group, stream, b, p):
        r.append(dict(side=side, group=group, stream=stream, baseline=b, policy=p, delta=p - b))

    # payment side: who pays
    for k in ("households_oop", "households_esi_premiums", "households_nongroup_premiums",
              "households_medicare_premiums", "households_supplemental_premiums", "employer_esi_premiums",
              "federal_medicare", "federal_medicaid", "federal_nongroup_subsidies", "government_other_premium_support",
              "state_medicaid"):
        add("pay", "existing_sources", k, *L[f"src_{k}"])
    for k in ("employer_payroll", "employee_payroll", "income_surtax", "high_income"):
        add("pay", "new_financing", f"tax_{k}", *L[f"tax_{k}"])
    add("pay", "new_financing", "federal_offset_passthrough_tax", *L["federal_offset_passthrough_tax"])
    add("pay", "new_financing", "deficit", *L["deficit_financing"])
    # income side: who receives
    for svc, x in blk.iterrows():
        add("income", f"provider_{svc}", "clinical_and_other_labor", x.clin_comp0, x.clin_comp1)
        add("income", f"provider_{svc}", "bir_staff_labor", x.bir_staff0, x.bir_staff1)
        add("income", f"provider_{svc}", "bir_vendors", x.bir_vendor0, x.bir_vendor1)
        add("income", f"provider_{svc}", "other_purchases", x.other0, x.other1)
        add("income", f"provider_{svc}", "operating_margin", x.margin0, x.margin1)
    for k in ic0:
        add("income", "insurance", f"{k}_labor", ic0[k], ic1[k])
    add("income", "insurance", "profit_and_other_admin", ip0, ip1)
    add("income", "government", "public_program_admin", ga0, ga1)
    add("income", "government", "sp_admin_labor", 0.0, sp_lab)
    add("income", "government", "sp_admin_other", 0.0, sp_admin - sp_lab)
    add("income", "employers", "wage_passthrough", *L["wage_passthrough"])
    add("income", "employers", "retained_premium_savings", *L["employer_retained"])
    return pd.DataFrame(r)


def disruption(sc: Score) -> dict:
    led = sc.ledger
    gdp = sc.lines["gdp"][0]
    inc = led[led.side == "income"]
    pay = led[led.side == "pay"]
    gross_inc = float(inc.delta.abs().sum())
    net_inc = float(inc.delta.sum())
    gross_pay = float(pay.delta.abs().sum())
    return dict(gross_income_bn=gross_inc, net_income_bn=net_inc, gross_income_pct_gdp=100 * gross_inc / gdp,
                gross_payment_bn=gross_pay, gross_payment_pct_gdp=100 * gross_pay / gdp,
                income_disruption_ratio=gross_inc / max(abs(net_inc), 1e-9))


# --------------------------------------------------------------------------- distribution
def decile_incidence(base: Base, cfg: Config, sc: Score, sp0, sp1, taxes, pt_wages) -> pd.DataFrame:
    """Allocate aggregate household flows to MEPS persons, then sum by family-income decile."""
    st = cfg.structure
    p = base.persons
    w = p.w.values
    cov = p["cov"].values

    def alloc(pool, key):
        key = np.asarray(key, dtype=float)
        s = float((key * w).sum())
        return pool * 1e9 * key / s if s > 0 else np.zeros(len(p))   # $ per person

    oop_key = sum(p[f"s_{s}_oop"] for s in MEPS_SERVICES.values()).values
    esi = (cov == "esi").astype(float)
    ng_key = (cov == "nongroup") * np.clip(p.povlev.values / 400.0, 0.2, 1.0)
    mc = np.isin(cov, ["medicare", "medicare_medicaid"]).astype(float)
    wage = np.clip(p.wage_income.fillna(0).values, 0, None)
    inc = np.clip(p.person_income.fillna(0).values, 0, None)
    top = (p.decile.values == 10) * inc

    d = np.zeros(len(p))
    d += alloc(sp0["households_oop"] - sp1["households_oop"], oop_key)
    d += alloc(sp0["households_esi_premiums"] - sp1["households_esi_premiums"], esi)
    d += alloc(sp0["households_nongroup_premiums"] - sp1["households_nongroup_premiums"], ng_key)
    d += alloc(sp0["households_medicare_premiums"] - sp1["households_medicare_premiums"], mc)
    d += alloc(pt_wages * (1 - st.marginal_tax_rate_wages), esi)   # ESI families receive the pass-through
    d -= alloc(worker_payroll_burden(cfg, taxes), wage)
    d -= alloc(taxes["income_surtax"], inc)
    d -= alloc(taxes["high_income"], top)
    fam_inc_pc = np.clip(p.faminc.values, 0, None) / p.famsize.clip(lower=1).values
    df = pd.DataFrame({"decile": p.decile.values, "w": w, "d": d, "inc_pc": fam_inc_pc})
    g = df.groupby("decile").apply(lambda x: pd.Series({
        "persons_m": x.w.sum() / 1e6,
        "net_gain_per_person": (x.d * x.w).sum() / x.w.sum(),
        "net_gain_pct_income": 100 * (x.d * x.w).sum() / (x.inc_pc * x.w).sum(),
        "net_gain_total_bn": (x.d * x.w).sum() / 1e9,
    }), include_groups=False)
    return g


# --------------------------------------------------------------------------- path
def score_path(base: Base, cfg: Config, mode: str = "naive") -> tuple[pd.DataFrame, dict]:
    """Annual static path over the simulation window, with phase-in and undocumented exclusion."""
    rows, scores = [], {}
    for y, cov in coverage_path(base, cfg).items():
        s = score_full(base, cfg, int(y), mode, cover_share=cov)
        scores[int(y)] = s
        row = {"year": int(y), "covered_share": cov.volume}
        for k in ("nhe", "sp_benefits", "sp_admin", "new_federal_cost_gross", "financing_need",
                  "deficit_financing", "household_health_payments", "household_net_gain",
                  "employer_premiums_saved", "wage_passthrough", "intermediary_netcost"):
            row[f"{k}_base"], row[f"{k}_pol"] = s.lines[k]
        row["gdp"] = s.lines["gdp"][0]
        row["jobs_admin_k"] = float(s.jobs.loc[s.jobs.kind == "admin", "delta_k"].sum())
        row["jobs_clinical_k"] = float(s.jobs.loc[s.jobs.kind == "clinical", "delta_k"].sum())
        row["identity_gap_bn"] = identity_gap(s)
        dis = disruption(s)
        row.update({k: dis[k] for k in ("gross_income_pct_gdp", "gross_payment_pct_gdp", "income_disruption_ratio")})
        rows.append(row)
    return pd.DataFrame(rows).set_index("year"), scores


def identity_gap(sc: Score) -> float:
    """Payment-side change minus health-system spending change (should be ~0)."""
    led = sc.ledger
    pay = float(led.loc[led.side == "pay", "delta"].sum())
    L = sc.lines
    spend = (sc.delta("nhe") + L["worker_assistance"][1] + L["transition_fund"][1])
    return pay - spend


def aggregate_uplift(base: Base, cfg: Config, mode: str = "demand", exclude_ltc: bool = True) -> float:
    """Replaced-volume-weighted uplift across covered services (CBO 'demand increase' comparator)."""
    up = service_uplift(base, cfg, mode)
    b = base.blocks
    svcs = [s for s in covered_services(cfg) if not (exclude_ltc and s in LTC_SERVICES)]
    q = b.loc[svcs, "rev_replaced"]
    return float(sum(up[s] * q[s] for s in svcs) / q.sum())


# --------------------------------------------------------------------------- hospital agents (static)
def hospital_static(base: Base, cfg: Config, mode: str = "naive") -> pd.DataFrame:
    """Per-hospital static margin under full single payer (scale-free, so year-independent).

    Revenue: Medicare, Medicaid and the replaced part of commercial (PHI + OOP) are re-priced at the
    SP hospital rate; the rest of commercial (other third party, other public) is unchanged; uncompensated
    care becomes paid at the SP rate. Costs: variable share scales with volume; BIR staff and vendor costs
    fall by bir_reduction; freed clinician time offsets added variable labor cost.
    """
    st, pol = cfg.structure, cfg.policy
    h = base.hospitals.copy()
    info = base.hospital_info
    r = pol.hospital_rate
    ug = uplift_by_group(base, cfg, "hospital", mode)
    rp_mcd = rel_price(cfg, "hospital", "medicaid")
    q_med = h.rev_medicare / 1.0
    q_mcd = h.rev_medicaid / rp_mcd
    com_rep = h.rev_commercial * info["commercial_replaced_share"]
    q_com = com_rep / info["commercial_replaced_rp"]
    com_keep = h.rev_commercial - com_rep
    q_uc = h.uc_cost / (1 - st.hospital_medicare_margin)
    vol0 = q_med + q_mcd + q_com
    vol1 = q_med * (1 + ug["medicare"]) + q_mcd * (1 + ug["medicaid"]) + q_com * (1 + ug["commercial"])
    rev1 = vol1 * r + com_keep + q_uc * (1 + ug["uninsured"]) * r
    g = (vol1 + q_uc * ug["uninsured"]) / vol0 - 1       # proportional volume change (UC care already delivered)
    bir = st.bir_share["hospital"] * h.npr
    staff_frac = base.blocks.attrs["bir_staff_frac"]
    savings = bir * pol.bir_reduction * (1 - st.bir_clinician_frac)       # staff + vendor BIR cost removed
    clin_freed = bir * st.bir_clinician_frac * pol.bir_reduction
    var_add = h.opex * st.hospital_variable_cost_share * g
    opex1 = h.opex + var_add - savings - np.minimum(clin_freed, var_add.clip(lower=0))
    h["rev1"] = rev1
    h["opex1"] = opex1
    h["margin1"] = (rev1 + h.other_inc - opex1) / (rev1 + h.other_inc)
    h["d_margin"] = h.margin1 - h.base_margin
    h["d_rev_pct"] = 100 * (rev1 / h.npr - 1)
    h["vol_growth"] = g
    h["bir_staff_saved_share"] = staff_frac
    h["com_quintile"] = pd.qcut(h.commercial_share_rev.rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    return h


def hospital_summary(h: pd.DataFrame, closure_margin: float) -> pd.DataFrame:
    def agg(g):
        w = g.npr
        return pd.Series({
            "hospitals": len(g),
            "commercial_share": float((g.commercial_share_rev * w).sum() / w.sum()),
            "d_rev_pct_wavg": float((g.d_rev_pct * w).sum() / w.sum()),
            "margin0_median": float(g.base_margin.median()),
            "margin1_median": float(g.margin1.median()),
            "share_below_closure0": float((g.base_margin < closure_margin).mean()),
            "share_below_closure1": float((g.margin1 < closure_margin).mean()),
            "share_worse": float((g.d_margin < 0).mean()),
        })
    parts = {"commercial quintile": h.groupby("com_quintile").apply(agg, include_groups=False),
             "rural": h.groupby("rural").apply(agg, include_groups=False),
             "ownership": h.groupby("ownership").apply(agg, include_groups=False)}
    out = pd.concat(parts, names=["cut", "group"])
    allrow = agg(h).to_frame().T
    allrow.index = pd.MultiIndex.from_tuples([("all", "all")], names=["cut", "group"])
    return pd.concat([allrow, out])


def hospital_breakeven_rate(base: Base, cfg: Config, mode: str = "naive") -> float:
    """SP hospital rate (x Medicare) that leaves aggregate hospital sector margin unchanged."""
    from scipy.optimize import brentq
    c = cfg.copy()

    def gap(r):
        c.policy.hospital_rate = r
        h = hospital_static(base, c, mode)
        return float((h.rev1 + h.other_inc - h.opex1).sum() - (h.npr + h.other_inc - h.opex).sum())
    return brentq(gap, 0.5, 3.0)
