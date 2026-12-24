"""Run the M4A shock in FRB/US. Runs in the FRB/US environment (pandas<3; see docs/FRBUS_SETUP.md),
normally called by m4a/macro/frbus_bridge.py:

    python frbus_side/run_m4a_shock.py --shocks shocks.csv --out paths.csv

Input CSV (one row per quarter, from m4a/macro/frbus_bridge.py), all flows as % of nominal GDP unless noted:
    period            e.g. 2027Q1
    net_outlays_pct   net new federal outlays (SP benefits + admin + transition/worker funds - existing federal
                      health spending folded in - state MOE)               -> gtn (transfers to persons)
    taxes_pct         new federal taxes (payroll, surtax, high-income)     -> trptx (personal tax rate, exogenous)
    comp_loss_pct     employer premiums removed from compensation, net of wage pass-through -> yniln add-factor
                      (national-income labor compensation; corporate profits rise by the same amount)
    hours_pct         labor-supply deviation, %                            -> qlfpr and lfpr (participation)
    realloc_pct       potential-output gain from reallocating health/admin labor, % of GDP -> mfpt (trend MFP)

Mapping notes
- Federal fiscal accounting is native: transfers, tax rates, interest, debt. The fiscal rule is switched off
  (dfpex=1, exogenous tax rate = baseline trend path + the M4A taxes) so taxes do not respond to the debt.
- Households: they receive net outlays as transfers (which replace their premiums and OOP and the employer premiums),
  and compensation falls by the employer premiums not passed through (those become profits). Net household cash gain
  = household premiums + OOP + pass-through + health-sector income change - new taxes, matching the ABM.
- The one-time fall in the health price level is NOT fed in. Lowering PCE prices would raise real income a second
  time on top of the premium savings. The bridge adds it to headline PCE afterwards.
- Monetary policy: inertial Taylor rule (LONGBASE default dmpintay=1). VAR-based expectations.
"""
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from pyfrbus.frbus import Frbus
from pyfrbus.load_data import load_data

FRBUS = Path(os.environ.get("M4A_FRBUS_DIR", Path(__file__).resolve().parents[1] / "frbus"))
MODEL = FRBUS / "pyfrbus" / "models" / "model.xml"
DATA = FRBUS / "pyfrbus" / "data" / "LONGBASE.TXT"

REPORT = {  # var: transform
    "xgdp": "pct", "xgdpt": "pct", "xgap2": "pp", "ecnia": "pct", "ebfi": "pct", "lur": "pp", "lurnat": "pp",
    "lfpr": "pp100", "leh": "lvl", "lhp": "pct", "picxfe": "pp", "picnia": "pp", "pcnia": "pct", "rff": "pp",
    "rg10": "pp", "gfsrpn": "gdp", "gfdbtn": "gdp", "gtn": "gdp", "tpn": "gdp", "gfintn": "gdp", "yhln": "pct",
    "xgdpn": "pct", "mfpt": "pct",
}


def coeff(name: str) -> float:
    x = MODEL.read_text(encoding="utf-8")
    m = re.search(r"<cf_name>\s*%s\s*</cf_name>\s*<cf_value>\s*([-0-9.eE]+)" % name, x)
    return float(m.group(1)) if m else float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shocks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--policy", choices=["intay", "fixed"], default="intay")
    a = ap.parse_args()

    sh = pd.read_csv(a.shocks)
    sh.index = pd.PeriodIndex(sh.period, freq="Q")
    start, end = sh.index[0], sh.index[-1]
    frbus = Frbus(str(MODEL))
    data = load_data(str(DATA))

    # exogenous fiscal policy: tax-rate trend fixed at its baseline path (no debt/surplus rule)
    data.loc[start:end, "dfpex"] = 1
    data.loc[start:end, "dfpdbt"] = 0
    data.loc[start:end, "dfpsrp"] = 0
    data.loc[start:end, "trptx"] = data.loc[start:end, "trpt"]
    with_adds = frbus.init_trac(start, end, data)
    if a.policy == "fixed":
        for sw in ("dmpintay", "dmptay", "dmptlr", "dmprr", "dmpalt"):
            if sw in with_adds.columns:
                with_adds.loc[start:end, sw] = 0
        with_adds.loc[start:end, "dmpex"] = 1
        with_adds.loc[start:end, "rfffix"] = with_adds.loc[start:end, "rff"]
        with_adds = frbus.init_trac(start, end, with_adds)
    base = frbus.solve(start, end, with_adds)

    s = with_adds.copy()
    w = slice(start, end)
    gdpn = base.loc[w, "xgdpn"]
    s.loc[w, "gtn_aerr"] += sh.net_outlays_pct.values / 100 * gdpn.values
    s.loc[w, "trptx"] += sh.taxes_pct.values / 100 * gdpn.values / (base.loc[w, "ypn"] - base.loc[w, "gtn"]).values
    # national-income labor compensation: the identity for corporate profits (ynicpn = ynin - yniln - ...) then
    # moves the employer's retained premium savings into profits (taxed via tcin, paid out via dividends)
    s.loc[w, "yniln_aerr"] -= sh.comp_loss_pct.values / 100 * gdpn.values
    dh = np.diff(np.r_[0.0, sh.hours_pct.values]) / 100
    s.loc[w, "qlfpr_aerr"] += base.loc[w, "qlfpr"].values * dh
    s.loc[w, "lfpr_aerr"] += base.loc[w, "lfpr"].values * dh
    bshare = (base.loc[w, "xb"] / base.loc[w, "xgdp"]).values
    dtfp = np.diff(np.r_[0.0, sh.realloc_pct.values / bshare]) / 100     # log points of business MFP
    s.loc[w, "mfpt_aerr"] += dtfp
    sim = frbus.solve(start, end, s)

    out = pd.DataFrame(index=sh.index)
    for v, tr in REPORT.items():
        if v not in sim.columns:
            continue
        b, x = base.loc[w, v], sim.loc[w, v]
        out[v] = {"pct": 100 * (x / b - 1), "pp": x - b, "pp100": 100 * (x - b), "lvl": x - b,
                  "gdp": 100 * (x - b) / base.loc[w, "xgdpn"]}[tr]
    out["xgdpn_base"] = base.loc[w, "xgdpn"]
    out["lur_base"] = base.loc[w, "lur"]
    out["rff_base"] = base.loc[w, "rff"]
    out.attrs = {}
    out.index.name = "period"
    out.to_csv(a.out)
    print(f"wrote {a.out}; xbt labor coeff {coeff('y_xbt_1')}")


if __name__ == "__main__":
    main()
