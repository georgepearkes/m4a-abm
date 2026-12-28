"""Metrics on simulation results: pure functions of a Result (policy) and optionally a baseline Result.

The prior test: M4A need not cut provider employment much (|d provider employment| < X%), yet it causes large
gross disruption of health-related income streams (gross reallocation > Y% of GDP).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .simulation import Result

PROVIDER_SERVICES = ("hospital", "physician_clinical", "other_professional", "dental", "home_health",
                     "nursing_ccrc", "other_hpc")     # NAICS 621-623 (+ HCBS); excludes pharmacy/pharma and DME
ACUTE = ("hospital", "physician_clinical", "other_professional", "dental")
LTC = ("home_health", "nursing_ccrc", "other_hpc")
STREAMS = ("prov_clinical_labor", "prov_bir_staff", "prov_bir_vendors", "prov_other_purchases", "prov_margin",
           "ins_labor", "ins_profit_other", "public_admin", "sp_admin", "wage_passthrough", "employer_retained")


def provider_jobs(r: Result, services=PROVIDER_SERVICES, family: str = "none") -> pd.DataFrame:
    """Provider employment (clinical + BIR staff), policy vs baseline, thousands.
    family: which workers of the family-care module count as home-care staff: 'none' (default: the module hires aides outside the
    model's labor limits), 'aides' (hired aides) or 'all' (aides and relatives paid for care they already gave). No effect when
    the module is off."""
    extra = {"none": 0.0, "aides": r.q.fc_aide_k, "all": r.q.fc_aide_k + r.q.fc_kin_k}[family]
    rows = []
    for s in services:
        x = r.services[s]
        clin0 = x.clin_jobs_k / x.n
        bir0 = (x.bir_jobs_k / x.beta).fillna(0)
        clin = x.clin_jobs_k + (extra if s == "other_hpc" else 0.0)
        rows.append(pd.DataFrame({"service": s, "t": x.index, "jobs": clin + x.bir_jobs_k,
                                  "jobs0": clin0 + bir0, "clin": clin, "clin0": clin0,
                                  "bir": x.bir_jobs_k, "bir0": bir0}))
    return pd.concat(rows, ignore_index=True)


def jobs_table(r: Result, t: int | None = None) -> pd.DataFrame:
    """Employment effects by group at quarter t (default: last), thousands."""
    q = r.q
    t = q.index[-1] if t is None else t
    pj = provider_jobs(r)
    pj = pj[pj.t == t].set_index("service")
    out = []
    for name, svcs in (("acute providers", ACUTE), ("LTC/home providers", LTC)):
        sub = pj.loc[list(svcs)]
        out.append(dict(group=name, kind="provider", baseline=sub.jobs0.sum(), policy=sub.jobs.sum()))
        out.append(dict(group="  of which clinical", kind="provider", baseline=sub.clin0.sum(), policy=sub.clin.sum()))
        out.append(dict(group="  of which BIR staff", kind="provider", baseline=sub.bir0.sum(), policy=sub.bir.sum()))
    rx = r.services["rx"].loc[t]
    out.append(dict(group="pharmacies (clinical)", kind="other", baseline=rx.clin_jobs_k / rx.n, policy=rx.clin_jobs_k))
    row = q.loc[t]
    out += [
        dict(group="BIR vendors", kind="admin", baseline=row.vendor_jobs0_k, policy=row.vendor_jobs_k),
        dict(group="insurers, TPAs, brokers (health)", kind="admin", baseline=row.ins_jobs0_k, policy=row.ins_jobs_k),
        dict(group="single-payer administration", kind="admin", baseline=0.0, policy=row.sp_admin_jobs_k),
        dict(group="pharma manufacturing", kind="other", baseline=row.pharma_jobs0_k, policy=row.pharma_jobs_k),
        dict(group="displaced, not yet re-employed", kind="memo", baseline=0.0, policy=row.displaced_unemployed_k),
    ]
    if r.cfg.family.enabled:
        out += [dict(group="hired aides, family-care module (not in LTC/home)", kind="memo", baseline=0.0, policy=row.fc_aide_k),
                dict(group="relatives now paid, family-care module (not in LTC/home)", kind="memo", baseline=0.0, policy=row.fc_kin_k)]
    df = pd.DataFrame(out)
    df["delta"] = df.policy - df.baseline
    df["pct"] = 100 * df.delta / df.baseline.replace(0, np.nan)
    return df


def gross_flows(r: Result) -> pd.DataFrame:
    """Per-year gross and net reallocation of income streams ($bn, annual rate averaged over the year)."""
    q = r.q
    cols = [f"stream_{k}" for k in STREAMS]
    a = q.groupby("year")[cols + ["gdp", "fc_outlay"]].mean()
    gross = a[cols].abs().sum(axis=1) + a.fc_outlay       # pay to aides, relatives and their administration (family-care module)
    net = a[cols].sum(axis=1) + a.fc_outlay
    return pd.DataFrame({"gross_bn": gross, "net_bn": net, "gross_pct_gdp": 100 * gross / a.gdp,
                         "net_pct_gdp": 100 * net / a.gdp})


def prior_test(r: Result, x_pct: float = 2.0, y_pct_gdp: float = 2.0) -> dict:
    """Evaluate the prior in every quarter after enactment and at the horizon.
    With the family-care module on, the headline leaves out its hired aides. The *_with_aides results count them as home-care staff,
    which can change the verdict; provider_jobs_pct_end_with_relatives also counts relatives who are now paid."""
    pj = provider_jobs(r).groupby("t")[["jobs", "jobs0", "clin", "clin0"]].sum()
    d_prov = 100 * (pj.jobs / pj.jobs0 - 1)
    acute = provider_jobs(r, ACUTE).groupby("t")[["jobs", "jobs0"]].sum()
    d_acute = 100 * (acute.jobs / acute.jobs0 - 1)
    gf = gross_flows(r)
    last = r.q.index[-1]
    worst_prov = float(d_prov.loc[d_prov.abs().idxmax()])
    extra = {}
    if r.cfg.family.enabled:
        for key, which in (("with_aides", "aides"), ("with_relatives", "all")):
            g = provider_jobs(r, family=which).groupby("t")[["jobs", "jobs0", "clin", "clin0"]].sum()
            x = 100 * (g.jobs / g.jobs0 - 1)
            extra[f"provider_jobs_pct_end_{key}"] = float(x.loc[last])
            if which == "aides":
                extra["provider_clinical_pct_end_with_aides"] = float(100 * (g.clin.loc[last] / g.clin0.loc[last] - 1))
                extra["prior_holds_with_aides"] = bool(x.abs().max() < x_pct and gf.gross_pct_gdp.max() > y_pct_gdp)
    return dict(
        provider_jobs_pct_end=float(d_prov.loc[last]), provider_jobs_pct_worst=worst_prov,
        provider_clinical_pct_end=float(100 * (pj.clin.loc[last] / pj.clin0.loc[last] - 1)),
        acute_jobs_pct_end=float(d_acute.loc[last]), acute_jobs_pct_worst=float(d_acute.loc[d_acute.abs().idxmax()]),
        gross_pct_gdp_peak=float(gf.gross_pct_gdp.max()), gross_pct_gdp_end=float(gf.gross_pct_gdp.iloc[-1]),
        net_pct_gdp_end=float(gf.net_pct_gdp.iloc[-1]),
        part_a_small_provider_effect=bool(abs(worst_prov) < x_pct),
        part_b_large_disruption=bool(gf.gross_pct_gdp.max() > y_pct_gdp),
        prior_holds=bool(abs(worst_prov) < x_pct and gf.gross_pct_gdp.max() > y_pct_gdp),
        x_pct=x_pct, y_pct_gdp=y_pct_gdp, **extra,
    )


def annual_summary(r: Result) -> pd.DataFrame:
    q = r.q
    a = q.groupby("year").mean(numeric_only=True)
    out = pd.DataFrame({
        "covered_share": a.f,
        "nhe_pct": 100 * (a.nhe / a.nhe0 - 1),
        "sp_benefits_bn": a.sp_benefits, "deficit_bn": a.deficit, "deficit_pct_gdp": 100 * a.deficit / a.gdp,
    })
    pjy = provider_jobs(r)
    pjy["year"] = r.q.year.reindex(pjy.t).values
    g = pjy.groupby(["year", "t"])[["jobs", "jobs0"]].sum().groupby("year").mean()
    out["provider_jobs_k"] = g.jobs - g.jobs0
    out["provider_jobs_pct"] = 100 * (g.jobs / g.jobs0 - 1)
    out["admin_jobs_k"] = (a.vendor_jobs_k - a.vendor_jobs0_k) + (a.ins_jobs_k - a.ins_jobs0_k) + a.sp_admin_jobs_k
    out["displaced_unemployed_k"] = a.displaced_unemployed_k
    out["hosp_closed"] = q.groupby("year").hosp_closed.max()
    out["hosp_closed_beds_pct"] = 100 * q.groupby("year").hosp_closed_beds_share.max()
    out["hosp_agg_margin"] = a.hosp_agg_margin
    out["wage_passthrough_bn"] = a.wage_passthrough
    out["hh_d_disposable_bn"] = a.hh_d_disposable
    out["hh_d_consumption_bn"] = a.hh_d_consumption
    gf = gross_flows(r)
    out["gross_income_pct_gdp"] = gf.gross_pct_gdp
    return out
