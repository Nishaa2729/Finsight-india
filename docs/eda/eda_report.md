# FinSight India — Formal EDA Report (Phase 5)

Generated: `2026-12-24 13:52:12` from PostgreSQL `analytics.vw_*` views (read-only).

## 1. Data Quality & Completeness Audit

| View | Rows | Span | Key Quality Check |
| :--- | ---: | :--- | :--- |
| `vw_upi_monthly_kpis` | 128 | `201604..202611` | Distinct months=128, null_vol=0, null_uptime=128, null_td=128, null_bd=128 |
| `vw_phonepe_upi_quarterly_share` | 43 | `20162..20264` | Partial UPI quarters=1, full overlapping quarters=35 |
| `vw_phonepe_state_summary_qtr` | 1260 | `20181..20263` | States/UTs=36, null_registered_users=0 |
| `vw_phonepe_category_mix_qtr` | 3779 | `20181..20263` | Categories=3 |
| `vw_phonepe_top_districts_latest` | 789 | `20263` | null_avg_ticket=0 |
| `vw_rbi_ombudsman_summary` | 22 | `FY2022-23..FY2025-26` | Distinct report_table_ref slices=4 |

## 2. NPCI UPI Seasonality, Shocks & Ticket Size

### Median MoM Daily Volume % by Calendar Month (2021+)
| Month | Median MoM Daily % | Observations |
| :--- | ---: | ---: |
| Jan | +1.56% | 6 |
| Feb | +5.47% | 6 |
| Mar | +4.00% | 6 |
| Apr | +2.14% | 6 |
| May | +1.56% | 6 |
| Jun | +2.00% | 6 |
| Jul | +2.86% | 6 |
| Aug | +4.14% | 6 |
| Sep | +3.46% | 6 |
| Oct | +4.43% | 6 |
| Nov | +1.96% | 6 |
| Dec | +3.66% | 5 |

### Sharpest Monthly Shocks (2018+, Calendar-Adjusted Daily Volume)
* **Largest drops:** `202004` (-17.16%), `202003` (-12.01%), `201905` (-9.21%)
* **Largest jumps:** `201806` (+34.37%), `201809` (+34.36%), `201802` (+24.90%)

### Average Ticket Size Evolution (Median of Monthly Avg Ticket)
| Calendar Year | Median Avg Ticket | Active Months |
| ---: | ---: | ---: |
| 2017 | Rs 2,960.78 | 12 |
| 2021 | Rs 1,851.04 | 12 |
| 2023 | Rs 1,564.51 | 12 |
| 2025 | Rs 1,312.28 | 12 |
| 2026 | Rs 1,273.17 | 11 |

## 3. PhonePe District Concentration & Skewness (Latest Quarter)
* **Districts reported:** 789
* **Total TPV:** Rs 4,512,938.85 Cr
* **Mean vs. Median TPV:** Rs 5,719.82 Cr vs. Rs 2,809.10 Cr (mean is 2.04x median)
* **IQR spread:** Q1=Rs 878.21 Cr, Q3=Rs 6,553.93 Cr, upper fence=Rs 15,067.51 Cr (50 high-end outliers)
* **Moment skewness:** 10.70 (strongly right-skewed when >> 1)
* **Pareto concentration:** Top 10 = **18.81%**, Top 20 = **25.74%**, Top 50 = **39.48%**, Bottom 50% of districts = **9.10%**
### Top 10 Districts by TPV
| Rank | State | District | TPV (Rs Cr) | Share % | Avg Ticket |
| ---: | :--- | :--- | ---: | ---: | ---: |
| 1 | Karnataka | bengaluru urban district | 238,075.42 | 5.28% | Rs 1,043.32 |
| 2 | Maharashtra | pune district | 111,546.32 | 2.47% | Rs 886.49 |
| 3 | Telangana | rangareddy district | 110,685.11 | 2.45% | Rs 1,218.01 |
| 4 | Telangana | medchal malkajgiri district | 95,471.31 | 2.12% | Rs 1,188.71 |
| 5 | Rajasthan | jaipur district | 74,955.96 | 1.66% | Rs 1,095.58 |
| 6 | Telangana | hyderabad district | 70,024.42 | 1.55% | Rs 1,130.79 |
| 7 | Andhra Pradesh | visakhapatnam district | 39,990.21 | 0.89% | Rs 1,230.51 |
| 8 | Maharashtra | nashik district | 37,749.17 | 0.84% | Rs 1,143.89 |
| 9 | Haryana | gurugram district | 35,572.45 | 0.79% | Rs 795.72 |
| 10 | Madhya Pradesh | indore district | 34,631.79 | 0.77% | Rs 949.42 |
## 4. State User Engagement Correlation (Quarter `20263`)

* **Missing fields in latest quarter (out of 36 states/UTs):** null_opens_per_user=36, null_tx_per_user=0, null_avg_ticket=0
* **Pearson r (`opens_per_registered_user` vs `tx_per_registered_user`):** N/A (n=0)
* **Pearson r (`registered_users` vs `tx_count_mn`):** 0.902 (n=36)

| Extreme | State | Tx / User | Opens / User | Avg Ticket |
| :--- | :--- | ---: | ---: | ---: |
| Top | Telangana | 109.07 | N/A | Rs 1,277.27 |
| Top | Andhra Pradesh | 97.99 | N/A | Rs 1,361.99 |
| Top | Karnataka | 88.76 | N/A | Rs 1,135.37 |
| Bottom | Tripura | 19.70 | N/A | Rs 1,121.63 |
| Bottom | Manipur | 14.01 | N/A | Rs 1,509.81 |
| Bottom | Mizoram | 13.87 | N/A | Rs 1,268.30 |

## 5. Reconciliation, Category Continuity & RBI Slice Check
### PhonePe Pulse vs. NPCI UPI (Full 3-Month Quarters)
* **Full quarters analyzed:** 35 (`20181..20263`)
* **Volume ratio range:** min=26.32%, median=51.46%, max=58.30% (latest=55.89%)
* **Value ratio range:** min=25.91%, median=49.67%, max=53.17% (latest=50.66%)
### PhonePe Category Timeline Continuity
| Category | Quarters Present | Span | Total Tx (Mn) |
| :--- | ---: | :--- | ---: |
| Retail | 35 | `20181..20263` | 282,791.44 |
| P2P | 35 | `20181..20263` | 161,293.80 |
| Utility | 35 | `20181..20263` | 33,725.26 |
### RBI Ombudsman FY2025-26 Credit Card Slice Check
* National Credit Cards (`Appendix 1.5`): **66,043** vs. sum of 6 published RE groups: **65,848** (gap = **195** smaller/unlisted entities).