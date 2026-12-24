"""Labor markets.

ClinicalPool: an aggregate pool of trained clinical workers, measured as a ratio to baseline clinical
employment. Providers' hiring is rationed when total desired clinical employment exceeds the pool; the
shortfall shows up as vacancies, which push the relative clinical wage up; the pool grows with the wage
(training, re-entry, immigration, hours).

DisplacedPools: stocks of workers displaced from administrative and other health-related jobs, by type.
Each quarter a hazard of re-employment applies (modulated by a macro labor-market factor once the macro block
is on); displaced insurer staff are first offered single-payer administration jobs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

TYPES = ("insurer", "broker_tpa", "bir_staff", "bir_vendor", "pharma", "clinical")


@dataclass
class ClinicalPool:
    supply: float = 1.0            # pool / baseline clinical employment
    slack: float = 0.01            # frictional headroom in the baseline
    transfers: float = 0.0         # cumulative net inflow from other pools (share of baseline employment)

    def ration(self, n_now: np.ndarray, n_want: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, float]:
        """Scale proposed hires so total clinical employment fits the pool.
        Returns (n_new, rationed share of desired hires that the pool could not supply)."""
        cap = self.supply * (1 + self.slack)
        total_want = float((n_want * weights).sum())
        if total_want <= cap:
            return n_want, 0.0
        inc = np.maximum(n_want - n_now, 0.0)
        dec = np.minimum(n_want - n_now, 0.0)
        base_tot = float(((n_now + dec) * weights).sum())
        room = max(0.0, cap - base_tot)
        need = float((inc * weights).sum())
        scale = min(1.0, room / need) if need > 0 else 1.0
        n_new = n_now + dec + inc * scale
        return n_new, (1.0 - scale)

    def set_level(self, rel_wage: float, elasticity: float) -> None:
        """Pool level = (1 + cross-pool transfers) x relative wage^elasticity (a level relation, so a persistent
        wage gap shifts supply once rather than compounding every quarter)."""
        self.supply = (1.0 + self.transfers) * max(rel_wage, 1e-6) ** elasticity


@dataclass
class DisplacedPools:
    stock: dict = field(default_factory=lambda: {k: 0.0 for k in TYPES})      # thousands
    cum_displaced: dict = field(default_factory=lambda: {k: 0.0 for k in TYPES})
    cum_reemployed: float = 0.0
    cum_absorbed_sp: float = 0.0
    sp_open: float = 0.0            # unfilled SP administration openings (thousands)

    def step(self, separations: dict, hazard: float, sp_openings: float, absorption: float) -> dict:
        """separations: new displaced (thousands) by type this quarter; sp_openings: SP admin positions not yet filled
        by displaced insurer staff (carried over across quarters)."""
        for k, x in separations.items():
            self.stock[k] += max(0.0, x)
            self.cum_displaced[k] += max(0.0, x)
        # SP administration hires displaced insurer/TPA/broker staff first: each quarter up to `absorption` of that
        # stock is placed while openings last; openings not filled this way are filled from the wider market
        self.sp_open = max(0.0, self.sp_open + sp_openings)
        pool = self.stock["insurer"] + self.stock["broker_tpa"]
        absorbed = min(self.sp_open, absorption * pool)
        if pool > 0:
            for k in ("insurer", "broker_tpa"):
                self.stock[k] -= absorbed * self.stock[k] / pool
        self.sp_open = (self.sp_open - absorbed) * 0.5
        reemp = {k: v * hazard for k, v in self.stock.items()}
        for k in self.stock:
            self.stock[k] -= reemp[k]
        self.cum_reemployed += sum(reemp.values())
        self.cum_absorbed_sp += absorbed
        return dict(unemployed=sum(self.stock.values()), reemployed=sum(reemp.values()), absorbed_sp=absorbed)
