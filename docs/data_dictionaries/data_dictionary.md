# FinSight India - Live Data Dictionary (`analytics` schema)

Auto-generated from PostgreSQL `information_schema` on `2026-12-25 12:30:29` by `src/08_generate_data_dictionary.py`.

## Object Inventory

| Object | Role | Live Rows | Grain |
| :--- | :--- | ---: | :--- |
| `analytics.dim_bank_group` | Dimension | 7 | 1 row = 1 RBI Regulated Entity (RE) group |
| `analytics.dim_data_source` | Dimension | 6 | 1 row = 1 ingested dataset/source |
| `analytics.dim_fiscal_year` | Dimension | 11 | 1 row = 1 Indian financial year (Apr-Mar) |
| `analytics.dim_month` | Dimension | 128 | 1 row = 1 calendar month (YYYYMM) |
| `analytics.dim_quarter` | Dimension | 43 | 1 row = 1 calendar quarter (YYYYQ) |
| `analytics.dim_state` | Dimension | 36 | 1 row = 1 Indian State or Union Territory |
| `analytics.etl_run_log` | Audit Log | 18 | 1 row = 1 ETL execution or backfill entry |
| `analytics.fact_findex_india_survey` | Fact (Placeholder) | 0 | 1 row = survey_year x respondent_key |
| `analytics.fact_npci_upi_monthly` | Fact | 128 | 1 row = 1 calendar month (201604..202611) |
| `analytics.fact_phonepe_district_tx_qtr` | Fact | 27,405 | 1 row = state x district x quarter x release_tag |
| `analytics.fact_phonepe_merchant_qtr` | Fact | 26,740 | 1 row = state x district x quarter x release_tag |
| `analytics.fact_phonepe_state_tx_qtr` | Fact | 3,779 | 1 row = state x quarter x tx_category x release_tag |
| `analytics.fact_phonepe_user_qtr` | Fact | 1,260 | 1 row = state x quarter x release_tag |
| `analytics.fact_rbi_complaints_annual` | Fact | 22 | 1 row = FY x report_table_ref x bank_group x category |
| `analytics.vw_phonepe_category_mix_qtr` | SQL View | 3,779 | 1 row = state x quarter x tx_category |
| `analytics.vw_phonepe_state_summary_qtr` | SQL View | 1,260 | 1 row = state x quarter |
| `analytics.vw_phonepe_top_districts_latest` | SQL View | 789 | 1 row = district in MAX(quarter_key) |
| `analytics.vw_phonepe_upi_quarterly_share` | SQL View | 43 | 1 row = 1 calendar quarter with PhonePe or NPCI data |
| `analytics.vw_rbi_ombudsman_summary` | SQL View | 22 | 1 row = FY x report_table_ref x entity group x category |
| `analytics.vw_upi_monthly_kpis` | SQL View | 128 | 1 row = 1 calendar month |

## Detailed Schema & Constraints

