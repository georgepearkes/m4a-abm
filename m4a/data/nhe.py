"""CMS National Health Expenditure Accounts loader.

Outputs (data/processed/): nhe.parquet, nhe_sponsor.parquet, nhe_macro.parquet,
nhe_phi_sponsor.parquet (Table 05-6: private insurance premiums by payer),
nhe_public_sponsor.parquet (Tables 05-3/4/5: Medicaid federal/state split, Medicare premiums).
See SCHEMA.md for the contract and docs/data_notes_nhe_bls.md for mapping notes.

Sources (all cms.gov, public):
  hist matrix : national-health-expenditures-type-service-source-funds-cy-1960-2025.zip (NHE2025.csv)
  proj matrix : nhe-historical-projections-data.zip (NHE60-34.csv; only years after last hist year used)
  sponsor     : nhe-tables.zip (Table 05) + nhe-projections-tables.zip (Table16)
  macro       : nhe-summary-including-share-gdp-cy-1960-2025.zip (GDP, population),
                nhe-projections-tables.zip (Table01 GDP, population)
"""
from __future__ import annotations

import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "nhe"
OUT = ROOT / "data" / "processed"
BASE = "https://www.cms.gov/files/zip/"
UA = "Mozilla/5.0 research-script"
ZIPS = [
    "national-health-expenditures-type-service-source-funds-cy-1960-2025",
    "nhe-historical-projections-data",
    "nhe-tables",
    "nhe-projections-tables",
    "nhe-summary-including-share-gdp-cy-1960-2025",
]
HIST_CSV = RAW / ZIPS[0] / "NHE2025.csv"
PROJ_CSV = RAW / ZIPS[1] / "NHE60-34.csv"
SUMMARY_CSV = RAW / ZIPS[4] / "NHE25_Summary.csv"
SPONSOR_HIST = RAW / "nhe-tables" / "Table 05 National Health Expenditures by Type of Sponsor.xlsx"
SPONSOR_PROJ = RAW / "nhe-projections-tables" / (
    "Table16 National Health Expenditure Amounts and Average Annual Growth "
    "From Previous Year Shown By Type of Sponsor.xlsx")
MACRO_PROJ = RAW / "nhe-projections-tables" / "Table01 National Health Expenditures and Selected Economic Indicators.xlsx"

PAYERS = ["oop", "phi", "medicare", "medicaid", "chip", "dod", "va", "other_public", "other_third_party"]

# --- historical-file mapping -------------------------------------------------
HIST_BLOCKS = {
    "Total Hospital Expenditures": "hospital",
    "Total Physician and Clinical Expenditures": "physician_clinical",
    "Total Dental Services Expenditures": "dental",
    "Total Other Professional Services Expenditures": "other_professional",
    "Total Home Health Care Expenditures": "home_health",
    "Other Non-Durable Medical Products Expenditures": "other_nondurable",
    "Total Prescription Drug Expenditures": "rx",
    "Total Durable Medical Equipment Expenditures": "dme",
    "Total Nursing Care Facilities and Continuing Care Retirement Communities": "nursing_ccrc",
    "Total Other Health, Residential, and Personal Care Expenditures": "other_hpc",
    "State and Local  Administration Expenditures": "govt_admin",
    "Federal Administration Expenditures": "govt_admin",
    "Non-Medical Insurance Expenditures": "net_cost_insurance",
}
HIST_PAYER = {
    "Out of pocket": "oop",
    "Private Health Insurance": "phi",
    "Medicare": "medicare",
    "Medicaid (Title XIX)": "medicaid",
    "CHIP (Title XIX and Title XXI)": "chip",
    "Department of Defense": "dod",
    "Department of Veterans Affairs": "va",
    "Worksite Health Care": "other_third_party",
    "Other Private Revenues": "other_third_party",
    "Indian Health Services": "other_third_party",
    "Workers' Compensation": "other_third_party",
    "General Assistance": "other_public",
    "Maternal/Child Health": "other_public",
    "Vocational Rehabilitation": "other_public",
    "Other Federal Programs*": "other_public",
    "SAMHSA": "other_public",
    "Other State and Local Programs**": "other_public",
    "School Health": "other_public",
}
# --- projection-file mapping ---------------------------------------------------
PROJ_BLOCKS = {
    "Hospital Expenditures": "hospital",
    "Physician and Clinical Expenditures": "physician_clinical",
    "Dental Services Expenditures": "dental",
    "Other Professional Services Expenditures": "other_professional",
    "Home Health Care Expenditures": "home_health",
    "Other Non-Durable Medical Products Expenditures": "other_nondurable",
    "Prescription Drug Expenditures": "rx",
    "Durable Medical Equipment Expenditures": "dme",
    "Nursing Care Facilities and Continuing Care Retirement Communities": "nursing_ccrc",
    "Other Health, Residential, and Personal Care Expenditures": "other_hpc",
    "Government Administration Expenditures": "govt_admin",
    "Nonmedical Insurance Expenditures": "net_cost_insurance",
}
PROJ_PAYER = {
    "Out of pocket": "oop",
    "Private Health Insurance": "phi",
    "Medicare": "medicare",
    "Medicaid (Title XIX)": "medicaid",
    "Other Health Insurance": "_ohi",          # CHIP + DoD + VA, split by last-hist shares
    "Other Third Party Payers and Programs": "_otp",  # other_third_party + other_public, split likewise
}
INVEST_PRIVATE = {"Private"}
INVEST_GOVT = {"Federal Govt", "State and Local Govt", "Federal Gov't", "State and Local Gov't"}


