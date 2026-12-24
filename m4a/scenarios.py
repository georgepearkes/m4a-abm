"""Phase 5: scenario presets, one-at-a-time tornado, and the dashboard grid.

- run_scenarios: every preset YAML (configs/scenarios/**) at central behavior, internal macro closure; optional FRB/US.
- tornado: one knob at a time from the central config, low and high value, for policy knobs and the MC behavioral
  ranges. Complements the MC Spearman ranking (global) with signed, unit-bearing swings (local).
- run_grid: full factorial over the dashboard knobs (configs/grids/*.yaml); one row per point plus annual paths.

Calibration ('structure') parameters that feed build_base are cached by value, so presets that differ only in run-time
parameters share one base.
"""
from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .calibrate import Base, build_base
from .config import ROOT, Config, get_dotted, load_yaml, set_dotted
from .metrics import provider_jobs
from .montecarlo import DEFAULT_UNCERTAIN, summarize_run
from .simulation import run

SCEN_DIR = ROOT / "configs" / "scenarios"

# key outcomes reported in comparisons (summarize_run keys; year-suffixed ones are resolved at run time)
HEADLINE = ["provider_jobs_pct_end", "provider_clinical_pct_end", "acute_jobs_pct_end", "gross_pct_gdp_peak",
            "net_pct_gdp_end", "closures", "nhe_pct_end", "peak_displaced_k", "prior_holds"]

POLICY_TORNADO = {     # key -> (low, high); 'central' is the default.yaml value
    "policy.hospital_rate": (1.00, 1.30),
    "policy.physician_rate": (0.90, 1.20),
    "policy.drug_discount": (0.10, 0.40),
    "policy.bir_reduction": (0.20, 0.65),          # high = PERI 2018
    "policy.sp_admin_share": (0.015, 0.06),        # CBO 2020 / Urban 2019
    "policy.cost_sharing": (0.0, 0.12),
    "policy.phase_in_years": (2, 6),
    "policy.ltc": (False, True),
    "policy.payment_model": ("ffs", "global_budget"),
    "policy.transition_fund_bn": (0.0, 25.0),
    "policy.financing": ({"employer_payroll": 0.0, "employee_payroll": 0.0, "income_surtax": 0.4, "high_income": 0.6,
                          "deficit": 0.0},
                         {"employer_payroll": 0.0, "employee_payroll": 0.0, "income_surtax": 0.0, "high_income": 0.0,
                          "deficit": 1.0}),
}
POLICY_TORNADO_LABELS = {"policy.financing": ("progressive taxes", "deficit-financed"),
                         "policy.payment_model": ("FFS", "global budget"),
                         "policy.transition_fund_bn": ("none", "$25bn/yr x10")}


# settings that must move together with a knob to give it any effect: knob -> {side: {key: value}}
POLICY_TORNADO_WITH = {"policy.transition_fund_bn": {"high": {"policy.transition_fund_years": 10}}}


def _base_key(cfg: Config) -> str:
    return repr((cfg.time, cfg.structure))


class BaseCache:
    def __init__(self):
        self._c: dict[str, Base] = {}

    def get(self, cfg: Config) -> Base:
        k = _base_key(cfg)
        if k not in self._c:
            self._c[k] = build_base(cfg)
        return self._c[k]


def preset_paths(include_cbo: bool = True) -> list[Path]:
    ps = sorted(SCEN_DIR.glob("*.yaml")) + sorted((SCEN_DIR / "variants").glob("*.yaml"))
    if include_cbo:
        ps += sorted((SCEN_DIR / "cbo").glob("*.yaml"))
    return ps


def summarize(r) -> dict:
    """summarize_run plus fiscal and hospital extras."""
    out = summarize_run(r)
    q = r.q
    a = q.groupby("year").mean(numeric_only=True)
    y = a.index[-1]
    out.update(
        hospital_rate_end=float(q.hospital_rate.iloc[-1]),
        sp_benefits_bn_end=float(a.loc[y, "sp_benefits"]), taxes_bn_end=float(a.loc[y, "taxes"]),
        transition_fund_bn_total=float(q.transition_fund.sum() / 4),
        hosp_margin_end=float(q.hosp_agg_margin.iloc[-1]), hosp_margin0=float(q.hosp_agg_margin0.iloc[0]),
        hosp_wait_end=float(r.services["hospital"].wait.iloc[-1]),
        hh_d_disposable_bn_end=float(a.loc[y, "hh_d_disposable"]),
    )
    return out


