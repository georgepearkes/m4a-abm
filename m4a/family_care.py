"""Family care: unpaid childcare and elder care, and the relatives they free for paid work. Off by default.

Two routes feed back into the macro model:

Route 1, childcare. Part of the fall in hours worked comes from women of grandmother age. For each hour such a woman stops
working, a daughter with a child under 13 works `spill` hours more. (Kaufmann, Ozdemir and Ye 2022, 2026: 0.5 to 0.67 in the
Netherlands; no effect for grandfathers, sons or daughters without young children.)

Route 2, elder care (only if the policy covers long-term care). Some people cared for only by unpaid relatives start using
paid home care (CBO 2020-08, Exhibit 8-3). A share `kin_paid` of those hours goes to the same relatives, who are now paid. Hired
aides do the rest, and some of the relatives they replace take paid jobs.
  - Relatives who are paid: hours and GDP rise at the care wage, though the same work was done before.
  - Hired aides: drawn from similarly paid jobs, so total hours and GDP do not change; the government pays for them.
  - Relatives who take jobs: hours and GDP rise.
The cost is federal. The model's taxes are already sized for home care at full demand, more than it delivers, so only the part of the
cost above that undelivered care needs new taxes (`already_budgeted`). New taxes also reduce hours worked. CBO expects enough
aides (supply elasticity about 20), so hired aides do not pass through the model's long-term care labor pool. No cost sharing.

`ledger` then counts time as well as GDP. It leaves out health, financial protection and waiting.
Values are [evidence], [derived] or [assumed]; low and high ends are in RANGES.
"""
from __future__ import annotations

from dataclasses import dataclass, fields

import numpy as np
import pandas as pd


@dataclass
class FamilyCareConfig:
    enabled: bool = False
    # route 1: childcare
    older_women_share: float = 0.20      # [derived] share of the lost hours that comes from women aged 50-66. They are 14% of
                                         #   employment (MEPS 2024); older workers respond more than average [assumed]
    has_daughter_young_child: float = 0.30   # [derived, rough] share of them with a daughter whose child is under 13
    spill: float = 0.40                  # [evidence, cut for the US] daughter's added hours per hour the grandmother stops working
    # route 2: elder care
    unpaid_users_m: float = 7.0          # [evidence] people using only unpaid home care in 2030, millions (CBO)
    unpaid_users_growth: float = 0.02    # [assumed] annual growth around 2030
    switch_share: float = 0.50           # [evidence] share who start using paid care (CBO; "highly uncertain")
    hours_per_user: float = 1050.0       # [derived] paid hours a year per switcher: CBO's 1,400 less 25% for lighter needs
    kin_paid: float = 0.40               # [evidence, rough] share of those hours done by relatives who are now paid
    reentry_per_user: float = 0.15       # [derived] full-time jobs taken by relatives per person whose care moves to hired aides
    ramp_q: float = 0.10                 # [assumed] share of the remaining switch completed each quarter
    care_wage_2024: float = 20.41        # [evidence] hourly value of care, 2024 dollars (AARP 2026)
    hours_per_worker: float = 1770.0     # [assumed] average annual hours per US worker
    reentry_productivity: float = 0.85   # [assumed] output of returning relatives relative to the average non-health worker
    # ledger only
    care_time_share: float = 0.10        # [evidence] share of freed hours that goes to child and elder care (recession data)
    home_time_share: float = 0.30        # [evidence] share that goes to all home production, care included or not (recession data)
    time_value: float = 1.00             # [assumed] value of a freed hour relative to its after-tax pay
    relief_value: float = 0.75           # [assumed] value to relatives of an hour of care lifted, relative to the care wage
    relative_surplus: float = 0.50       # [assumed] share of returning relatives' after-tax pay that is a net gain to them


RANGES = {   # (low, middle, high): "high" means more real work returning, or more value placed on time. Relatives who are paid for care
             # they already gave add no real work, so kin_paid runs from high to low.
    "older_women_share": (0.14, 0.20, 0.33), "has_daughter_young_child": (0.20, 0.30, 0.40), "spill": (0.25, 0.40, 0.67),
    "switch_share": (0.25, 0.50, 0.75), "hours_per_user": (525.0, 1050.0, 1400.0), "kin_paid": (0.60, 0.40, 0.25),
    "reentry_per_user": (0.0, 0.15, 0.35), "reentry_productivity": (0.75, 0.85, 0.95),
    "time_value": (0.75, 1.0, 1.25), "relief_value": (0.50, 0.75, 1.0), "relative_surplus": (0.25, 0.50, 0.75),
}


def preset(level: str, **over) -> FamilyCareConfig:
    i = {"low": 0, "middle": 1, "high": 2}[level]
    return FamilyCareConfig(enabled=True, **{**{k: v[i] for k, v in RANGES.items()}, **over})


def validate(fc: FamilyCareConfig) -> None:
    for f in fields(fc):
        v = getattr(fc, f.name)
        if f.name != "enabled" and not (np.isfinite(v) and v >= 0):
            raise ValueError(f"family.{f.name} must be finite and not negative (got {v})")
    for k in ("older_women_share", "has_daughter_young_child", "spill", "switch_share", "kin_paid", "ramp_q", "care_time_share",
              "home_time_share", "relief_value", "relative_surplus"):
        if getattr(fc, k) > 1:
            raise ValueError(f"family.{k} is a share and cannot exceed 1")
    if fc.hours_per_worker <= 0:
        raise ValueError("family.hours_per_worker must be positive")