# ------------------------------------------------------------------ download
def _download():
    RAW.mkdir(parents=True, exist_ok=True)
    for z in ZIPS:
        d = RAW / z
        if d.exists() and any(d.iterdir()):
            continue
        zp = RAW / f"{z}.zip"
        if not zp.exists():
            req = urllib.request.Request(BASE + z + ".zip", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, open(zp, "wb") as f:
                f.write(r.read())
        with zipfile.ZipFile(zp) as zf:
            zf.extractall(d)


def _num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(), errors="coerce")


# ------------------------------------------------------------------ matrix
def _parse_hist() -> pd.DataFrame:
    d = pd.read_csv(HIST_CSV, header=None, dtype=str, encoding="cp1252")
    years = [int(y) for y in d.iloc[1, 1:].dropna()]
    vals = d.iloc[:, 1:1 + len(years)].apply(_num)
    vals.columns = years
    rows, block = [], None
    for i in range(2, len(d)):
        lab = d.iloc[i, 0]
        if not isinstance(lab, str) or lab.startswith(("*", "NOTE", "SOURCE")):
            continue
        indent = len(lab) - len(lab.lstrip(" "))
        s = lab.strip()
        if indent == 0:
            block = s
            continue
        v = vals.iloc[i].fillna(0.0)
        if block in HIST_BLOCKS and indent < 20 and s in HIST_PAYER:
            rows.append((HIST_BLOCKS[block], HIST_PAYER[s], v))
        elif block == "Public Health Activity" and s in ("Federal Funds", "State/Local Funds"):
            rows.append(("public_health", "other_public", v))
        elif block == "Research" and indent == 5 and s in ("Private", "Federal Gov't", "State and Local Gov't"):
            rows.append(("investment", "other_third_party" if s == "Private" else "other_public", v))
        elif block == "Total Structures and Equipment" and indent == 5 and s in (
                "Private", "Federal Gov't", "State and Local Gov't"):
            rows.append(("investment", "other_third_party" if s == "Private" else "other_public", v))
    recs = []
    for svc, pay, v in rows:
        for y, x in v.items():
            recs.append((int(y), svc, pay, x / 1000.0))
    df = pd.DataFrame(recs, columns=["year", "service", "payer", "value_bn"])
    df = df.groupby(["year", "service", "payer"], as_index=False)["value_bn"].sum()
    total = pd.Series(vals.iloc[2].values / 1000.0, index=years)  # 'Total National Health Expenditures'
    assert d.iloc[2, 0].strip().startswith("Total National Health"), d.iloc[2, 0]
    return df.assign(kind="hist"), total


