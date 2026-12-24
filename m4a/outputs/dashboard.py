"""Export model outputs as the dashboard's data files: output/dashboard/*.json ({rows, meta}) and the two large
grid tables as CSV.

Inputs (written by run.py): output/grid/dashboard/{points,paths}.csv, output/scenarios/scenarios.csv,
output/tornado/central/tornado_long.csv, output/frbus/central_intay/closure_comparison.csv.
Run: python -m m4a.outputs.dashboard
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import ROOT

OUT = ROOT / "output" / "dashboard"
AXES = {"policy.hospital_rate": "hospital_rate", "policy.bir_reduction": "bir_reduction",
        "structure.uplift_scale": "uplift_scale", "behavior.passthrough": "passthrough", "policy.ltc": "ltc",
        "financing": "financing"}
LAST = 2036
POINT_COLS = {"provider_jobs_pct_end": "provider_jobs_pct", "provider_clinical_pct_end": "clinical_pct",
              "gross_pct_gdp_peak": "gross_realloc_pct_gdp", "closures": "closures", "nhe_pct_end": "nhe_pct",
              f"gdp_pct_{LAST}": "gdp_pct_2036", f"employment_k_{LAST}": "employment_k_2036",
              f"deficit_pct_gdp_{LAST}": "deficit_pct_gdp_2036", "prior_holds": "prior_holds"}
SCEN_LABELS = {
    "central": "Central (1.10x hospital, FFS)", "sanders_s1129": "Sanders S.1129 (2019)",
    "jayapal_global_budget": "Jayapal H.R.1384 (global budgets)", "optimistic_peri": "Optimistic (PERI-style)",
    "skeptic_mercatus": "Skeptic (Mercatus-style)", "central_cost_sharing": "Central + 12% cost-sharing",
    "central_global_budget": "Central + global budgets", "central_no_ltc": "Central without LTC",
    "central_rate_rule": "Central + closure rate rule", "central_transition_fund": "Central + $25bn/yr fund",
    "central_rand_demand": "Central, RAND demand response",
    "fin_deficit": "Central, deficit-financed", "fin_payroll": "Central, payroll taxes",
    "fin_progressive": "Central, progressive taxes", "cbo_opt1": "CBO option 1", "cbo_opt2": "CBO option 2",
    "cbo_opt3": "CBO option 3", "cbo_opt4": "CBO option 4", "cbo_opt5": "CBO option 5",
}
KNOB_LABELS = {
    "policy.hospital_rate": "Hospital rate (x Medicare)", "policy.physician_rate": "Physician rate (x Medicare)",
    "policy.drug_discount": "Drug price cut", "policy.bir_reduction": "Billing-admin cut",
    "policy.sp_admin_share": "Single-payer admin cost", "policy.cost_sharing": "Cost-sharing",
    "policy.phase_in_years": "Phase-in years", "policy.ltc": "LTC benefit", "policy.payment_model": "Hospital payment",
    "policy.transition_fund_bn": "Transition fund", "policy.financing": "Financing",
    "structure.uplift_scale": "Demand response to coverage", "behavior.supply_elasticity.hospital": "Hospital supply elasticity",
    "behavior.supply_elasticity.physician_clinical": "Physician supply elasticity",
    "behavior.gap_close.hospital": "Hospital gap closing", "behavior.wait_elasticity": "Wait elasticity",
    "behavior.clinical_supply_elasticity": "Clinical labor supply elasticity",
    "behavior.rent_sharing_elasticity": "Rent-sharing elasticity", "behavior.wage_adjust_speed_annual": "Wage adjustment speed",
    "behavior.cost_adjust_speed_annual": "Cost adjustment speed", "behavior.cost_adjust_labor_share": "Labor share of cost cuts",
    "behavior.max_intensity_change": "Staffing-intensity cap", "behavior.closure_margin": "Closure margin",
    "behavior.passthrough": "Premium pass-through to wages", "behavior.sector_matching_rate": "Re-employment rate",
    "behavior.insurer_staff_absorption": "Insurer staff absorbed by SP", "macro.labor_supply_subst": "Labor supply: substitution",
    "macro.labor_supply_income": "Labor supply: income", "macro.impulse_multiplier": "Demand multiplier",
    "macro.real_rate_sensitivity": "Rate sensitivity of demand", "macro.okun": "Okun coefficient",
}


def _clean(df: pd.DataFrame, nd: int = 3) -> list[dict]:
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == bool:
            df[c] = df[c].map({True: "yes", False: "no"})
        elif pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].round(nd)
    return json.loads(df.to_json(orient="records"))


def _write(name: str, rows: list[dict], inputs: str) -> None:
    code = Path(__file__).read_text(encoding="utf-8")
    meta = [{"label": "dashboard.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Input", "value": inputs}]
    (OUT / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    g = ROOT / "output" / "grid" / "dashboard"
    pts = pd.read_csv(g / "points.csv")
    pts["pid"] = np.arange(len(pts))
    keys = list(AXES)
    p = pts[["pid"] + keys + list(POINT_COLS)].rename(columns={**AXES, **POINT_COLS})
    p["closures"] = p.closures.astype(int)
    p["employment_k_2036"] = p.employment_k_2036.round(0)
    p["prior_holds"] = p.prior_holds.map({True: "yes", False: "no"})
    p["ltc"] = p.ltc.map({True: "yes", False: "no"})
    p.round(2).to_csv(OUT / "grid.csv", index=False)          # CSV: ~5x smaller than JSON for 2,520 rows

    paths = pd.read_csv(g / "paths.csv")
    paths = paths.merge(pts[["pid"] + keys], on=keys, how="left")
    pc = ["pid", "year", "gdp_pct", "provider_jobs_pct", "provider_clinical_pct", "deficit_pct_gdp"]
    paths[pc].round(2).to_csv(OUT / "grid_paths.csv", index=False)

    sc = pd.read_csv(ROOT / "output" / "scenarios" / "scenarios.csv")
    cols = {"scenario": "scenario", "provider_jobs_pct_end": "provider_jobs_pct", "provider_clinical_pct_end": "clinical_pct",
            "gross_pct_gdp_peak": "gross_realloc_pct_gdp", "closures": "closures", "nhe_pct_end": "nhe_pct",
            "hospital_rate_end": "hospital_rate_end", f"frbus_gdp_pct_{LAST}": "gdp_pct_2036_frbus",
            f"gdp_pct_{LAST}": "gdp_pct_2036_internal", f"frbus_deficit_pct_gdp_{LAST}": "deficit_pct_gdp_2036_frbus",
            "prior_holds": "prior_holds"}
    s = sc[[c for c in cols if c in sc]].rename(columns=cols)
    s.insert(1, "label", s.scenario.map(SCEN_LABELS).fillna(s.scenario))
    s.insert(2, "kind", np.where(s.scenario.str.startswith("cbo"), "CBO benchmark",
                                 np.where(s.scenario.isin(["sanders_s1129", "jayapal_global_budget", "optimistic_peri",
                                                           "skeptic_mercatus"]), "Preset", "Variant of central")))
    s["closures"] = s.closures.astype(int)
    _write("scenarios", _clean(s, 2), "output/scenarios/scenarios.csv (python run.py scenarios --frbus)")

    t = pd.read_csv(ROOT / "output" / "tornado" / "central" / "tornado_long.csv")
    rows = []
    for out, lab in (("provider_jobs_pct_end", "Provider jobs, %"), ("provider_clinical_pct_end", "Clinical jobs, %"),
                     ("gross_pct_gdp_peak", "Gross reallocation, % GDP"), (f"gdp_pct_{LAST}", "Real GDP 2036, %"),
                     (f"deficit_pct_gdp_{LAST}", "Deficit 2036, % GDP")):
        x = t[t.knob != "central"].pivot_table(index=["group", "knob"], columns="side", values=f"d_{out}", aggfunc="first")
        v = t[t.knob != "central"].pivot_table(index=["group", "knob"], columns="side", values="value", aggfunc="first")
        d = pd.DataFrame({"low_value": v["low"], "high_value": v["high"], "low_delta": x["low"], "high_delta": x["high"]})
        d["swing"] = (d.high_delta - d.low_delta).abs()
        d = d.sort_values("swing", ascending=False).head(10).reset_index()
        d.insert(0, "outcome", lab)
        d["central"] = float(t.loc[t.knob == "central", out].iloc[0])
        d["label"] = d.knob.map(KNOB_LABELS).fillna(d.knob)
        rows.append(d)
    tt = pd.concat(rows, ignore_index=True)
    tt["id"] = tt.outcome + "|" + tt.knob
    _write("tornado", _clean(tt, 3), "output/tornado/central/tornado_long.csv (python run.py tornado)")

    c = pd.read_csv(ROOT / "output" / "frbus" / "central_intay" / "closure_comparison.csv")
    c = c.melt(id_vars=["variable", "closure"], var_name="year", value_name="value")
    c["year"] = c.year.astype(int)
    c["closure"] = c.closure.str.replace(" (+ABM displaced)", "", regex=False)
    _write("closures", _clean(c, 3), "output/frbus/central_intay/closure_comparison.csv (python run.py frbus)")
    for f in sorted(list(OUT.glob("*.json")) + list(OUT.glob("*.csv"))):
        print(f.name, f"{f.stat().st_size / 1e3:,.0f} KB")


if __name__ == "__main__":
    main()
