"""BLS employment and occupation loader.

Outputs (data/processed/): bls_employment.parquet, oews_occupations.parquet.

Sources (all public, no key):
  CES   : BLS public API v1 (api.bls.gov/publicAPI/v1), NSA series CEU..., employment (thousands), AHE, AWE.
          v1 limits: 25 series/query, 10 years/query, 25 queries/day -> every response is cached in data/raw/bls/.
  QCEW  : open-data CSV API (data.bls.gov/cew/data/api/<year>/<a|q>/industry/<naics>.csv), national (US000) rows.
  OEWS  : BLS public API v1 (series OEUN...), latest May reference year only (the API serves just that vintage).
download.bls.gov and www.bls.gov flat files return 403 to automated clients; they are NOT used.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "bls"
OUT = ROOT / "data" / "processed"
UA = "Mozilla/5.0 research-script"
API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
QCEW = "https://data.bls.gov/cew/data/api/{y}/{p}/industry/{c}.csv"

CES_START, CES_END = 2015, 2026
QCEW_FIRST = 2015
QCEW_LAST_ANNUAL_TRY = 2026   # probes downward until a file exists

# CES industry code (8 digit) -> (sector_code, sector_name)
CES_SECTORS = {
    "65621000": ("621", "Ambulatory health care services"),
    "65621100": ("6211", "Offices of physicians"),
    "65621200": ("6212", "Offices of dentists"),
    "65621300": ("6213", "Offices of other health practitioners"),
    "65621400": ("6214", "Outpatient care centers"),
    "65621500": ("6215", "Medical and diagnostic laboratories"),
    "65621600": ("6216", "Home health care services"),
    "65622000": ("622", "Hospitals"),
    "65623000": ("623", "Nursing and residential care facilities"),
    "65620000": ("62", "Health care and social assistance (private)"),
    "55524000": ("524", "Insurance carriers and related activities"),
    "55524100": ("5241", "Insurance carriers"),
    "55524200": ("5242", "Agencies, brokerages, other insurance related activities"),
    "32325400": ("3254", "Pharmaceutical and medicine manufacturing"),
    "00000000": ("total_nonfarm", "Total nonfarm"),
}
CES_DT = {"01": "employment_k", "03": "avg_hourly_earnings", "11": "avg_weekly_earnings"}

QCEW_SECTORS = {
    "10": ("total_all_industries", "Total, all industries"),
    "621": ("621", "Ambulatory health care services"),
    "6211": ("6211", "Offices of physicians"),
    "6212": ("6212", "Offices of dentists"),
    "6213": ("6213", "Offices of other health practitioners"),
    "6214": ("6214", "Outpatient care centers"),
    "6215": ("6215", "Medical and diagnostic laboratories"),
    "6216": ("6216", "Home health care services"),
    "622": ("622", "Hospitals"),
    "623": ("623", "Nursing and residential care facilities"),
    "5241": ("5241", "Insurance carriers"),
    "524114": ("524114", "Direct health and medical insurance carriers"),
    "5242": ("5242", "Agencies, brokerages, other insurance related activities"),
    "524210": ("524210", "Insurance agencies and brokerages"),
    "524291": ("524291", "Claims adjusting"),
    "524292": ("524292", "Third party administration of insurance and pension funds"),
    "3254": ("3254", "Pharmaceutical and medicine manufacturing"),
    "4461": ("4461", "Pharmacies and drug stores"),
}

# OEWS
OCC_TITLES = {
    "000000": "All occupations", "290000": "Healthcare practitioners and technical occupations",
    "310000": "Healthcare support occupations", "291141": "Registered nurses", "291171": "Nurse practitioners",
    "291215": "Family medicine physicians", "291216": "General internal medicine physicians",
    "291229": "Physicians, all other", "291248": "Surgeons, except ophthalmologists",
    "291051": "Pharmacists", "291021": "Dentists, general", "291292": "Dental hygienists",
    "292061": "Licensed practical and licensed vocational nurses", "292052": "Pharmacy technicians",
    "292072": "Medical records specialists", "292011": "Medical and clinical laboratory technologists",
    "291126": "Respiratory therapists", "311120": "Home health and personal care aides",
    "311131": "Nursing assistants", "319092": "Medical assistants", "319091": "Dental assistants",
    "433021": "Billing and posting clerks", "439041": "Insurance claims and policy processing clerks",
    "436013": "Medical secretaries and administrative assistants",
    "131031": "Claims adjusters, examiners, and investigators",
    "119111": "Medical and health services managers", "413021": "Insurance sales agents",
}
OEWS_SCOPES = {"000000": "all", "621000": "621", "622000": "622", "623000": "623", "524114": "524114"}
OEWS_EXTRA = {"524210": ["413021", "439041", "433021", "131031", "119111"]}
OEWS_DT = {"01": "employment", "04": "mean_wage"}

BLOCKED: list[str] = []


# ------------------------------------------------------------------ http
def _get(url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
    h = {"User-Agent": UA}
    h.update(headers or {})
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            if e.code == 403:
                if attempt == 0:
                    h["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
                    continue
                BLOCKED.append(url)
            raise
        except urllib.error.URLError:
            if attempt == 0:
                time.sleep(2)
                continue
            raise


def _api(ids: list[str], start: int, end: int, force: bool) -> list[dict]:
    """BLS API v1 call with on-disk cache. Returns list of series dicts."""
    key = hashlib.sha1((",".join(sorted(ids)) + f"|{start}|{end}").encode()).hexdigest()[:12]
    f = RAW / f"api_{key}.json"
    if f.exists() and not force:
        resp = json.loads(f.read_text())
    else:
        body = json.dumps({"seriesid": ids, "startyear": str(start), "endyear": str(end)}).encode()
        resp = json.loads(_get(API, body, {"Content-Type": "application/json"}))
        if resp.get("status") != "REQUEST_SUCCEEDED" or not resp.get("Results"):
            raise RuntimeError(f"BLS API failure: {resp.get('message')}")
        f.write_text(json.dumps(resp))
    return resp["Results"]["series"]


def _api_many(ids: list[str], start: int, end: int, force: bool) -> list[dict]:
    out = []
    for i in range(0, len(ids), 25):
        out += _api(ids[i:i + 25], start, end, force)
    return out


# ------------------------------------------------------------------ CES
def _ces(force: bool) -> pd.DataFrame:
    recs = []
    ids_all = [f"CEU{c}{dt}" for c in CES_SECTORS for dt in CES_DT]
    ids_emp = [f"CEU{c}01" for c in CES_SECTORS]
    series = _api_many(ids_all, 2017, CES_END, force) + _api_many(ids_emp, CES_START, 2016, force)
    for s in series:
        sid = s["seriesID"]
        ind, dt = sid[3:11], sid[11:13]
        code, name = CES_SECTORS[ind]
        for d in s["data"]:
            if not d["period"].startswith("M") or d["period"] == "M13" or d["value"] in ("-", ""):
                continue
            recs.append((sid, code, name, CES_DT[dt], int(d["year"]), int(d["period"][1:]), float(d["value"])))
    df = pd.DataFrame(recs, columns=["series_id", "sector_code", "sector_name", "measure", "y", "m", "value"])
    df = df.drop_duplicates(["series_id", "y", "m"])
    # annual average of NSA monthly values (full years only)
    cnt = df.groupby(["series_id", "y"]).m.transform("nunique")
    ann = df[cnt == 12].groupby(["series_id", "sector_code", "sector_name", "measure", "y"], as_index=False).value.mean()
    ann["date"] = pd.to_datetime(ann.y.astype(str) + "-01-01")
    ann["freq"] = "A"
    # monthly: last 24 months per series
    df["date"] = pd.to_datetime(dict(year=df.y, month=df.m, day=1))
    mon = df.sort_values("date").groupby("series_id").tail(24).copy()
    mon["freq"] = "M"
    cols = ["date", "series_id", "sector_code", "sector_name", "measure", "value", "freq"]
    res = pd.concat([ann[cols], mon[cols]], ignore_index=True)
    res["source"] = "CES"
    return res


# ------------------------------------------------------------------ QCEW
def _qcew_file(year, per, code, force) -> pd.DataFrame | None:
    f = RAW / f"qcew_{year}_{per}_{code}.csv.gz"
    if f.exists() and not force:
        raw = gzip.decompress(f.read_bytes())
    else:
        try:
            raw = _get(QCEW.format(y=year, p=per, c=code))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        f.write_bytes(gzip.compress(raw))
    d = pd.read_csv(io.BytesIO(raw), dtype={"area_fips": str, "industry_code": str, "own_code": str, "size_code": str}, low_memory=False)
    return d[(d.area_fips == "US000") & (d.size_code == "0")]


def _own_collapse(d: pd.DataFrame, emp_cols: list[str], wage_col: str) -> pd.DataFrame:
    """Use own_code 0 (all ownerships) if present, else sum federal/state/local/private (1,2,3,5)."""
    if (d.own_code == "0").any():
        return d[d.own_code == "0"]
    x = d[d.own_code.isin(["1", "2", "3", "5"])]
    return x


def _qcew(force: bool) -> pd.DataFrame:
    recs = []
    latest = None  # (year, qtr)
    # find latest available quarter using a small file
    for y in (QCEW_LAST_ANNUAL_TRY, QCEW_LAST_ANNUAL_TRY - 1):
        for q in (4, 3, 2, 1):
            if latest is None and _qcew_file(y, str(q), "524114", force) is not None:
                latest = (y, q)
    for code, (sc, name) in QCEW_SECTORS.items():
        sid = f"QCEW.US000.{code}"
        for y in range(QCEW_FIRST, QCEW_LAST_ANNUAL_TRY + 1):
            d = _qcew_file(y, "a", code, force)
            if d is None or d.empty:
                continue
            x = _own_collapse(d, ["annual_avg_emplvl"], "total_annual_wages")
            x = x[x.disclosure_code.isna() | (x.disclosure_code != "N")]
            emp = x.annual_avg_emplvl.sum()
            if emp <= 0:
                continue
            wages = x.total_annual_wages.sum()
            dt = pd.Timestamp(y, 1, 1)
            pe = x[x.own_code == "5"].annual_avg_emplvl.sum()
            if pe > 0:
                recs.append((dt, sid + ".priv", sc, name + " (private ownership only)", "employment_k", pe / 1000.0, "A"))
            recs += [(dt, sid, sc, name, "employment_k", emp / 1000.0, "A"),
                     (dt, sid, sc, name, "annual_mean_wage", wages / emp, "A"),
                     (dt, sid, sc, name, "avg_weekly_earnings", wages / emp / 52.0, "A")]
        if latest:
            y, q = latest
            d = _qcew_file(y, str(q), code, force)
            if d is not None and not d.empty:
                x = _own_collapse(d, ["month3_emplvl"], "total_qtrly_wages")
                for k in (1, 2, 3):
                    e = x[f"month{k}_emplvl"].sum()
                    if e > 0:
                        recs.append((pd.Timestamp(y, 3 * (q - 1) + k, 1), sid, sc, name, "employment_k", e / 1000.0, "M"))
                e3 = x[["month1_emplvl", "month2_emplvl", "month3_emplvl"]].sum().mean()
                if e3 > 0:
                    recs.append((pd.Timestamp(y, 3 * (q - 1) + 3, 1), sid, sc, name, "avg_weekly_earnings",
                                 x.total_qtrly_wages.sum() / e3 / 13.0, "M"))
    df = pd.DataFrame(recs, columns=["date", "series_id", "sector_code", "sector_name", "measure", "value", "freq"])
    df["source"] = "QCEW"
    return df, latest


# ------------------------------------------------------------------ OEWS
def _oews(force: bool) -> pd.DataFrame:
    spec = {}
    for ind, scope in OEWS_SCOPES.items():
        for occ in OCC_TITLES:
            for dt in OEWS_DT:
                spec[f"OEUN0000000{ind}{occ}{dt}"] = (occ, scope, dt)
    for ind, occs in OEWS_EXTRA.items():
        for occ in occs:
            for dt in OEWS_DT:
                spec[f"OEUN0000000{ind}{occ}{dt}"] = (occ, ind, dt)
    series = _api_many(list(spec), 2024, 2026, force)
    recs = []
    for s in series:
        occ, scope, dt = spec[s["seriesID"]]
        for d in s["data"]:
            if d["value"] in ("-", ""):
                continue
            recs.append((int(d["year"]), occ, scope, OEWS_DT[dt], float(d["value"])))
    df = pd.DataFrame(recs, columns=["year", "occ", "naics_scope", "m", "v"])
    w = df.pivot_table(index=["year", "occ", "naics_scope"], columns="m", values="v").reset_index()
    # derived NAICS 621-623 (health care ex social assistance): employment sum, employment-weighted wage
    h = w[w.naics_scope.isin(["621", "622", "623"])].copy()
    h["wb"] = h.employment * h.mean_wage
    g = h.groupby(["year", "occ"], as_index=False).agg(employment=("employment", "sum"), wb=("wb", "sum"))
    g["mean_wage"] = g.wb / g.employment
    g["naics_scope"] = "621-623"
    w = pd.concat([w, g.drop(columns="wb")], ignore_index=True)
    w["occ_code"] = w.occ.str[:2] + "-" + w.occ.str[2:]
    w["occ_title"] = w.occ.map(OCC_TITLES)
    w["year"] = w.year.astype("int64")
    return w[["year", "occ_code", "occ_title", "naics_scope", "employment", "mean_wage"]] \
        .sort_values(["year", "occ_code", "naics_scope"]).reset_index(drop=True)


# ------------------------------------------------------------------ build
def build(force: bool = False) -> Path:
    """Build outputs. force=True re-downloads everything (uses BLS API quota: ~20 of 25 daily v1 queries)."""
    t1, t2 = OUT / "bls_employment.parquet", OUT / "oews_occupations.parquet"
    if not force and t1.exists() and t2.exists():
        return t1
    return rebuild(refetch=force)


def rebuild(refetch: bool = False) -> Path:
    """Re-run parsing; uses cached raw files unless refetch=True."""
    force = refetch
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    t1, t2 = OUT / "bls_employment.parquet", OUT / "oews_occupations.parquet"
    ces = _ces(force)
    q, latest = _qcew(force)
    emp = pd.concat([ces, q], ignore_index=True)
    emp["value"] = emp["value"].astype(float)
    emp = emp[["date", "series_id", "sector_code", "sector_name", "measure", "value", "source", "freq"]]
    emp = emp.sort_values(["series_id", "measure", "date"]).reset_index(drop=True)
    emp.to_parquet(t1, index=False)
    oews = _oews(force)
    oews.to_parquet(t2, index=False)

    print(f"[bls] QCEW latest quarter: {latest}; CES through {ces[ces.freq == 'M'].date.max():%Y-%m}")
    if BLOCKED:
        print("[bls] BLOCKED (403) urls:", BLOCKED)
    ann = emp[(emp.freq == "A") & (emp.measure == "employment_k")]
    ly = ann.groupby("source").date.max()
    for src in ("CES", "QCEW"):
        a = ann[(ann.source == src) & (ann.date == ly[src])][["sector_code", "value"]]
        print(f"[bls] {src} annual employment (k) {ly[src].year}:\n", a.round(1).to_string(index=False))
    return t1


if __name__ == "__main__":
    print(build(force=False))
