"""Build the standalone results site (published at m4a.peark.es) from m4a/outputs/web/index.html.

The page calls a small `dash` runtime. A ~60-line shim provides it
(dash.data, dash.draw, dash.onData, dash.colors) over static files, and CSS variables stand in for the
platform's design tokens. Result: output/site/ = index.html + results.html (full tables) + data/ + d3.min.js (vendored).

Run: python -m m4a.outputs.dashboard && python -m m4a.outputs.site [--d3 path/to/d3.min.js]
"""
from __future__ import annotations

import argparse
import shutil
from datetime import date
from pathlib import Path

from ..config import ROOT
from .results_page import build_results

DASH = ROOT / "output" / "dashboard"
SITE = ROOT / "output" / "site"
FILES = {"grid": "grid.csv", "grid_paths": "grid_paths.csv", "scenarios": "scenarios.json",
         "tornado": "tornado.json", "closures": "closures.json"}

TOKENS = """
:root {
  --font-anthropic-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Calibri, Roboto, Helvetica, Arial, sans-serif;
  --font-anthropic-serif: Georgia, "Times New Roman", serif;
  --cds-font-size-caption: 12.5px; --cds-font-size-body: 15px; --cds-font-size-heading: 19px; --cds-font-size-title: 28px;
  --cds-font-weight-medium: 600;
  --cds-gap-xs: 4px; --cds-gap-sm: 8px; --cds-gap-md: 14px; --cds-gap-lg: 20px; --cds-gap-xl: 32px;
  --cds-pad-sm: 8px; --cds-pad-md: 12px; --cds-pad-lg: 18px; --cds-radius: 8px;
  --color-fg: #1a1f2b; --color-fg-muted: #5f6673; --color-bg: #ffffff; --color-panel: #f7f8fa;
  --color-border-line: #e1e4ea; --color-ok: #00873e; --color-warn: #b26b00; --color-bad: #c00000;
  --c0: #002060; --c1: #5b9bd5; --c2: #00b050; --c3: #c00000; --c4: #a5a5a5; --c5: #ed7d31;
  --cds-chart-muted: #a5a5a5; --cds-chart-status-critical: #c00000;
  --cds-chart-grid: #eceef2; --cds-chart-axis: #c9ced6; --cds-chart-reference: #7b8494;
  --cds-surface-popover: #ffffff; --cds-border: #d5d9e0; --cds-shadow-popover: 0 4px 14px rgba(0,0,0,.12);
  --cds-text-secondary: #5f6673;
}
@media (prefers-color-scheme: dark) {
  :root {
    --color-fg: #e8eaef; --color-fg-muted: #a3a9b5; --color-bg: #14171d; --color-panel: #1c2028;
    --color-border-line: #2c313b; --color-ok: #3ccf7a; --color-bad: #ff6b6b;
    --c0: #6fa8ff; --c1: #9cc7ee; --cds-chart-status-critical: #ff6b6b;
    --cds-chart-grid: #252a33; --cds-chart-axis: #3a404b; --cds-chart-reference: #8a92a0;
    --cds-surface-popover: #222731; --cds-border: #353b46; --cds-text-secondary: #a3a9b5;
  }
}
html, body { margin: 0; background: var(--color-bg); }
.site-wrap { max-width: 1180px; margin: 0 auto; padding: 28px 20px 48px; }
.site-foot { margin-top: 36px; font-size: 12.5px; color: var(--color-fg-muted); font-family: var(--font-anthropic-sans); }
.site-foot a { color: inherit; }
.site-wrap a { color: var(--c0); }
"""

SHIM = """
(function () {
  const FILES = %s;
  const store = {}, draws = new Map(), onData = [];
  const colors = ['var(--c0)', 'var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)'];
  const runDraw = (name) => {
    const fn = draws.get(name);
    if (!fn) return;
    document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => {
      try { fn(el); } catch (e) { console.error('draw ' + name, e); }
    });
  };
  const runAll = () => {
    onData.forEach((f) => { try { f(); } catch (e) { console.error(e); } });
    draws.forEach((_, n) => runDraw(n));
  };
  window.dash = {
    colors,
    data(id) { return store[id] || { status: 'loading', data: [], columns: [] }; },
    draw(name, fn) { if (fn) { draws.set(name, fn); } else { runDraw(name); } },
    onData(fn) { onData.push(fn); try { fn(); } catch (e) { console.error(e); } },
  };
  Object.entries(FILES).forEach(([id, file]) => {
    const url = 'data/' + file;
    const p = file.endsWith('.csv') ? d3.csv(url) : d3.json(url).then((j) => (j && Array.isArray(j.rows) ? j.rows : j));
    p.then((rows) => { store[id] = { status: 'ok', data: rows, columns: rows.columns || [] }; runAll(); })
     .catch((e) => { console.error(id, e); store[id] = { status: 'error', data: [], message: String(e) }; runAll(); });
  });
  let t = null, lastW = 0;
  window.addEventListener('resize', () => {
    if (Math.abs(window.innerWidth - lastW) < 8) return;
    lastW = window.innerWidth;
    clearTimeout(t); t = setTimeout(runAll, 150);
  });
  window.addEventListener('load', () => { lastW = window.innerWidth; runAll(); });
})();
"""


def build(d3_path: Path) -> Path:
    page = (Path(__file__).parent / "web" / "index.html").read_text(encoding="utf-8")
    page = "\n".join(l for l in page.splitlines() if not l.startswith('<meta name="dash-'))
    import json
    for anchor, link in (('  </header>\n', '<p><a href="results.html">Full results tables</a></p>\n'),
                         ('  <section class="card" id="tornado"', '<p><a href="results.html">See every scenario, year and sensitivity in the full results tables</a></p>\n\n')):
        if page.count(anchor) != 1:
            raise ValueError(f"dashboard page changed: cannot place the results link at {anchor!r}")
        page = page.replace(anchor, link + anchor)
    foot = (f'<footer class="site-foot">Model results as of {date.today():%B %d, %Y}. Built from an agent-based model '
            'of Medicare for All with a soft link to the Federal Reserve\'s FRB/US model. Results are model output, not '
            'forecasts. <a href="https://peark.es">peark.es</a></footer>')
    html = ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>Medicare for All: macro ABM explorer</title>\n"
            "<meta name=\"description\" content=\"Agent-based model of the macroeconomic effects of Medicare for All: "
            "health jobs, income disruption, GDP and the deficit under alternative designs.\">\n"
            f"<style>{TOKENS}</style>\n<script src=\"d3.min.js\"></script>\n<script>{SHIM % json.dumps(FILES)}</script>\n"
            f"</head>\n<body>\n<div class=\"site-wrap\">\n{page}\n{foot}\n</div>\n</body>\n</html>\n")
    SITE.mkdir(parents=True, exist_ok=True)
    for p in SITE.iterdir():          # clear old files but keep a hosting link folder if present
        if p.name == ".netlify":
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    (SITE / "index.html").write_text(html, encoding="utf-8")
    (SITE / "data").mkdir(exist_ok=True)
    for f in FILES.values():
        shutil.copy2(DASH / f, SITE / "data" / f)
    shutil.copy2(d3_path, SITE / "d3.min.js")
    build_results(SITE, TOKENS, foot)
    (SITE / "_headers").write_text("/data/*\n  Cache-Control: public, max-age=3600\n", encoding="utf-8")
    return SITE


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--d3", default=str(Path(__file__).parent / "vendor" / "d3.min.js"))
    a = ap.parse_args()
    out = build(Path(a.d3))
    print(f"wrote {out}: " + ", ".join(sorted(p.name for p in out.rglob('*') if p.is_file())))
