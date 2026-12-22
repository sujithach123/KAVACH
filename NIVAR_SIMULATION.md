> Historical research archive — not the connected KAVACH application or measured pilot impact. Run commands from repository root.
# KAVACH — Cyclone Nivar seed distribution simulation

Reproducible historical-data scenario using the Andhra Pradesh Commissionerate of
Agriculture's Rabi 2020–21 Weekly Reports 12 and 13 (5 and 12 January 2021).
Cyclone Nivar occurred in November 2020; the seed distribution snapshots are from January 2021.

## Run locally

Install Python 3.10+ (tested with Python 3.12.16). From this directory:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python kavach_simulation.py --out results
python -m unittest discover -s tests -v
```

The original workbook uses 50% recovery and 50% capacity. To explore a 20%
recovery assumption instead, without overwriting the default results:

```bash
python kavach_simulation.py --recovery 0.20 --capacity 0.50 --out results_20
```

Both rates are fractions between 0 and 1. No internet or private farmer data is
required to run after installation.

## Model

For each district, gap = paid farmer count − distributed farmer count.
Simulated additions = min(floor(gap × recovery), floor(gap × capacity)).
Simulated distributed = reported distributed + simulated additions.
Rounding happens separately for every district. Registration and payment
remain fixed. This is a deterministic sensitivity scenario, not a predictive
machine-learning model or field trial.

### Default workbook comparison

| Measure | Count |
| --- | ---: |
| Reported registered | 77,924 |
| Reported paid | 73,252 |
| Reported distributed | 69,481 |
| Paid minus distributed | 3,771 |
| Hypothetical additional completions | 1,884 |
| Simulated distributed | 71,365 |
| Remaining count gap | 1,887 |

Recovery sweep at 50% capacity: 0%, 25%, 50%, 75%, 100% yields 0, 939,
1,884, 1,884, 1,884 respectively.

## Repository contents

- `kavach_simulation.py`: simulation, exports and chart generation.
- `data/`: original transcribed district CSVs, including published totals.
  The script embeds identical rows to preserve the original implementation.
- `tests/`: automated regression and boundary tests.
- `results/`: default reproducible model JSON, CSVs and three PNG graphs.
- `requirements.txt`: tested matplotlib dependency.
- `VALIDATION.md`: comparison with the supplied workbooks.

## Sources and interpretation

Original report URLs as recorded in the supplied source code:
- [Weekly Report 12](https://apagrisnet.gov.in/2020/weekly/June/weekly_report_%28Rabi%29_12_06-01-2021.pdf)
- [Weekly Report 13](https://apagrisnet.gov.in/2020/weekly/June/weekly_report_%28Rabi%29_13_12-01-2021.pdf)

Transcribed published statewide totals are preserved separately from district
sums. Minor differences in published quantities and monetary totals are not
silently corrected. The 5 January and 12 January distribution stages use
different labels (RBK and D Krishi). They are snapshots, not matched orders.
The reported paid-to-distributed difference is not proof that 3,771 distinct
farmers never received seed. Coverage is registered seed quantity divided by
indent quantity, not the percentage of eligible farmers reached.
The model cannot verify inventory, farmer tenure, pickup dates, planting
deadlines, implementation costs or yield. Simulated additions are conditional
assumptions, not measured KAVACH impact.

## Interactive frontend

Open `frontend/index.html` directly in your browser. See `frontend/README.md` for the UX direction, workflow, limitations and how to rebuild from the original model. The app is an offline-ready interactive prototype, not a production farmer data service.

## API-connected backend

See `backend/README.md` for the FastAPI/Python API, real provider OTP configuration, SQLite development and PostgreSQL integration setup, role-scoped UI, tests and production deployment checklist. The original simulation and demo frontend are preserved.