def _parse_proj(last_hist: int, hist: pd.DataFrame) -> pd.DataFrame:
    d = pd.read_csv(PROJ_CSV, header=None, dtype=str, encoding="cp1252")
    years = [int(y) for y in d.iloc[2, 2:].dropna()]
    vals = d.iloc[:, 2:2 + len(years)].apply(_num)
    vals.columns = years
    rows = []
    for i in range(4, len(d)):
        blk, lab = d.iloc[i, 0], d.iloc[i, 1]
        if not isinstance(blk, str) or not isinstance(lab, str):
            continue
        s = lab.strip()
        v = vals.iloc[i] / 1000.0
        if blk in PROJ_BLOCKS and s in PROJ_PAYER:
            rows.append((PROJ_BLOCKS[blk], PROJ_PAYER[s], v))
        elif blk == "Public Health Activity Expenditures" and s in ("Federal Funds", "State/Local Funds"):
            rows.append(("public_health", "other_public", v))
        elif blk in ("Research Expenditures", "Structures Expenditures", "Equipment Expenditures") \
                and s in INVEST_PRIVATE | INVEST_GOVT:
            rows.append(("investment", "other_third_party" if s in INVEST_PRIVATE else "other_public", v))
    recs = [(int(y), svc, pay, x) for svc, pay, v in rows for y, x in v.items() if y > last_hist]
    p = pd.DataFrame(recs, columns=["year", "service", "payer", "value_bn"])
    p = p.groupby(["year", "service", "payer"], as_index=False)["value_bn"].sum()

    # split lumped payers using last-historical-year within-service shares
    h = hist[hist.year == last_hist]
    out = [p[~p.payer.isin(["_ohi", "_otp"])]]
    for tag, members in (("_ohi", ["chip", "dod", "va"]), ("_otp", ["other_third_party", "other_public"])):
        hs = h[h.payer.isin(members)].pivot_table(index="service", columns="payer", values="value_bn", aggfunc="sum")
        hs = hs.reindex(columns=members).fillna(0.0)
        overall = hs.sum() / hs.sum().sum()
        sh = hs.div(hs.sum(axis=1).replace(0, np.nan), axis=0)
        sh = sh.apply(lambda r: r if r.notna().all() else overall, axis=1)
        q = p[p.payer == tag]
        for m in members:
            x = q.copy()
            x["payer"] = m
            x["value_bn"] = x["value_bn"] * x["service"].map(sh[m]).fillna(overall[m])
            out.append(x)
    p = pd.concat(out, ignore_index=True)
    p = p.groupby(["year", "service", "payer"], as_index=False)["value_bn"].sum()
    tot_row = d.index[(d.iloc[:, 0] == "National Health Expenditures") & (d.iloc[:, 1].str.strip() == "Total Expenditures")][0]
    total = pd.Series(vals.iloc[tot_row].values / 1000.0, index=years)
    return p.assign(kind="proj"), total


def _build_nhe():
    hist, htot = _parse_hist()
    last = int(hist.year.max())
    proj, ptot = _parse_proj(last, hist)
    df = pd.concat([hist, proj], ignore_index=True)
    df["year"] = df["year"].astype("int64")
    df = df.sort_values(["year", "service", "payer"]).reset_index(drop=True)
    # residual check: matrix vs published NHE total
    tot = pd.concat([htot, ptot[ptot.index > last]])
    got = df.groupby("year")["value_bn"].sum()
    res = (got - tot.reindex(got.index)).dropna()
    print(f"[nhe] matrix vs NHE total, $bn residual: max|res|={res.abs().max():.3f} "
          f"(hist max {res[res.index <= last].abs().max():.3f}, proj max {res[res.index > last].abs().max():.3f}); "
          f"{last} residual {res.loc[last]:.3f}")
    return df, last, tot


