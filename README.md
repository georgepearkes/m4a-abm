# Medicare for All: macro agent-based model

Agent-based model of what US Medicare for All could do to health jobs, hospitals, income flows, GDP and the federal deficit,
2027-2036. Results are model output, not forecasts. **Explore them at https://m4a.peark.es**; tables are in `results/`.

## Install (Python 3.11+)
```
pip install -r requirements.txt
python -m m4a.data.meps              # once: downloads MEPS survey data from AHRQ (terms in docs/DATA.md)
```
## Run
```
python run.py sim                    # central case, by quarter             -> output/sim/
python run.py scenarios              # bills, variants and CBO options      -> output/scenarios/
python run.py mc | tornado | grid    # uncertainty and sensitivity
python run.py --help                 # everything else; add --config configs/scenarios/<name>.yaml for one scenario
python -m pytest tests -q
```
The published GDP and deficit figures for named scenarios use the Federal Reserve's FRB/US model. It is **not included**:
[docs/FRBUS_SETUP.md](docs/FRBUS_SETUP.md) says where to get it. Everything else runs without it.

Guide: [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md) | Data: [docs/DATA.md](docs/DATA.md) | Choices: [docs/DECISIONS.md](docs/DECISIONS.md) | License: [MIT](LICENSE)
