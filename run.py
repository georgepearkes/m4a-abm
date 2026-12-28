"""Command-line entry point.

    python run.py calibrate                          # base-year calibration report
    python run.py static [--config configs/default.yaml] [--mode naive|demand|delivered] [--year 2030]
    python run.py benchmark                          # static score vs CBO 2020 Options 1-5
    python run.py sim [--config ...]                 # behavioral simulation + macro closure (quarterly)
    python run.py mc [--config ...] [--draws N]      # Monte Carlo (common random numbers) + prior-test shares
    python run.py frbus [--config ...] [--policy intay|fixed]   # ABM <-> FRB/US soft link + closure comparison
    python run.py scenarios [--frbus]                # all presets in configs/scenarios/** side by side
    python run.py tornado [--config ...]             # one-at-a-time policy + behavioral swings
    python run.py grid [--grid configs/grids/dashboard.yaml]   # full-factorial dashboard grid
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from m4a.calibrate import build_base, check_table
from m4a.config import ROOT, load_yaml
from m4a.static import (aggregate_uplift, disruption, hospital_breakeven_rate, hospital_static,
                        hospital_summary, score_path)


def md(obj, index: bool = True) -> str:
    """Minimal markdown table (avoids the optional tabulate dependency)."""
    df = obj.to_frame() if isinstance(obj, pd.Series) else obj
    if index:
        df = df.reset_index()
    cols = [str(c) for c in df.columns]
    def fmt(v):
        if isinstance(v, float):
            return f"{v:,.3f}" if abs(v) < 10 else f"{v:,.1f}"
        return str(v)
    rows = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    rows += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def cmd_calibrate(args) -> None:
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    out = ROOT / "output" / "calibration"
    out.mkdir(parents=True, exist_ok=True)
    ct = check_table(b)
    ct.to_csv(out / "checks.csv", index=False)
    b.scale.to_csv(out / "meps_scale_factors.csv", index=False)
    b.blocks.to_csv(out / "service_blocks.csv")
    pd.Series({k: v for k, v in b.sponsors.items()}).to_csv(out / "sponsors.csv")
    lines = [f"# Calibration report ({b.year})", "",
             f"Max abs error by check group (%): {ct.groupby('group').err_pct.apply(lambda s: s.abs().max()).round(4).to_dict()}",
             "", "## Service blocks ($bn, thousands of jobs)", "",
             md(b.blocks[["revenue", "rev_replaced", "q_replaced", "emp_k", "comp", "labor_share", "bir_cost",
                          "bir_staff_emp_k", "bir_vendor_emp_k"]].round(1)), "",
             f"Dedicated BIR staff share of BIR cost: {b.blocks.attrs['bir_staff_frac']:.3f}", "",
             "## Insurance intermediaries", "",
             md(pd.Series({k: (round(v, 1) if isinstance(v, float) else str(v)) for k, v in b.insurance.items()}, name="value")), "",
             "## Sponsors of replaced payers ($bn)", "", md(pd.Series(b.sponsors, name="bn").round(1)), "",
             "## Hospitals", "", f"scale factor {b.hospital_info['scale_k']:.3f}; "
             f"commercial effective price {b.hospital_info['commercial_eff_rp']:.3f}x Medicare; "
             f"median total margin {b.hospitals.base_margin.median():.3f}", ""]
    (out / "calibration_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {out}")


def cmd_static(args) -> None:
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    out = ROOT / "output" / "static" / f"{cfg.name}_{args.mode}"
    out.mkdir(parents=True, exist_ok=True)
    path, scores = score_path(b, cfg, args.mode)
    path.to_csv(out / "path.csv")
    s = scores[args.year]
    s.ledger.to_csv(out / f"ledger_{args.year}.csv", index=False)
    s.jobs.to_csv(out / f"jobs_{args.year}.csv", index=False)
    s.blocks.to_csv(out / f"provider_blocks_{args.year}.csv")
    s.deciles.to_csv(out / f"deciles_{args.year}.csv")
    h = hospital_static(b, cfg, args.mode)
    hs = hospital_summary(h, cfg.behavior.closure_margin)
    hs.to_csv(out / "hospitals_summary.csv")
    h[["prvdr_num", "state", "rural", "ownership", "cah", "npr", "commercial_share_rev", "com_quintile",
       "base_margin", "margin1", "d_rev_pct", "vol_growth"]].to_csv(out / "hospitals_detail.csv", index=False)
    dis = disruption(s)
    j = s.jobs
    gdp = s.lines["gdp"][0]
    L = s.lines

    def d(k):
        return L[k][1] - L[k][0]
    summ = [
        f"# Static score: {cfg.name} ({args.mode}), {args.year}", "",
        f"Covered share of replaced volume in {args.year}: {path.loc[args.year, 'covered_share']:.3f}", "",
        "## Spending and fiscal ($bn)", "",
        f"- National health expenditure: {L['nhe'][0]:,.0f} -> {L['nhe'][1]:,.0f} ({100*d('nhe')/L['nhe'][0]:+.1f}%)",
        f"- Demand uplift (ex-LTC, full coverage): {100*aggregate_uplift(b, cfg, args.mode):.1f}%",
        f"- Single-payer benefits {L['sp_benefits'][1]:,.0f}; admin {L['sp_admin'][1]:,.0f}; worker assistance {L['worker_assistance'][1]:,.0f}",
        f"- New federal cost (gross): {L['new_federal_cost_gross'][1]:,.0f} ({100*L['new_federal_cost_gross'][1]/gdp:.1f}% of GDP)",
        f"- Pass-through tax offset: {L['federal_offset_passthrough_tax'][1]:,.0f}; financing need {L['financing_need'][1]:,.0f}; deficit-financed {L['deficit_financing'][1]:,.0f}",
        f"- Household health payments: {L['household_health_payments'][0]:,.0f} -> {L['household_health_payments'][1]:,.0f}",
        f"- Employer premiums saved {L['employer_premiums_saved'][1]:,.0f}: wage pass-through {L['wage_passthrough'][1]:,.0f}, retained {L['employer_retained'][1]:,.0f}",
        f"- Household net gain after new taxes: {L['household_net_gain'][1]:,.0f}", "",
        "## Prior-test metrics", "",
        f"- Gross income-stream reallocation: {dis['gross_income_bn']:,.0f} bn = {dis['gross_income_pct_gdp']:.1f}% of GDP "
        f"(net {dis['net_income_bn']:+,.0f}; gross/net ratio {dis['income_disruption_ratio']:.1f})",
        f"- Gross payment-side reallocation: {dis['gross_payment_pct_gdp']:.1f}% of GDP",
        f"- Jobs (thousands, static, before reallocation): admin {j.loc[j.kind=='admin','delta_k'].sum():+,.0f}; "
        f"clinical {j.loc[j.kind=='clinical','delta_k'].sum():+,.0f}; gross losses {j.delta_k.clip(upper=0).sum():,.0f}, "
        f"gross gains {j.delta_k.clip(lower=0).sum():+,.0f}",
        f"- Hospital breakeven SP rate (aggregate margin unchanged): {hospital_breakeven_rate(b, cfg, args.mode):.3f}x Medicare "
        f"vs policy {cfg.policy.hospital_rate:.2f}x", "",
        "## Provider revenue: price vs volume ($bn)", "",
        md(s.blocks[["covered", "uplift", "rev0", "rev1", "price_effect", "volume_effect", "margin0", "margin1"]].round(3)), "",
        "## Hospitals by commercial-revenue quintile (static)", "", md(hs.round(3)), "",
        "## Jobs detail (thousands)", "", md(j.round(1), index=False), "",
        "## Households by family-income decile", "", md(s.deciles.round(2)), "",
        "## Phase-in path", "", md(path.round(3)), "",
    ]
    (out / "summary.md").write_text("\n".join(summ), encoding="utf-8")
    print("\n".join(summ[:22]))
    print(f"\nwrote {out}")


def cmd_sim(args) -> None:
    from m4a.metrics import annual_summary, gross_flows, jobs_table, prior_test
    from m4a.simulation import run
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    r = run(cfg, b)
    out = ROOT / "output" / "sim" / cfg.name
    out.mkdir(parents=True, exist_ok=True)
    r.q.to_csv(out / "quarterly.csv")
    pd.concat({k: v for k, v in r.services.items()}, names=["service"]).to_csv(out / "services_quarterly.csv")
    r.hospitals_final.to_csv(out / "hospitals_final.csv", index=False)
    r.deciles.to_csv(out / "deciles_quarterly.csv", index=False)
    a = annual_summary(r)
    a.to_csv(out / "annual_summary.csv")
    pt = prior_test(r)
    jt_end = jobs_table(r)
    jt_peak = jobs_table(r, int(r.q.displaced_unemployed_k.idxmax()))
    hf = r.hospitals_final
    closed = hf[hf.closed_q >= 0]
    lines = [f"# Behavioral simulation: {cfg.name}", "",
             f"Horizon {cfg.time.start_year}-{cfg.time.start_year + cfg.time.quarters // 4 - 1}; macro closure: {cfg.macro.closure}", "",
             "## Prior test", "",
             f"- Provider employment (NAICS 621-623 + HCBS): {pt['provider_jobs_pct_end']:+.2f}% at horizon; worst {pt['provider_jobs_pct_worst']:+.2f}% "
             f"(threshold |x| < {pt['x_pct']}%) -> {'PASS' if pt['part_a_small_provider_effect'] else 'FAIL'}",
             f"- of which clinical staff: {pt['provider_clinical_pct_end']:+.2f}% at horizon (the rest is in-house billing staff)",
             *([f"- Family-care module on: these figures leave out its hired aides. Counting them: {pt['provider_jobs_pct_end_with_aides']:+.2f}% "
                f"(clinical {pt['provider_clinical_pct_end_with_aides']:+.2f}%), prior holds: {pt['prior_holds_with_aides']}; with paid relatives too: {pt['provider_jobs_pct_end_with_relatives']:+.2f}%"] if cfg.family.enabled else []),
             f"- Acute providers: {pt['acute_jobs_pct_end']:+.2f}% at horizon",
             f"- Gross income-stream reallocation: peak {pt['gross_pct_gdp_peak']:.1f}% of GDP (net {pt['net_pct_gdp_end']:+.1f}% at horizon; "
             f"threshold > {pt['y_pct_gdp']}%) -> {'PASS' if pt['part_b_large_disruption'] else 'FAIL'}",
             f"- Prior holds: {pt['prior_holds']}", "",
             "## Jobs at horizon (thousands)", "", md(jt_end.round(1), index=False), "",
             f"## Jobs at peak displacement (quarter {int(r.q.displaced_unemployed_k.idxmax())})", "", md(jt_peak.round(1), index=False), "",
             "## Annual summary", "", md(a.round(2)), "",
             "## Hospital closures", "",
             f"{len(closed)} of {len(hf)} hospitals close ({100*len(closed)/len(hf):.1f}%); median commercial revenue share of closures "
             f"{closed.commercial_share_rev.median():.2f} vs {hf.commercial_share_rev.median():.2f} overall; "
             f"rural {int(closed.rural.sum())}, CAH {int(closed.cah.sum())}; by ownership {closed.ownership.value_counts().to_dict()}", "",
             "## Gross vs net income reallocation by year", "", md(gross_flows(r).round(2)), ""]
    if "mac_gdp_pct" in r.q:
        mc = [c for c in r.q.columns if c.startswith("mac_")]
        lines += ["## Macro (internal closure; deviations from baseline)", "",
                  "gdp/potential/gap/hours in % of baseline; unemployment, inflation and rates in pp; $bn annual rates", "",
                  md(r.q.groupby("year")[mc].mean().rename(columns=lambda c: c[4:]).round(2)), ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:12]))
    print(f"wrote {out}")


def cmd_mc(args) -> None:
    from m4a.montecarlo import mc_summary, run_mc, tornado_from_mc
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    df = run_mc(cfg, b, n_draws=args.draws)
    out = ROOT / "output" / "mc" / cfg.name
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "draws.csv")
    s = mc_summary(df)
    s.to_csv(out / "summary_quantiles.csv")
    tor = pd.concat([tornado_from_mc(df, t) for t in ("provider_jobs_pct_end", "gross_pct_gdp_peak",
                                                       [c for c in df.columns if c.startswith("gdp_pct_")][-1])], axis=1)
    tor.to_csv(out / "tornado_spearman.csv")
    lines = [f"# Monte Carlo: {cfg.name} ({len(df)} draws, common random numbers)", "",
             f"- Prior holds (|provider jobs| < 2% AND gross reallocation > 2% GDP): **{100*df.prior_holds.mean():.0f}%** of draws",
             *([f"- Prior holds if the family-care module's hired aides are counted: {100*df.prior_holds_with_aides.mean():.0f}%"]
               if "prior_holds_with_aides" in df else []),
             f"- Part A (small provider employment effect): {100*df.part_a.mean():.0f}%",
             f"- Part B (large gross disruption): {100*df.part_b.mean():.0f}%", "",
             "## Outcome quantiles", "", md(s.round(2)), "", "## Global sensitivity (Spearman rank correlation)", "",
             md(tor.round(2)), ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:6]))
    print(f"wrote {out}")


def cmd_frbus(args) -> None:
    from m4a.macro.frbus_bridge import compare, export_shocks, run_linked
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    r, paths, r_int = run_linked(cfg, b, passes=2, policy=args.policy)
    out = ROOT / "output" / "frbus" / f"{cfg.name}_{args.policy}"
    out.mkdir(parents=True, exist_ok=True)
    paths.to_csv(out / "frbus_paths.csv", index=False)
    export_shocks(r.q, cfg).to_csv(out / "frbus_shocks.csv", index=False)
    r.q.to_csv(out / "abm_quarterly_frbus_closure.csv")
    cmp_ = compare(r_int, paths)
    cmp_.to_csv(out / "closure_comparison.csv")
    lines = [f"# Closure comparison: {cfg.name} (FRB/US monetary policy: {args.policy})", "",
             "Deviations from each model's own baseline, annual averages. FRB/US is soft-linked: ABM fiscal flows, "
             "household income, labor supply and reallocation productivity enter as shocks; FRB/US unemployment "
             "feeds back into the ABM re-employment hazard (2 passes).", "",
             md(cmp_.round(2).reset_index()), "", "## Why the closures diverge", "",
             "- **Potential**: both closures shift potential by the same labor-supply and reallocation inputs. FRB/US "
             "also lowers the capital stock with the smaller labor force through its investment block, so its GDP keeps falling.",
             "- **Gap, inflation, rates**: the internal block has a low interest-rate sensitivity and no shift in the "
             "neutral rate (r*), so a supply contraction leaves a persistent positive gap and rising inflation. FRB/US "
             "closes the gap through investment and consumption and keeps core inflation near baseline.",
             "- **Deficit**: FRB/US taxes a smaller labor-income base, scales trend transfers with potential GDP, and "
             "accumulates interest on its own debt dynamics.",
             "- **Health price level**: kept out of FRB/US (lower prices would raise real income twice) and added to "
             "headline PCE afterwards.", ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(cmp_.round(2).to_string())
    print(f"wrote {out}")


SCEN_COLS = {   # column -> label for the scenario comparison table
    "provider_jobs_pct_end": "Provider jobs %", "provider_clinical_pct_end": "Clinical %",
    "gross_pct_gdp_peak": "Gross realloc. % GDP", "closures": "Closures", "nhe_pct_end": "NHE %",
    "hospital_rate_end": "Hosp. rate end", "peak_displaced_k": "Peak displaced k",
}


def cmd_scenarios(args) -> None:
    from m4a.scenarios import run_scenarios
    df, cmp_ = run_scenarios(frbus=args.frbus, frbus_policy=args.policy)
    out = ROOT / "output" / "scenarios"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "scenarios.csv")
    for nm, cm in cmp_.items():
        (out / "frbus").mkdir(exist_ok=True)
        cm.to_csv(out / "frbus" / f"{nm}_closure_comparison.csv")
    last = [c for c in df.columns if c.startswith("gdp_pct_")][-1][-4:]
    cols = dict(SCEN_COLS)
    cols.update({f"gdp_pct_{last}": f"GDP % {last}", f"employment_k_{last}": f"Employment k {last}",
                 f"deficit_pct_gdp_{last}": f"Deficit % GDP {last}"})
    cols.update({c: c.replace("frbus_", "FRB/US ").replace("_pct_gdp", " % GDP").replace("_pct", " %")
                 for c in df.columns if c.startswith("frbus_")})
    t = df[list(cols)].rename(columns=cols)
    t.insert(0, "Prior holds", df.prior_holds.map({True: "yes", False: "no"}))
    note = ""
    if "prior_holds_with_aides" in df:       # a scenario with the family-care module; blank for the others
        t["Prior holds, aides counted"] = df.prior_holds_with_aides.map({True: "yes", False: "no"}).fillna("")
        for c, lab in (("provider_jobs_pct_end_with_aides", "Provider jobs %, aides counted"),
                       ("provider_clinical_pct_end_with_aides", "Clinical %, aides counted")):
            t[lab] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:.2f}")
        note = (" Family-care scenarios: the headline leaves out the module's hired aides, who are added outside the model's "
                "labor limits; the last three columns count them.")
    lines = [f"# Scenario comparison ({len(df)} scenarios, central behavior, internal macro closure)", "",
             "Provider jobs and clinical % at the 10-year horizon; gross reallocation at its peak year; macro columns "
             "are the last-year average. CBO options are validation benchmarks, not presets. Public option is not "
             "modeled yet (needs payer-specific replacement; see docs/DOCUMENTATION.md)." + note, "", md(t.round(2)), ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out}")


def cmd_tornado(args) -> None:
    from m4a.scenarios import tornado, tornado_table
    cfg = load_yaml(args.config)
    b = build_base(cfg)
    df = tornado(cfg, b)
    out = ROOT / "output" / "tornado" / cfg.name
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "tornado_long.csv", index=False)
    last = [c for c in df.columns if c.startswith("gdp_pct_")][-1][-4:]
    targets = ["provider_jobs_pct_end", "provider_clinical_pct_end", "gross_pct_gdp_peak", "closures",
               f"gdp_pct_{last}", f"deficit_pct_gdp_{last}"]
    cen = df[df.knob == "central"].iloc[0]
    lines = [f"# One-at-a-time sensitivity: {cfg.name}", "",
             "Each knob moved alone from the central config to its low and high value (policy: design range; behavior: "
             "MC triangle endpoints). Deltas vs central. See output/mc for the global (Spearman) ranking.", ""]
    for tgt in targets:
        tt = tornado_table(df, tgt)
        tt.to_csv(out / f"tornado_{tgt}.csv")
        lines += [f"## {tgt} (central {cen[tgt]:.2f})", "", md(tt.head(12).round(2)), ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:30]))
    print(f"wrote {out}")


def cmd_grid(args) -> None:
    import time
    from m4a.scenarios import load_grid, run_grid
    cfg = load_yaml(args.config)
    spec = load_grid(args.grid)
    t0 = time.time()
    pts, paths = run_grid(cfg, spec)
    out = ROOT / "output" / "grid" / Path(args.grid).stem
    out.mkdir(parents=True, exist_ok=True)
    pts.to_csv(out / "points.csv", index=False)
    paths.to_csv(out / "paths.csv", index=False)
    print(f"{len(pts)} points in {time.time() - t0:.0f}s; prior holds in {100 * pts.prior_holds.mean():.0f}%")
    print(f"wrote {out}")


def cmd_benchmark(args) -> None:
    from m4a.benchmark_cbo import main as benchmark
    benchmark()


def main() -> None:
    ap = argparse.ArgumentParser(description="M4A macro ABM")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("calibrate", "static", "benchmark", "sim", "mc", "frbus", "scenarios", "tornado", "grid"):
        p = sub.add_parser(name)
        p.add_argument("--config", default=str(ROOT / "configs" / "default.yaml"))
        p.add_argument("--mode", default="delivered", choices=["naive", "demand", "delivered"])
        p.add_argument("--year", type=int, default=2030)
        p.add_argument("--draws", type=int, default=None)
        p.add_argument("--policy", default="intay", choices=["intay", "fixed"])
        p.add_argument("--frbus", action="store_true", help="scenarios: also run the FRB/US soft link")
        p.add_argument("--grid", default=str(ROOT / "configs" / "grids" / "dashboard.yaml"))
    args = ap.parse_args()
    {"calibrate": cmd_calibrate, "static": cmd_static, "benchmark": cmd_benchmark, "sim": cmd_sim,
     "mc": cmd_mc, "frbus": cmd_frbus, "scenarios": cmd_scenarios, "tornado": cmd_tornado,
     "grid": cmd_grid}[args.cmd](args)


if __name__ == "__main__":
    main()
