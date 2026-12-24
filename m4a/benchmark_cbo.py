"""Static benchmark against CBO (2020) Options 1-5, year 2030: python run.py benchmark"""
from __future__ import annotations

import pandas as pd

from .calibrate import build_base
from .config import ROOT, load_yaml
from .static import aggregate_uplift, score_full, undocumented_volume_share

CBO = {  # WP 2020-08 Exh 1-1 (via docs/cbo_benchmarks_notes.md): dNHE %, dFederal % GDP, demand %, delivered %
    1: (-2, 6.8, 6.9, 5.7), 2: (-11, 4.9, 7.3, 4.0), 3: (-10, 5.7, 11.5, 5.3),
    4: (-1, 7.7, 11.8, 7.2), 5: (4, 9.7, 17.3, 12.7),
}


def main() -> None:
    rows = []
    base = None
    for k in range(1, 6):
        cfg = load_yaml(ROOT / "configs" / "scenarios" / "cbo" / f"cbo_opt{k}.yaml")
        if base is None:
            base = build_base(cfg)
        f = 1 - (1 - 0.8) * undocumented_volume_share(base)  # CBO: ~8 of 10M undocumented enroll
        r = {"opt": k}
        for mode in ("demand", "delivered"):
            s = score_full(base, cfg, 2030, mode, cover_share=f)
            nb, npol = s.lines["nhe"]
            r[f"dNHE%_{mode}"] = 100 * (npol / nb - 1)
            r[f"dFed%GDP_{mode}"] = 100 * s.lines["new_federal_cost_gross"][1] / s.lines["gdp"][0]
        r["demand%"] = 100 * aggregate_uplift(base, cfg, "demand", exclude_ltc=False)
        r["delivered%"] = 100 * aggregate_uplift(base, cfg, "delivered", exclude_ltc=False)
        c = CBO[k]
        r.update({"CBO_dNHE%": c[0], "CBO_dFed%GDP": c[1], "CBO_demand%": c[2], "CBO_delivered%": c[3]})
        rows.append(r)
    t = pd.DataFrame(rows).set_index("opt").round(1)
    pd.set_option("display.width", 220)
    print(t.to_string())
    (ROOT / "output").mkdir(exist_ok=True)
    t.to_csv(ROOT / "output" / "benchmark_cbo_static.csv")


if __name__ == "__main__":
    main()