def _run_named(name: str, cfg: Config, base: Base) -> dict:
    res = summarize(run(cfg, base))
    res["scenario"] = name
    return res


def run_scenarios(paths: list[Path] | None = None, n_jobs: int = -1, frbus: bool = False,
                  frbus_policy: str = "intay") -> tuple[pd.DataFrame, dict]:
    """Returns (one row per scenario, {name: FRB/US closure comparison} if frbus)."""
    paths = paths or preset_paths()
    cache = BaseCache()
    cfgs = [(p.stem if p.parent.name != "cbo" else p.stem, load_yaml(p)) for p in paths]
    cfgs.insert(0, ("central", load_yaml(ROOT / "configs" / "default.yaml")))
    names = [c.name or n for n, c in cfgs]
    bases = [cache.get(c) for _, c in cfgs]
    from joblib import Parallel, delayed
    rows = Parallel(n_jobs=n_jobs)(delayed(_run_named)(nm, c, b) for nm, (_, c), b in zip(names, cfgs, bases))
    df = pd.DataFrame(rows).set_index("scenario")
    cmp_ = {}
    if frbus:
        from .macro.frbus_bridge import compare, run_linked
        def one(nm, c, b):
            r, paths_, r_int = run_linked(c, b, passes=2, policy=frbus_policy)
            return nm, compare(r_int, paths_), summarize(r)
        res = Parallel(n_jobs=min(4, len(cfgs)), backend="threading")(
            delayed(one)(nm, c, b) for nm, (_, c), b in zip(names, cfgs, bases))
        for nm, cm, s in res:
            cmp_[nm] = cm
            y = cm.columns.max()
            for var, col in (("Real GDP, %", "gdp_pct"), ("Potential GDP, %", "potential_pct"),
                             ("Core PCE inflation, pp", "core_infl_pp"), ("Fed funds rate, pp", "ffr_pp"),
                             ("Federal deficit, % GDP", "deficit_pct_gdp"), ("Business investment, %", "invest_pct")):
                df.loc[nm, f"frbus_{col}_{y}"] = float(cm.loc[(var, "FRB/US"), y])
    return df, cmp_


# --------------------------------------------------------------------------- tornado
def tornado(cfg: Config, base: Base | None = None, policy_knobs: dict | None = None,
            behavior_knobs: dict | None = None, n_jobs: int = -1) -> pd.DataFrame:
    """One-at-a-time swings from the central config. Long table: knob, side, value, outcomes, and delta vs central."""
    base = base or build_base(cfg)
    pk = POLICY_TORNADO if policy_knobs is None else policy_knobs
    bk = {k: (lo, hi) for k, (lo, _m, hi) in DEFAULT_UNCERTAIN.items()} if behavior_knobs is None else behavior_knobs
    jobs = [("central", "central", None, None, "central")]
    for group, knobs in (("policy", pk), ("behavior", bk)):
        for k, (lo, hi) in knobs.items():
            labels = POLICY_TORNADO_LABELS.get(k, (lo, hi))
            jobs.append((k, "low", lo, labels[0], group))
            jobs.append((k, "high", hi, labels[1], group))
    cache = BaseCache()
    cache._c[_base_key(cfg)] = base

    def one(k, side, val, label, group):
        c = cfg.copy()
        if k != "central":
            set_dotted(c, k, val)
            for k2, v2 in POLICY_TORNADO_WITH.get(k, {}).get(side, {}).items():
                set_dotted(c, k2, v2)
        b = cache.get(c)   # structure knobs (uplift_scale) are run-time in practice: same base key unless structure changed
        s = summarize(run(c, b))
        s.update(knob=k, side=side, value=str(label), group=group)
        return s
    from joblib import Parallel, delayed
    rows = Parallel(n_jobs=n_jobs)(delayed(one)(*j) for j in jobs)
    df = pd.DataFrame(rows)
    cen = df[df.knob == "central"].iloc[0]
    num = [c for c in df.columns if c not in ("knob", "side", "value", "group") and np.issubdtype(df[c].dtype, np.number)]
    for c in num:
        df[f"d_{c}"] = df[c] - cen[c]
    return df


