"""MEPS Household Component Full-Year Consolidated loader -> data/processed/meps_persons.parquet.

Run:  python -m m4a.data.meps   (from the project root)
See docs/data_notes_meps.md for the variable mapping and precedence rules.
"""
from __future__ import annotations

import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "meps"
OUT = ROOT / "data" / "processed" / "meps_persons.parquet"

# Newest first: (HC file number, data year). Extend when AHRQ releases a newer FYC file.
CANDIDATES = [(256, 2024), (251, 2023), (243, 2022)]
URL = "https://meps.ahrq.gov/mepsweb/data_files/pufs/h{n}/h{n}dta.zip"
UA = "Mozilla/5.0 (compatible; research-data-loader)"

SERVICES = ["hospital", "physician_clinical", "other_professional", "dental",
            "home_health", "rx", "dme_other"]
PAYERS = ["oop", "phi", "medicare", "medicaid", "other_public", "other_third_party"]

# MEPS source-of-payment suffix -> payer code. TRI/VA are folded into other_public and also
# kept as memo columns (exp_<svc>_dod, exp_<svc>_va).
SRC = {"SLF": "oop", "PRV": "phi", "MCR": "medicare", "MCD": "medicaid",
       "OFD": "other_public", "STL": "other_public", "TRI": "other_public", "VA": "other_public",
       "WCP": "other_third_party", "OSR": "other_third_party"}
MONTHS = ["JA", "FE", "MA", "AP", "MY", "JU", "JL", "AU", "SE", "OC", "NO", "DE"]


def _download(n: int, force: bool) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dta = RAW_DIR / f"h{n}.dta"
    if dta.exists() and not force:
        return dta
    req = urllib.request.Request(URL.format(n=n), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        blob = r.read()
    zpath = RAW_DIR / f"h{n}dta.zip"
    zpath.write_bytes(blob)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        member = next(m for m in z.namelist() if m.lower().endswith(".dta"))
        dta.write_bytes(z.read(member))
    return dta


def _get_raw(force: bool) -> tuple[Path, int, int]:
    last = None
    for n, yr in CANDIDATES:
        try:
            return _download(n, force), n, yr
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"Could not download any MEPS FYC file ({last}). Fetch by hand from "
                       f"https://meps.ahrq.gov/mepsweb/data_stats/download_data_files.jsp into {RAW_DIR}")


def _first_valid(d: pd.DataFrame, cols: list[str], positive: bool = True) -> pd.Series:
    """Latest round's value that is a valid (>0 or >=0) response; NaN otherwise."""
    out = pd.Series(np.nan, index=d.index)
    for c in cols:  # ordered latest round first
        v = d[c].astype(float)
        ok = (v > 0) if positive else (v >= 0)
        out = out.where(out.notna(), v.where(ok))
    return out


def _s(d: pd.DataFrame, c: str) -> pd.Series:
    """Dollar column, missing column -> 0, negative (inapplicable codes) -> 0."""
    if c not in d:
        return pd.Series(0.0, index=d.index)
    return d[c].astype(float).clip(lower=0)


