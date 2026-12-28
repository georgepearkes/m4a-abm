"""Full results tables for the public site: output/site/results.html plus one CSV per table in output/site/data/results/.

Tables are written as plain HTML from the model's own output files, so the page always matches the last run.
Called by m4a.outputs.site. Hospital-level results are summarized by group; no single hospital is listed.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import pandas as pd

from ..config import ROOT
from .dashboard import KNOB_LABELS, SCEN_LABELS

OUT = ROOT / "output"
OUTCOMES = {
    "provider_jobs_pct_end": "Provider jobs 2036, %", "provider_jobs_pct_worst": "Provider jobs, worst quarter, %",
    "provider_clinical_pct_end": "Clinical jobs 2036, %", "acute_jobs_pct_end": "Acute-care jobs 2036, %",
    "gross_pct_gdp_peak": "Gross reallocation, peak, % GDP", "net_pct_gdp_end": "Net reallocation 2036, % GDP",
    "closures": "Hospital closures", "nhe_pct_end": "Health spending 2036, %",
    "peak_displaced_k": "Peak displaced workers, thousands",
    "gdp_pct_2036": "Real GDP 2036, %", "potential_pct_2036": "Potential GDP 2036, %",
    "employment_k_2036": "Employment 2036, thousands FTE", "core_infl_pp_2036": "Core inflation 2036, pp",
    "ffr_pp_2036": "Fed funds rate 2036, pp", "deficit_pct_gdp_2036": "Federal deficit 2036, % GDP",
}
FRB = {
    "frbus_gdp_pct_2036": "Real GDP 2036, %", "frbus_potential_pct_2036": "Potential GDP 2036, %",
    "frbus_invest_pct_2036": "Business investment 2036, %", "frbus_core_infl_pp_2036": "Core inflation 2036, pp",
    "frbus_ffr_pp_2036": "Fed funds rate 2036, pp", "frbus_deficit_pct_gdp_2036": "Federal deficit 2036, % GDP",
}
HEALTH = ["provider_jobs_pct_end", "provider_jobs_pct_worst", "provider_clinical_pct_end", "acute_jobs_pct_end",
          "gross_pct_gdp_peak", "net_pct_gdp_end", "closures", "nhe_pct_end", "peak_displaced_k"]
MACRO = ["gdp_pct_2036", "potential_pct_2036", "employment_k_2036", "core_infl_pp_2036", "ffr_pp_2036",
         "deficit_pct_gdp_2036"]
WORDS = {"oop": "out-of-pocket", "esi": "employer-plan", "nongroup": "individual-market", "bir": "billing", "sp": "single-payer",
         "tpa": "benefit administrators", "ltc": "long-term care", "rx": "prescription drugs", "dme": "medical equipment",
         "hpc": "health and personal care", "cah": "critical access", "phi": "private insurance", "rd": "R&D", "sga": "sales and admin", "moe": "contribution"}


def PRETTY(s) -> str:
    s = str(s).replace("physician_clinical", "physician offices").replace("nursing_ccrc", "nursing homes")
    s = s.replace("employer_esi_premiums", "employer premiums").replace("forprofit", "for-profit")
    w = " ".join(WORDS.get(x, x) for x in s.split("_"))
    w = w.replace("medicare", "Medicare").replace("medicaid", "Medicaid").replace("passthrough", "pass-through")
    return w[:1].upper() + w[1:]


def _tables() -> list[tuple[str, str, str, str, pd.DataFrame]]:
    """(section, slug, title, note, table)"""
    t = []
    s = pd.read_csv(OUT / "scenarios" / "scenarios.csv")
    lab = s.scenario.map(SCEN_LABELS).fillna(s.scenario)
    x = s[HEALTH].rename(columns=OUTCOMES)
    x.insert(0, "Scenario", lab)
    x["Prior holds"] = s.prior_holds.map({True: "yes", False: "no"})
    t.append(("Scenarios", "scenarios_health", "Health sector, all scenarios",
              "Policy minus baseline. The prior holds when provider jobs stay within ±2% in every quarter and gross "
              "reallocation exceeds 2% of GDP."
              + (" Family-care scenarios leave out the module's hired aides." if "prior_holds_with_aides" in s else ""), x))
    x = s[list(FRB)].rename(columns=FRB)
    x.insert(0, "Scenario", lab)
    t.append(("Scenarios", "scenarios_macro_frbus", "Economy, all scenarios (FRB/US)",
              "From the soft link to the Federal Reserve's FRB/US model.", x))
    x = s[MACRO].rename(columns=OUTCOMES)
    x.insert(0, "Scenario", lab)
    t.append(("Scenarios", "scenarios_macro_internal", "Economy, all scenarios (internal macro block)",
              "The internal block overstates inflation and interest rates after a supply shock. Employment is hours "
              "worked expressed as full-time jobs.", x))

    a = pd.read_csv(OUT / "sim" / "central" / "annual_summary.csv")
    a["covered_share"] *= 100
    a["hosp_agg_margin"] *= 100
    a = a.rename(columns={
        "year": "Year", "covered_share": "Covered spending replaced, %", "nhe_pct": "Health spending, %",
        "sp_benefits_bn": "Single-payer benefits, $bn", "deficit_bn": "Program deficit, $bn",
        "deficit_pct_gdp": "Program deficit, % GDP", "provider_jobs_k": "Provider jobs, thousands",
        "provider_jobs_pct": "Provider jobs, %", "admin_jobs_k": "Admin jobs, thousands",
        "displaced_unemployed_k": "Displaced, not re-employed, thousands", "hosp_closed": "Hospitals closed (cumulative)",
        "hosp_closed_beds_pct": "Beds closed, %", "hosp_agg_margin": "Hospital margin, %",
        "wage_passthrough_bn": "Premium savings passed to wages, $bn",
        "hh_d_disposable_bn": "Household disposable income, $bn", "hh_d_consumption_bn": "Household consumption, $bn",
        "gross_income_pct_gdp": "Gross reallocation, % GDP"})
    t.append(("Central case", "central_by_year", "Year by year",
              "Program deficit is before macroeconomic feedback.", a))
    c = pd.read_csv(OUT / "frbus" / "central_intay" / "closure_comparison.csv")
    c = c.rename(columns={"variable": "Variable", "closure": "Macro model"})
    c["Macro model"] = c["Macro model"].replace({"internal": "Internal block"})
    t.append(("Central case", "central_macro_paths", "Economy by year, both macro models", "Difference from baseline.", c))

    st = OUT / "static" / "central_delivered"
    j = pd.read_csv(st / "jobs_2030.csv")
    j = pd.DataFrame({"Group": j.group.map(PRETTY), "Sector": j.sector.map(PRETTY), "Type": j.kind.map(PRETTY),
                      "Change, thousands": j.delta_k})
    acct = "Accounting score for 2030, before providers and workers adjust. "
    t.append(("Accounting score, 2030", "static_jobs_2030", "Jobs by group", acct, j))
    l = pd.read_csv(st / "ledger_2030.csv")
    l = pd.DataFrame({"Side": l.side.replace({"pay": "Who pays"}).map(PRETTY), "Group": l.group.map(PRETTY),
                      "Stream": l.stream.map(PRETTY), "Baseline, $bn": l.baseline, "Policy, $bn": l.policy,
                      "Change, $bn": l.delta})
    t.append(("Accounting score, 2030", "static_ledger_2030", "Income and payment streams", acct, l))
    d = pd.read_csv(st / "deciles_2030.csv").rename(columns={
        "decile": "Income decile", "persons_m": "People, millions", "net_gain_per_person": "Net gain per person, $",
        "net_gain_pct_income": "Net gain, % of income", "net_gain_total_bn": "Net gain, $bn"})
    t.append(("Accounting score, 2030", "static_deciles_2030", "Household gains and losses by income",
              acct + "Net of new taxes, including premium savings passed to wages.", d))
    h = pd.read_csv(st / "hospitals_summary.csv")
    h = pd.DataFrame({"Cut": h.cut.map(PRETTY), "Group": [{"False": "No", "True": "Yes", "0": "No", "1": "Yes"}.get(str(v), PRETTY(v)) if c == "rural"
                                                     else PRETTY(v) for c, v in zip(h.cut, h.group)],
                      "Hospitals": h.hospitals.astype(int), "Commercial share of revenue, %": 100 * h.commercial_share,
                      "Revenue change, %": h.d_rev_pct_wavg, "Median margin before, %": 100 * h.margin0_median,
                      "Median margin after, %": 100 * h.margin1_median,
                      "Below closure threshold before, %": 100 * h.share_below_closure0,
                      "Below closure threshold after, %": 100 * h.share_below_closure1})
    t.append(("Accounting score, 2030", "static_hospitals", "Hospitals by type", acct, h))

    q = pd.read_csv(OUT / "mc" / "central" / "summary_quantiles.csv", index_col=0)
    q = q[q.index.isin(OUTCOMES)]
    q.insert(0, "Outcome", q.index.map(OUTCOMES))
    n = len(pd.read_csv(OUT / "mc" / "central" / "draws.csv", usecols=["draw"]))
    t.append(("Uncertainty and sensitivity", "monte_carlo", "Monte Carlo ranges, central design",
              f"{n} draws over behavioral and macro parameters. Payment-rate ratios and policy settings are not varied, so "
              "the true uncertainty is wider.",
              q.rename(columns={"p5": "5th pct.", "p25": "25th", "p50": "Median", "p75": "75th", "p95": "95th pct.", "mean": "Mean"})))
    r = pd.read_csv(OUT / "mc" / "central" / "tornado_spearman.csv", index_col=0)
    r = r.rename(columns=lambda k: OUTCOMES.get(k.replace("spearman_", ""), k))
    r.insert(0, "Parameter", [KNOB_LABELS.get(k, PRETTY(k.split(".", 1)[-1])) for k in r.index])
    t.append(("Uncertainty and sensitivity", "monte_carlo_drivers", "What drives the Monte Carlo spread",
              "Rank correlation between each parameter and the outcome (−1 to 1).", r))
    o = pd.read_csv(OUT / "tornado" / "central" / "tornado_long.csv")
    base = o[o.knob == "central"].iloc[0]
    o = o[o.knob != "central"]
    show = ["provider_jobs_pct_end", "provider_clinical_pct_end", "closures", "nhe_pct_end", "gdp_pct_2036", "deficit_pct_gdp_2036"]
    y = pd.DataFrame({"Setting": o.knob.map(KNOB_LABELS).fillna(o.knob), "Type": o.group.map(PRETTY), "Side": o.side,
                      "Value": o.value.map(lambda v: f"{float(v):g}" if str(v).replace(".", "", 1).replace("-", "", 1).isdigit() else str(v))})
    for k in show:
        y[OUTCOMES[k]] = o[k].values
    cen = {"Setting": "Central case", "Type": "", "Side": "", "Value": ""} | {OUTCOMES[k]: base[k] for k in show}
    t.append(("Uncertainty and sensitivity", "one_at_a_time", "Each setting moved alone",
              "Results at each setting's low and high value (internal macro block).", pd.concat([pd.DataFrame([cen]), y], ignore_index=True)))
    g = pd.read_csv(OUT / "grid" / "dashboard" / "points.csv")
    z = g.groupby("policy.hospital_rate").agg(n=("prior_holds", "size"), p=("prior_holds", "mean"),
        lo=("provider_jobs_pct_end", "min"), md=("provider_jobs_pct_end", "median"), hi=("provider_jobs_pct_end", "max")).reset_index()
    z["p"] *= 100
    z.columns = ["Hospital rate (× Medicare)", "Designs", "Prior holds, % of designs", "Provider jobs, lowest, %",
                 "Provider jobs, median, %", "Provider jobs, highest, %"]
    t.append(("Uncertainty and sensitivity", "grid_by_hospital_rate", f"All {len(g):,} explorer designs, by hospital rate",
              'Every design is in <a href="data/grid.csv" download>grid.csv</a>.', z))

    b = pd.read_csv(OUT / "benchmark_cbo_static.csv")
    b = b.rename(columns={"opt": "CBO option", "dNHE%_demand": "Health spending, all demand met, %",
        "dFed%GDP_demand": "Federal cost, all demand met, % GDP", "dNHE%_delivered": "Health spending, model, %",
        "dFed%GDP_delivered": "Federal cost, model, % GDP", "demand%": "Demand, model, %", "delivered%": "Care delivered, model, %",
        "CBO_dNHE%": "Health spending, CBO, %", "CBO_dFed%GDP": "Federal cost, CBO, % GDP", "CBO_demand%": "Demand, CBO, %",
        "CBO_delivered%": "Care delivered, CBO, %"})
    t.append(("Validation", "cbo_benchmark", "Model vs CBO (2020), options 1–5",
              "Federal cost is close to CBO; national health spending comes out several points higher than CBO's.", b))
    return t


def _fmt(v, year: bool = False) -> str:
    if isinstance(v, str):
        return escape(v)
    if pd.isna(v):
        return "–"
    if float(v).is_integer() and abs(v) < 1e6 and (year or isinstance(v, (int,)) or abs(v) >= 1000):
        s = f"{int(v)}" if year else f"{int(v):,}"
    else:
        s = f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.1f}" if abs(v) >= 100 else f"{v:.2f}"
    return s.replace("-", "−") if s.strip("-0.,") else s.replace("-", "")


def _html_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    text = [not pd.api.types.is_numeric_dtype(df[c]) for c in cols]
    ints = [pd.api.types.is_integer_dtype(df[c]) for c in cols]
    head = "".join(f'<th scope="col"{" class=t" if tx else ""}>{escape(str(c))}</th>' for c, tx in zip(cols, text))
    rows = []
    for rec in df.itertuples(index=False):
        cells = []
        for c, v, tx, it in zip(cols, rec, text, ints):
            s = f"{int(v)}" if c == "Year" else (f"{int(v):,}".replace("-", "−") if it else _fmt(v))
            cells.append(f'<td{" class=t" if tx else ""}>{s}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


CSS = """
body { color: var(--color-fg); font: 15px/1.5 var(--font-anthropic-sans); }
h1 { font-size: 28px; margin: 8px 0 4px; } h2 { font-size: 19px; margin: 32px 0 10px; }
a { color: var(--c0); } .muted { color: var(--color-fg-muted); margin: 0 0 8px; }
details { background: var(--color-panel); border: 1px solid var(--color-border-line); border-radius: 8px; margin: 0 0 10px; }
summary { cursor: pointer; padding: 12px 16px; font-weight: 600; }
details > div { padding: 0 16px 16px; }
.scroll { overflow: auto; max-height: 75vh; }
table { border-collapse: collapse; font-size: 12.5px; font-variant-numeric: tabular-nums; min-width: 100%; }
th, td { padding: 6px 10px; text-align: right; border-bottom: 1px solid var(--color-border-line); white-space: nowrap; }
th { position: sticky; top: 0; background: var(--color-panel); color: var(--color-fg-muted); white-space: normal; vertical-align: bottom; min-width: 76px; }
th.t, td.t { text-align: left; }
button { font: inherit; font-size: 12.5px; padding: 4px 10px; border: 1px solid var(--color-border-line); border-radius: 6px; background: var(--color-panel); color: inherit; cursor: pointer; }
"""


def build_results(site: Path, tokens: str, footer: str) -> Path:
    data = site / "data" / "results"
    data.mkdir(parents=True, exist_ok=True)
    body, last = [], None
    for section, slug, title, note, df in _tables():
        df.to_csv(data / f"{slug}.csv", index=False, encoding="utf-8-sig", float_format="%.6g")
        if section != last:
            body.append(f"<h2>{escape(section)}</h2>")
            last = section
        opened = " open" if slug == "scenarios_health" else ""
        body.append(f'<details id="{slug}"{opened}><summary>{escape(title)}</summary><div><p class="muted">{note.strip()} '
                    f'<a href="data/results/{slug}.csv" download>Download CSV</a></p>'
                    f'<div class="scroll" tabindex="0" role="region" aria-label="{escape(title)}">{_html_table(df)}</div></div></details>')
    toggle = "document.querySelectorAll('details').forEach(d => d.open = %s)"
    html = ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>Medicare for All: full results tables</title>\n"
            "<meta name=\"description\" content=\"Full results tables from the Medicare for All agent-based model.\">\n"
            f"<style>{tokens}{CSS}</style>\n</head>\n<body>\n<div class=\"site-wrap\">\n<p><a href=\"./\">← Back to the explorer</a></p>\n"
            "<h1>Full results tables</h1>\n<p class=\"muted\">Every figure is the policy run minus a no-M4A baseline unless noted.</p>\n"
            f"<p><button type=\"button\" onclick=\"{toggle % 'true'}\">Open all</button> "
            f"<button type=\"button\" onclick=\"{toggle % 'false'}\">Close all</button></p>\n"
            + "\n".join(body) + f"\n{footer}\n</div>\n</body>\n</html>\n")
    (site / "results.html").write_text(html, encoding="utf-8")
    return site / "results.html"
