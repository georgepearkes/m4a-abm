"""Phase 2 behavioral simulation (quarterly).

Each quarter:
 1. policy state: covered shares by payer and service (coverage.py), SP rates (hospital rate may move under the rate rule)
 2. admin: BIR staff/vendors shrink toward (1 - bir_reduction * covered share); freed clinician time raises productivity
 3. demand: desired use moves toward 1 + covered uplift with a lag; waits damp effective demand
 4. health market: realized volume = min(effective demand, capacity); unmet share = wait index
 5. providers: target capacity from demand and price/unit cost (CBO-style supply elasticity + gap closing); hiring is
    rationed by the clinical labor pool; wages respond to vacancies (up) and margin pressure (down, rigid)
 6. hospital agents: revenue, costs, margins, distress cost-cutting, exit, patient reallocation
 7. insurers wind down; SP administration hires; pharma employment responds to revenue
 8. displaced workers: pools with a re-employment hazard
 9. employers pass premium savings through to wages with a lag; taxes at rates fixed in law
10. households: decile disposable income and consumption; government: deficit
11. record

All provider state is a ratio to baseline; dollar flows are annual rates in $bn; jobs in thousands.
Macro closure is 'none' in Phase 2 (baseline macro path); Phase 3 adds the internal macro block.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .macro.internal import InternalMacro
from .family_care import ZERO as FC_ZERO, FamilyCare
from .agents.households import Employers, Households
from .agents.providers import HospitalAgents, ServiceBlocks
from .calibrate import REPLACED_PAYERS, Base, build_base
from .config import Config
from .coverage import Coverage, coverage_quarterly
from .markets.labor_market import ClinicalPool, DisplacedPools
from .policy import build_schedule
from .static import (FEDERAL_SPONSORS, PRIVATE_SPONSORS, comp_index, finance, payroll_base_loss_rate, score_full,
                     sp_rate, sponsor_takeover, worker_payroll_burden)


# --------------------------------------------------------------------------- helpers
def first_full_year(cfg: Config) -> int:
    """First calendar year with everyone eligible in all four quarters (last simulated year if never)."""
    full = build_schedule(cfg).full
    y0, n = cfg.time.start_year, (cfg.time.quarters + 3) // 4
    return next((y0 + i for i in range(n) if full[4 * i:4 * i + 4].all()), y0 + n - 1)


def annual_full_scores(base: Base, cfg: Config, years) -> dict:
    """Static naive full-coverage scores by year: the dollar scaffolding for the dynamic run."""
    return {y: score_full(base, cfg, y, "naive", cover_share=1.0) for y in years}


@dataclass
class Result:
    cfg: Config
    q: pd.DataFrame                      # quarterly aggregates
    services: dict                       # name -> DataFrame (quarter x variable)
    hospitals_final: pd.DataFrame
    deciles: pd.DataFrame                # quarter-by-decile disposable income change (long)
    meta: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- main loop
def run(cfg: Config, base: Base | None = None, macro_paths: pd.DataFrame | None = None) -> Result:
    """macro_paths: FRB/US deviation paths (closure='frbus'); FRB/US unemployment then drives re-employment."""
    base = base or build_base(cfg)
    pol, beh, st = cfg.policy, cfg.behavior, cfg.structure
    T = cfg.time.quarters
    y0 = cfg.time.start_year
    years = list(range(y0, y0 + (T + 3) // 4))
    blk = ServiceBlocks.from_base(base, cfg)
    S = len(blk.names)
    ih = blk.names.index("hospital")
    irx = blk.names.index("rx")
    hosp = HospitalAgents.from_base(base, cfg, blk)
    gb_on = pol.enabled and pol.payment_model == "global_budget"
    cfg_s = cfg
    if gb_on:   # static scaffolding and tax sizing use the FFS rate that pays the same as the budget at baseline volume
        gb_blk = hosp.gb_block_ratio() * blk.theta[ih] / max(float((hosp.theta_h * hosp.npr).sum() / hosp.npr.sum()), 1e-12)
        cfg_s = cfg.copy()
        cfg_s.policy.payment_model = "ffs"
        cfg_s.policy.hospital_rate = gb_blk / max(blk.a[ih], 1e-12)
    full = annual_full_scores(base, cfg_s, years)
    cq = coverage_quarterly(base, cfg)
    all_cov = Coverage.uniform(1.0, blk.names)
    nhe_y = {y: base.nhe(y) for y in years}
    flows: dict = {}        # (year, coverage) -> (dollars taken over by sponsor, covered dollar shares by service)

    def flow(y: int, cov: Coverage) -> tuple[dict, np.ndarray]:
        k = (y, id(cov))
        if k not in flows:
            n = nhe_y[y].loc[blk.names, list(REPLACED_PAYERS)]
            num = np.array([sum(cov.rev[s][p] * n.at[s, p] for p in REPLACED_PAYERS) for s in blk.names])
            flows[k] = sponsor_takeover(base, cfg, nhe_y[y], cov)[1], num / np.maximum(n.sum(axis=1).values, 1e-12)
        return flows[k]
    hb = base.blocks.loc["hospital"]
    v_gb = 1.0
    hosp_m0 = float((hosp.npr + hosp.other_inc - hosp.opex).sum() / (hosp.npr + hosp.other_inc).sum())
    segs = sorted(set(beh.labor_segments[s] for s in blk.names))
    seg_of = np.array([beh.labor_segments[s] for s in blk.names])
    lpools = {g: ClinicalPool() for g in segs}
    disp = DisplacedPools()
    hh = Households.build(base, cfg)
    macro = InternalMacro(cfg) if (pol.enabled and cfg.macro.closure in ("internal", "frbus")) else None
    if cfg.macro.closure == "frbus" and pol.enabled and macro_paths is None:
        raise ValueError("closure='frbus' needs macro_paths (use m4a.macro.frbus_bridge.run_linked)")
    mres = {}
    hazard_mult = 1.0
    fam = FamilyCare(cfg.family, pol.enabled and pol.ltc, pol.sp_admin_share)
    hh_fam = Households.build(base, cfg) if cfg.family.enabled else None      # relatives' pay, tracked apart (see step 10)
    emp = Employers(beh.passthrough, beh.passthrough_lag_q)

    # employment scaffolding (thousands, base year) and growth
    E_tot = base.blocks.emp_k.values
    E_bir = base.blocks.bir_staff_emp_k.values
    E_vend = base.blocks.bir_vendor_emp_k.values
    E_pharma0 = float(base.blocks.loc["rx", "emp_k"] - cfg.structure.pharmacy_emp_k)   # manufacturing (3254) jobs
    E_clin = np.maximum(E_tot - E_bir, 0.0)
    E_clin[irx] -= E_pharma0                       # pharma manufacturing jobs are tracked separately
    seg_E = {g: float(E_clin[seg_of == g].sum()) for g in segs}
    E_health0 = float(E_tot.sum() + E_vend.sum() + sum(base.insurance["jobs_k"].values()))
    ins = base.insurance
    keep = {"prohibited": 0.0, "supplemental": st.supplemental_residual_share,
            "duplicative": 3 * st.supplemental_residual_share}[pol.private_role] if pol.enabled else 1.0
    jl = {"carriers": 1.0, "tpa": 1.0, "brokers": st.broker_job_loss_per_commission}
    pharma_ratio = 1.0

    # tax rates fixed in law: permanent financing need at the first full-coverage year (static 'delivered' projection).
    # Temporary programs (worker assistance, transition fund) are financed separately, only while they run.
    y_full = first_full_year(cfg)
    cfg_p = cfg_s.copy()
    cfg_p.policy.worker_assistance_share = cfg_p.policy.transition_fund_bn = 0.0
    sfull = score_full(base, cfg_p, y_full, "delivered", cover_share=1.0)
    gdp_full = sfull.lines["gdp"][0]
    tax_rate = {k: sfull.lines[f"tax_{k}"][1] / gdp_full for k in
                ("employer_payroll", "employee_payroll", "income_surtax", "high_income")} if pol.enabled else \
        {k: 0.0 for k in ("employer_payroll", "employee_payroll", "income_surtax", "high_income")}

    r_hosp_add = 0.0
    trig_k = 0
    lost_cum = 0.0
    g_emp0 = (1 + beh.baseline_health_emp_growth) ** (y0 - base.year)
    E_ins_prev = {k: v * g_emp0 for k, v in ins["jobs_k"].items()}     # separations measured from baseline levels
    E_bir_prev, E_vend_prev, E_ph_prev = E_bir * g_emp0, E_vend * g_emp0, E_pharma0 * g_emp0
    J_sp_prev = 0.0
    rec: list[dict] = []
    svc_rec = {s: [] for s in blk.names}
    dec_rec = []

    for t in range(T):
        y = y0 + t // 4
        F = full[y]
        g_emp = (1 + beh.baseline_health_emp_growth) ** ((y0 - base.year) + t / 4)
        cov = cq[t]
        f = cov.volume                                    # headline covered share (reporting)
        take, f_rev = flow(y, cov)
        lagq = beh.insurer_winddown_lag_q
        cov_lag = cq[t - lagq] if t >= lagq else Coverage.uniform(0.0, blk.names)
        FB = F.blocks
        rev0 = FB.rev0.values                             # baseline revenue by service, $bn
        blk.set_year((FB.q_rep.values + FB.q_uc.values) / rev0, FB.q_rep.values / rev0, FB.rep0.values / rev0)
        blk.set_coverage(f_rev, np.array([cov.q[s] for s in blk.names]), np.array([cov.uplift[s] for s in blk.names]),
                         cov.uninsured)
        ch = cov.rev["hospital"]
        hosp.set_coverage(dict(
            medicare=ch["medicare"], uninsured=cov.uninsured,
            medicaid=(ch["medicaid"] * hb.rev_medicaid + ch["chip"] * hb.rev_chip) / (hb.rev_medicaid + hb.rev_chip),
            commercial=(ch["phi"] * hb.rev_phi + ch["oop"] * hb.rev_oop) / (hb.rev_phi + hb.rev_oop)))
        rates = np.array([sp_rate(cfg, s) for s in blk.names])
        rates[ih] += r_hosp_add

        # 2. admin restructuring
        red = np.where(blk.covered, pol.bir_reduction * blk.f_q, 0.0) if pol.enabled else np.zeros(S)
        blk.beta += beh.admin_layoff_speed * ((1 - red) - blk.beta)
        blk.eps += beh.admin_layoff_speed * ((1 - red) - blk.eps)
        blk.pi = (1 + blk.cts * (1 - blk.beta)) / blk.lam      # freed clinician time and staffing intensity

        # 3. demand
        d_star = 1 + blk.f_u * blk.sigma * blk.U             # only covered (replaced-payer) volume gets the uplift
        blk.d += (d_star - blk.d) / max(beh.demand_adjust_q, 1.0)
        d_eff = blk.d * (1 - beh.wait_elasticity * blk.w)

        # 4. market clearing
        facility = np.ones(S)
        facility[ih] = 1 - lost_cum
        # total clinical staff per patient (all channels: cost-cutting, freed billing time, slack use) cannot fall
        # more than max_intensity_change below baseline (large-shock evidence, see docs/staffing_intensity_evidence.md)
        smin = 1 - beh.max_intensity_change
        cap = np.minimum(blk.n * blk.pi * (1 + beh.capacity_slack), blk.n / smin)
        blk.v = np.minimum(d_eff, cap)
        blk.w = np.where(d_eff > 0, (d_eff - blk.v) / d_eff, 0.0)
        R, sp_share = blk.revenue(rates, blk.v)
        gb_index = None
        if gb_on:   # lump-sum hospital budget: grows at the policy gap to baseline, recognizes part of lagged volume
            v_gb += (blk.v[ih] - v_gb) / 4.0
            gb_index = ((1 + pol.global_budget_growth_gap) ** (t / 4) * (1 + pol.global_budget_volume_adj * (v_gb - 1))
                        * (1 + r_hosp_add))
            sp_share[ih] = blk.f_a[ih] * gb_blk * gb_index
            R[ih] = (1 - blk.f_rev[ih] * blk.theta[ih]) + sp_share[ih]
        blk.p = R / np.maximum(blk.v, 1e-9)

        # 5. provider supply decisions and labor
        # supply willingness responds to price relative to unit cost: BIR cuts, freed clinician time and lower wages
        # all make extra volume worth supplying (CBO: admin savings raise delivered care)
        unit_cost = (blk.c * blk.omega / blk.pi + blk.b * blk.beta + blk.e * blk.eps + blk.o * blk.kap) / (blk.c + blk.b + blk.e + blk.o)
        will = np.power(np.maximum(blk.p / unit_cost, 1e-6), blk.eta)
        tv = np.minimum(d_eff, will + blk.gap * np.maximum(0.0, d_eff - will))
        n_star = np.maximum(tv / blk.pi, smin * tv)
        n_star[ih] = min(n_star[ih], facility[ih] * (1 + beh.hospital_headroom + beh.hospital_expansion_annual * t / 4))
        n_prop = blk.n + beh.clinical_hire_speed * (n_star - blk.n)
        n_new = n_prop.copy()
        rationed = {}
        for g in segs:
            m = seg_of == g
            if seg_E[g] <= 0:
                continue
            wg = E_clin[m] / seg_E[g]
            n_new[m], rationed[g] = lpools[g].ration(blk.n[m], n_prop[m], wg)
        vac = np.maximum(0.0, n_star - n_new) / np.maximum(n_new, 1e-9)
        costs = blk.costs()
        price_loss = np.maximum(0.0, -(blk.p - 1)) * blk.v
        cost_tot = costs["clin"] + costs["bir"] + costs["vendor"] + costs["other"] - blk.absorb_other * price_loss
        margin_share = R - cost_tot
        blk.margin = margin_share / np.maximum(R, 1e-9)

        # 6. hospital agents
        y_in = t // 4
        tf_cap = pol.transition_fund_bn if (pol.enabled and y_in < pol.transition_fund_years) else 0.0
        npr_tot = float(hosp.npr.sum())
        hres = hosp.step(t, rates[ih], blk.v[ih], blk.d[ih], blk.n[ih], blk.omega[ih], blk.beta[ih],
                         blk.eps[ih], cfg, kap=blk.kap[ih], gb_index=gb_index,
                         subsidy_pool=tf_cap / rev0[ih] * npr_tot)
        tf = hres["subsidy"] / npr_tot * rev0[ih]          # $bn/yr actually paid out
        if tf > 0:   # the fund is hospital revenue outside the single-payer benefit
            R[ih] += tf / rev0[ih]
            margin_share[ih] += tf / rev0[ih]
            blk.margin[ih] = margin_share[ih] / R[ih]
        if hres["lost_vol_share"] > 0:
            lost_cum += hres["lost_vol_share"]
            released = blk.n[ih] * hres["lost_vol_share"]
            n_new[ih] = max(0.0, n_new[ih] - released)
        # cost adjustment (White & Wu 2014): close margin gaps through staffing intensity and non-labor costs
        gap = blk.m0 - blk.margin
        gap[ih] = hosp_m0 - hres["agg_margin_op"]       # cost-cutting ignores temporary transition support
        if pol.enabled:
            blk.adjust_costs(gap, R, beh)
        if pol.rate_rule and hres["closed_beds_share"] > pol.rate_rule_closure_trigger * (trig_k + 1):
            r_hosp_add += pol.rate_rule_step
            trig_k += 1

        # wages: partial adjustment toward a level target set by rent sharing (revenue per clinical worker) and
        # vacancies; relative cuts are bounded (they happen through slower raises), so employment and non-labor
        # costs carry more of the adjustment to price cuts
        rpw = np.log(np.maximum(R, 1e-9) / np.maximum(n_new, 1e-9))
        rs = np.where(rpw > 0, beh.rent_sharing_up_ratio, 1.0) * beh.rent_sharing_elasticity * rpw
        target = np.exp(rs) * (1 + beh.provider_wage_tightness_response * vac)
        dw = beh.wage_adjust_speed_annual / 4.0 * (np.log(target) - np.log(blk.omega))
        dw = np.clip(dw, -beh.max_wage_cut_annual / 4.0, beh.max_wage_rise_annual / 4.0)
        blk.omega *= np.exp(dw)
        clin_n_released = np.maximum(0.0, blk.n - n_new)
        blk.n = n_new
        # released clinical workers partly move to other pools (pro rata to their baseline size)
        rel_k = clin_n_released * E_clin
        for g in segs:
            out_k = float(rel_k[seg_of == g].sum()) * beh.cross_segment_mobility
            if out_k <= 0:
                continue
            lpools[g].transfers -= out_k / seg_E[g]
            others = [h for h in segs if h != g and seg_E[h] > 0]
            tot = sum(seg_E[h] for h in others)
            for h in others:
                lpools[h].transfers += out_k * seg_E[h] / tot / seg_E[h]
        for g in segs:
            m = seg_of == g
            if seg_E[g] > 0:
                lpools[g].set_level(float((blk.omega[m] * E_clin[m]).sum() / seg_E[g]), beh.clinical_supply_elasticity)

        # 7. jobs: providers, insurers, SP admin, pharma
        clin_jobs = blk.n * E_clin * g_emp
        bir_jobs = blk.beta * E_bir * g_emp
        vend_jobs = blk.eps * E_vend * g_emp
        E_ins0 = {k: v * g_emp for k, v in ins["jobs_k"].items()}
        # carriers also administer Medicare Advantage and Medicaid plans; TPAs and brokers serve private insurance
        f_plan = sum(cov_lag.payer[p] * v for p, v in F.netcost.items()) / sum(F.netcost.values())
        f_ins = {"carriers": f_plan, "tpa": cov_lag.payer["phi"], "brokers": cov_lag.payer["phi"]}
        E_ins = {k: E_ins0[k] * (1 - f_ins[k] * (1 - keep) * jl[k]) for k in E_ins0} if pol.enabled else E_ins0
        sp_ben_total = float((sp_share * rev0)[blk.covered].sum())
        sp_paid = sp_ben_total * (1 - pol.cost_sharing)
        sp_admin = pol.sp_admin_share * sp_paid
        govadm_gone = sum(cov.payer[p] * v for p, v in F.govadm.items())      # existing program admin folded into the SP
        J_sp = max(0.0, (sp_admin - govadm_gone) * st.sp_admin_labor_share * 1e9
                   / (st.sp_admin_comp_k * comp_index(base, cfg, y) * 1e3) / 1e3)
        mfr_rev_ratio = blk.v[irx] * blk.p[irx]
        pharma_target = 1 + beh.pharma_rd_elasticity * (mfr_rev_ratio - 1)
        pharma_ratio += (pharma_target - pharma_ratio) / max(beh.pharma_emp_lag_q, 1.0)
        pharma_jobs = E_pharma0 * pharma_ratio * g_emp

        # 8. displaced workers
        sep = {
            "insurer": max(0.0, E_ins_prev["carriers"] - E_ins["carriers"]),
            "broker_tpa": max(0.0, (E_ins_prev["tpa"] + E_ins_prev["brokers"]) - (E_ins["tpa"] + E_ins["brokers"])),
            "bir_staff": float(np.maximum(0.0, E_bir_prev - bir_jobs).sum()),
            "bir_vendor": float(np.maximum(0.0, E_vend_prev - vend_jobs).sum()),
            "pharma": max(0.0, E_ph_prev - pharma_jobs),
            "clinical": float((clin_n_released * E_clin * g_emp).sum()) * (1 - beh.cross_segment_mobility),
        }
        dres = disp.step(sep, beh.sector_matching_rate * hazard_mult, J_sp - J_sp_prev, beh.insurer_staff_absorption)
        E_ins_prev, E_bir_prev, E_vend_prev, E_ph_prev, J_sp_prev = E_ins, bir_jobs, vend_jobs, pharma_jobs, J_sp

        # 9. employers, taxes, government
        years_in = y - y0
        wa = (pol.worker_assistance_share * (sp_paid + sp_admin)
              if (pol.enabled and years_in < pol.worker_assistance_years) else 0.0)
        L = F.lines
        emp_saved = take["employer_esi_premiums"]
        W, retained = emp.step(emp_saved)
        gdp = L["gdp"][0]
        # new taxes phase in with the private payments they replace; temporary programs use the same financing mix
        take_full = flow(y, all_cov)[0]
        f_tax = sum(take[k] for k in PRIVATE_SPONSORS) / sum(take_full[k] for k in PRIVATE_SPONSORS)
        fc = dict(FC_ZERO)
        if cfg.family.enabled and pol.enabled and macro is None:
            raise ValueError("the family-care module needs a macro block")
        if macro is not None:      # last quarter's hours; hourly rates follow baseline pay and the single payer's home-care rate
            i_hc = blk.names.index("other_hpc")
            fc = fam.step(y0 + t / 4, cov.q["other_hpc"], macro.s.hours,
                          cfg.macro.emp0_k * (1 + cfg.macro.baseline_lf_growth) ** ((y0 - base.year) + t / 4),
                          comp_index(base, cfg, y) * comp_index(base, cfg, base.year + 1) ** (base.year - 2024) * float(rates[i_hc]),
                          unmet=max(0.0, float(blk.d[i_hc] - blk.v[i_hc])) * float(rev0[i_hc] * rates[i_hc]))
        temp = finance(cfg, wa + tf + fc["new_taxable"])
        taxes = {k: tax_rate[k] * gdp * f_tax + temp[k] for k in tax_rate}
        fed_exist = sum(take[k] for k in FEDERAL_SPONSORS)
        moe = take["state_medicaid"] if pol.financing.state_moe else 0.0
        base_loss = taxes["employer_payroll"] * payroll_base_loss_rate(cfg)      # lower taxable wages
        offset = W * st.marginal_tax_rate_wages + retained * st.corp_tax_rate - base_loss
        deficit = sp_paid + sp_admin + wa + tf + fc["outlay"] - fed_exist - moe - sum(taxes.values()) - offset

        # 10. households
        residual = L["intermediary_netcost"][1] * cov.payer["phi"]        # supplemental coverage kept by households
        hh_pools = {
            "oop": take["households_oop"] - pol.cost_sharing * sp_ben_total,
            "esi_premiums": take["households_esi_premiums"],
            "nongroup_premiums": take["households_nongroup_premiums"] - residual,
            "medicare_premiums": take["households_medicare_premiums"],
            "passthrough": W * (1 - st.marginal_tax_rate_wages),
            "payroll_tax": -worker_payroll_burden(cfg, taxes),
            "surtax": -taxes["income_surtax"],
            "high_income_tax": -taxes["high_income"],
        }
        hres_h = hh.step(hh_pools)
        hh_disp, hh_cons = hres_h["d_disposable"], hres_h["d_consumption"]
        if hh_fam is not None:      # reported for households, but not added to d_cons: the macro block already counts this pay as demand
            x = hh_fam.step({"family_pay": fc["kin_pay"] * (1 - cfg.macro.avg_tax_labor)})
            hh_disp, hh_cons = hh_disp + x["d_disposable"], hh_cons + x["d_consumption"]

        # national health expenditure and income streams
        netcost0 = L["intermediary_netcost"][0]
        netcost = netcost0 - sum(cov.payer[p] * v for p, v in F.netcost.items()) + residual
        d_prov = (R - 1) * rev0
        nhe = L["nhe"][0] + float(d_prov.sum()) + (netcost - netcost0) - govadm_gone + sp_admin + fc["outlay"]
        gi = netcost0 / ins["intermediary_netcost"]
        ins_comp0 = {k: v * gi for k, v in ins["comp_bn"].items()}
        ins_comp = {k: ins_comp0[k] * E_ins[k] / E_ins0[k] for k in ins_comp0}
        streams = {
            "prov_clinical_labor": float(((blk.c * blk.n * blk.omega - blk.c) * rev0).sum()),
            "prov_bir_staff": float(((blk.b * blk.beta - blk.b) * rev0).sum()),
            "prov_bir_vendors": float(((blk.e * blk.eps - blk.e) * rev0).sum()),
            "prov_other_purchases": float(((blk.o * blk.v * blk.kap - blk.absorb_other * price_loss - blk.o) * rev0).sum()),
            "prov_margin": float(((margin_share - blk.m0) * rev0).sum()),
            "ins_labor": sum(ins_comp.values()) - sum(ins_comp0.values()),
            "ins_profit_other": (netcost - sum(ins_comp.values())) - (netcost0 - sum(ins_comp0.values())),
            "public_admin": -govadm_gone,
            "sp_admin": sp_admin,
            "wage_passthrough": W,
            "employer_retained": retained,
        }

        # 11. macro closure
        if macro is not None:
            M = cfg.macro
            rx_rd = float(blk.absorb_other[irx] * price_loss[irx] * rev0[irx])
            jobs_pol = float(clin_jobs.sum() + bir_jobs.sum() + vend_jobs.sum()) + sum(E_ins.values()) + J_sp + pharma_jobs
            jobs_base = float(((E_clin + E_bir + E_vend) * g_emp).sum()) + sum(E_ins0.values()) + E_pharma0 * g_emp
            g_lf = (1 + M.baseline_lf_growth) ** ((y0 - base.year) + t / 4)     # economy-wide, not health-sector, growth
            emp0 = M.emp0_k * g_lf
            d_return = (W * (1 - st.marginal_tax_rate_wages)
                        - worker_payroll_burden(cfg, taxes) - taxes["income_surtax"] * M.surtax_labor_share
                        - taxes["high_income"] * M.high_income_labor_share - emp_saved)
            d_unearned = (hh_pools["oop"] + hh_pools["esi_premiums"] + hh_pools["nongroup_premiums"]
                          + hh_pools["medicare_premiums"] + emp_saved
                          # free care, and after-tax pay for care already given, are extra income without extra work
                          + fc["aide_pay"] + fc["kin_pay"] * (1 - M.avg_tax_labor))
            mres = macro.step(dict(
                gdp0=gdp, d_health_real=float(((blk.v - 1) * rev0).sum()) + (netcost - netcost0) + sp_admin - govadm_gone,
                d_cons=float(hres_h["d_consumption"].sum()),
                d_health_income=sum(v for k, v in streams.items() if k not in ("wage_passthrough", "employer_retained")),
                d_invest=-M.pharma_rd_us_share * rx_rd + M.profit_spend * retained * (1 - st.corp_tax_rate),
                d_return_work=d_return, d_unearned=d_unearned,
                comp_after_tax0=M.labor_share * gdp * (1 - M.avg_tax_labor),
                dL_health_k=jobs_pol - jobs_base, displaced_k=dres["unemployed"], emp0_k=emp0,
                lf0_k=M.lf0_k * g_lf,
                avg_product_nonhealth=gdp * (1 - M.health_va_share) / (emp0 - E_health0 * g_emp),
                health_price_log=float(np.log((R * rev0).sum() / (blk.v * rev0).sum())),
                health_pce_share=M.health_pce_share, deficit_abm=deficit,
                fc_reentry_eff_k=fc["reentry_eff_k"], fc_kin_pay=fc["kin_pay"], fc_aide_pay=fc["aide_pay"] + fc["admin_pay"],
                fc_jobs_k=fc["kin_k"] + fc["reentry_elder_k"] + fc["reentry_child_k"]))
            mres.update(emp0_k=emp0, avg_product_nonhealth=gdp * (1 - M.health_va_share) / (emp0 - E_health0 * g_emp))
            du_cyc = mres["du_cyclical"]
            if cfg.macro.closure == "frbus":   # FRB/US unemployment gap (its lur excludes ABM-displaced workers)
                du_cyc = float(macro_paths["lur"].iloc[min(t, len(macro_paths) - 1)])
                mres["du_cyclical_frbus"] = du_cyc
            hazard_mult = float(np.exp(-M.hazard_u_semi * du_cyc))

        r_eff = cfg_s.policy.hospital_rate * gb_index if gb_on else rates[ih]   # GB: FFS rate paying the same budget
        row = dict(t=t, year=y, quarter=t % 4 + 1, f=f, hospital_rate=r_eff, nhe0=L["nhe"][0], nhe=nhe,
                   gdp=gdp, sp_benefits=sp_paid, sp_admin=sp_admin, worker_assistance=wa, transition_fund=tf,
                   fed_existing=fed_exist, state_moe=moe, taxes=sum(taxes.values()), passthrough_offset=offset,
                   payroll_tax_base_loss=base_loss,
                   deficit=deficit, employer_saved=emp_saved, wage_passthrough=W, employer_retained=retained,
                   hh_d_disposable=float(hh_disp.sum()), hh_d_consumption=float(hh_cons.sum()),
                   clin_jobs_k=float(clin_jobs.sum()), clin_jobs0_k=float((E_clin * g_emp).sum()),
                   bir_jobs_k=float(bir_jobs.sum()), bir_jobs0_k=float((E_bir * g_emp).sum()),
                   vendor_jobs_k=float(vend_jobs.sum()), vendor_jobs0_k=float((E_vend * g_emp).sum()),
                   ins_jobs_k=sum(E_ins.values()), ins_jobs0_k=sum(E_ins0.values()), sp_admin_jobs_k=J_sp,
                   pharma_jobs_k=pharma_jobs, pharma_jobs0_k=E_pharma0 * g_emp,
                   displaced_unemployed_k=dres["unemployed"], cum_absorbed_sp_k=disp.cum_absorbed_sp,
                   **{f"pool_{g}": lpools[g].supply for g in segs}, **{f"rationed_{g}": rationed.get(g, 0.0) for g in segs},
                   hosp_agg_margin=hres["agg_margin"], hosp_agg_margin0=hosp_m0, hosp_median_margin=hres["median_margin"],
                   hosp_share_neg=hres["share_neg"], hosp_share_below=hres["share_below"], hosp_closed=hres["closed"],
                   hosp_closed_beds_share=hres["closed_beds_share"], hosp_lost_capacity=lost_cum,
                   **{f"sep_{k}": v for k, v in sep.items()}, **{f"stream_{k}": v for k, v in streams.items()},
                   **{f"fc_{k}": v for k, v in fc.items()}, **{f"mac_{k}": v for k, v in mres.items()})
        rec.append(row)
        for i, s in enumerate(blk.names):
            svc_rec[s].append(dict(t=t, d=blk.d[i], d_eff=d_eff[i], v=blk.v[i], cap=cap[i], wait=blk.w[i],
                                   p=blk.p[i], n=blk.n[i], omega=blk.omega[i], beta=blk.beta[i], pi=blk.pi[i],
                                   margin=blk.margin[i], vac=vac[i], rev=R[i] * rev0[i], rev0=rev0[i],
                                   clin_jobs_k=clin_jobs[i], bir_jobs_k=bir_jobs[i]))
        dec_rec.append(pd.DataFrame({"t": t, "decile": range(1, 11), "d_disposable": hh_disp,
                                     "d_consumption": hh_cons}))

    q = pd.DataFrame(rec).set_index("t")
    services = {s: pd.DataFrame(v).set_index("t") for s, v in svc_rec.items()}
    hf = base.hospitals[["prvdr_num", "state", "rural", "ownership", "cah", "npr", "commercial_share_rev",
                         "base_margin"]].copy()
    hf["margin_final"] = hosp.margin
    hf["closed_q"] = hosp.closed_q
    hf["cost_cut"] = hosp.cut
    return Result(cfg=cfg, q=q, services=services, hospitals_final=hf, deciles=pd.concat(dec_rec, ignore_index=True),
                  meta=dict(tax_rate=tax_rate, y_full=y_full, disp_cum=disp.cum_displaced))
