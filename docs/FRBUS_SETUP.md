# Adding FRB/US (optional)

FRB/US is the Federal Reserve Board's model of the US economy. **It is not included in this repository.** We use it unmodified,
through the Board's own Python package, PyFRB/US. The Board publishes it as US government work in the public domain; we link to
the source so you get the official version and can see exactly what is ours and what is theirs.

- Project page: https://www.federalreserve.gov/econres/us-models-about.htm
- Python package (code and equations): https://www.federalreserve.gov/econres/files/pyfrbus.zip
- Data: https://www.federalreserve.gov/econres/files/data_only_package.zip

Without it, everything runs on the model's internal macro block except `run.py frbus` and `run.py scenarios --frbus`.

## Install
FRB/US needs pandas below 3, so it gets its own environment. We ran it on Python 3.11.

1. `python -m m4a.macro.update_frbus` downloads the package and data from the Board into `frbus/` (git-ignored).
   By hand instead: unzip `pyfrbus.zip` so that `frbus/pyfrbus/setup.py` exists, then put `LONGBASE.TXT` from
   `data_only_package.zip` in `frbus/pyfrbus/data/`.
2. Create the environment and install the package (it has many dependencies; this took us about 15 minutes):
```
python3.11 -m venv frbus/.venv
frbus/.venv/bin/python -m pip install -e frbus/pyfrbus          # Windows: py -3.11 -m venv ... and frbus\.venv\Scripts\python
```
3. Check it: `python -m pytest tests/test_frbus_bridge.py -q` should report 2 passed, not skipped.

## Update the data
`python -m m4a.macro.update_frbus --check` compares your files with the Board's. Without `--check` it updates the data file and
keeps the old one in `frbus/archive/`, because the Board serves only the latest; `--restore <file>` goes back to it. Add
`--package` to update the model package too. After an update, rerun `run.py frbus` and `run.py scenarios --frbus`.

## Keep it elsewhere
A folder named `frbus` next to this repository also works. For any other place, set `M4A_FRBUS_DIR` (folder holding `pyfrbus/`) and, if needed, `M4A_FRBUS_PYTHON` (its interpreter).

## Version behind the published results
PyFRB/US 1.1.1 with the data vintage the Board posted on 2026-02-26. The Board updates the data, so newer files give slightly
different results: with the data posted 2026-11-04, central-case GDP in 2036 is -2.30% instead of -2.24%, and the deficit 2.48% of GDP
instead of 2.46%. SHA-256 of the files we used:
```
data/LONGBASE.TXT  e9df6ad21f5313e42dea8e7d9983c3e1a0604594c90b8cb8220592a1b21d95ca
models/model.xml   3227f4d2a1d48d6c59e055b11c719a2c40f29e2dfd5094601ec16c24fdd4f24b
```

## What is ours
`frbus_side/run_m4a_shock.py` turns our results into FRB/US shocks and `m4a/macro/frbus_bridge.py` runs it. The mapping is in
`DOCUMENTATION.md` section 5. The Federal Reserve has no connection to this project and does not endorse its results.
