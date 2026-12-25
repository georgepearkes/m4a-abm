"""ABM <-> FRB/US soft link.

Pass 1: run the ABM with the internal closure. Its supply-side pieces (hours, reallocation potential) and fiscal
and household flows become FRB/US shocks (frbus_side/run_m4a_shock.py, run in the separate frbus venv,
which needs pandas<3).
Pass k>1: rerun the ABM with closure='frbus'. FRB/US's cyclical unemployment drives the displaced workers'
re-employment hazard. Re-export the shocks and re-solve FRB/US. Two passes converge (the feedback is weak).
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..calibrate import Base
from ..config import ROOT, Config

# FRB/US is not part of this repository: see docs/FRBUS_SETUP.md. Looked for in M4A_FRBUS_DIR, then frbus/
# here, then frbus/ next to this repository; its Python in M4A_FRBUS_PYTHON, then <folder>/.venv, then ~/.venvs/frbus.
_DIRS = [ROOT / "frbus", ROOT.parent / "frbus"]
FRBUS_DIR = Path(os.environ.get("M4A_FRBUS_DIR") or next((d for d in _DIRS if (d / "pyfrbus").exists()), _DIRS[0])).resolve()
_BIN = "Scripts/python.exe" if os.name == "nt" else "bin/python"
_PYS = [FRBUS_DIR / ".venv" / _BIN, Path.home() / ".venvs" / "frbus" / _BIN]
FRBUS_PY = Path(os.environ.get("M4A_FRBUS_PYTHON") or next((p for p in _PYS if p.exists()), _PYS[0]))
SCRIPT = ROOT / "frbus_side" / "run_m4a_shock.py"


def export_shocks(q: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    gdp = q.gdp
    net_outlays = (q.sp_benefits + q.sp_admin + q.worker_assistance + q.transition_fund
                   - q.fed_existing - q.state_moe + q.fc_outlay)
    periods = [f"{y}Q{qq}" for y, qq in zip(q.year, q.quarter)]
    return pd.DataFrame({
        "period": periods,
        "net_outlays_pct": 100 * net_outlays / gdp,
        "taxes_pct": 100 * (q.taxes - q.payroll_tax_base_loss) / gdp,   # net of the income/payroll tax lost on lower wages
        "comp_loss_pct": 100 * (q.employer_saved - q.wage_passthrough) / gdp,
        "hours_pct": q.mac_hours_pct + q.mac_care_hours_pct,
        "realloc_pct": q.mac_potential_realloc_pct,
    })


def run_frbus(shocks: pd.DataFrame, policy: str = "intay") -> pd.DataFrame:
    if not (FRBUS_PY.exists() and (FRBUS_DIR / "pyfrbus").exists()):
        raise FileNotFoundError(f"FRB/US not found (python: {FRBUS_PY}, model folder: {FRBUS_DIR / 'pyfrbus'}). "
                                "See docs/FRBUS_SETUP.md, or run without the FRB/US step.")
    with tempfile.TemporaryDirectory() as d:
        si, so = Path(d) / "shocks.csv", Path(d) / "paths.csv"
        shocks.to_csv(si, index=False)
        res = subprocess.run([str(FRBUS_PY), str(SCRIPT), "--shocks", str(si), "--out", str(so), "--policy", policy],
                             capture_output=True, text=True, env={**os.environ, "M4A_FRBUS_DIR": str(FRBUS_DIR)})
        if res.returncode != 0:
            raise RuntimeError(f"FRB/US run failed:\n{res.stdout[-2000:]}\n{res.stderr[-4000:]}")
        return pd.read_csv(so)


def run_linked(cfg: Config, base: Base, passes: int = 2, policy: str = "intay"):
    """Returns (result of the final ABM pass, FRB/US paths, internal-closure result)."""
    from ..simulation import run
    c0 = cfg.copy()
    c0.macro.closure = "internal"
    r_int = run(c0, base)
    paths = run_frbus(export_shocks(r_int.q, cfg), policy)
    r = r_int
    for _ in range(passes - 1):
        c = cfg.copy()
        c.macro.closure = "frbus"
        r = run(c, base, macro_paths=paths)
        paths = run_frbus(export_shocks(r.q, cfg), policy)
    return r, paths, r_int


def compare(r_int, paths: pd.DataFrame, r_frbus=None) -> pd.DataFrame:
    """Annual side-by-side of the two closures (deviations from baseline)."""
    q = r_int.q
    yr = q.groupby("year").mean(numeric_only=True)
    p = paths.copy()
    p["year"] = p.period.str[:4].astype(int)
    py = p.groupby("year").mean(numeric_only=True)
    # headline PCE: FRB/US core path plus the health price level shift (kept out of FRB/US, see run_m4a_shock.py)
    hp = q.groupby("year").mac_headline_infl_pp.mean() - q.groupby("year").mac_core_infl_pp.mean()
    rows = {
        ("Real GDP, %", "internal"): yr.mac_gdp_pct, ("Real GDP, %", "FRB/US"): py.xgdp,
        ("Potential GDP, %", "internal"): yr.mac_potential_pct, ("Potential GDP, %", "FRB/US"): py.xgdpt,
        ("Unemployment rate, pp", "internal"): yr.mac_du_total,
        ("Unemployment rate, pp", "FRB/US (+ABM displaced)"): py.lur + yr.mac_du_structural,
        ("Core PCE inflation, pp", "internal"): yr.mac_core_infl_pp, ("Core PCE inflation, pp", "FRB/US"): py.picxfe,
        ("Headline PCE inflation, pp", "internal"): yr.mac_headline_infl_pp,
        ("Headline PCE inflation, pp", "FRB/US"): py.picnia + hp,
        ("Fed funds rate, pp", "internal"): yr.mac_ffr_pp, ("Fed funds rate, pp", "FRB/US"): py.rff,
        ("Real consumption, %", "FRB/US"): py.ecnia, ("Business investment, %", "FRB/US"): py.ebfi,
        ("Federal deficit, % GDP", "internal"): 100 * yr.mac_deficit_total / yr.gdp,
        ("Federal deficit, % GDP", "FRB/US"): -py.gfsrpn,
        ("Federal debt, % GDP", "internal"): 100 * q.groupby("year").mac_debt.last() / yr.gdp,
        ("Federal debt, % GDP", "FRB/US"): p.groupby("year").gfdbtn.last(),
    }
    df = pd.DataFrame(rows).T
    df.index = pd.MultiIndex.from_tuples(df.index, names=["variable", "closure"])
    return df