# ------------------------------------------------------------------ sponsor
def _build_sponsor(last: int) -> pd.DataFrame:
    h = pd.read_excel(SPONSOR_HIST, header=None)
    yrs = h.iloc[1, 1:].astype(float).astype(int).tolist()
    lab = h.iloc[:, 0].astype(str).str.strip()
    hmap = {"Private Business": "private_business", "Household": "households", "Other Private": "other_private",
            "Federal": "federal", "State and Local": "state_local"}
    recs = []
    for i in range(3, 11):
        for k, v in hmap.items():
            if lab[i].startswith(k):
                for y, x in zip(yrs, h.iloc[i, 1:1 + len(yrs)]):
                    recs.append((y, v, float(x), "hist"))
    p = pd.read_excel(SPONSOR_PROJ, header=None)
    py = [int(y) for y in p.iloc[2, 1:].astype(float)]
    pl = p.iloc[:, 0].astype(str).str.strip()
    pmap = {5: "private_business", 8: "households", 12: "other_private", 14: "federal", 20: "state_local"}
    assert pl[5].startswith("Private business") and pl[8] == "Household" and pl[12].startswith("Other private") \
        and pl[14].startswith("Federal") and pl[20].startswith("State and local"), "sponsor proj layout changed"
    for i, v in pmap.items():
        for y, x in zip(py, p.iloc[i, 1:1 + len(py)]):
            if y > last:
                recs.append((y, v, float(x), "proj"))
    df = pd.DataFrame(recs, columns=["year", "sponsor", "value_bn", "kind"])
    return df.sort_values(["year", "sponsor"]).reset_index(drop=True)


PHI_SPONSOR_ROWS = {   # Table 5-6 row label prefix -> key
    "Private Business Contribution to Employer-Sponsored": "employer_private",
    "Household Contribution to Employer-Sponsored": "household_esi",
    "Household Contribution to Direct Purchase": "household_direct",
    "Federal Government Contribution to Employer-Sponsored": "employer_federal",
    "Marketplace Tax Credits and Subsidies": "marketplace_subsidies",
    "Other Federal": "other_federal",
    "State and Local Government Contribution to Employer-Sponsored": "employer_state_local",
    "Other State and Local": "other_state_local",
}


def _build_phi_sponsor() -> pd.DataFrame:
    """Private health insurance spending by who pays the premium (Table 5-6, $bn levels), all historical years."""
    h = pd.read_excel(SPONSOR_HIST.with_name("Table 05-6 Private Health Insurance by Sponsor.xlsx"), header=None)
    hdr = next(i for i in range(5) if pd.to_numeric(h.iloc[i, 1:], errors="coerce").notna().sum() > 30)
    years = h.iloc[hdr, 1:].astype(float).astype(int).tolist()
    lab = [" ".join(str(x).split()) for x in h.iloc[:, 0]]
    recs, seen = [], {}
    for i in range(hdr + 1, len(h)):
        k = next((v for pre, v in PHI_SPONSOR_ROWS.items() if lab[i].startswith(pre)), None)
        if lab[i] == "Private Health Insurance":
            k = "total"
        if k and k not in seen:                       # levels come first; growth rates and shares repeat the labels
            seen[k] = h.iloc[i, 1:1 + len(years)].astype(float).values
    missing = set(PHI_SPONSOR_ROWS.values()) | {"total"}
    assert set(seen) == missing, f"Table 5-6 layout changed: {missing - set(seen)}"
    gap = abs(sum(v for k, v in seen.items() if k != "total") - seen["total"]).max()
    assert gap < 0.5, f"Table 5-6 parts miss the total by ${gap:.1f}bn"
    for k, v in seen.items():
        recs += [(y, k, float(x)) for y, x in zip(years, v)]
    return pd.DataFrame(recs, columns=["year", "source", "value_bn"])


PUBLIC_SPONSOR_ROWS = [   # (table file, row label prefix, key)
    ("Table 05-3 Federal Government Sponsor Expenditures", "Federal Portion of Medicaid Payments", "medicaid_federal"),
    ("Table 05-4 State and Local Government Sponsor Expenditures", "State Portion of Medicaid Payments", "medicaid_state"),
    ("Table 05-5 Medicare Spending by Sponsor", "Medicare", "medicare_total"),
    ("Table 05-5 Medicare Spending by Sponsor", "Premiums Paid by Individuals to Medicare Supplementary",
     "medicare_household_premiums"),
]


