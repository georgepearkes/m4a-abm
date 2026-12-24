"""Provider agents: service blocks (one per covered service) and hospital agents (HCRIS).

State is held as ratios to the baseline path (baseline = 1 for every ratio), so the no-policy run is
trivially an equilibrium and every reported effect is a paired difference.

Per service s (vectorized over services):
  d   desired-demand ratio            n   clinical FTE ratio           omega  relative clinical wage
  beta BIR-staff ratio                eps BIR-vendor ratio             pi     clinical productivity ratio
  v   realized volume ratio           w   wait index (unmet / demand)  p      price ratio

Revenue identity (shares of baseline revenue): p = (1 - f_rev*theta) + f_a*a*r, where f_rev and f_a are the covered
shares of the service's replaced dollars and volume (they differ by payer mix), theta is the replaced-payer share,
a the replaced volume per revenue dollar (Medicare-price units) and r the SP rate. Costs: clinical labor c*n*omega,
BIR staff b*beta, vendors e*eps, other purchases o*v; margin m = baseline residual.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..calibrate import Base, rel_price
from ..config import Config
from ..static import covered_services, service_uplift, sp_rate, uplift_by_group


@dataclass
class ServiceBlocks:
    names: list
    covered: np.ndarray       # bool
    a: np.ndarray             # replaced volume (Medicare-price $) per baseline revenue $ (incl. UC for hospital)
    theta: np.ndarray         # replaced-payer share of baseline revenue
    U: np.ndarray             # full-coverage demand uplift
    c: np.ndarray             # clinical & other labor share of baseline revenue
    b: np.ndarray             # BIR staff share
    e: np.ndarray             # BIR vendor share
    o: np.ndarray             # other purchases share
    m0: np.ndarray            # baseline margin share
    cts: np.ndarray           # clinician BIR time share of clinical labor (freed per unit of BIR cut)
    eta: np.ndarray           # supply elasticity w.r.t. price
    gap: np.ndarray           # share of remaining demand gap providers close
    absorb_other: np.ndarray  # share of a price cut absorbed by other purchases (Rx R&D/SG&A)
    sigma: np.ndarray = None  # replaced-payer share of total volume (only covered volume gets the uplift)
    a_rep: np.ndarray = None  # replaced volume (excl. UC) per revenue $: marginal volume is priced at the SP rate
    # covered shares this quarter, by service: replaced dollars, replaced volume, demand uplift, replaced volume + UC
    f_rev: np.ndarray = None
    f_q: np.ndarray = None
    f_u: np.ndarray = None
    f_a: np.ndarray = None
    # state
    d: np.ndarray = None
    n: np.ndarray = None
    omega: np.ndarray = None
    beta: np.ndarray = None
    eps: np.ndarray = None
    pi: np.ndarray = None
    v: np.ndarray = None
    w: np.ndarray = None
    p: np.ndarray = None
    margin: np.ndarray = None
    lam: np.ndarray = None    # clinical staff per unit volume (cost-adjustment intensity), ratio to baseline
    kap: np.ndarray = None    # non-labor cost per unit volume, ratio to baseline

    @classmethod
    def from_base(cls, base: Base, cfg: Config) -> "ServiceBlocks":
        blk = base.blocks
        names = list(blk.index)
        cov = set(covered_services(cfg))
        st, beh = cfg.structure, cfg.behavior
        up = service_uplift(base, cfg, "demand")
        rev0 = blk.revenue.values
        uc = np.zeros(len(names))
        if "hospital" in names:
            uc[names.index("hospital")] = base.hospitals.uc_cost.sum() / (1 - st.hospital_medicare_margin)
        a = (blk.q_replaced.values + uc) / rev0
        theta = blk.rev_replaced.values / rev0
        comp = blk.comp.values
        b = blk.bir_staff_cost.values / rev0
        c = comp / rev0 - b
        e = blk.bir_vendor_cost.values / rev0
        m0 = np.array([st.base_margin.get(s, 0.05) for s in names])
        o = 1 - c - b - e - m0
        covered = np.array([s in cov for s in names])
        absorb = np.array([1.0 - st.price_cut_margin_share.get(s, 1.0) for s in names])
        x = cls(names=names, covered=covered, a=np.where(covered, a, 0.0), theta=np.where(covered, theta, 0.0),
                U=np.array([up[s] if s in cov else 0.0 for s in names]), c=c, b=b, e=e, o=o, m0=m0,
                cts=np.nan_to_num(blk.bir_clin_time_share.values), eta=np.array([beh.supply_elasticity[s] for s in names]),
                gap=np.array([beh.gap_close[s] for s in names]), absorb_other=absorb)
        q_rep = blk.q_replaced.values
        x.sigma = np.where(covered, q_rep / np.maximum(q_rep + (rev0 - blk.rev_replaced.values), 1e-9), 0.0)
        x.a_rep = np.where(covered, q_rep / rev0, 0.0)
        S = len(names)
        x.d, x.n, x.omega, x.beta, x.eps, x.pi, x.v, x.p, x.lam, x.kap = (np.ones(S) for _ in range(10))
        x.f_rev, x.f_q, x.f_u, x.f_a = (np.zeros(S) for _ in range(4))
        x.w = np.zeros(S)
        x.margin = m0.copy()
        return x

    def set_year(self, a: np.ndarray, a_rep: np.ndarray, theta: np.ndarray) -> None:
        """Year-specific payer structure (replaced and other payers grow at different rates)."""
        self.a = np.where(self.covered, a, 0.0)
        self.a_rep = np.where(self.covered, a_rep, 0.0)
        self.theta = np.where(self.covered, theta, 0.0)

    def set_coverage(self, f_rev: np.ndarray, f_q: np.ndarray, f_u: np.ndarray, f_unins: float) -> None:
        """Covered shares by service for this quarter (call after set_year)."""
        self.f_rev, self.f_q, self.f_u = f_rev, f_q, f_u
        uc = self.a - self.a_rep
        self.f_a = np.where(self.a > 0, (f_q * self.a_rep + f_unins * uc) / np.maximum(self.a, 1e-12), 0.0)

    def revenue(self, rates: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Revenue ratio and SP-paid share. Baseline-volume revenue is re-priced for the covered share; volume
        beyond baseline belongs to covered patients and is paid at the SP rate (matches the static 'demand' score:
        R = 1 - theta + a*r*(1+U) at full coverage)."""
        marg = np.where(self.sigma > 0, self.a_rep / np.maximum(self.sigma, 1e-9), 0.0) * rates
        sp = self.f_a * self.a * rates + np.where(self.f_a > 0, (v - 1.0) * marg, 0.0)
        R = np.where(self.covered, (1 - self.f_rev * self.theta) + sp, v)
        return R, np.where(self.covered, sp, 0.0)

    def costs(self) -> dict:
        return dict(clin=self.c * self.n * self.omega, bir=self.b * self.beta, vendor=self.e * self.eps,
                    other=self.o * self.v * self.kap)

    def adjust_costs(self, gap: np.ndarray, R: np.ndarray, beh) -> None:
        """Providers close a share of the margin gap (baseline minus current, share of revenue) per year by changing
        staffing intensity and non-labor cost per patient; windfalls are partly absorbed by rising costs."""
        g = np.where(gap < 0, beh.cost_windfall_ratio * gap, gap)
        dC = beh.cost_adjust_speed_annual / 4.0 * g * R
        clin = np.maximum(self.c * self.n * self.omega, 1e-12)
        oth = np.maximum(self.o * self.v * self.kap, 1e-12)
        lo, hi = 1 - beh.max_intensity_change, 1 + beh.max_intensity_change
        # shortfalls: staffing intensity + non-labor; windfalls: non-labor only (staff-per-patient increases would cut
        # throughput while demand is rising; windfall wage sharing runs through rent sharing instead)
        ls = np.where(dC > 0, beh.cost_adjust_labor_share, 0.0)
        self.lam = np.clip(self.lam * (1 - ls * dC / clin), lo, 1.0)
        self.kap = np.clip(self.kap * (1 - (1 - ls) * dC / oth), lo, hi)


