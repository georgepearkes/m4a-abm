"""FRB/US soft-link checks (slow: each solve ~15s). Skipped when FRB/US is not installed."""
import numpy as np
import pandas as pd
import pytest

from m4a.config import Config
from m4a.macro.frbus_bridge import FRBUS_DIR, FRBUS_PY, run_frbus
from m4a.macro.internal import InternalMacro

pytestmark = pytest.mark.skipif(not (FRBUS_PY.exists() and (FRBUS_DIR / "pyfrbus").exists()),
                                reason="FRB/US not installed (docs/FRBUS_SETUP.md)")
COLS = ["net_outlays_pct", "taxes_pct", "comp_loss_pct", "hours_pct", "realloc_pct"]


def shocks(**kw):
    df = pd.DataFrame({"period": [str(p) for p in pd.period_range("2027Q1", periods=20, freq="Q")]})
    for c in COLS:
        df[c] = kw.get(c, 0.0)
    return df


def test_zero_shock_gives_zero():
    p = run_frbus(shocks())
    assert np.abs(p[["xgdp", "lur", "rff", "picxfe", "gfsrpn"]].values).max() < 1e-6


def test_transfer_shock_same_sign_as_internal():
    p = run_frbus(shocks(net_outlays_pct=1.0))          # deficit-financed transfer, 1% of GDP
    m = InternalMacro(Config())
    gdp0 = 30000.0
    x = dict(gdp0=gdp0, d_health_real=0.0, d_cons=0.6 * 0.01 * gdp0, d_invest=0.0, d_return_work=0.0,
             d_unearned=0.0, comp_after_tax0=12000.0, dL_health_k=0.0, displaced_k=0.0, emp0_k=163000.0,
             lf0_k=170000.0, avg_product_nonhealth=0.18, d_health_income=0.0, health_price_log=0.0,
             health_pce_share=0.17, deficit_abm=0.01 * gdp0)
    out = [m.step(dict(x)) for _ in range(8)]
    assert p.xgdp.iloc[4] > 0 and out[4]["gdp_pct"] > 0
    assert p.rff.iloc[7] > 0 and out[7]["ffr_pp"] > 0
    assert p.gfsrpn.iloc[4] < 0                          # deficit widens