ZERO = dict(kin_k=0.0, aide_k=0.0, reentry_elder_k=0.0, reentry_child_k=0.0, reentry_eff_k=0.0, kin_pay=0.0, aide_pay=0.0,
            admin_pay=0.0, outlay=0.0, new_taxable=0.0, already_budgeted=0.0, switched_m=0.0)


class FamilyCare:
    """One step per quarter. Workers are thousands of average workers; money is $bn at annual rates."""

    def __init__(self, fc: FamilyCareConfig, ltc: bool, admin_share: float):
        validate(fc)
        self.fc, self.ltc, self.admin = fc, ltc, admin_share
        self.ramp = 0.0

    def step(self, year: float, coverage: float, hours_pct: float, emp0_k: float, wage_index_2024: float,
             already_budgeted: float = 0.0) -> dict:
        """coverage: covered share of home care (phase-in); already_budgeted: home care taxed for but not delivered, with its administration, $bn;
        hours_pct: labor-supply deviation, % (negative = fewer hours);
        wage_index_2024: nominal pay relative to 2024."""
        fc = self.fc
        if not fc.enabled:
            return dict(ZERO)
        lost_k = max(0.0, -hours_pct) / 100 * emp0_k
        child_k = lost_k * fc.older_women_share * fc.has_daughter_young_child * fc.spill
        kin_k = aide_k = elder_k = users = 0.0
        if self.ltc:
            self.ramp += fc.ramp_q * (coverage - self.ramp)
            users = fc.unpaid_users_m * (1 + fc.unpaid_users_growth) ** (year - 2030) * fc.switch_share * self.ramp   # millions
            paid_k = users * 1e3 * fc.hours_per_user / fc.hours_per_worker
            kin_k = paid_k * fc.kin_paid
            aide_k = paid_k - kin_k
            elder_k = users * 1e3 * (1 - fc.kin_paid) * fc.reentry_per_user
        pay_k = fc.care_wage_2024 * wage_index_2024 * fc.hours_per_worker / 1e6      # $bn per thousand workers
        kin_pay, aide_pay = kin_k * pay_k, aide_k * pay_k
        admin_pay = self.admin * (kin_pay + aide_pay)
        outlay = kin_pay + aide_pay + admin_pay
        return dict(kin_k=kin_k, aide_k=aide_k, reentry_elder_k=elder_k, reentry_child_k=child_k,
                    reentry_eff_k=fc.reentry_productivity * (elder_k + child_k), kin_pay=kin_pay, aide_pay=aide_pay,
                    admin_pay=admin_pay, outlay=outlay, new_taxable=max(0.0, outlay - already_budgeted),
                    already_budgeted=already_budgeted, switched_m=users)


def ledger(r, gdp_pct: float | None = None, year: int = 2036) -> pd.Series:
    """Time-adjusted result for one year, % of baseline GDP. gdp_pct: GDP change to start from (default: internal block).

    GDP change
      + value of the time of people who work less          (their after-tax pay x time_value)
      - relatives now paid for care they already gave     (GDP rises, but nothing more is done)
      - home time given up by relatives who take jobs     (the part of after-tax pay that is not a net gain)
      - cost of hired aides and administration + value of the care the aides lift from relatives
    """
    cfg, fc, m = r.cfg, r.cfg.family, r.cfg.macro
    y = r.q[r.q.year == year].mean(numeric_only=True)
    gdp = y.gdp
    a = y.mac_avg_product_nonhealth * m.labor_share * (1 - m.avg_tax_labor)        # after-tax pay, $bn per thousand workers
    lost_k = -y.mac_hours_pct / 100 * y.mac_emp0_k
    p = lambda v: 100 * v / gdp
    out = {
        "gdp": y.mac_gdp_pct if gdp_pct is None else gdp_pct,
        "time_of_leavers": p(fc.time_value * a * lost_k),
        "care_relabelled": -p(y.fc_kin_pay),
        "home_time_given_up": -p((1 - fc.relative_surplus) * a * y.fc_reentry_eff_k),
        "aides_net": p((fc.relief_value - 1) * y.fc_aide_pay - y.fc_admin_pay),
    }
    out["time_adjusted"] = sum(out.values())
    hours_bn = lost_k * fc.hours_per_worker / 1e6
    out.update(memo_unpaid_care_hours_bn=hours_bn * fc.care_time_share, memo_home_hours_bn=hours_bn * fc.home_time_share,
               memo_outlay_pct=p(y.fc_outlay), memo_already_budgeted_pct=p(y.fc_already_budgeted), memo_new_taxable_pct=p(y.fc_new_taxable), memo_switched_m=y.fc_switched_m,
               jobs_reported_k=y.mac_d_employment_k, jobs_kin_k=y.fc_kin_k, jobs_child_k=y.fc_reentry_child_k,
               jobs_elder_k=y.fc_reentry_elder_k, aides_k=y.fc_aide_k, hours_pct=y.mac_hours_pct)
    return pd.Series(out, dtype=float)
