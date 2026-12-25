# FinSight India — Digital Payments & Consumer Trust

End-to-end analytics warehouse, forecasting pipeline, and interactive Streamlit dashboard combining **NPCI UPI** monthly statistics, **PhonePe Pulse** quarterly state/district data, and **RBI Ombudsman** annual complaint records (`2024–25`). *(World Bank Global Findex 2025 survey microdata is planned for a future phase and is not yet loaded into the active PostgreSQL schema.)*

---

## Key Highlights

- **PostgreSQL 16 Galaxy Schema (`analytics`):** **14 tables / 6 analytical views** holding **59,334 live fact rows** across **6 populated fact tables + 1 intentional stub**.
- **Data Freshness:** NPCI UPI monthly totals through **Nov 2026**; PhonePe Pulse through **2026 Q3** (`release=pulse-2018Q1-2026Q3-1239e9f`); RBI Ombudsman annual complaints (`2024–25`).
- **Interactive Dashboard (`dashboard/app.py`):** 5-tab **Streamlit** app styled with a unified navy-and-teal light theme (`.streamlit/config.toml`) and connected via a session-locked **read-only** helper (`src/db_utils.py`).
- **6-Month UPI Forecast (`src/09_forecast_upi.py`):** Chronological 12-month holdout backtest selecting `Ridge: Linear Trend + Seasonality` (**5.54% MAPE**, **42.65 Mn/day RMSE**).
- **Automated Documentation & Audit:** Live schema dictionary (`docs/data_dictionaries/data_dictionary.md`) and ETL audit table (`analytics.etl_run_log`).

---

## Dashboard Overview

Run `streamlit run dashboard\app.py` to launch all 5 tabs locally at `http://localhost:8501`:

1. **Macro UPI Growth** — Monthly volume/value KPIs and long-run adoption trends.
2. **PhonePe & States** — Quarterly state comparisons, reconciliation, and category mix.
3. **District Concentration** — Top districts and geographic concentration analysis.
4. **RBI Consumer Trust** — Annual Ombudsman complaint breakdown and trust metrics.
5. **Data Quality & Lineage** — Live table/view inventory, `analytics.etl_run_log` audit table, and read-only session status.

---

## Data Quality & ETL Audit (`analytics.etl_run_log`)

Across **18 logged ETL runs**: **16 `PASS`**, **0 `FAIL`**, and **2 `WARN`**.

- Both `WARN` entries (`run_id = 3` and `run_id = 7`, `source_code = 'PHONEPE_PULSE'`, `release=pulse-2018Q1-2026Q3-1239e9f`) targeted **`analytics.fact_phonepe_user_qtr`**, logging `rows_read = 1260`, `rows_loaded = 0`, and `null_key_rows = 1260`.
- Rather than inserting orphaned rows, the pipeline skipped loading and kept the table as a documented stub pending a key-mapping update in `src/02_load_phonepe.py`.

---

## Phase 8 — NPCI UPI Volume Forecast (6-Month Horizon)

`src/09_forecast_upi.py` models calendar-adjusted **`avg_daily_tx_mn`** (removing 28/30/31-day distortions) from the 2021+ series using a linear time trend plus 1st and 2nd annual Fourier harmonics (`sin`/`cos`, 12-month period) inside a `StandardScaler` + `Ridge(alpha=1.0)` pipeline.

### 12-Month Holdout Backtest Metrics

| Model | MAE (Mn/day) | RMSE (Mn/day) | MAPE (%) | Bias (Mn/day) |
| :--- | ---: | ---: | ---: | ---: |
| **Ridge: Linear Trend + Seasonality** | **42.18** | **42.65** | **5.54%** | **-42.18** |
| Naive (Last Value) | 76.82 | 87.13 | 9.86% | -76.82 |
| Seasonal Naive (YoY) | 147.09 | 147.23 | 19.45% | -147.09 |
| Ridge: Log-Linear Trend + Seasonality | 291.48 | 307.60 | 37.83% | 291.48 |

*Model diagnostic:* Because `MAE` equals `-Bias` (`42.18` vs. `-42.18`), actual holdout volume slightly outpaced the linear trend in every holdout month, whereas pure log-linear extrapolation severely overshot (`+291.48` bias). A future iteration can evaluate damped-growth or piecewise-linear trend terms.

