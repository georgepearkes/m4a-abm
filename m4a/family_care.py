"""Family care: unpaid childcare and elder care, and the relatives they free for paid work. Off by default.

Two routes feed back into the macro model:

Route 1, childcare. Part of the fall in hours worked comes from women of grandmother age. For each hour such a woman stops
working, a daughter with a child under 13 works `spill` hours more. (Kaufmann, Ozdemir and Ye 2026, for the Netherlands; no
effect for grandfathers, sons or daughters without young children. See `spill` for the limits.)

Route 2, elder care (only if the policy covers long-term care). Some people cared for only by unpaid relatives start using
paid home care (CBO 2020-08, Exhibit 8-3). A share `kin_paid` of those hours goes to the same relatives, who are now paid. Hired
aides do the rest, and some of the relatives they replace take paid jobs.
  - Relatives who are paid: hours and GDP rise by their pay, though the same work was done before.
  - Hired aides: drawn from similarly paid jobs, so potential GDP does not change before tax and income effects. Reported GDP can
    still rise a little through demand.
  - Relatives who take jobs: hours and GDP rise.

The base model already raises home-care demand for the long-term care benefit (`structure.ltc_demand_uplift`) and delivers only part
of it, because staff are short. These switchers are part of that demand, not an addition to it. So the module's care is capped at the
home care the base model leaves undelivered (`unmet`). To study a larger switch, raise `ltc_demand_uplift`. Relatives need no
hiring; for aides, filling the gap assumes CBO's view that enough can be hired (supply elasticity about 20, WP 2020-08, p. 106)
rather than the base model's tighter labor pool. `kin_paid=1` is the case where no extra aides can be found. The module charges no
cost sharing, even if the policy does, so with `policy.cost_sharing` above 0 it costs a little more than the taxes were sized for.

Money: the cost is federal. The base model fixes tax rates on a projection that delivers all home-care demand, and lets later
differences fall on the deficit. Undelivered care therefore lowers the base deficit, and delivering it raises the deficit by the
same amount. That is the default here. `tax_full_cost=True` instead raises new taxes for the whole cost at the policy's normal
financing mix. Report both: part of the GDP gain comes from the larger deficit.

`ledger` then counts time as well as GDP, and `compare` sets a run with the module beside one without it, with time valued the same
way in both. They leave out health, financial protection and waiting.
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
    has_daughter_young_child: float = 0.23   # [assumed] share of them with a daughter who has a child under 13. No direct US figure found.
                                         #   Built from: 45% are grandmothers (between SIPP 2024 for both sexes, 27% at 50-59 and 51% at
                                         #   60-69 (Pew 2026), and HRS women of older cohorts, 38-70% (PMC6093390)) x 80% with a grandchild
                                         #   under 13 x 65% through a daughter; the last two are guesses
    spill: float = 0.40                  # [assumed, from Dutch evidence] daughter's added hours per hour the grandmother stops working.
                                         #   Kaufmann, Ozdemir and Ye (J. Labor Economics 2026; figures from the October 2025 version):
                                         #   0.63 (SE 0.28) when the youngest child is 4-12; by age 0.30 (0.21) at 1-3, 0.81 (0.33) at 4-7,
                                         #   0.28 (0.29) at 8-12. Cut for ages 1-3 and for the US. Limits: grandmothers there were 60-64 and
                                         #   worked MORE after a pension reform; the reverse, and ages 50-66, are untested. The authors say
                                         #   Dutch part-time work and short school hours may explain the size
    # route 2: elder care
    unpaid_users_m: float = 7.0          # [evidence] people using only unpaid home care in 2030, millions (CBO WP 2020-08, pp. 104-105)
    unpaid_users_growth: float = 0.02    # [assumed] annual growth around 2030
    switch_share: float = 0.50           # [evidence] share who start using paid care (CBO WP 2020-08, p. 104; "highly uncertain")
    hours_per_user: float = 1400.0       # [evidence] unpaid hours a year per user that become paid (CBO WP 2022-02, p. 15). Low end 620
                                         #   [derived]: CBO's 3.0% of all hours worked, spread over its 14m users
    kin_paid: float = 0.35               # [assumed] share of those hours done by relatives who are now paid. CBO calls this difficult to
                                         #   predict (WP 2020-08, p. 107). Built from: 51% of older dual eligibles using Medicaid personal
                                         #   care direct their own care (PMC12605748) x about 2/3 of directly hired workers being former
                                         #   unpaid caregivers (Cash and Counseling, Brown et al. 2007; the program's 2005 three-state
                                         #   worker report says about 80%, which would give 0.41). High end 0.70: California IHSS,
                                         #   where 73% of paid providers for clients of all ages are relatives (September 2026)
    reentry_per_user: float = 0.15       # [derived, rough] full-time jobs taken by relatives per 1,400 hours (one CBO user) of care moved to
                                         #   hired aides: 50% of older people with unpaid help get some from a daughter (NHATS 2011,
                                         #   PMC5612447) x 85% of caregiving children are under 65 (PMC6215459) x one more daughter working
                                         #   full time per 2.4-3 whose parent gets paid care (Shen 2021; J. Public Economics 2024) = 0.14-0.18.
                                         #   Shen's sample is low-income seniors. She counts all daughters, 1.65 per senior, which would give
                                         #   0.55 or more; the high end, 0.35, is halfway there. Low end 0: no response
    ramp_q: float = 0.10                 # [assumed] share of the remaining switch completed each quarter
    kin_wage_2024: float = 20.41         # [assumed] cost per hour of a paid relative, 2024 $: AARP's value of unpaid care (Valuing the
                                         #   Invaluable 2026), a blend of 75% wages and 25% agency prices. Also values care lifted (ledger)
    aide_price_2024: float = 33.50       # [evidence] cost per hour of a hired aide, 2024 $: national median agency prices are $33 (homemaker)
                                         #   and $34 (home health aide) (CareScout 2024). Private-pay prices; a single payer might pay less
    tax_full_cost: bool = False          # raise new taxes for the whole cost (True) or leave it to the financing already in place (False)
    hours_per_worker: float = 1770.0     # [assumed] average annual hours per US worker
    reentry_productivity: float = 0.85   # [assumed] output of returning relatives relative to the average non-health worker
    # ledger only
    care_time_share: float = 0.10        # [evidence] share of freed hours that goes to child and elder care (recession data)
    home_time_share: float = 0.30        # [evidence] share that goes to all home production, care included or not (recession data)
    time_value: float = 0.94             # [derived] value of a freed hour relative to its old after-tax pay. People who choose to stop
                                         #   value the time at or below that pay, and above the new pay, which is 12.5% lower in the central
                                         #   case (2036): midpoint 0.94, ceiling 1.0. Low end 0.75 [assumed]: leavers earn less than average
    relief_value: float = 0.75           # [assumed] value to relatives of an hour of care lifted, relative to the rate paid to relatives
    relative_surplus: float = 0.50       # [assumed] share of returning relatives' after-tax pay that is a net gain to them


RANGES = {   # (low, middle, high): "high" means more real work returning, or more value placed on time. Relatives who are paid for care
             # they already gave add no real work, so kin_paid runs from high to low.
    "older_women_share": (0.14, 0.20, 0.33), "has_daughter_young_child": (0.15, 0.23, 0.36), "spill": (0.25, 0.40, 0.63),
    "switch_share": (0.25, 0.50, 0.75), "hours_per_user": (620.0, 1400.0, 1400.0), "kin_paid": (0.70, 0.35, 0.15),
    "reentry_per_user": (0.0, 0.15, 0.35), "reentry_productivity": (0.75, 0.85, 0.95),
    "time_value": (0.75, 0.94, 1.0), "relief_value": (0.50, 0.75, 1.0), "relative_surplus": (0.25, 0.50, 0.75),
}
LEDGER_ONLY = ("time_value", "relief_value", "relative_surplus")     # change how results are valued, not the simulation


def preset(level: str, **over) -> FamilyCareConfig:
    i = {"low": 0, "middle": 1, "high": 2}[level]
    return FamilyCareConfig(enabled=True, **{**{k: v[i] for k, v in RANGES.items()}, **over})


def validate(fc: FamilyCareConfig) -> None:
    for f in fields(fc):
        v = getattr(fc, f.name)
        if f.type != "bool" and not (np.isfinite(v) and v >= 0):
            raise ValueError(f"family.{f.name} must be finite and not negative (got {v})")
    for k in ("older_women_share", "has_daughter_young_child", "spill", "switch_share", "kin_paid", "ramp_q", "care_time_share",
              "home_time_share", "time_value", "relief_value", "relative_surplus"):
        if getattr(fc, k) > 1:
            raise ValueError(f"family.{k} is a share and cannot exceed 1")
    for k in ("hours_per_worker", "kin_wage_2024", "aide_price_2024"):
        if getattr(fc, k) <= 0:
            raise ValueError(f"family.{k} must be positive")


CBO_HOURS = 1400.0     # unpaid hours a year per user that become paid (CBO WP 2022-02, p. 15)

ZERO = dict(kin_k=0.0, aide_k=0.0, reentry_elder_k=0.0, reentry_child_k=0.0, reentry_eff_k=0.0, kin_pay=0.0, aide_pay=0.0,
            admin_pay=0.0, outlay=0.0, new_taxable=0.0, unmet=0.0, switched_m=0.0, wanted_m=0.0, care_lifted=0.0)


class FamilyCare:
    """One step per quarter. Workers are thousands of average workers; money is $bn at annual rates."""

    def __init__(self, fc: FamilyCareConfig, ltc: bool, admin_share: float):
        validate(fc)
        self.fc, self.ltc, self.admin = fc, ltc, admin_share
        self.ramp = 0.0

    def step(self, year: float, coverage: float, hours_pct: float, emp0_k: float, wage_index_2024: float,
             unmet: float = float("inf")) -> dict:
        """coverage: covered share of home care (phase-in); unmet: home care the base model demands but does not deliver, $bn, the most
        this module may deliver; hours_pct: labor-supply deviation, % (negative = fewer hours);
        wage_index_2024: hourly rates relative to 2024."""
        fc = self.fc
        if not fc.enabled:
            return dict(ZERO)
        lost_k = max(0.0, -hours_pct) / 100 * emp0_k
        child_k = lost_k * fc.older_women_share * fc.has_daughter_young_child * fc.spill
        kin_k = aide_k = elder_k = users = wanted = 0.0
        to_bn = wage_index_2024 * fc.hours_per_worker / 1e6             # hourly rate, 2024 $ -> $bn per thousand workers
        kin_rate, aide_rate = fc.kin_wage_2024 * to_bn, fc.aide_price_2024 * to_bn
        if self.ltc:
            self.ramp += fc.ramp_q * (coverage - self.ramp)
            wanted = fc.unpaid_users_m * (1 + fc.unpaid_users_growth) ** (year - 2030) * fc.switch_share * self.ramp   # millions
            per_user = 1e3 * fc.hours_per_user / fc.hours_per_worker    # thousand workers per million users
            cost = wanted * per_user * (fc.kin_paid * kin_rate + (1 - fc.kin_paid) * aide_rate)
            users = wanted * min(1.0, unmet / cost) if cost > 0 else 0.0
            kin_k = users * per_user * fc.kin_paid
            aide_k = users * per_user * (1 - fc.kin_paid)
            elder_k = aide_k * fc.hours_per_worker / CBO_HOURS * fc.reentry_per_user      # by hours of care moved, not by head
        kin_pay, aide_pay = kin_k * kin_rate, aide_k * aide_rate
        admin_pay = self.admin * (kin_pay + aide_pay)
        outlay = kin_pay + aide_pay + admin_pay
        return dict(kin_k=kin_k, aide_k=aide_k, reentry_elder_k=elder_k, reentry_child_k=child_k,
                    reentry_eff_k=fc.reentry_productivity * (elder_k + child_k), kin_pay=kin_pay, aide_pay=aide_pay,
                    admin_pay=admin_pay, outlay=outlay, new_taxable=outlay if fc.tax_full_cost else 0.0, unmet=unmet,
                    switched_m=users, wanted_m=wanted, care_lifted=aide_k * kin_rate)


def ledger(r, gdp_pct: float | None = None, year: int = 2036, values: FamilyCareConfig | None = None) -> pd.Series:
    """Time-adjusted result for one year, % of baseline GDP. gdp_pct: GDP change to start from (default: internal block).
    values: settings used to value time (default: the run's own). A run without the module must be valued at the settings of the run
    it is compared with; `compare` does that.

    GDP change
      + value of the time of people who work less          (their after-tax pay x time_value)
      - relatives now paid for care they already gave     (GDP rises, but nothing more is done)
      - home time given up by relatives who take jobs     (the part of after-tax pay that is not a net gain)
      - cost of hired aides and administration + value of the care the aides lift from relatives (at the rate paid to relatives)
    """
    fc, m = values or r.cfg.family, r.cfg.macro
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
        "aides_net": p(fc.relief_value * y.fc_care_lifted - y.fc_aide_pay - y.fc_admin_pay),
    }
    out["time_adjusted"] = sum(out.values())
    hours_bn = lost_k * fc.hours_per_worker / 1e6
    out.update(memo_unpaid_care_hours_bn=hours_bn * fc.care_time_share, memo_home_hours_bn=hours_bn * fc.home_time_share,
               memo_deficit_pct=p(y.deficit), memo_deficit_with_macro_pct=p(y.mac_deficit_total),
               memo_outlay_pct=p(y.fc_outlay), memo_unmet_pct=p(y.fc_unmet), memo_new_taxable_pct=p(y.fc_new_taxable),
               memo_switched_m=y.fc_switched_m, memo_wanted_m=y.fc_wanted_m,
               jobs_reported_k=y.mac_d_employment_k, jobs_kin_k=y.fc_kin_k, jobs_child_k=y.fc_reentry_child_k,
               jobs_elder_k=y.fc_reentry_elder_k, aides_k=y.fc_aide_k, hours_pct=y.mac_hours_pct)
    return pd.Series(out, dtype=float)


def compare(off, on, gdp_off: float | None = None, gdp_on: float | None = None, year: int = 2036) -> pd.DataFrame:
    """A run without the module, one with it, and the difference. Time is valued at the settings of the run with the module on both sides."""
    a = ledger(off, gdp_off, year, values=on.cfg.family)
    b = ledger(on, gdp_on, year)
    return pd.DataFrame({"off": a, "on": b, "effect": b - a})
