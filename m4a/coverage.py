"""Who is covered in each quarter, by payer, service and premium source.

Phase-in is not proportional across payers: year 1 (age 55+, under 19, existing Medicare) moves most Medicare dollars
but well under half of employer-plan dollars. Applying one all-payer share to every stream would overstate early
employer savings and commercial price cuts and understate early Medicare flows. `Coverage` therefore carries the
covered share of each stream, computed from MEPS persons; `Coverage.uniform(f)` applies the same share everywhere.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .calibrate import MEPS_SERVICES, REPLACED_PAYERS, SCALED_PAYERS, Base, rel_price
from .config import Config
from .policy import build_schedule

LTC_PROXY = "home_health"      # MEPS has no institutional care: LTC blocks use home-health users' payer-specific shares
CHILD_AGE = 19                 # CHIP dollars follow Medicaid dollars of persons under 19


@dataclass(frozen=True)
class Coverage:
    volume: float              # share of all replaced-payer volume (headline covered share)
    uninsured: float           # share of the uninsured's volume (uncompensated care)
    esi: float                 # share of employer-plan premium dollars
    nongroup: float            # share of individually purchased premium dollars
    payer: dict                # payer -> share of its person-level dollars (all services)
    rev: dict                  # service -> {payer -> share of replaced dollars}
    q: dict                    # service -> share of replaced volume
    uplift: dict               # service -> covered share of the full-coverage demand uplift

    @classmethod
    def uniform(cls, f: float, services) -> "Coverage":
        f = float(f)
        p = {k: f for k in REPLACED_PAYERS}
        return cls(f, f, f, f, p, {s: dict(p) for s in services}, {s: f for s in services}, {s: f for s in services})

    @classmethod
    def mean(cls, cs: list) -> "Coverage":
        def avg(get):
            return float(np.mean([get(c) for c in cs]))
        c0 = cs[0]
        return cls(*(avg(lambda c, k=k: getattr(c, k)) for k in ("volume", "uninsured", "esi", "nongroup")),
                   {k: avg(lambda c: c.payer[k]) for k in c0.payer},
                   {s: {k: avg(lambda c: c.rev[s][k]) for k in d} for s, d in c0.rev.items()},
                   {s: avg(lambda c: c.q[s]) for s in c0.q}, {s: avg(lambda c: c.uplift[s]) for s in c0.uplift})


def coverage_quarterly(base: Base, cfg: Config) -> list[Coverage]:
    """Coverage in each simulated quarter."""
    sch, services = build_schedule(cfg), list(base.blocks.index)
    if not cfg.policy.enabled:
        return [Coverage.uniform(0.0, services)] * sch.T
    p = base.persons
    w, cov, age = p.w.values, p["cov"].values, p.age.fillna(40).values
    child = age < CHILD_AGE
    medicare = np.isin(cov, ["medicare", "medicare_medicaid"])
    u = p["cov"].map(cfg.structure.uplift_by_cov).fillna(0.0).values
    ms = list(MEPS_SERVICES.values())
    s = {(ns, k): p[f"s_{ns}_{k}"].values * w for ns in ms for k in SCALED_PAYERS}
    s.update({(ns, "chip"): s[ns, "medicaid"] * child for ns in ms})
    q = {ns: p[f"q_{ns}"].values * w for ns in ms}
    q_all = sum(q.values())
    pay = {k: sum(s[ns, k] for ns in ms) for k in REPLACED_PAYERS}
    e = base.insurance["esi_frac"]         # private premiums of other people (e.g. retirees) are split pro rata
    phi_esi = pay["phi"] * np.where(cov == "esi", 1.0, np.where(cov == "nongroup", 0.0, e))
    phi_ng = pay["phi"] - phi_esi

    def one(m: np.ndarray) -> Coverage:
        def share(x, default=0.0):
            tot = x.sum()
            return float(x[m].sum() / tot) if tot > 0 else default
        payer = {k: share(v) for k, v in pay.items()}
        rev = {ns: {k: share(s[ns, k], payer[k]) for k in REPLACED_PAYERS} for ns in ms}
        vol = share(q_all)
        qs = {ns: share(q[ns], vol) for ns in ms}
        up = {ns: share(q[ns] * u, qs[ns]) for ns in ms}
        for svc in services:
            if svc in ms:
                continue
            rev[svc] = dict(rev[LTC_PROXY])
            b = base.blocks.loc[svc]
            qp = {k: b[f"rev_{k}"] / rel_price(cfg, svc, "medicaid" if k == "chip" else k) for k in REPLACED_PAYERS}
            tot = sum(qp.values())
            qs[svc] = up[svc] = float(sum(rev[svc][k] * v for k, v in qp.items()) / tot) if tot > 0 else vol
        return Coverage(volume=vol, uninsured=share(q_all * (cov == "uninsured")), esi=share(phi_esi),
                        nongroup=share(phi_ng), payer=payer, rev=rev, q=qs, uplift=up)

    cache, out = {}, []
    for t in range(sch.T):
        key = (bool(sch.full[t]), float(sch.age_threshold[t]), float(sch.linear_share[t])
               if cfg.policy.phase_in_mode == "linear" else 0.0)
        if key not in cache:
            cache[key] = one(sch.covered_mask(t, age, p.u_linear.values, p.undoc.values, cfg.policy.phase_in_mode,
                                              cfg.policy.cover_undocumented, medicare=medicare))
        out.append(cache[key])
    return out
