"""Monte Carlo over behavioral and macro parameters with common random numbers.

Each draw i samples every uncertain parameter from a triangular [low, mode, high] distribution using a generator
seeded by (cfg.mc.seed, i). The same draw i therefore uses identical parameter values in every scenario, so
differences between scenarios are paired. The baseline run is an exact equilibrium (tested), so each policy run
is already a paired policy-minus-baseline effect.

Only run-time parameters are sampled; calibration-time 'structure' parameters that need build_base are held fixed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .calibrate import Base, build_base
from .config import Config, get_dotted, set_dotted
from .family_care import LEDGER_ONLY, RANGES as FAMILY_RANGES
from .metrics import prior_test
from .simulation import run

# dotted key -> (low, mode, high); mode = central value. A scenario that sets one of these keys keeps its own value as
# the mode (see draw_params). Sources in docs/DECISIONS.md / literature_params.yaml.
DEFAULT_UNCERTAIN = {
    "structure.uplift_scale": (0.5, 1.0, 1.5),                   # x uplift_by_cov; uninsured 12-38% (Oregon 20-40%)
    "behavior.supply_elasticity.hospital": (0.0, 0.2, 0.5),      # CBO 2020
    "behavior.supply_elasticity.physician_clinical": (0.2, 0.45, 0.7),
    "behavior.gap_close.hospital": (0.0, 0.15, 0.4),
    "behavior.wait_elasticity": (0.25, 0.5, 1.0),
    "behavior.clinical_supply_elasticity": (0.1, 0.3, 0.6),
    "behavior.rent_sharing_elasticity": (0.05, 0.10, 0.15),      # Card et al. 2018
    "behavior.wage_adjust_speed_annual": (0.15, 0.25, 0.40),
    "behavior.cost_adjust_speed_annual": (0.25, 0.5, 1.0),       # White & Wu 2014; Lindrooth et al. 2006
    "behavior.cost_adjust_labor_share": (0.4, 0.67, 0.75),
    "behavior.max_intensity_change": (0.05, 0.08, 0.12),         # large-shock evidence (see docs/staffing_intensity_evidence.md)
    "behavior.closure_margin": (-0.12, -0.08, -0.05),
    "behavior.passthrough": (0.6, 0.8, 1.0),
    "behavior.sector_matching_rate": (0.06, 0.12, 0.20),
    "behavior.insurer_staff_absorption": (0.1, 0.25, 0.4),
    "macro.labor_supply_subst": (0.10, 0.27, 0.40),              # CBO 2012
    "macro.labor_supply_income": (-0.10, -0.05, 0.0),
    "macro.impulse_multiplier": (0.5, 0.9, 1.5),
    "macro.real_rate_sensitivity": (0.08, 0.12, 0.18),
    "macro.okun": (0.4, 0.5, 0.6),
}


def _draw(cfg: Config, ranges: dict, own: dict, rng) -> dict:
    spec = {}
    for k, (lo, _mode, hi) in ranges.items():      # centre on the scenario's own setting
        v = float(get_dotted(cfg, k))
        spec[k] = (min(lo, hi, v), v, max(lo, hi, v))
    for k, v in own.items():
        a, mode, b = v
        if not min(a, b) <= mode <= max(a, b):
            raise ValueError(f"mc.uncertain {k}: expected [low, mode, high], got {list(v)}")
        spec[k] = (min(a, b), mode, max(a, b))
    out = {}
    for k in sorted(spec):                       # sorted: draw order independent of dict insertion
        lo, mode, hi = spec[k]
        out[k] = float(rng.triangular(lo, mode, hi)) if hi > lo else float(mode)
    return out


def draw_params(cfg: Config, i: int) -> dict:
    own = cfg.mc.uncertain
    out = _draw(cfg, DEFAULT_UNCERTAIN, {k: v for k, v in own.items() if not k.startswith("family.")},
                np.random.default_rng([cfg.mc.seed, i]))
    if cfg.family.enabled:     # a separate stream, so every other parameter keeps the draw it has with the module off
        out.update(_draw(cfg, {f"family.{k}": v for k, v in FAMILY_RANGES.items() if k not in LEDGER_ONLY},
                         {k: v for k, v in own.items() if k.startswith("family.")}, np.random.default_rng([cfg.mc.seed, i, 1])))
    return out


def summarize_run(r) -> dict:
    q = r.q
    pt = prior_test(r)
    yrs = q.groupby("year").mean(numeric_only=True)
    out = {k: v for k, v in pt.items() if not isinstance(v, bool) and k not in ("x_pct", "y_pct_gdp")}
    out.update(prior_holds=pt["prior_holds"], part_a=pt["part_a_small_provider_effect"],
               part_b=pt["part_b_large_disruption"],
               closures=int(q.hosp_closed.iloc[-1]), nhe_pct_end=100 * (q.nhe.iloc[-1] / q.nhe0.iloc[-1] - 1),
               peak_displaced_k=float(q.displaced_unemployed_k.max()))
    if "prior_holds_with_aides" in pt:       # family-care module on
        out["prior_holds_with_aides"] = pt["prior_holds_with_aides"]
    for y in (yrs.index[3], yrs.index[-1]):
        if "mac_gdp_pct" in yrs:
            out[f"gdp_pct_{y}"] = yrs.loc[y, "mac_gdp_pct"]
            out[f"potential_pct_{y}"] = yrs.loc[y, "mac_potential_pct"]
            out[f"hours_pct_{y}"] = yrs.loc[y, "mac_hours_pct"]
            out[f"employment_k_{y}"] = yrs.loc[y, "mac_d_employment_k"]
            out[f"core_infl_pp_{y}"] = yrs.loc[y, "mac_core_infl_pp"]
            out[f"ffr_pp_{y}"] = yrs.loc[y, "mac_ffr_pp"]
            out[f"deficit_pct_gdp_{y}"] = 100 * yrs.loc[y, "mac_deficit_total"] / yrs.loc[y, "gdp"]
        out[f"deficit_abm_pct_gdp_{y}"] = 100 * yrs.loc[y, "deficit"] / yrs.loc[y, "gdp"]
    return out


def _one(cfg: Config, base: Base, i: int) -> dict:
    c = cfg.copy()
    p = draw_params(cfg, i)
    for k, v in p.items():
        set_dotted(c, k, v)
    res = summarize_run(run(c, base))
    res["draw"] = i
    res.update({f"p:{k}": v for k, v in p.items()})
    return res


def run_mc(cfg: Config, base: Base | None = None, n_draws: int | None = None, n_jobs: int = -1) -> pd.DataFrame:
    base = base or build_base(cfg)
    n = n_draws or cfg.mc.n_draws
    if n_jobs == 1:
        rows = [_one(cfg, base, i) for i in range(n)]
    else:
        from joblib import Parallel, delayed
        rows = Parallel(n_jobs=n_jobs)(delayed(_one)(cfg, base, i) for i in range(n))
    return pd.DataFrame(rows).set_index("draw").sort_index()


def mc_summary(df: pd.DataFrame) -> pd.DataFrame:
    num = df[[c for c in df.columns if not c.startswith("p:") and df[c].dtype != bool]]
    s = num.quantile([0.05, 0.25, 0.5, 0.75, 0.95]).T
    s.columns = ["p5", "p25", "p50", "p75", "p95"]
    s["mean"] = num.mean()
    return s


def tornado_from_mc(df: pd.DataFrame, target: str = "provider_jobs_pct_end") -> pd.DataFrame:
    """Rank-correlation of each sampled parameter with a target outcome (global sensitivity)."""
    ps = [c for c in df.columns if c.startswith("p:")]
    r = {c[2:]: df[c].rank().corr(df[target].rank()) for c in ps}
    return pd.Series(r, name=f"spearman_{target}").sort_values(key=np.abs, ascending=False).to_frame()
