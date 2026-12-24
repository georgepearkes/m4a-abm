"""Base-year calibration: turn the processed data into agent tables that add up to NHE/BLS aggregates.

Outputs a `Base` object:
- nhe_path   long table (year, service, payer, value_bn) 2025..2036, projections rebased to latest history
- gdp        Series year -> GDP $bn
- persons    MEPS persons, weights scaled to population, spending scaled to NHE by service x payer
- hospitals  HCRIS agents, revenue by payer group raked to NHE non-federal hospital cells
- blocks     one row per covered service: revenue by payer, volume, employment, compensation, BIR split
- insurance  intermediary block: premiums, net cost, jobs and compensation
- sponsors   who finances the payers that single payer would replace

Every number is in $bn at the national level unless the column says otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import yaml

from .config import DATA_PROCESSED, Config

# MEPS service -> NHE service
MEPS_SERVICES = {
    "hospital": "hospital", "physician_clinical": "physician_clinical",
    "other_professional": "other_professional", "dental": "dental",
    "home_health": "home_health", "rx": "rx", "dme_other": "dme",
}
SCALED_PAYERS = ("oop", "phi", "medicare", "medicaid")        # person-attributable payers (medicaid incl. CHIP)
REPLACED_PAYERS = ("oop", "phi", "medicare", "medicaid", "chip")  # payers single payer takes over
PERSONAL_SERVICES = ("hospital", "physician_clinical", "other_professional", "dental", "home_health",
                     "nursing_ccrc", "other_hpc", "rx", "dme", "other_nondurable")
COV_PRICE_PAYER = {  # whose price applies to a person's OOP dollars
    "esi": "phi", "nongroup": "phi", "medicare": "medicare", "medicare_medicaid": "medicare",
    "medicaid": "medicaid", "other_public": "medicare", "uninsured": "uninsured",
}
LAST_YEAR = 2036


@dataclass
class Base:
    year: int
    nhe_path: pd.DataFrame
    gdp: pd.Series
    persons: pd.DataFrame
    hospitals: pd.DataFrame
    blocks: pd.DataFrame
    insurance: dict
    sponsors: dict
    scale: pd.DataFrame
    lit: dict
    checks: list = field(default_factory=list)

    def nhe(self, year: int | None = None) -> pd.DataFrame:
        y = self.year if year is None else year
        d = self.nhe_path[self.nhe_path.year == y]
        return d.pivot_table(index="service", columns="payer", values="value_bn", aggfunc="sum").fillna(0.0)


# --------------------------------------------------------------------------- helpers
def load_lit() -> dict:
    with open(DATA_PROCESSED / "literature_params.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def rel_price(cfg: Config, service: str, payer: str) -> float:
    rp = cfg.structure.rel_price.get(service, {})
    return float(rp.get(payer, 1.0))


def _bls_value(bls: pd.DataFrame, code: str, measure: str, year: int, source: str = "QCEW",
               private: bool = False) -> float:
    sid_suffix = ".priv" if private else ""
    d = bls[(bls.freq == "A") & (bls.sector_code == code) & (bls.measure == measure) & (bls.source == source)
            & (pd.to_datetime(bls.date).dt.year == year)]
    if source == "QCEW":
        d = d[d.series_id.str.endswith(sid_suffix)] if private else d[~d.series_id.str.endswith(".priv")]
    if d.empty:
        raise KeyError(f"BLS {source} {code} {measure} {year} not found")
    return float(d.value.iloc[0])


# --------------------------------------------------------------------------- NHE path
def build_nhe_path(base_year: int) -> tuple[pd.DataFrame, pd.Series]:
    n = pd.read_parquet(DATA_PROCESSED / "nhe.parquet")
    hist = n[(n.kind == "hist") & (n.year == base_year)].groupby(["service", "payer"]).value_bn.sum()
    proj = n[n.kind == "proj"].groupby(["year", "service", "payer"]).value_bn.sum().unstack(["service", "payer"])
    proj = proj.reindex(columns=hist.index).fillna(0.0)
    # year-on-year growth by cell; the first projection year has no matching base in the same vintage,
    # so it uses the following year's growth (the projections are an older vintage than the history).
    g = proj / proj.shift(1)
    g = g.replace([np.inf, -np.inf], np.nan)
    first = proj.index.min()
    g.loc[first] = g.loc[first + 1]
    # extend beyond the last projection year with the trailing 4-year average growth
    last = proj.index.max()
    tail = g.loc[last - 3:last].mean()
    for y in range(last + 1, LAST_YEAR + 1):
        g.loc[y] = tail
    g = g.sort_index().fillna(1.0)
    levels = {base_year: hist}
    for y in range(base_year + 1, LAST_YEAR + 1):
        levels[y] = levels[y - 1] * g.loc[y] if y in g.index else levels[y - 1]
    path = pd.concat(levels, names=["year"]).rename("value_bn").reset_index()

    mac = pd.read_parquet(DATA_PROCESSED / "nhe_macro.parquet").set_index("year").gdp_bn
    gl = mac.loc[mac.index.max() - 4:].pct_change().mean()
    for y in range(int(mac.index.max()) + 1, LAST_YEAR + 1):
        mac.loc[y] = mac.loc[y - 1] * (1 + gl)
    return path, mac.sort_index()


# --------------------------------------------------------------------------- persons
def build_persons(cfg: Config, nhe: pd.DataFrame, pop_m: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    path = DATA_PROCESSED / "meps_persons.parquet"
    if not path.exists():
        raise FileNotFoundError("MEPS person file not built yet. Run: python -m m4a.data.meps (see docs/DATA.md)")
    d = pd.read_parquet(path)
    d = d[d.perwt > 0].copy()
    d["w"] = d.perwt * (pop_m * 1e6 / d.perwt.sum())
    rows = []
    for ms, ns in MEPS_SERVICES.items():
        for p in SCALED_PAYERS:
            col = f"exp_{ms}_{p}"
            meps_tot = float((d[col] * d.w).sum()) / 1e9
            target = float(nhe.loc[ns, p]) + (float(nhe.loc[ns, "chip"]) if p == "medicaid" else 0.0)
            f = target / meps_tot if meps_tot > 0 else 0.0
            d[f"s_{ns}_{p}"] = d[col] * f
            rows.append(dict(service=ns, payer=p, meps_bn=meps_tot, nhe_bn=target, factor=f))
    scale = pd.DataFrame(rows)

    # volume in Medicare-price dollars (replaced payers only) and baseline effective coinsurance
    for ns in MEPS_SERVICES.values():
        q = np.zeros(len(d))
        for p in ("phi", "medicare", "medicaid"):
            q += d[f"s_{ns}_{p}"] / rel_price(cfg, ns, p)
        oop_rp = d["cov"].map(lambda c: rel_price(cfg, ns, COV_PRICE_PAYER[c])).astype(float)
        q += d[f"s_{ns}_oop"] / oop_rp
        d[f"q_{ns}"] = q
        tot = sum(d[f"s_{ns}_{p}"] for p in SCALED_PAYERS)
        d[f"spend_{ns}"] = tot

    # undocumented imputation: adults 18-64, 4x likelier if uninsured, total weight = undocumented_m * in_frame
    rng = np.random.default_rng(cfg.mc.seed)
    elig = (d.age >= 18) & (d.age < 65)
    pr = np.where(elig, np.where(d["cov"] == "uninsured", 4.0, 1.0), 0.0)
    target = cfg.structure.undocumented_m * 1e6 * cfg.structure.undocumented_in_frame
    pr = pr * target / float((pr * d.w).sum())
    d["undoc"] = rng.random(len(d)) < np.clip(pr, 0, 1)
    d["u_linear"] = rng.random(len(d))

    # family income deciles (person-weighted)
    fam_inc = d.faminc.clip(lower=0)
    order = np.argsort(fam_inc.values, kind="stable")
    cw = np.cumsum(d.w.values[order]) / d.w.sum()
    dec = np.empty(len(d), dtype=int)
    dec[order] = np.minimum((cw * 10).astype(int), 9) + 1
    d["decile"] = dec
    return d.reset_index(drop=True), scale


# --------------------------------------------------------------------------- hospitals
def build_hospitals(cfg: Config, nhe: pd.DataFrame, persons: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    h = pd.read_parquet(DATA_PROCESSED / "hospitals.parquet").copy()
    targets = {
        "medicare": float(nhe.loc["hospital", "medicare"]),
        "medicaid": float(nhe.loc["hospital", ["medicaid", "chip"]].sum()),
        "commercial": float(nhe.loc["hospital", ["phi", "oop", "other_third_party", "other_public"]].sum()),
    }
    total = sum(targets.values())
    k = total * 1e9 / h.net_patient_revenue.sum()      # raw HCRIS is in $; targets in $bn
    h["npr"] = h.net_patient_revenue * k / 1e9            # $bn, scaled to the non-federal hospital sector
    h["opex"] = h.total_operating_expense * k / 1e9
    h["uc_cost"] = h.uncompensated_care.fillna(0) * k / 1e9
    h["other_inc"] = h.other_income.fillna(0).clip(lower=0) * k / 1e9   # non-patient income (unaffected by SP)
    h["fte"] = h.fte_total.fillna(0)
    days = pd.DataFrame({
        "medicare": h.medicare_days, "medicaid": h.medicaid_days,
        "commercial": (h.total_days - h.medicare_days - h.medicaid_days).clip(lower=0),
    }).fillna(0).astype(float)
    rp = {"medicare": 1.0, "medicaid": rel_price(cfg, "hospital", "medicaid"),
          "commercial": rel_price(cfg, "hospital", "phi")}
    R = days * pd.Series(rp)
    R = R.div(R.sum(axis=1).replace(0, np.nan), axis=0).fillna(1 / 3).mul(h.npr, axis=0)
    tvec = pd.Series(targets)
    for _ in range(50):  # IPF: columns to NHE cells, rows to hospital NPR
        R = R * (tvec / R.sum())
        R = R.mul(h.npr / R.sum(axis=1), axis=0)
    col_err = float((R.sum() / tvec - 1).abs().max())
    for c in R:
        h[f"rev_{c}"] = R[c]

    # effective price of the commercial group (phi at 2.54, OOP at its payer mix, other third party, other public)
    com_cells = {p: float(nhe.loc["hospital", p]) for p in ("phi", "oop", "other_third_party", "other_public")}
    oop_rp = _oop_rel_price(cfg, "hospital", persons)
    com_q = (com_cells["phi"] / rel_price(cfg, "hospital", "phi") + com_cells["oop"] / oop_rp
             + com_cells["other_third_party"] / rel_price(cfg, "hospital", "other_third_party")
             + com_cells["other_public"] / 1.0)
    info = dict(scale_k=k, ipf_col_err=col_err, targets=targets,
                commercial_eff_rp=sum(com_cells.values()) / com_q,
                commercial_replaced_share=(com_cells["phi"] + com_cells["oop"]) / sum(com_cells.values()),
                commercial_replaced_rp=(com_cells["phi"] + com_cells["oop"])
                / (com_cells["phi"] / rel_price(cfg, "hospital", "phi") + com_cells["oop"] / oop_rp),
                oop_rp=oop_rp)
    h["commercial_share_rev"] = h.rev_commercial / h.npr
    h["base_margin"] = (h.npr + h.other_inc - h.opex) / (h.npr + h.other_inc)   # total margin
    h["base_op_margin"] = (h.npr - h.opex) / h.npr                               # patient operating margin
    return h, info


def _oop_rel_price(cfg: Config, service: str, persons: pd.DataFrame) -> float:
    """OOP-dollar-weighted price ratio across coverage types (from MEPS)."""
    ms = {v: k for k, v in MEPS_SERVICES.items()}.get(service)
    if ms is None:
        return 1.0
    w = persons.groupby("cov").apply(lambda g: float((g[f"s_{service}_oop"] * g.w).sum()), include_groups=False)
    rps = pd.Series({c: rel_price(cfg, service, COV_PRICE_PAYER[c]) for c in w.index})
    return float((w * rps).sum() / w.sum()) if w.sum() > 0 else 1.0


# --------------------------------------------------------------------------- service blocks
def build_blocks(cfg: Config, nhe: pd.DataFrame, persons: pd.DataFrame, bls: pd.DataFrame, year_bls: int) -> pd.DataFrame:
    s = cfg.structure

    def emp(code):
        return _bls_value(bls, code, "employment_k", year_bls)

    def wage(code):
        return _bls_value(bls, code, "annual_mean_wage", year_bls)

    def wavg(codes):
        e = np.array([emp(c) for c in codes])
        w = np.array([wage(c) for c in codes])
        return float(e.sum()), float((e * w).sum() / e.sum())

    e623, w623 = emp("623"), wage("623")
    e6216, w6216 = emp("6216"), wage("6216")
    jobs = {
        "hospital": (emp("622") - s.federal_hospital_emp_k, wage("622")),
        "physician_clinical": wavg(["6211", "6214", "6215"]),
        "other_professional": (emp("6213"), wage("6213")),
        "dental": (emp("6212"), wage("6212")),
        "home_health": (e6216, w6216),
        "nursing_ccrc": (s.nursing_share_of_623 * e623, w623),
        "other_hpc": ((1 - s.nursing_share_of_623) * e623 + s.hcbs_emp_k, w623 * 0.85),
        "rx": (emp("3254") + s.pharmacy_emp_k, (emp("3254") * wage("3254") + s.pharmacy_emp_k * 45000)
               / (emp("3254") + s.pharmacy_emp_k)),
        "dme": (0.0, 0.0),
    }
    rows = []
    for svc in jobs:
        rev = nhe.loc[svc]
        replaced = float(rev[list(REPLACED_PAYERS)].sum())
        other = float(rev.sum() - replaced)
        q = 0.0
        for p in ("phi", "medicare", "medicaid", "chip"):
            rp = rel_price(cfg, svc, "medicaid" if p == "chip" else p)
            q += float(rev[p]) / rp
        q += float(rev["oop"]) / _oop_rel_price(cfg, svc, persons)
        e_k, w = jobs[svc]
        comp = e_k * 1e3 * w * (1 + s.benefits_load) / 1e9
        total_rev = float(rev.sum())
        bir_cost = s.bir_share.get(svc, 0.05) * total_rev
        rows.append(dict(service=svc, revenue=total_rev, rev_replaced=replaced, rev_other=other,
                         q_replaced=q, emp_k=e_k, wage=w, comp=comp,
                         labor_share=comp / total_rev if total_rev else np.nan,
                         bir_cost=bir_cost, **{f"rev_{p}": float(rev[p]) for p in rev.index}))
    b = pd.DataFrame(rows).set_index("service")
    # BIR split: dedicated staff share is calibrated so total dedicated BIR staff = bir_staff_target_k
    has_emp = b.emp_k > 0                      # e.g. DME suppliers: no employment mapped, so no in-house BIR staff
    staff_frac = s.bir_staff_target_k * 1e3 * s.admin_comp_k * 1e3 / 1e9 / b.bir_cost[has_emp].sum()
    b["bir_staff_cost"] = np.where(has_emp, b.bir_cost * staff_frac, 0.0)
    b["bir_staff_emp_k"] = b.bir_staff_cost * 1e9 / (s.admin_comp_k * 1e3) / 1e3
    b["bir_clin_cost"] = b.bir_cost * s.bir_clinician_frac
    b["bir_vendor_cost"] = b.bir_cost - b.bir_staff_cost - b.bir_clin_cost
    b["bir_vendor_emp_k"] = b.bir_vendor_cost * s.bir_vendor_labor_frac * 1e9 / (s.bir_vendor_comp_k * 1e3) / 1e3
    b.attrs["bir_staff_frac"] = staff_frac
    # clinician BIR time as a share of block compensation = capacity freed per unit of BIR reduction
    b["bir_clin_time_share"] = (b.bir_clin_cost / b.comp.replace(0, np.nan)).fillna(0)
    return b


# --------------------------------------------------------------------------- insurance + sponsors
def build_insurance(cfg: Config, nhe: pd.DataFrame, persons: pd.DataFrame, bls: pd.DataFrame, year_bls: int) -> dict:
    s = cfg.structure
    ps = phi_premium_sources(cfg.time.base_year)
    esi_frac = float(ps[["employer", "household_esi"]].sum())
    phi_benefits = float(nhe["phi"].drop(["net_cost_insurance"], errors="ignore").sum())
    phi_netcost = float(nhe.loc["net_cost_insurance", "phi"])
    premiums = phi_benefits + phi_netcost
    plan_netcost_public = float(nhe.loc["net_cost_insurance", ["medicare", "medicaid", "chip"]].sum())
    gov_admin = float(nhe.loc["govt_admin", ["medicare", "medicaid", "chip"]].sum())

    e_car, w_car = _bls_value(bls, "524114", "employment_k", year_bls), _bls_value(bls, "524114", "annual_mean_wage", year_bls)
    e_tpa, w_tpa = _bls_value(bls, "524292", "employment_k", year_bls), _bls_value(bls, "524292", "annual_mean_wage", year_bls)
    e_brk, w_brk = _bls_value(bls, "524210", "employment_k", year_bls), _bls_value(bls, "524210", "annual_mean_wage", year_bls)
    jobs = {"carriers": e_car, "tpa": s.tpa_health_share * e_tpa, "brokers": s.broker_health_share * e_brk}
    wages = {"carriers": w_car, "tpa": w_tpa, "brokers": w_brk}
    comp = {k: jobs[k] * 1e3 * wages[k] * (1 + s.benefits_load) / 1e9 for k in jobs}
    return dict(
        esi_frac=esi_frac, premiums=premiums, premiums_esi=premiums * esi_frac,
        premiums_nongroup=premiums * (1 - esi_frac), phi_benefits=phi_benefits, phi_netcost=phi_netcost,
        plan_netcost_public=plan_netcost_public, gov_admin=gov_admin,
        intermediary_netcost=phi_netcost + plan_netcost_public,
        jobs_k=jobs, wages=wages, comp_bn=comp,
        profit_and_other=phi_netcost + plan_netcost_public - sum(comp.values()),
    )


def phi_premium_sources(year: int) -> pd.Series:
    """Shares of private health insurance spending by who pays (CMS NHE Table 5-6)."""
    t = pd.read_parquet(DATA_PROCESSED / "nhe_phi_sponsor.parquet")
    v = t[t.year == year].set_index("source").value_bn
    return pd.Series({
        "employer": v.employer_private + v.employer_federal + v.employer_state_local,      # incl. government employers
        "household_esi": v.household_esi, "household_nongroup": v.household_direct,
        "marketplace_subsidies": v.marketplace_subsidies,
        "other_government": v.other_federal + v.other_state_local,                         # retiree drug subsidy, BHP
    }) / v.total


def public_program_shares(year: int) -> tuple[float, float]:
    """(federal share of Medicaid, share of Medicare spending paid by beneficiary Part B/D premiums), CMS NHE Tables
    5-3 to 5-5. The Medicaid split is also applied to CHIP (3% of the total), which CMS does not split."""
    t = pd.read_parquet(DATA_PROCESSED / "nhe_public_sponsor.parquet")
    v = t[t.year == year].set_index("source").value_bn
    return (float(v.medicaid_federal / (v.medicaid_federal + v.medicaid_state)),
            float(v.medicare_household_premiums / v.medicare_total))


def build_sponsors(cfg: Config, nhe: pd.DataFrame, ins: dict) -> dict:
    """Who pays for the replaced payers' dollars (benefits + plan net cost + govt admin)."""
    s = cfg.structure
    med = float(nhe["medicare"].sum())
    mcd = float(nhe[["medicaid", "chip"]].sum().sum())
    oop = float(nhe["oop"].sum())
    ps = phi_premium_sources(cfg.time.base_year)
    ps = ps / ps.sum()                       # published parts are rounded
    fed_mcd, hh_med = public_program_shares(cfg.time.base_year)
    return dict(
        households_oop=oop,
        households_esi_premiums=ins["premiums"] * ps.household_esi,
        employer_esi_premiums=ins["premiums"] * ps.employer,
        households_nongroup_premiums=ins["premiums"] * ps.household_nongroup,
        federal_nongroup_subsidies=ins["premiums"] * ps.marketplace_subsidies,
        government_other_premium_support=ins["premiums"] * ps.other_government,
        households_medicare_premiums=med * hh_med,
        federal_medicare=med * (1 - hh_med),
        federal_medicaid=mcd * fed_mcd,
        state_medicaid=mcd * (1 - fed_mcd),
    )