def build(force: bool = False) -> Path:
    if OUT.exists() and not force:
        return OUT
    dta, n, yr = _get_raw(force)
    y = f"{yr % 100:02d}"
    d = pd.read_stata(dta, convert_categoricals=False)
    p = pd.DataFrame(index=d.index)

    # ---- identifiers, design, demographics
    p["dupersid"] = d["DUPERSID"].astype(str).str.strip()
    p["year"] = yr
    p["perwt"] = d[f"PERWT{y}F"].astype(float)
    p["varpsu"] = d["VARPSU"].astype(int)
    p["varstr"] = d["VARSTR"].astype(int)
    p["age"] = d[f"AGE{y}X"].astype(float).where(d[f"AGE{y}X"] >= 0)
    p["sex"] = d["SEX"].astype(int)
    p["region"] = d[f"REGION{y}"].where(d[f"REGION{y}"] > 0).fillna(d["REGION31"].where(d["REGION31"] > 0))
    p["famid"] = d["DUID"].astype(str).str.strip() + "_" + d["FAMIDYR"].astype(str).str.strip()
    p["faminc"] = d[f"FAMINC{y}"].astype(float)
    p["povcat"] = d[f"POVCAT{y}"].astype(int)
    p["povlev"] = d[f"POVLEV{y}"].astype(float)
    p["person_income"] = d[f"TTLP{y}X"].astype(float)
    p["wage_income"] = d[f"WAGEP{y}X"].astype(float)
    p["famsize"] = d[f"FAMSZE{y}"].astype(float).where(d[f"FAMSZE{y}"] > 0)

    # health status: latest round with a valid 1-5 answer
    p["health_status"] = _first_valid(d, ["RTHLTH53", "RTHLTH42", "RTHLTH31"])

    # ---- employment (latest round, imputed status: 1 employed, 2 job to return to, 34 not employed)
    est = _first_valid(d, ["EMPST53H", "EMPST42H", "EMPST31H"])
    p["employed"] = est.isin([1, 2]).where(est.notna())
    p["hourly_wage"] = _first_valid(d, ["HRWG53H", "HRWG42H", "HRWG31H"])
    nm = _first_valid(d, ["NMEMP53H", "NMEMP42H", "NMEMP31H"])
    p["n_employees"] = nm
    # 1: <10, 2: 10-49, 3: 50-99, 4: 100-499, 5: 500+ (MEPS top-codes at 500)
    p["firm_size_cat"] = pd.cut(nm, [0, 9, 49, 99, 499, 1e9], labels=[1, 2, 3, 4, 5]).astype(float)
    off = _first_valid(d, ["OFFER53H", "OFFER42H", "OFFER31H"])
    p["offered_esi"] = (off == 1).where(off.notna())
    p["industry_cat"] = _first_valid(d, ["INDCAT53_17", "INDCAT42_17", "INDCAT31_17"])
    p["union_member"] = (_first_valid(d, ["UNION53H", "UNION42H", "UNION31H"]) == 1).where(
        _first_valid(d, ["UNION53H", "UNION42H", "UNION31H"]).notna())

    # ---- coverage
    def mon(prefix: str, suffix: str = "") -> pd.DataFrame:
        return pd.concat([(d[f"{prefix}{m}{y}{suffix}"] == 1).astype(int) for m in MONTHS], axis=1)

    pri, mcr, mcd = mon("PRI"), mon("MCR"), mon("MCD")
    peg, pub = mon("PEG"), mon("PUB", "X")
    p["cov_months_insured"] = ((pri.values | pub.values).sum(axis=1)).astype(int)
    m_pri, m_mcr, m_mcd, m_peg = pri.sum(axis=1), mcr.sum(axis=1), mcd.sum(axis=1), peg.sum(axis=1)
    ever_mcr, ever_mcd = d[f"MCREV{y}"] == 1, d[f"MCDEV{y}"] == 1
    ever_pri, ever_tri = d[f"PRVEV{y}"] == 1, d[f"TRIEV{y}"] == 1
    unins = d[f"INSCOV{y}"] == 3
    esi_flag = (m_peg > 0) | (d[f"PRIEU{y}"] == 1)
    cov = pd.Series("other_public", index=d.index)  # residual: TRICARE/VA/other public only
    priv_cat = np.where(esi_flag, "esi", "nongroup")
    cov = cov.where(~ever_pri, pd.Series(priv_cat, index=d.index))
    # Medicaid vs private: more covered months wins; tie -> medicaid
    cov = cov.mask(ever_mcd & (~ever_pri | (m_mcd >= m_pri)), "medicaid")
    cov = cov.mask(ever_mcr, "medicare")
    cov = cov.mask(ever_mcr & ever_mcd, "medicare_medicaid")
    cov = cov.mask(unins, "uninsured")
    p["cov"] = cov
    p["ever_tricare"] = ever_tri

    # ---- expenditures
    def comp(prefix: str, src: str) -> pd.Series:
        return _s(d, f"{prefix}{src}{y}")

    def bucket(prefixes: list[str], sign: dict | None = None) -> dict[str, pd.Series]:
        out = {k: pd.Series(0.0, index=d.index) for k in PAYERS + ["dod", "va"]}
        for pf in prefixes:
            for s, pay in SRC.items():
                v = comp(pf, s)
                out[pay] = out[pay] + v
                if s == "TRI":
                    out["dod"] = out["dod"] + v
                if s == "VA":
                    out["va"] = out["va"] + v
        return out

    # OB: doctor (OBD) -> physician_clinical; remainder (OBV - OBD) -> other_professional
    def diff(a: dict, b: dict) -> dict:
        return {k: (a[k] - b[k]).clip(lower=0) for k in a}

    def add(*xs: dict) -> dict:
        return {k: sum(x[k] for x in xs) for k in xs[0]}

    obv, obd = bucket(["OBV"]), bucket(["OBD"])
    svc = {
        "hospital": bucket(["IPF", "OPF", "ERF"]),
        "physician_clinical": add(obd, bucket(["IPD", "OPD", "ERD"])),
        "other_professional": diff(obv, obd),
        "dental": bucket(["DVT"]),
        "home_health": bucket(["HHA", "HHN"]),
        "rx": bucket(["RX"]),
        "dme_other": bucket(["VIS", "OTH"]),
    }
    for s_, pay in svc.items():
        tot = 0
        for k, v in pay.items():
            if k in ("dod", "va"):
                p[f"exp_{s_}_{k}"] = v
            else:
                p[f"exp_{s_}_{k}"] = v
                tot = tot + v
        p[f"exp_{s_}_total"] = tot
    p["exp_total_all"] = sum(p[f"exp_{s_}_total"] for s_ in SERVICES)
    p["totexp_meps"] = d[f"TOTEXP{y}"].astype(float)

    # ---- visit counts
    def cnt(c: str) -> pd.Series:
        return d[c].astype(float).clip(lower=0) if c in d else pd.Series(0.0, index=d.index)

    p["n_visits_hospital"] = cnt(f"IPDIS{y}") + cnt(f"ERTOT{y}") + cnt(f"OPTOTV{y}")
    p["n_visits_physician_clinical"] = cnt(f"OBDRV{y}")
    p["n_visits_other_professional"] = (cnt(f"OBTOTV{y}") - cnt(f"OBDRV{y}")).clip(lower=0)
    p["n_visits_dental"] = cnt(f"DVTOT{y}")
    p["n_visits_home_health"] = cnt(f"HHTOTD{y}")
    p["n_visits_rx"] = cnt(f"RXTOT{y}")

    # not in the consolidated file
    p["premium_contrib"] = np.nan

    OUT.parent.mkdir(parents=True, exist_ok=True)
    p.to_parquet(OUT, index=False)
    p.attrs["source"] = f"MEPS HC-{n} ({yr})"
    _report(p, n, yr)
    return OUT


