"""Policy design -> per-quarter policy state.

Phase-in modes
- immediate:    everyone covered from quarter 0.
- linear:       a random-but-fixed share u_i ~ U(0,1) of persons moves when u_i < t / (4 * years).
- age_stepdown: Sanders (S.1129) style. Children (<19) and the existing Medicare population are
                covered from year 1. The eligibility age falls 10 years per year (55, 45, 35, ...)
                and everyone is covered in the final phase-in year (4 years: 55, 45, 35, all).

Payment rates for covered persons switch to the single-payer schedule on coverage. Providers'
baseline rates for not-yet-covered persons follow the baseline payer path.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import Config


@dataclass
class PolicySchedule:
    T: int
    active: np.ndarray            # (T,) bool: policy in force this quarter
    age_threshold: np.ndarray     # (T,) persons aged >= threshold are covered (age_stepdown)
    child_age: int                # persons aged < child_age covered from year 1 (age_stepdown)
    linear_share: np.ndarray      # (T,) cumulative share covered (linear)
    full: np.ndarray              # (T,) bool: everyone covered
    hospital_rate: np.ndarray     # (T,) multiple of Medicare (may be raised by the rate rule at run time)
    physician_rate: np.ndarray
    other_rate: np.ndarray
    drug_discount: np.ndarray     # (T,) fraction; ramps in with coverage
    worker_assistance_on: np.ndarray  # (T,) bool
    transition_fund_bn_q: np.ndarray  # (T,) $bn per quarter

    def covered_mask(self, t: int, age: np.ndarray, u_linear: np.ndarray,
                     undocumented: np.ndarray | None, mode: str, cover_undoc: bool,
                     medicare: np.ndarray | None = None) -> np.ndarray:
        """Boolean mask of persons covered by the single payer in quarter t. medicare: existing enrollees of any
        age (incl. under-55 disabled), covered from year 1 under the age step-down."""
        n = age.shape[0]
        if not self.active[t]:
            return np.zeros(n, dtype=bool)
        if self.full[t]:
            m = np.ones(n, dtype=bool)
        elif mode == "immediate":
            m = np.ones(n, dtype=bool)
        elif mode == "linear":
            m = u_linear < self.linear_share[t]
        else:  # age_stepdown
            m = (age >= self.age_threshold[t]) | (age < self.child_age)
            if medicare is not None:
                m |= medicare
        if undocumented is not None and not cover_undoc:
            m &= ~undocumented
        return m


def build_schedule(cfg: Config) -> PolicySchedule:
    T = cfg.time.quarters
    p = cfg.policy
    q = np.arange(T)
    active = np.full(T, bool(p.enabled))
    years = max(int(p.phase_in_years), 0)
    nq = 4 * years

    if not p.enabled:
        thr = np.full(T, 999.0)
        lin = np.zeros(T)
        full = np.zeros(T, dtype=bool)
    elif p.phase_in_mode == "immediate" or years == 0:
        thr = np.zeros(T)
        lin = np.ones(T)
        full = np.ones(T, dtype=bool)
    else:
        year_idx = q // 4                       # 0-based year since enactment
        # Sanders S.1129 steps: 55, 45, 35, ... in 10-year steps; final phase-in year -> everyone
        thr = np.where(year_idx >= years - 1, 0.0, np.maximum(65.0 - 10.0 * (year_idx + 1), 0.0))
        lin = np.minimum((q + 1) / nq, 1.0)
        full = q >= nq - 4 if p.phase_in_mode == "age_stepdown" else q >= nq - 1
        full = full | (thr <= 0)

    # coverage-weighted ramp for aggregate levers (drug negotiation applies to covered spending)
    ramp = lin if p.enabled else np.zeros(T)
    if p.enabled and p.phase_in_mode == "immediate":
        ramp = np.ones(T)

    def flat(v):
        return np.full(T, float(v) if p.enabled else np.nan)

    wa_q = 4 * int(p.worker_assistance_years)
    tf_q = 4 * int(p.transition_fund_years)
    return PolicySchedule(
        T=T,
        active=active,
        age_threshold=thr.astype(float),
        child_age=19,
        linear_share=lin.astype(float),
        full=np.asarray(full, dtype=bool),
        hospital_rate=flat(p.hospital_rate),
        physician_rate=flat(p.physician_rate),
        other_rate=flat(p.other_rate),
        drug_discount=(p.drug_discount * ramp) if p.enabled else np.zeros(T),
        worker_assistance_on=(q < wa_q) & active,
        transition_fund_bn_q=np.where((q < tf_q) & active, p.transition_fund_bn / 4.0, 0.0),
    )