# --------------------------------------------------------------------------- main
def build_base(cfg: Config) -> Base:
    y = cfg.time.base_year
    path, gdp = build_nhe_path(y)
    nhe = path[path.year == y].pivot_table(index="service", columns="payer", values="value_bn", aggfunc="sum").fillna(0.0)
    mac = pd.read_parquet(DATA_PROCESSED / "nhe_macro.parquet").set_index("year")
    pop = float(mac.loc[y, "population_m"])
    persons, scale = build_persons(cfg, nhe, pop)
    hospitals, hinfo = build_hospitals(cfg, nhe, persons)
    bls = pd.read_parquet(DATA_PROCESSED / "bls_employment.parquet")
    blocks = build_blocks(cfg, nhe, persons, bls, y)
    ins = build_insurance(cfg, nhe, persons, bls, y)
    spons = build_sponsors(cfg, nhe, ins)
    base = Base(year=y, nhe_path=path, gdp=gdp, persons=persons, hospitals=hospitals, blocks=blocks,
                insurance=ins, sponsors=spons, scale=scale, lit=load_lit())
    base.hospital_info = hinfo  # type: ignore[attr-defined]
    _checks(base, nhe)
    return base


def _checks(b: Base, nhe: pd.DataFrame) -> None:
    c = b.checks
    # persons reproduce NHE cells
    for _, r in b.scale.iterrows():
        got = float((b.persons[f"s_{r.service}_{r.payer}"] * b.persons.w).sum()) / 1e9
        c.append(("persons", f"{r.service}/{r.payer}", r.nhe_bn, got))
    # hospitals reproduce NHE hospital cells
    for k, v in b.hospital_info["targets"].items():
        c.append(("hospitals", k, v, float(b.hospitals[f"rev_{k}"].sum())))
    # blocks reproduce NHE service totals
    for svc, r in b.blocks.iterrows():
        c.append(("blocks", svc, float(nhe.loc[svc].sum()), float(r.revenue)))
    # sponsors cover the replaced dollars
    rep = float(nhe[list(REPLACED_PAYERS)].sum().sum())
    c.append(("sponsors", "replaced payers", rep, float(sum(b.sponsors.values()))))


def check_table(b: Base) -> pd.DataFrame:
    t = pd.DataFrame(b.checks, columns=["group", "item", "target", "model"])
    t["err_pct"] = 100 * (t.model / t.target.replace(0, np.nan) - 1)
    return t
