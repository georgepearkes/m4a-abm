"""Hospital-agent loader: CMS HCRIS cost reports (form CMS-2552-10) -> data/processed/hospitals.parquet.

Run from the project root:  python -m m4a.data.hcris
Worksheet/line/column map and caveats: docs/data_notes_hcris.md
"""
from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "hcris"
OUT = ROOT / "data" / "processed" / "hospitals.parquet"
FYS = [2023, 2022]  # try newest first; CMS "FY" file = cost reports with FY beginning in federal FY
URL = "https://downloads.cms.gov/FILES/HCRIS/HOSP10FY{fy}.ZIP"
UA = "Mozilla/5.0 (compatible; research-data-loader)"

# (worksheet, line, column) -> name.  NMRC file.
NMRC = {
    ("S300001", "01400", "00200"): "beds",             # S-3 Pt I line 14 col 2: total beds
    ("S300001", "01400", "00600"): "medicare_days",    # col 6: Title XVIII days
    ("S300001", "01400", "00700"): "medicaid_days",    # col 7: Title XIX days
    ("S300001", "01400", "00800"): "total_days",       # col 8: total all-patient days
    ("S300001", "00200", "00600"): "medicare_hmo_days",  # line 2 col 6: Medicare managed-care (MA) days
    ("S300001", "00200", "00700"): "medicaid_hmo_days",  # line 2 col 7: Medicaid managed-care days
    ("S300001", "01400", "00900"): "fte_interns",      # col 9: interns & residents FTE
    ("S300001", "01400", "01000"): "fte_total",        # col 10: employees on payroll FTE
    ("G300000", "00100", "00100"): "gross_patient_rev",
    ("G300000", "00300", "00100"): "net_patient_revenue",       # G-3 line 3
    ("G300000", "00400", "00100"): "total_operating_expense",   # G-3 line 4
    ("G300000", "02500", "00100"): "other_income",              # G-3 line 25
    ("G300000", "02800", "00100"): "other_expense",             # G-3 line 28
    ("G300000", "02900", "00100"): "net_income",                # G-3 line 29
    ("S100001", "00100", "00100"): "s10_ccr",                   # S-10 line 1 cost-to-charge
    ("S100001", "02300", "00300"): "charity_cost",              # S-10 line 23 col 3
    ("S100001", "02900", "00100"): "bad_debt_cost",             # S-10 line 29
    ("S100001", "03000", "00100"): "uncompensated_care",        # S-10 line 30
    ("S100001", "03100", "00100"): "uncomp_incl_shortfall",     # S-10 line 31
    ("A000000", "00500", "00100"): "ag_salaries",               # Wkst A line 5 col 1
    ("A000000", "11800", "00100"): "total_salaries",            # Wkst A line 118 col 1
}
# ALPHA file: S-2 Part I
ALPHA = {("S200001", "00200", "00200"): "state"}
RURAL_KEY = ("S200001", "02600", "00100")  # NMRC: 1 urban, 2 rural

NE = "CT ME MA NH RI VT NJ NY PA".split()
MW = "IL IN MI OH WI IA KS MN MO NE ND SD".split()
SOUTH = "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX".split()
WEST = "AZ CO ID MT NV NM UT WY AK CA HI OR WA".split()
REGION = {**{s: 1 for s in NE}, **{s: 2 for s in MW}, **{s: 3 for s in SOUTH}, **{s: 4 for s in WEST}}
# RPT PRVDR_CTRL_TYPE_CD: 1-2 voluntary nonprofit, 3-6 proprietary, 7-13 governmental
OWN = {**{str(i): "nonprofit" for i in (1, 2)}, **{str(i): "forprofit" for i in (3, 4, 5, 6)},
       **{str(i): "government" for i in range(7, 14)}}
RPT_COLS = ["rec", "ctrl", "prvdr", "npi", "stus", "bgn", "end", "proc", "initl", "last", "trn", "fi",
            "vndr", "ficre", "util", "npr", "spec", "rcpt"]