### `analytics.dim_bank_group` (Dimension, 7 rows)
* **Grain:** 1 row = 1 RBI Regulated Entity (RE) group
* **Notes / Caveats:** Standardizes entity names for Appendix 1.3 and 1.5 slices.
* **Constraints:** PRIMARY KEY (`bank_group_id`); UNIQUE (`bank_group_name`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `bank_group_id` | `integer` | NO | nextval('analytics.dim_bank_group_bank_group_id_seq'::regclass) |
| `bank_group_name` | `character varying` | NO | - |

### `analytics.dim_data_source` (Dimension, 6 rows)
* **Grain:** 1 row = 1 ingested dataset/source
* **Notes / Caveats:** Tracks publisher, release edition, grain, and caveat notes for lineage.
* **Constraints:** PRIMARY KEY (`source_id`); UNIQUE (`source_code`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `source_id` | `integer` | NO | nextval('analytics.dim_data_source_source_id_seq'::regclass) |
| `source_code` | `character varying` | NO | - |
| `source_name` | `character varying` | NO | - |
| `publisher` | `character varying` | NO | - |
| `edition_or_release` | `character varying` | YES | - |
| `data_grain` | `character varying` | NO | - |
| `caveat_note` | `text` | YES | - |
| `created_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.dim_fiscal_year` (Dimension, 11 rows)
* **Grain:** 1 row = 1 Indian financial year (Apr-Mar)
* **Notes / Caveats:** Bridges RBI annual reporting with calendar quarters and months.
* **Constraints:** PRIMARY KEY (`fy_code`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `fy_code` | `character varying` | NO | - |
| `fy_start_date` | `date` | NO | - |
| `fy_end_date` | `date` | NO | - |

### `analytics.dim_month` (Dimension, 128 rows)
* **Grain:** 1 row = 1 calendar month (YYYYMM)
* **Notes / Caveats:** Links NPCI monthly grain upward to quarter and fiscal year.
* **Constraints:** FOREIGN KEY (`fy_code`); FOREIGN KEY (`quarter_key`); PRIMARY KEY (`month_key`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `month_key` | `integer` | NO | - |
| `calendar_year` | `smallint` | NO | - |
| `calendar_month` | `smallint` | NO | - |
| `month_start` | `date` | NO | - |
| `quarter_key` | `integer` | YES | - |
| `fy_code` | `character varying` | YES | - |

### `analytics.dim_quarter` (Dimension, 43 rows)
* **Grain:** 1 row = 1 calendar quarter (YYYYQ)
* **Notes / Caveats:** Links PhonePe quarterly grain to dim_fiscal_year.
* **Constraints:** FOREIGN KEY (`fy_code`); PRIMARY KEY (`quarter_key`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `quarter_key` | `integer` | NO | - |
| `calendar_year` | `smallint` | NO | - |
| `calendar_quarter` | `smallint` | NO | - |
| `quarter_start` | `date` | NO | - |
| `fy_code` | `character varying` | YES | - |

### `analytics.dim_state` (Dimension, 36 rows)
* **Grain:** 1 row = 1 Indian State or Union Territory
* **Notes / Caveats:** Conformed numeric state_id shared across PhonePe facts.
* **Constraints:** PRIMARY KEY (`state_id`); UNIQUE (`state_slug`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `state_id` | `integer` | NO | nextval('analytics.dim_state_state_id_seq'::regclass) |
| `state_slug` | `character varying` | NO | - |
| `state_name` | `character varying` | NO | - |
| `region` | `character varying` | YES | - |
| `entity_type` | `character varying` | YES | 'State'::character varying |

### `analytics.etl_run_log` (Audit Log, 18 rows)
* **Grain:** 1 row = 1 ETL execution or backfill entry
* **Notes / Caveats:** Tracks rows_read, rows_loaded, null_key_rows, and PASS/WARN/FAIL status.
* **Constraints:** FOREIGN KEY (`source_code`); PRIMARY KEY (`run_id`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `run_id` | `bigint` | NO | nextval('analytics.etl_run_log_run_id_seq'::regclass) |
| `source_code` | `character varying` | NO | - |
| `target_table` | `character varying` | NO | - |
| `rows_read` | `integer` | YES | - |
| `rows_loaded` | `integer` | YES | - |
| `null_key_rows` | `integer` | YES | 0 |
| `validation_status` | `character varying` | NO | - |
| `notes` | `text` | YES | - |
| `executed_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_findex_india_survey` (Fact (Placeholder), 0 rows)
* **Grain:** 1 row = survey_year x respondent_key
* **Notes / Caveats:** Schema placeholder for respondent-level Findex India survey microdata (sampling_weight, strata_code, psu_code, demographics, account/digital-payment flags). Currently unpopulated (0 rows).
* **Constraints:** FOREIGN KEY (`source_id`); PRIMARY KEY (`id`); UNIQUE (`survey_year, respondent_key`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_findex_india_survey_id_seq'::regclass) |
| `source_id` | `integer` | NO | - |
| `survey_year` | `smallint` | NO | 2025 |
| `respondent_key` | `character varying` | NO | - |
| `sampling_weight` | `numeric` | YES | - |
| `strata_code` | `character varying` | YES | - |
| `psu_code` | `character varying` | YES | - |
| `urban_rural` | `character varying` | YES | - |
| `gender` | `character varying` | YES | - |
| `income_quintile` | `character varying` | YES | - |
| `education_level` | `character varying` | YES | - |
| `age_years` | `smallint` | YES | - |
| `has_account` | `smallint` | YES | - |
| `made_or_recv_digital_pmt` | `smallint` | YES | - |
| `has_internet_access` | `smallint` | YES | - |
| `has_mobile_phone` | `smallint` | YES | - |
| `saved_any` | `smallint` | YES | - |
| `raw_attributes` | `jsonb` | YES | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_npci_upi_monthly` (Fact, 128 rows)
* **Grain:** 1 row = 1 calendar month (201604..202611)
* **Notes / Caveats:** Loaded via UPSERT on month_key. uptime_pct, technical_decline_pct, and business_decline_pct are NULL in the CSV mirror.
* **Constraints:** FOREIGN KEY (`month_key`); FOREIGN KEY (`source_id`); PRIMARY KEY (`id`); UNIQUE (`month_key`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_npci_upi_monthly_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `month_key` | `integer` | NO | - |
| `live_banks` | `integer` | YES | - |
| `tx_volume_mn` | `numeric` | YES | - |
| `tx_value_cr` | `numeric` | YES | - |
| `uptime_pct` | `numeric` | YES | - |
| `technical_decline_pct` | `numeric` | YES | - |
| `business_decline_pct` | `numeric` | YES | - |
| `source_note` | `text` | YES | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_phonepe_district_tx_qtr` (Fact, 27,405 rows)
* **Grain:** 1 row = state x district x quarter x release_tag
* **Notes / Caveats:** Source of truth for PhonePe rupee TPV (tx_amount_inr is NOT NULL). Right-skewed distribution (skew 10.70 in latest Q3 2026).
* **Constraints:** FOREIGN KEY (`quarter_key`); FOREIGN KEY (`source_id`); FOREIGN KEY (`state_id`); PRIMARY KEY (`id`); UNIQUE (`state_id, district_name, quarter_key, release_tag`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_phonepe_district_tx_qtr_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `state_id` | `integer` | NO | - |
| `district_name` | `character varying` | NO | - |
| `quarter_key` | `integer` | NO | - |
| `tx_count` | `bigint` | NO | - |
| `tx_amount_inr` | `numeric` | NO | - |
| `release_tag` | `character varying` | NO | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_phonepe_merchant_qtr` (Fact, 26,740 rows)
* **Grain:** 1 row = state x district x quarter x release_tag
* **Notes / Caveats:** Tracks registered_merchants at district-quarter grain, separated from transaction facts to prevent fan-out. Populated in PostgreSQL; not yet surfaced in the 6 analytics views.
* **Constraints:** FOREIGN KEY (`quarter_key`); FOREIGN KEY (`source_id`); FOREIGN KEY (`state_id`); PRIMARY KEY (`id`); UNIQUE (`state_id, district_name, quarter_key, release_tag`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_phonepe_merchant_qtr_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `state_id` | `integer` | NO | - |
| `district_name` | `character varying` | YES | - |
| `quarter_key` | `integer` | NO | - |
| `registered_merchants` | `bigint` | NO | - |
| `release_tag` | `character varying` | NO | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_phonepe_state_tx_qtr` (Fact, 3,779 rows)
* **Grain:** 1 row = state x quarter x tx_category x release_tag
* **Notes / Caveats:** Category-level counts only; tx_amount_inr allows NULL because rupee amounts were absent in this extract.
* **Constraints:** FOREIGN KEY (`quarter_key`); FOREIGN KEY (`source_id`); FOREIGN KEY (`state_id`); PRIMARY KEY (`id`); UNIQUE (`state_id, quarter_key, tx_category, release_tag`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_phonepe_state_tx_qtr_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `state_id` | `integer` | NO | - |
| `quarter_key` | `integer` | NO | - |
| `tx_category` | `character varying` | NO | - |
| `tx_count` | `bigint` | NO | - |
| `tx_amount_inr` | `numeric` | YES | - |
| `release_tag` | `character varying` | NO | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_phonepe_user_qtr` (Fact, 1,260 rows)
* **Grain:** 1 row = state x quarter x release_tag
* **Notes / Caveats:** Separates user counts from transactions to avoid fan-out. Caveat: app_opens is NULL across all loaded rows.
* **Constraints:** FOREIGN KEY (`quarter_key`); FOREIGN KEY (`source_id`); FOREIGN KEY (`state_id`); PRIMARY KEY (`id`); UNIQUE (`state_id, quarter_key, release_tag`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_phonepe_user_qtr_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `state_id` | `integer` | NO | - |
| `quarter_key` | `integer` | NO | - |
| `registered_users` | `bigint` | NO | - |
| `app_opens` | `bigint` | YES | - |
| `release_tag` | `character varying` | NO | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.fact_rbi_complaints_annual` (Fact, 22 rows)
* **Grain:** 1 row = FY x report_table_ref x bank_group x category
* **Notes / Caveats:** Filter by report_table_ref to prevent double-counting. Reloaded via transactional DELETE + INSERT per source_id.
* **Constraints:** FOREIGN KEY (`bank_group_id`); FOREIGN KEY (`fy_code`); FOREIGN KEY (`source_id`); FOREIGN KEY (`state_id`); PRIMARY KEY (`id`)

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `id` | `bigint` | NO | nextval('analytics.fact_rbi_complaints_annual_id_seq'::regclass) |
| `source_id` | `integer` | YES | - |
| `fy_code` | `character varying` | NO | - |
| `bank_group_id` | `integer` | YES | - |
| `state_id` | `integer` | YES | - |
| `complaint_category` | `character varying` | NO | - |
| `complaints_received` | `integer` | NO | - |
| `complaints_disposed` | `integer` | YES | - |
| `maintainable_count` | `integer` | YES | - |
| `non_maintainable_count` | `integer` | YES | - |
| `report_table_ref` | `character varying` | YES | - |
| `loaded_at` | `timestamp without time zone` | YES | CURRENT_TIMESTAMP |

### `analytics.vw_phonepe_category_mix_qtr` (SQL View, 3,779 rows)
* **Grain:** 1 row = state x quarter x tx_category
* **Notes / Caveats:** Volume-only view; omits NULL tx_amount_inr to avoid fake Rs 0 charts.

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `quarter_key` | `integer` | YES | - |
| `calendar_year` | `smallint` | YES | - |
| `calendar_quarter` | `smallint` | YES | - |
| `quarter_start` | `date` | YES | - |
| `fy_code` | `character varying` | YES | - |
| `state_id` | `integer` | YES | - |
| `state_name` | `character varying` | YES | - |
| `tx_category` | `character varying` | YES | - |
| `tx_count` | `bigint` | YES | - |
| `tx_count_mn` | `numeric` | YES | - |
| `category_share_of_state_vol_pct` | `numeric` | YES | - |
| `category_share_of_nat_vol_pct` | `numeric` | YES | - |

### `analytics.vw_phonepe_state_summary_qtr` (SQL View, 1,260 rows)
* **Grain:** 1 row = state x quarter
* **Notes / Caveats:** Pre-aggregates district TPV and user counts separately before joining to prevent fan-out.

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `quarter_key` | `integer` | YES | - |
| `calendar_year` | `smallint` | YES | - |
| `calendar_quarter` | `smallint` | YES | - |
| `quarter_start` | `date` | YES | - |
| `fy_code` | `character varying` | YES | - |
| `state_id` | `integer` | YES | - |
| `state_name` | `character varying` | YES | - |
| `districts_reported` | `integer` | YES | - |
| `tx_count` | `numeric` | YES | - |
| `tx_count_mn` | `numeric` | YES | - |
| `tx_amount_inr` | `numeric` | YES | - |
| `tx_amount_cr` | `numeric` | YES | - |
| `avg_ticket_inr` | `numeric` | YES | - |
| `registered_users` | `numeric` | YES | - |
| `app_opens` | `numeric` | YES | - |
| `tx_per_registered_user` | `numeric` | YES | - |
| `opens_per_registered_user` | `numeric` | YES | - |
| `share_of_nat_tpv_pct` | `numeric` | YES | - |
| `share_of_nat_vol_pct` | `numeric` | YES | - |

### `analytics.vw_phonepe_top_districts_latest` (SQL View, 789 rows)
* **Grain:** 1 row = district in MAX(quarter_key)
* **Notes / Caveats:** Dynamic latest-quarter snapshot with national and within-state TPV/volume rankings.

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `quarter_key` | `integer` | YES | - |
| `state_id` | `integer` | YES | - |
| `state_name` | `character varying` | YES | - |
| `district_name` | `character varying` | YES | - |
| `tx_count` | `bigint` | YES | - |
| `tx_count_mn` | `numeric` | YES | - |
| `tx_amount_inr` | `numeric` | YES | - |
| `tx_amount_cr` | `numeric` | YES | - |
| `avg_ticket_inr` | `numeric` | YES | - |
| `nat_vol_rank` | `integer` | YES | - |
| `nat_tpv_rank` | `integer` | YES | - |
| `state_tpv_rank` | `integer` | YES | - |
| `share_of_nat_tpv_pct` | `numeric` | YES | - |

### `analytics.vw_phonepe_upi_quarterly_share` (SQL View, 43 rows)
* **Grain:** 1 row = 1 calendar quarter with PhonePe or NPCI data
* **Notes / Caveats:** Populates ratio columns only when upi_months_in_qtr = 3; represents volume/value ratio (not pure UPI app share).

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `quarter_key` | `integer` | YES | - |
| `calendar_year` | `smallint` | YES | - |
| `calendar_quarter` | `smallint` | YES | - |
| `quarter_start` | `date` | YES | - |
| `fy_code` | `character varying` | YES | - |
| `upi_months_in_qtr` | `integer` | YES | - |
| `phonepe_tx_count` | `numeric` | YES | - |
| `phonepe_tx_mn` | `numeric` | YES | - |
| `phonepe_tpv_inr` | `numeric` | YES | - |
| `phonepe_tpv_cr` | `numeric` | YES | - |
| `phonepe_avg_ticket_inr` | `numeric` | YES | - |
| `upi_tx_mn` | `numeric` | YES | - |
| `upi_val_cr` | `numeric` | YES | - |
| `upi_avg_ticket_inr` | `numeric` | YES | - |
| `phonepe_vol_to_upi_pct` | `numeric` | YES | - |
| `phonepe_val_to_upi_pct` | `numeric` | YES | - |

### `analytics.vw_rbi_ombudsman_summary` (SQL View, 22 rows)
* **Grain:** 1 row = FY x report_table_ref x entity group x category
* **Notes / Caveats:** Slice-safe YoY LAG() partitioned by report_table_ref. disposal_rate_pct uses disposed/received (backlog-clearance ratio).

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `fy_code` | `character varying` | YES | - |
| `report_table_ref` | `character varying` | YES | - |
| `bank_group_name` | `character varying` | YES | - |
| `complaint_category` | `character varying` | YES | - |
| `complaints_received` | `integer` | YES | - |
| `complaints_disposed` | `integer` | YES | - |
| `maintainable_count` | `integer` | YES | - |
| `non_maintainable_count` | `integer` | YES | - |
| `disposal_rate_pct` | `numeric` | YES | - |
| `maintainable_share_pct` | `numeric` | YES | - |
| `non_maintainable_share_pct` | `numeric` | YES | - |
| `yoy_received_pct` | `numeric` | YES | - |

### `analytics.vw_upi_monthly_kpis` (SQL View, 128 rows)
* **Grain:** 1 row = 1 calendar month
* **Notes / Caveats:** Adds days_in_month, daily averages, avg_ticket_inr, and exact date-interval MoM/YoY comparisons.

| Column | Data Type | Nullable | Default |
| :--- | :--- | :---: | :--- |
| `month_key` | `integer` | YES | - |
| `month_start` | `date` | YES | - |
| `calendar_year` | `smallint` | YES | - |
| `calendar_month` | `smallint` | YES | - |
| `quarter_key` | `integer` | YES | - |
| `fy_code` | `character varying` | YES | - |
| `days_in_month` | `integer` | YES | - |
| `live_banks` | `integer` | YES | - |
| `tx_volume_mn` | `numeric` | YES | - |
| `tx_value_cr` | `numeric` | YES | - |
| `avg_daily_tx_mn` | `numeric` | YES | - |
| `avg_daily_value_cr` | `numeric` | YES | - |
| `avg_ticket_inr` | `numeric` | YES | - |
| `mom_vol_pct` | `numeric` | YES | - |
| `mom_val_pct` | `numeric` | YES | - |
| `mom_daily_vol_pct` | `numeric` | YES | - |
| `mom_daily_val_pct` | `numeric` | YES | - |
| `yoy_vol_pct` | `numeric` | YES | - |
| `yoy_val_pct` | `numeric` | YES | - |
| `uptime_pct` | `numeric` | YES | - |
| `technical_decline_pct` | `numeric` | YES | - |
| `business_decline_pct` | `numeric` | YES | - |