def tornado_table(df: pd.DataFrame, outcome: str) -> pd.DataFrame:
    """Wide tornado for one outcome: knob x (low value, high value, low delta, high delta, swing), sorted by swing."""
    t = df[df.knob != "central"].pivot_table(index=["group", "knob"], columns="side", values=f"d_{outcome}",
                                              aggfunc="first")
    v = df[df.knob != "central"].pivot_table(index=["group", "knob"], columns="side", values="value", aggfunc="first")
    out = pd.DataFrame({"low_value": v["low"], "high_value": v["high"], "low_delta": t["low"], "high_delta": t["high"]})
    out["swing"] = (out.high_delta - out.low_delta).abs()
    return out.sort_values("swing", ascending=False)


# --------------------------------------------------------------------------- grid
FINANCING_PRESETS = {
    "central": {"employer_payroll": 0.40, "employee_payroll": 0.10, "income_surtax": 0.20, "high_income": 0.10,
                "deficit": 0.20},
    "payroll": {"employer_payroll": 0.70, "employee_payroll": 0.30, "income_surtax": 0.0, "high_income": 0.0,
                "deficit": 0.0},
    "progressive": {"employer_payroll": 0.0, "employee_payroll": 0.0, "income_surtax": 0.40, "high_income": 0.60,
                    "deficit": 0.0},
    "deficit": {"employer_payroll": 0.0, "employee_payroll": 0.0, "income_surtax": 0.0, "high_income": 0.0,
                "deficit": 1.0},
}
PATH_SERIES = {   # annual paths kept per grid point (dashboard)
    "gdp_pct": "mac_gdp_pct", "potential_pct": "mac_potential_pct", "d_employment_k": "mac_d_employment_k",
    "core_infl_pp": "mac_core_infl_pp", "ffr_pp": "mac_ffr_pp",
}


def load_grid(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _grid_point(cfg: Config, base: Base, point: dict) -> tuple[dict, pd.DataFrame]:
    c = cfg.copy()
    for k, v in point.items():
        if k == "financing":
            set_dotted(c, "policy.financing", dict(FINANCING_PRESETS[v]))
        else:
            set_dotted(c, k, v)
    r = run(c, base)
    s = summarize(r)
    s.update(point)
    q = r.q
    a = q.groupby("year").mean(numeric_only=True)
    paths = pd.DataFrame({k: a[v] for k, v in PATH_SERIES.items() if v in a})
    paths["deficit_pct_gdp"] = 100 * a.mac_deficit_total / a.gdp if "mac_deficit_total" in a else 100 * a.deficit / a.gdp
    pj = provider_jobs(r)
    pj["year"] = q.year.reindex(pj.t).values
    g = pj.groupby(["year", "t"])[["jobs", "jobs0", "clin", "clin0"]].sum().groupby("year").mean()
    paths["provider_jobs_pct"] = 100 * (g.jobs / g.jobs0 - 1)
    paths["provider_clinical_pct"] = 100 * (g.clin / g.clin0 - 1)
    paths["nhe_pct"] = 100 * (a.nhe / a.nhe0 - 1)
    for k, v in point.items():
        paths[k] = v
    return s, paths.reset_index()


def run_grid(cfg: Config, spec: dict, base: Base | None = None, n_jobs: int = -1) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Full factorial over spec['axes'] (dotted key -> list; 'financing' -> FINANCING_PRESETS names)."""
    base = base or build_base(cfg)
    axes = spec["axes"]
    keys = list(axes)
    points = [dict(zip(keys, vals)) for vals in itertools.product(*(axes[k] for k in keys))]
    from joblib import Parallel, delayed
    res = Parallel(n_jobs=n_jobs, batch_size=8)(delayed(_grid_point)(cfg, base, p) for p in points)
    pts = pd.DataFrame([s for s, _ in res])
    paths = pd.concat([p for _, p in res], ignore_index=True)
    return pts, paths