def _download(fy: int, force: bool) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    p = RAW / f"HOSP10FY{fy}.ZIP"
    if p.exists() and not force:
        return p
    req = urllib.request.Request(URL.format(fy=fy), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(p, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    return p


def _scan(z: zipfile.ZipFile, name: str, keys: dict, chunk=2_000_000) -> pd.DataFrame:
    """Stream a headerless HCRIS NMRC/ALPHA csv and keep only the wanted (ws,line,col) cells."""
    wanted = {k[0] for k in keys}
    out = []
    for ch in pd.read_csv(z.open(name), header=None, dtype=str, names=["rec", "ws", "line", "col", "val"],
                          chunksize=chunk, keep_default_na=False):
        ch = ch[ch.ws.isin(wanted)]
        k = list(zip(ch.ws, ch.line, ch.col))
        ch = ch[[x in keys for x in k]].copy()
        ch["name"] = [keys[x] for x in zip(ch.ws, ch.line, ch.col)]
        out.append(ch[["rec", "name", "val"]])
    d = pd.concat(out)
    return d.drop_duplicates(["rec", "name"], keep="last").pivot(index="rec", columns="name", values="val")


def _extract(zip_path: Path, fy: int) -> tuple[pd.DataFrame, dict]:
    stats: dict = {}
    z = zipfile.ZipFile(zip_path)
    rpt = pd.read_csv(z.open(f"HOSP10_{fy}_rpt.csv"), header=None, dtype=str, names=RPT_COLS)
    rpt["bgn"] = pd.to_datetime(rpt.bgn, format="%m/%d/%Y")
    rpt["end"] = pd.to_datetime(rpt.end, format="%m/%d/%Y")
    rpt["days"] = (rpt.end - rpt.bgn).dt.days + 1
    stats["reports_in_file"] = len(rpt)
    stats["providers_in_file"] = rpt.prvdr.nunique()

    ccn = pd.to_numeric(rpt.prvdr.str[2:6], errors="coerce")
    rpt["cah"] = ccn.between(1300, 1399)
    stac = ccn.between(1, 879)
    rpt = rpt[stac | rpt.cah]
    stats["after_type_filter_stac_or_cah"] = len(rpt)
    rpt = rpt[rpt.days.between(350, 380)]
    stats["after_full_year_filter"] = len(rpt)
    n0 = len(rpt)
    rpt = rpt.sort_values(["prvdr", "end", "rec"]).drop_duplicates("prvdr", keep="last")
    stats["dropped_older_duplicate_reports"] = n0 - len(rpt)
    stats["providers_after_dedupe"] = len(rpt)

    nm = _scan(z, f"HOSP10_{fy}_nmrc.csv", {**NMRC, RURAL_KEY: "rural_code"})
    al = _scan(z, f"HOSP10_{fy}_alpha.csv", ALPHA)
    df = rpt.set_index("rec").join(nm, how="left").join(al, how="left")
    df["fy"] = fy
    return df.reset_index(), stats


def _clean(df: pd.DataFrame, stats: dict) -> pd.DataFrame:
    num = list(NMRC.values()) + ["rural_code"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # non-US / unknown state
    bad = ~df.state.isin(REGION.keys())
    stats["drop_non_state_or_missing_state"] = int(bad.sum())
    df = df[~bad].copy()
    m = df.rural_code.isna()
    stats["drop_missing_urban_rural"] = int(m.sum())
    df = df[~m]
    m = ~(df.net_patient_revenue > 0)
    stats["drop_nonpositive_or_missing_NPR"] = int(m.sum())
    df = df[~m]
    m = ~(df.total_operating_expense > 0)
    stats["drop_nonpositive_or_missing_opex"] = int(m.sum())
    df = df[~m]
    m = ~((df.total_days > 0) & (df.beds > 0))
    stats["drop_missing_beds_or_days"] = int(m.sum())
    df = df[~m]
    df["operating_margin"] = (df.net_patient_revenue - df.total_operating_expense) / df.net_patient_revenue
    m = df.operating_margin.abs() > 1.0
    stats["drop_op_margin_outside_pm100pct"] = int(m.sum())
    df = df[~m]
    for c in ("medicare_days", "medicaid_days", "medicare_hmo_days", "medicaid_hmo_days"):
        df[c] = df[c].fillna(0)
    df = df.rename(columns={"medicare_days": "medicare_days_ffs", "medicaid_days": "medicaid_days_ffs"})
    # Managed-care (line 2) days are additive to line-14 Title XVIII/XIX days in most reports; where adding them
    # would exceed total days they must already be included, so fall back to the line-14 figure alone.
    add_ok = (df.medicare_days_ffs + df.medicaid_days_ffs + df.medicare_hmo_days + df.medicaid_hmo_days) <= df.total_days
    stats["hmo_days_treated_as_included_(fallback)"] = int((~add_ok & ((df.medicare_hmo_days + df.medicaid_hmo_days) > 0)).sum())
    df["medicare_days"] = df.medicare_days_ffs + df.medicare_hmo_days.where(add_ok, 0)
    df["medicaid_days"] = df.medicaid_days_ffs + df.medicaid_hmo_days.where(add_ok, 0)
    df["medicare_share_days"] = df.medicare_days / df.total_days
    df["medicaid_share_days"] = df.medicaid_days / df.total_days
    m = (df.medicare_share_days + df.medicaid_share_days) > 1.0
    stats["drop_payer_days_exceed_total"] = int(m.sum())
    df = df[~m]
    df["other_share_days"] = 1 - df.medicare_share_days - df.medicaid_share_days
    df["total_margin"] = df.net_income / (df.net_patient_revenue + df.other_income)
    unc = df.uncompensated_care.copy()
    unc = unc.fillna(df.charity_cost.fillna(0) + df.bad_debt_cost.fillna(0))
    df["uncompensated_care"] = unc.where(unc >= 0)
    # admin FTE proxy: A&G salary share of total salaries applied to payroll FTEs
    share = (df.ag_salaries / df.total_salaries).where((df.total_salaries > 0) & (df.ag_salaries >= 0))
    df["ag_salary_share"] = share.where(share.between(0, 0.6))
    df["fte_admin"] = df.fte_total * df.ag_salary_share  # PROXY
    df["fte_admin_is_proxy"] = True
    df["fte_total"] = df.fte_total.where(df.fte_total > 0)
    df["fte_interns"] = df.fte_interns.fillna(0)
    df["prvdr_num"] = df.prvdr
    df["fy_end"] = df.end
    df["region"] = df.state.map(REGION).astype(int)
    df["rural"] = df.rural_code == 2
    df["ownership"] = df.ctrl.map(OWN)
    df["synthetic"] = False
    cols = ["prvdr_num", "fy", "fy_end", "state", "region", "rural", "ownership", "cah", "beds", "total_days",
            "medicare_days", "medicaid_days", "medicare_days_ffs", "medicaid_days_ffs", "net_patient_revenue", "total_operating_expense",
            "operating_margin", "total_margin", "other_income", "fte_total", "fte_interns", "fte_admin",
            "fte_admin_is_proxy", "ag_salary_share", "uncompensated_care", "charity_cost", "bad_debt_cost",
            "medicare_share_days", "medicaid_share_days", "other_share_days", "synthetic"]
    return df[cols].sort_values("prvdr_num").reset_index(drop=True)


def _report(df: pd.DataFrame, stats: dict) -> None:
    print("---- HCRIS build stats ----")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print(f"hospitals: {len(df)}  (CAH: {int(df.cah.sum())})")
    npr = df.net_patient_revenue.sum() / 1e9
    print(f"total NPR: ${npr:,.0f}B; ratio to NHE hospital care (~$1,500B): {npr / 1500:.2f}")
    om = df.operating_margin
    print(f"operating margin median {om.median():.3f}, IQR {om.quantile(.25):.3f} .. {om.quantile(.75):.3f}")
    print(f"total margin median {df.total_margin.median():.3f}")
    print(f"day shares (aggregate): Medicare {df.medicare_days.sum() / df.total_days.sum():.3f}, "
          f"Medicaid {df.medicaid_days.sum() / df.total_days.sum():.3f}; "
          f"hospital-median Medicare {df.medicare_share_days.median():.3f}, Medicaid {df.medicaid_share_days.median():.3f}")
    print("by ownership:\n", df.groupby("ownership").agg(n=("beds", "size"), npr_bn=("net_patient_revenue", lambda s: s.sum() / 1e9)).round(1))
    print("by rural:\n", df.groupby("rural").size())
    print(f"FTE total sum {df.fte_total.sum():,.0f}; admin-proxy FTE sum {df.fte_admin.sum():,.0f} "
          f"({df.fte_admin.sum() / df.fte_total[df.fte_admin.notna()].sum():.3f} of FTEs where derived); "
          f"admin FTE non-null {int(df.fte_admin.notna().sum())}")
    print(f"uncompensated care total ${df.uncompensated_care.sum() / 1e9:.1f}B")


def build(force: bool = False) -> Path:
    if OUT.exists() and not force:
        return OUT
    frames, allstats, last_err = [], {}, None
    for i, fy in enumerate(FYS):
        try:
            d, st = _extract(_download(fy, force), fy)
        except Exception as e:  # pragma: no cover
            last_err = e
            print(f"FY{fy} failed: {e}", file=sys.stderr)
            continue
        frames.append(d)
        allstats.update({f"FY{fy}_{k}": v for k, v in st.items()})
    if not frames:
        raise RuntimeError(f"HCRIS download/parse failed for all FYs: {last_err}")
    df = pd.concat(frames, ignore_index=True)
    n0 = len(df)
    df = df.sort_values(["prvdr", "end", "rec"]).drop_duplicates("prvdr", keep="last")
    allstats["older_FY_reports_superseded_by_newer"] = n0 - len(df)
    allstats["fallback_rows_from_older_FY"] = int((df.fy < max(FYS)).sum())
    out = _clean(df, allstats)
    stats = allstats
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    _report(out, stats)
    return OUT


if __name__ == "__main__":
    print(build(force="--force" in sys.argv))