def _report(p: pd.DataFrame, n: int, yr: int) -> None:
    w = p["perwt"]
    print(f"MEPS HC-{n} FYC {yr}: {len(p)} rows, {int((w > 0).sum())} with perwt>0")
    print(f"Weighted population: {w.sum() / 1e6:.1f}M")
    tot = (p["exp_total_all"] * w).sum()
    chk = (p["totexp_meps"] * w).sum()
    print(f"Weighted total exp (sum of mapped services): ${tot / 1e9:.1f}B; TOTEXP: ${chk / 1e9:.1f}B")
    print("  NHE personal health care 2024 ~ $4.9T; MEPS/NHE ratio ~ %.2f (use ~$4.9T if unsure)" % (tot / 4.9e12))
    print("By payer ($B):")
    for pay in PAYERS:
        print(f"  {pay:18s}{sum((p[f'exp_{s}_{pay}'] * w).sum() for s in SERVICES) / 1e9:9.1f}")
    print("By service ($B):")
    for s in SERVICES:
        print(f"  {s:20s}{(p[f'exp_{s}_total'] * w).sum() / 1e9:9.1f}")
    print("Weighted persons by cov (M):")
    print((p.groupby("cov")["perwt"].sum() / 1e6).round(1).to_string())
    o = p.assign(e=p["exp_total_all"]).query("perwt > 0").sort_values("e", ascending=False)
    cum = (o["e"] * o["perwt"]).cumsum()
    cutoff = o["perwt"].sum() * 0.05
    top = (o["perwt"].cumsum() <= cutoff)
    print(f"Top 5% of spenders share of spending: {cum[top].iloc[-1] / cum.iloc[-1]:.1%}")


if __name__ == "__main__":
    build(force="--force" in sys.argv)
