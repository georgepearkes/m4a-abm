"""Households (MEPS persons aggregated to family-income deciles) and employers' premium pass-through.

Aggregate household flows (OOP and premium savings, wage pass-through, new taxes) are allocated to deciles
with person-level keys from MEPS; consumption responds with a decile MPC and a lag.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..calibrate import MEPS_SERVICES, Base
from ..config import Config

POOLS = ("oop", "esi_premiums", "nongroup_premiums", "medicare_premiums", "passthrough",
         "payroll_tax", "surtax", "high_income_tax")


def decile_shares(base: Base) -> pd.DataFrame:
    """Share of each aggregate pool falling on each family-income decile (columns sum to 1)."""
    p = base.persons
    w = p.w.values
    cov = p["cov"].values
    wage = np.clip(p.wage_income.fillna(0).values, 0, None)
    inc = np.clip(p.person_income.fillna(0).values, 0, None)
    keys = {
        "oop": sum(p[f"s_{s}_oop"] for s in MEPS_SERVICES.values()).values,
        "esi_premiums": (cov == "esi").astype(float),
        "nongroup_premiums": (cov == "nongroup") * np.clip(p.povlev.values / 400.0, 0.2, 1.0),
        "medicare_premiums": np.isin(cov, ["medicare", "medicare_medicaid"]).astype(float),
        "passthrough": (cov == "esi").astype(float),
        "payroll_tax": wage,
        "surtax": inc,
        "high_income_tax": (p.decile.values == 10) * inc,
        # pay to relatives (family-care module): spread evenly over working-age adults, as CBO does (WP 2022-02, p. 15)
        "family_pay": ((p.age.values >= 18) & (p.age.values <= 64)).astype(float),
    }
    out = {}
    for k, key in keys.items():
        v = pd.Series(key * w).groupby(p.decile.values).sum()
        out[k] = v / v.sum()
    df = pd.DataFrame(out).reindex(range(1, 11)).fillna(0.0)
    df.attrs["income_bn"] = (pd.Series(np.clip(p.faminc.values, 0, None) / p.famsize.clip(lower=1).values * w)
                             .groupby(p.decile.values).sum() / 1e9)
    df.attrs["persons_m"] = pd.Series(w).groupby(p.decile.values).sum() / 1e6
    return df


@dataclass
class Households:
    shares: pd.DataFrame
    mpc: np.ndarray            # (10,)
    adjust_q: float
    dC: np.ndarray = None      # consumption change by decile ($bn, annual rate)

    @classmethod
    def build(cls, base: Base, cfg: Config) -> "Households":
        h = cls(shares=decile_shares(base), mpc=np.asarray(cfg.behavior.mpc_by_decile, dtype=float),
                adjust_q=max(cfg.behavior.mpc_adjust_q, 1.0))
        h.dC = np.zeros(10)
        return h

    def step(self, flows: dict) -> dict:
        """flows: pool -> $bn (annual rate), positive = gain to households (taxes enter negative)."""
        d = np.zeros(10)
        for k, v in flows.items():
            d += v * self.shares[k].values
        target = self.mpc * d
        self.dC = self.dC + (target - self.dC) / self.adjust_q
        return dict(d_disposable=d, d_consumption=self.dC.copy())


@dataclass
class Employers:
    passthrough: float
    lag_q: float
    W: float = 0.0             # wage pass-through ($bn, annual rate)

    def step(self, premium_savings: float) -> tuple[float, float]:
        self.W += (self.passthrough * premium_savings - self.W) / max(self.lag_q, 1.0)
        return self.W, premium_savings - self.W
