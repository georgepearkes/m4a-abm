"""Internal macro closure (quarterly, deviations from the no-M4A baseline).

Demand side (short run): real GDP is demand-determined; demand follows a partial-adjustment multiplier on the
quarterly demand impulse from the ABM (real health volume, admin services, non-health consumption out of
disposable income, investment) less a real-rate channel:
    yd_t = rho*yd_{t-1} + (1-rho)*mult*impulse_t - sigma*dr_{t-1}                      (% of baseline GDP)
Supply side (potential): a production identity. Health output is the ABM's real volume (+ admin services);
non-health output moves with non-health employment, which is total labor supply (hours response) minus
health-sector employment, valued at the non-health marginal product (rising toward the average product as
capital adjusts):
    dy*_t = [d_health_real + mpl_t * (L0*dh_t - dL_health_t)] / GDP0
Labor supply (CBO 2012 'How the Supply of Labor Responds to Changes in Fiscal Policy'): hours respond to the
after-tax return to work (substitution elasticity 0.27) and unearned income (income elasticity -0.05). The return
to work falls with new labor taxes and with the loss of employer coverage (in-kind compensation no longer tied to
work) and rises with premium pass-through into cash wages; free coverage raises unearned income.
Gap = yd - dy*; cyclical unemployment = -okun*gap; displaced (structural) unemployment comes from the ABM.
Inflation: core Phillips curve on the gap; a one-time health price level shift moves headline PCE only.
Monetary policy: inertial Taylor rule on core inflation and the gap, with the ELB on the baseline level.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class MacroState:
    yd: float = 0.0          # demand-determined real GDP deviation, % of baseline
    ystar: float = 0.0       # potential deviation, %
    gap: float = 0.0
    hours: float = 0.0       # labor-supply deviation, %
    kfrac: float = 0.0       # share of the capital stock adjustment completed (0 -> 1)
    dpi: float = 0.0         # core inflation deviation, pp annualized
    di: float = 0.0          # policy rate deviation, pp
    dr: float = 0.0          # real rate deviation, pp
    debt: float = 0.0        # cumulative federal debt deviation, $bn
    health_price: float = 0.0  # health price level deviation, log
    t: int = 0
    kin_prev: float = 0.0    # pay of relatives last quarter, $bn (family care)
    dystar: float = 0.0      # smoothed annual change in potential (pp), drives the investment accelerator
    pl: float = 0.0          # core price level deviation, % (cumulated core inflation)
    di_hist: list = field(default_factory=list)   # policy-rate deviations by quarter (debt vintages)


class InternalMacro:
    def __init__(self, cfg):
        self.m = cfg.macro
        self.s = MacroState()

    def step(self, x: dict) -> dict:
        """x (annual-rate $bn unless noted): gdp0, d_health_real, d_cons, d_invest, d_return_work, d_unearned,
        comp_after_tax0, dL_health_k, displaced_k, emp0_k, lf0_k, health_price_log, health_pce_share, deficit_abm."""
        m, s = self.m, self.s
        gdp0 = x["gdp0"]
        # labor supply: target hours, partial adjustment
        h_target = 100 * (m.labor_supply_subst * x["d_return_work"] + m.labor_supply_income * x["d_unearned"]) \
            / x["comp_after_tax0"]
        s.hours += m.labor_supply_speed_q * (h_target - s.hours)
        # potential (production identity)
        s.kfrac += m.capital_adjust_speed / 4 * (1 - s.kfrac)
        mpl = x["avg_product_nonhealth"] * (m.labor_share + (1 - m.labor_share) * s.kfrac)   # $bn per thousand workers
        dL_nh = x["emp0_k"] * s.hours / 100 - x["dL_health_k"]
        ystar_prev = s.ystar
        back_k, kin, aides = x.get("fc_reentry_eff_k", 0.0), x.get("fc_kin_pay", 0.0), x.get("fc_aide_pay", 0.0)   # family care
        s.ystar = (x["d_health_real"] + mpl * (dL_nh + back_k) + kin) / gdp0 * 100
        # supply-side income moves demand: households consume out of the permanent change in non-health income
        # (hours choice, reallocated workers); firms invest to keep capital in line with potential (accelerator)
        # displaced workers earn no non-health income until re-employed
        supply_income = (mpl * (dL_nh + back_k - x["displaced_k"]) - aides) * (1 - m.avg_tax_labor)   # aides left similar jobs
        # price cuts are transfers: payers' savings are in d_cons; the matching losses of provider/insurer
        # workers and owners (health income change in excess of the real demand change) are spent at a lower MPC
        transfer_cons = m.mpc_health_income * (x["d_health_income"] - x["d_health_real"])
        s.dystar = m.invest_smooth * s.dystar + (1 - m.invest_smooth) * (s.ystar - ystar_prev - 100 * (kin - s.kin_prev) / gdp0) * 4
        s.kin_prev = kin                    # paying relatives for care they already gave needs no new capital
        accel = m.capital_output_ratio * s.dystar / 100 * gdp0
        # demand impulse (% of GDP): consumption and investment leak to imports
        imp = (x["d_health_real"] + kin + aides
               + (1 - m.import_share) * (x["d_cons"] + transfer_cons + m.mpc_permanent * supply_income)
               + (1 - m.import_share) * (x["d_invest"] + accel)) / gdp0 * 100
        s.yd = m.is_persistence * s.yd + (1 - m.is_persistence) * m.impulse_multiplier * imp \
            - m.real_rate_sensitivity * s.dr
        s.gap = s.yd - s.ystar
        du_cyc = -m.okun * s.gap
        du_struct = x["displaced_k"] / x["lf0_k"] * 100
        # inflation and policy rate
        s.dpi = m.inflation_persistence * s.dpi + m.price_phillips * s.gap
        dhp = x["health_price_log"] - s.health_price
        s.health_price = x["health_price_log"]
        headline = s.dpi + 400 * x["health_pce_share"] * dhp
        i_star = m.taylor_pi * s.dpi + m.taylor_gap * s.gap
        di = m.taylor_inertia * s.di + (1 - m.taylor_inertia) * i_star
        s.di = max(di, m.elb - m.baseline_ffr)
        s.dr = s.di - s.dpi
        # fiscal feedback: revenue on output and inflation, interest on accumulated debt and on rate changes
        s.pl += s.dpi / 4
        dnom = ((1 + s.yd / 100) * (1 + s.pl / 100) - 1) * gdp0   # nominal GDP deviation, $bn
        d_rev = m.marginal_revenue_rate * dnom
        s.t += 1
        # existing debt reprices by vintage: 1/maturity of the stock rolls over each quarter at that quarter's rate
        s.di_hist.append(s.di)
        n = int(m.debt_maturity_q)
        avg_di = sum(s.di_hist[-n:]) / n
        d_int = s.debt * (m.baseline_ffr + s.di) / 100 + m.debt_to_gdp0 * gdp0 * avg_di / 100
        deficit = x["deficit_abm"] - d_rev + d_int
        s.debt += deficit / 4
        wage_growth = m.wage_phillips * (-du_cyc) + s.dpi
        return dict(gdp_pct=s.yd, potential_pct=s.ystar, gap=s.gap, hours_pct=s.hours, hours_target_pct=h_target,
                    du_cyclical=du_cyc, du_structural=du_struct, du_total=du_cyc + du_struct,
                    core_infl_pp=s.dpi, headline_infl_pp=headline, ffr_pp=s.di, real_rate_pp=s.dr,
                    impulse_pct=imp, price_level_pct=s.pl, transfer_cons=transfer_cons, macro_revenue=d_rev, interest=d_int, deficit_total=deficit, debt=s.debt,
                    wage_growth_pp=wage_growth, dL_nonhealth_k=dL_nh, mpl=mpl,
                    potential_realloc_pct=(x["d_health_real"] - mpl * x["dL_health_k"]) / gdp0 * 100,
                    d_employment_k=x["emp0_k"] * s.hours / 100 - (du_cyc + du_struct) / 100 * x["lf0_k"]
                    + x.get("fc_jobs_k", 0.0),
                    care_hours_pct=100 * (back_k + kin / mpl) / x["emp0_k"])