### Projected Next 6 Months (Refit on Full 2021+ History)

| Month | Days | Forecast Avg Daily (Mn/day) | Approx. Band (±1.96 × RMSE) | Implied Monthly Volume (Mn) |
| :--- | ---: | ---: | ---: | ---: |
| **Dec 2026** (`2026-12-01`) | 31 | 806.51 | 722.92 – 890.10 | 25,001.79 |
| **Jan 2027** (`2027-01-01`) | 31 | 819.96 | 736.37 – 903.55 | 25,418.75 |
| **Feb 2027** (`2027-02-01`) | 28 | 836.10 | 752.50 – 919.69 | 23,410.74 |
| **Mar 2027** (`2027-03-01`) | 31 | 850.10 | 766.51 – 933.70 | 26,353.22 |
| **Apr 2027** (`2027-04-01`) | 30 | 858.72 | 775.12 – 942.31 | 25,761.52 |
| **May 2027** (`2027-05-01`) | 31 | 863.59 | 780.00 – 947.18 | 26,771.31 |

*Note: Forecast bands are illustrative residual bands based on holdout RMSE and assume stable error variance.*

![NPCI UPI 6-Month Volume Forecast](docs/charts/06_upi_volume_forecast.png)

---

## Project Structure

```text
Finsight-india/
├── .streamlit/
│   └── config.toml                          # Light/teal theme & localhost server settings
├── dashboard/
│   └── app.py                               # 5-tab interactive Streamlit dashboard
├── docs/
│   ├── charts/
│   │   ├── 01_upi_monthly_growth.png
│   │   ├── 02_upi_seasonality.png
│   │   ├── 03_district_concentration.png
│   │   ├── 04_phonepe_reconciliation_and_depth.png
│   │   ├── 05_rbi_ombudsman_overview.png
│   │   └── 06_upi_volume_forecast.png       # Phase 8 backtest + 6-month forecast plot
│   └── data_dictionaries/
│       ├── data_dictionary.md               # Auto-generated live schema dictionary
│       └── phonepe_inspection.txt
├── exports/
│   ├── vw_upi_monthly_kpis.csv
│   ├── vw_phonepe_state_summary_qtr.csv
│   ├── vw_phonepe_category_mix_qtr.csv
│   ├── vw_phonepe_top_districts_latest.csv
│   ├── vw_phonepe_upi_quarterly_share.csv
│   ├── vw_rbi_ombudsman_summary.csv
│   ├── upi_forecast_backtest_metrics.csv
│   └── upi_volume_forecast_6m.csv
├── sql/
│   ├── 01_schema.sql                        # Galaxy schema & lineage tables
│   └── 02_analytics_views.sql               # 6 analytical SQL views
├── src/
│   ├── db_utils.py                          # PostgreSQL connector (read-only option)
│   ├── 01_inspect_phonepe.py
│   ├── 02_load_phonepe.py
│   ├── 03_load_npci.py
│   ├── 04_load_rbi.py
│   ├── 05_build_views.py
│   ├── 06_eda.py
│   ├── 07_export_and_charts.py
│   ├── 08_generate_data_dictionary.py
│   └── 09_forecast_upi.py                   # Phase 8 Ridge + Fourier forecasting
├── requirements.txt
└── README.md
```

---

## Quickstart (Windows / PowerShell)

1. **Activate your virtual environment and install dependencies:**
   ```powershell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Configure PostgreSQL credentials in a local `.env` file** (excluded by `.gitignore`) with the connection settings expected by `src/db_utils.py`.
3. **Run the pipeline & artifacts (if rebuilding from scratch):**
   ```powershell
   python src\05_build_views.py
   python src\07_export_and_charts.py
   python src\08_generate_data_dictionary.py
   python src\09_forecast_upi.py
   ```
4. **Launch the live dashboard:**
   ```powershell
   streamlit run dashboard\app.py
   ```

---

## Future Enhancements

- Resolve key mapping for `analytics.fact_phonepe_user_qtr` in `src/02_load_phonepe.py` (currently a 1,260-row `WARN` stub).
- Test damped-growth or piecewise-linear trend features in `src/09_forecast_upi.py` to reduce the `-42.18` Mn/day linear holdout bias.
- Ingest World Bank Global Findex 2025 survey microdata into the warehouse.