def _build_public_sponsor() -> pd.DataFrame:
    """Who finances Medicaid and Medicare (Tables 5-3, 5-4, 5-5, $bn levels), all historical years."""
    recs = []
    for table, prefix, key in PUBLIC_SPONSOR_ROWS:
        h = pd.read_excel(SPONSOR_HIST.with_name(table + ".xlsx"), header=None)
        hdr = next(i for i in range(5) if pd.to_numeric(h.iloc[i, 1:], errors="coerce").notna().sum() > 30)
        years = h.iloc[hdr, 1:].astype(float).astype(int).tolist()
        lab = [" ".join(str(x).split()) for x in h.iloc[:, 0]]
        i = next(i for i in range(hdr + 1, len(h)) if lab[i].startswith(prefix))      # first match = levels block
        recs += [(y, key, float(x)) for y, x in zip(years, h.iloc[i, 1:1 + len(years)])]
    return pd.DataFrame(recs, columns=["year", "source", "value_bn"])


# ------------------------------------------------------------------ macro
def _build_macro(tot: pd.Series, last: int) -> pd.DataFrame:
    s = pd.read_csv(SUMMARY_CSV, header=None, dtype=str, encoding="cp1252")
    years = pd.to_numeric(s.iloc[1, 1:].astype(str).str.strip(), errors="coerce")
    ok = years.notna()
    yv = years[ok].astype(int).values
    def row(prefix):
        i = [j for j in range(len(s)) if str(s.iloc[j, 0]).startswith(prefix)][0]
        return pd.Series(_num(s.iloc[i, 1:][ok]).values, index=yv)
    gdp = row("Gross Domestic Product2  (Amount")
    pop = row("U.S. Population1 (Millions)")
    m = pd.DataFrame({"gdp_bn": gdp, "population_m": pop})
    m = m[m.index <= last]
    p = pd.read_excel(MACRO_PROJ, header=None)
    py = [int(y) for y in p.iloc[2, 1:].astype(float)]
    pl = p.iloc[:, 0].astype(str).str.strip()
    gi = pl[pl == "Gross Domestic Product"].index[0]
    pi_ = pl[pl == "U.S. Population1"].index[0]
    pm = pd.DataFrame({"gdp_bn": p.iloc[gi, 1:1 + len(py)].astype(float).values,
                       "population_m": p.iloc[pi_, 1:1 + len(py)].astype(float).values}, index=py)
    m = pd.concat([m, pm[pm.index > last]])
    m.index.name = "year"
    m = m.reset_index()
    m["nhe_total_bn"] = m["year"].map(tot)
    return m[["year", "gdp_bn", "nhe_total_bn", "population_m"]].sort_values("year").reset_index(drop=True)


# ------------------------------------------------------------------ build
def build(force: bool = False) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "nhe.parquet"
    outs = [target, OUT / "nhe_sponsor.parquet", OUT / "nhe_macro.parquet", OUT / "nhe_phi_sponsor.parquet",
            OUT / "nhe_public_sponsor.parquet"]
    if not force and all(o.exists() for o in outs):
        return target
    if force:
        for z in ZIPS:
            import shutil
            shutil.rmtree(RAW / z, ignore_errors=True)
            (RAW / f"{z}.zip").unlink(missing_ok=True)
    _download()
    df, last, tot = _build_nhe()
    df.to_parquet(target, index=False)
    sp = _build_sponsor(last)
    sp.to_parquet(outs[1], index=False)
    mac = _build_macro(tot, last)
    mac.to_parquet(outs[2], index=False)
    _build_phi_sponsor().to_parquet(outs[3], index=False)
    _build_public_sponsor().to_parquet(outs[4], index=False)

    # summaries
    b = df[df.year == last]
    print(f"[nhe] base year {last}: total ${b.value_bn.sum():,.1f}bn; years {df.year.min()}-{df.year.max()} "
          f"(proj from {last + 1})")
    print("[nhe] by payer:\n", b.groupby("payer").value_bn.sum().round(1).sort_values(ascending=False).to_string())
    print("[nhe] by service:\n", b.groupby("service").value_bn.sum().round(1).sort_values(ascending=False).to_string())
    sb = sp[sp.year == last]
    print(f"[nhe] sponsor {last} total {sb.value_bn.sum():,.1f} vs matrix {b.value_bn.sum():,.1f}")
    return target


if __name__ == "__main__":
    print(build(force=False))