@dataclass
class HospitalAgents:
    npr: np.ndarray           # baseline net patient revenue ($bn, base year)
    other_inc: np.ndarray
    opex: np.ndarray
    a_h: np.ndarray           # replaced volume (+UC) per NPR $  -> price ratio p_h = (1 - f*theta_h) + f*a_h*r
    theta_h: np.ndarray       # replaced share of NPR
    vol_rel: np.ndarray       # relative demand uplift of this hospital vs the hospital block (payer-mix driven)
    cl: np.ndarray            # cost shares of opex: clinical labor, BIR staff, vendors, other
    bs: np.ndarray
    vs: np.ndarray
    os_: np.ndarray
    beds: np.ndarray
    margin0: np.ndarray = None
    U_blk: float = 0.0
    alive: np.ndarray = None
    below: np.ndarray = None  # consecutive quarters below closure margin
    cut: np.ndarray = None    # cumulative distress cost cut (share of opex)
    realloc: np.ndarray = None  # volume multiplier from absorbing closed hospitals' patients
    margin: np.ndarray = None
    closed_q: np.ndarray = None
    patience: np.ndarray = None
    backstop: np.ndarray = None
    parts: dict = None          # payer group -> (share of NPR, volume per NPR $); 'uninsured' has volume only
    f_theta_h: np.ndarray = None  # covered part of theta_h this quarter
    f_a_h: np.ndarray = None      # covered part of a_h this quarter
    gb_base: np.ndarray = None  # global budget at full coverage, baseline-ratio $ (same units as npr)

    @classmethod
    def from_base(cls, base: Base, cfg: Config, blocks: ServiceBlocks) -> "HospitalAgents":
        st = cfg.structure
        h = base.hospitals
        info = base.hospital_info
        rp_mcd = rel_price(cfg, "hospital", "medicaid")
        com_rep = h.rev_commercial * info["commercial_replaced_share"]
        q_rep = h.rev_medicare + h.rev_medicaid / rp_mcd + com_rep / info["commercial_replaced_rp"]
        q_uc = h.uc_cost / (1 - st.hospital_medicare_margin)
        if "hospital" in covered_services(cfg):
            a_h = ((q_rep + q_uc) / h.npr).values
            theta_h = ((h.rev_medicare + h.rev_medicaid + com_rep) / h.npr).values
            parts = {"medicare": (h.rev_medicare, h.rev_medicare), "medicaid": (h.rev_medicaid, h.rev_medicaid / rp_mcd),
                     "commercial": (com_rep, com_rep / info["commercial_replaced_rp"]), "uninsured": (0.0 * q_uc, q_uc)}
            parts = {k: ((r_ / h.npr).values, (q_ / h.npr).values) for k, (r_, q_) in parts.items()}
        else:
            a_h = np.zeros(len(h))
            theta_h = np.zeros(len(h))
            parts = {}
        ug = uplift_by_group(base, cfg, "hospital", "demand")
        # volume-weighted (Medicare-price units), like the block uplift it is compared with
        U_h = ((h.rev_medicare * ug["medicare"] + h.rev_medicaid / rp_mcd * ug["medicaid"]
                + com_rep / info["commercial_replaced_rp"] * ug["commercial"] + q_uc * ug["uninsured"])
               / np.maximum(q_rep, 1e-12)).values
        i = blocks.names.index("hospital")
        U_blk = blocks.U[i]
        vol_rel = (1 + U_h) / (1 + U_blk) if U_blk > -1 else np.ones(len(h))
        tot = blocks.c[i] + blocks.b[i] + blocks.e[i] + blocks.o[i]
        n = len(h)
        x = cls(npr=h.npr.values, other_inc=h.other_inc.values, opex=h.opex.values, a_h=a_h, theta_h=theta_h,
                vol_rel=vol_rel.astype(float), cl=np.full(n, blocks.c[i] / tot), bs=np.full(n, blocks.b[i] / tot),
                vs=np.full(n, blocks.e[i] / tot), os_=np.full(n, blocks.o[i] / tot), beds=h.beds.fillna(0).values,
                margin0=h.base_margin.values.copy(), U_blk=float(U_blk))
        x.parts, x.f_theta_h, x.f_a_h = parts, np.zeros(n), np.zeros(n)
        x.alive = np.ones(n, dtype=bool)
        x.below = np.zeros(n, dtype=int)
        x.cut = np.zeros(n)
        x.realloc = np.ones(n)
        x.margin = h.base_margin.values.copy()
        x.closed_q = np.full(n, -1)
        rng = np.random.default_rng(cfg.mc.seed + 1)
        x.patience = np.maximum(2, np.round(cfg.behavior.closure_quarters
                                            * rng.lognormal(0.0, cfg.behavior.closure_patience_sd, n))).astype(int)
        public = (h.ownership.values == "government") | h.cah.fillna(False).values.astype(bool)
        x.backstop = np.where(public, cfg.behavior.closure_public_backstop, 0.0)
        # global budget (Jayapal H.R.1384 sec. 611-614: lump-sum operating budgets from historical costs): replaced and
        # uncompensated patients' share of baseline operating cost, net of the BIR savings, plus a markup
        pol = cfg.policy
        sig = np.where(a_h > 0, a_h / np.maximum(a_h + (1 - theta_h), 1e-12), 0.0)
        bir_cut = pol.bir_reduction * (x.bs + x.vs)
        x.gb_base = sig * x.opex * (1 - bir_cut) * (1 + pol.global_budget_markup)
        return x

    def set_coverage(self, shares: dict) -> None:
        """shares: payer group -> covered share this quarter; weights each hospital by its own payer mix."""
        self.f_theta_h = sum((shares[k] * r_ for k, (r_, _) in self.parts.items()), np.zeros(len(self.npr)))
        self.f_a_h = sum((shares[k] * q_ for k, (_, q_) in self.parts.items()), np.zeros(len(self.npr)))

    def gb_block_ratio(self) -> float:
        """Aggregate global budget as a share of baseline hospital revenue."""
        return float(self.gb_base.sum() / self.npr.sum())

    def step(self, t: int, r: float, v_blk: float, demand_ratio_blk: float, n_blk: float, omega: float,
             beta: float, eps: float, cfg: Config, kap: float = 1.0, gb_index: float | None = None,
             subsidy_pool: float = 0.0) -> dict:
        """Advance hospitals one quarter given hospital-block aggregates. Returns aggregate outcomes.
        gb_index: global-budget index (None = fee-for-service at rate r). subsidy_pool: transition fund available this
        quarter in npr units; it restores loss-makers to min(own baseline margin, 0) (pro rata if it binds). It delays
        exit but does not stop cost-cutting, which responds to the operating margin before support."""
        beh = cfg.behavior
        # hospital-specific volume: block volume x payer-mix demand tilt (scaled by how far demand has moved)
        progress = min(1.0, max(0.0, (demand_ratio_blk - 1) / self.U_blk)) if self.U_blk > 1e-9 else 0.0
        tilt = 1 + (self.vol_rel - 1) * progress
        # survivors carry the whole block volume (the block already removed capacity lost to closures)
        raw = np.where(self.alive, tilt, 0.0)
        vh = raw * v_blk * self.npr.sum() / max(float((self.npr * raw).sum()), 1e-12)
        if gb_index is None:
            ph = (1 - self.f_theta_h) + self.f_a_h * r
            rev = self.npr * vh * ph
        else:   # budgets go to surviving hospitals; a closed hospital's budget follows its patients (normalization)
            gb = self.gb_base * raw * float(self.gb_base.sum()) / max(float((self.gb_base * raw).sum()), 1e-12)
            f_h = self.f_a_h / np.maximum(self.a_h, 1e-12)      # covered share of each hospital's budgeted volume
            rev = self.npr * vh * (1 - self.f_theta_h) + f_h * gb * gb_index
        staff = n_blk * vh / max(v_blk, 1e-9)
        opex = self.opex * (self.cl * staff * omega + self.bs * beta + self.vs * eps + self.os_ * vh * kap) * (1 - self.cut)
        self.subsidy = np.zeros(len(self.npr))
        # operating margin before transition support: drives cost-cutting (support is known to be temporary)
        margin_op = np.where(self.alive, (rev + self.other_inc - opex) / np.maximum(rev + self.other_inc, 1e-12), np.nan)
        agg_op = float((rev + self.other_inc - opex)[self.alive].sum() / max(float((rev + self.other_inc)[self.alive].sum()), 1e-12))
        if subsidy_pool > 0:
            floor = np.minimum(self.margin0, 0.0)   # targeted: restore loss-makers to min(own baseline, breakeven)
            short = np.where(self.alive, np.maximum(0.0, floor * (rev + self.other_inc) - (rev + self.other_inc - opex)), 0.0)
            tot = float(short.sum())
            if tot > 0:
                self.subsidy = short * min(1.0, subsidy_pool / tot)
                rev = rev + self.subsidy
        margin = (rev + self.other_inc - opex) / np.maximum(rev + self.other_inc, 1e-12)
        margin = np.where(self.alive, margin, np.nan)
        # distress response: cut controllable costs while losing money
        distressed = self.alive & (margin_op < np.minimum(0.0, self.margin0 - beh.closure_drop))
        self.cut = np.where(distressed, np.minimum(self.cut + beh.distress_cost_cut_q, beh.distress_cost_cut_max), self.cut)
        # exit after sustained losses below the closure threshold
        thresh = beh.closure_margin - self.backstop
        at_risk = (margin < thresh) & (margin < self.margin0 - beh.closure_drop)
        self.below = np.where(self.alive & at_risk, self.below + 1, 0)
        exiting = self.alive & (self.below >= self.patience)
        lost_vol = 0.0
        if exiting.any():
            ex_vol = float((self.npr * vh)[exiting].sum())
            self.alive &= ~exiting
            self.closed_q[exiting] = t
            lost_vol = ex_vol * (1 - beh.closure_capacity_transfer)   # the transferred part moves via normalization
        self.margin = margin
        alive = self.alive
        base_vol = float(self.npr.sum())
        open_ = ~np.isnan(margin)                       # closed hospitals are out of both numerator and denominator
        return dict(
            rev=float(rev[alive].sum()), opex=float(opex[alive].sum()), other_inc=float(self.other_inc[alive].sum()),
            agg_margin=float((rev + self.other_inc - opex)[alive].sum() / (rev + self.other_inc)[alive].sum()),
            median_margin=float(np.nanmedian(margin)), share_neg=float((margin[open_] < 0).mean()),
            share_below=float((margin[open_] < beh.closure_margin).mean()),
            closed=int((~alive).sum()), closed_beds_share=float(self.beds[~alive].sum() / max(self.beds.sum(), 1)),
            lost_vol_share=lost_vol / base_vol, exits_now=int(exiting.sum()),
            subsidy=float(self.subsidy.sum()), agg_margin_op=agg_op,
        )
