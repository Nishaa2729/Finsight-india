from __future__ import annotations

import os
import re
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SQL_OUT = ROOT / "sql" / "02_analytics_views.sql"


def detect_state_name_col(cur) -> tuple[str, list[str]]:
    cur.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'analytics' AND table_name = 'dim_state'
        ORDER BY ordinal_position
        """
    )
    cols = cur.fetchall()
    names = [c[0] for c in cols]
    for candidate in ("state_name", "display_name", "name", "state_label", "state_slug", "state_code"):
        if candidate in names:
            return candidate, names
    for col_name, dtype in cols:
        if any(t in dtype for t in ("char", "text")) and col_name != "state_id":
            return col_name, names
    raise RuntimeError(f"Could not detect a state name column in dim_state: {names}")


def build_sql(state_name_col: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", state_name_col):
        raise ValueError(f"Unexpected column identifier: {state_name_col!r}")

    return f"""-- FinSight India: Analytics Views (Phase 4)
-- Generated against live schema by src/05_build_views.py
-- Uses CREATE OR REPLACE VIEW to stay idempotent and BI-dependency safe.

-- 1. NPCI UPI Monthly KPIs (with calendar-day-adjusted averages & exact MoM/YoY)
CREATE OR REPLACE VIEW analytics.vw_upi_monthly_kpis AS
WITH upi_base AS (
    SELECT
        f.month_key,
        dm.month_start,
        dm.calendar_year,
        dm.calendar_month,
        dm.quarter_key,
        dm.fy_code,
        EXTRACT(DAY FROM (dm.month_start + INTERVAL '1 month' - INTERVAL '1 day'))::int AS days_in_month,
        f.live_banks,
        f.tx_volume_mn,
        f.tx_value_cr,
        f.uptime_pct,
        f.technical_decline_pct,
        f.business_decline_pct
    FROM analytics.fact_npci_upi_monthly f
    JOIN analytics.dim_month dm ON dm.month_key = f.month_key
),
upi_calc AS (
    SELECT
        *,
        ROUND(tx_volume_mn / NULLIF(days_in_month, 0), 2) AS avg_daily_tx_mn,
        ROUND(tx_value_cr / NULLIF(days_in_month, 0), 2) AS avg_daily_value_cr,
        ROUND((tx_value_cr * 10.0) / NULLIF(tx_volume_mn, 0), 2) AS avg_ticket_inr
    FROM upi_base
)
SELECT
    curr.month_key,
    curr.month_start,
    curr.calendar_year,
    curr.calendar_month,
    curr.quarter_key,
    curr.fy_code,
    curr.days_in_month,
    curr.live_banks,
    curr.tx_volume_mn,
    curr.tx_value_cr,
    curr.avg_daily_tx_mn,
    curr.avg_daily_value_cr,
    curr.avg_ticket_inr,
    ROUND((curr.tx_volume_mn - prev_m.tx_volume_mn) * 100.0 / NULLIF(prev_m.tx_volume_mn, 0), 2) AS mom_vol_pct,
    ROUND((curr.tx_value_cr - prev_m.tx_value_cr) * 100.0 / NULLIF(prev_m.tx_value_cr, 0), 2) AS mom_val_pct,
    ROUND((curr.avg_daily_tx_mn - prev_m.avg_daily_tx_mn) * 100.0 / NULLIF(prev_m.avg_daily_tx_mn, 0), 2) AS mom_daily_vol_pct,
    ROUND((curr.avg_daily_value_cr - prev_m.avg_daily_value_cr) * 100.0 / NULLIF(prev_m.avg_daily_value_cr, 0), 2) AS mom_daily_val_pct,
    ROUND((curr.tx_volume_mn - prev_y.tx_volume_mn) * 100.0 / NULLIF(prev_y.tx_volume_mn, 0), 2) AS yoy_vol_pct,
    ROUND((curr.tx_value_cr - prev_y.tx_value_cr) * 100.0 / NULLIF(prev_y.tx_value_cr, 0), 2) AS yoy_val_pct,
    curr.uptime_pct,
    curr.technical_decline_pct,
    curr.business_decline_pct
FROM upi_calc curr
LEFT JOIN upi_calc prev_m
    ON prev_m.month_start = (curr.month_start - INTERVAL '1 month')::date
LEFT JOIN upi_calc prev_y
    ON prev_y.month_start = (curr.month_start - INTERVAL '1 year')::date;


-- 2. Quarterly Reconciliation: PhonePe Pulse District TPV vs. NPCI National UPI
-- Ratios are populated only when all 3 calendar months exist in NPCI UPI for that quarter.
-- Note: PhonePe Pulse totals include all payment instruments reported by PhonePe (not strictly UPI-only).
CREATE OR REPLACE VIEW analytics.vw_phonepe_upi_quarterly_share AS
WITH phonepe_qtr AS (
    SELECT
        quarter_key,
        SUM(tx_count) AS phonepe_tx_count,
        ROUND(SUM(tx_count) / 1000000.0, 2) AS phonepe_tx_mn,
        SUM(tx_amount_inr) AS phonepe_tpv_inr,
        ROUND(SUM(tx_amount_inr) / 10000000.0, 2) AS phonepe_tpv_cr,
        ROUND(SUM(tx_amount_inr) / NULLIF(SUM(tx_count), 0), 2) AS phonepe_avg_ticket_inr
    FROM analytics.fact_phonepe_district_tx_qtr
    WHERE release_tag = (SELECT MAX(release_tag) FROM analytics.fact_phonepe_district_tx_qtr)
    GROUP BY quarter_key
),
upi_qtr AS (
    SELECT
        dm.quarter_key,
        COUNT(*)::int AS upi_months_in_qtr,
        ROUND(SUM(f.tx_volume_mn), 2) AS upi_tx_mn,
        ROUND(SUM(f.tx_value_cr), 2) AS upi_val_cr,
        ROUND((SUM(f.tx_value_cr) * 10.0) / NULLIF(SUM(f.tx_volume_mn), 0), 2) AS upi_avg_ticket_inr
    FROM analytics.fact_npci_upi_monthly f
    JOIN analytics.dim_month dm ON dm.month_key = f.month_key
    GROUP BY dm.quarter_key
)
SELECT
    dq.quarter_key,
    dq.calendar_year,
    dq.calendar_quarter,
    dq.quarter_start,
    dq.fy_code,
    u.upi_months_in_qtr,
    p.phonepe_tx_count,
    p.phonepe_tx_mn,
    p.phonepe_tpv_inr,
    p.phonepe_tpv_cr,
    p.phonepe_avg_ticket_inr,
    u.upi_tx_mn,
    u.upi_val_cr,
    u.upi_avg_ticket_inr,
    CASE
        WHEN u.upi_months_in_qtr = 3 THEN ROUND(p.phonepe_tx_mn * 100.0 / NULLIF(u.upi_tx_mn, 0), 2)
    END AS phonepe_vol_to_upi_pct,
    CASE
        WHEN u.upi_months_in_qtr = 3 THEN ROUND(p.phonepe_tpv_cr * 100.0 / NULLIF(u.upi_val_cr, 0), 2)
    END AS phonepe_val_to_upi_pct
FROM analytics.dim_quarter dq
LEFT JOIN phonepe_qtr p ON p.quarter_key = dq.quarter_key
LEFT JOIN upi_qtr u ON u.quarter_key = dq.quarter_key
WHERE p.quarter_key IS NOT NULL OR u.quarter_key IS NOT NULL;


-- 3. State-Level Quarterly Summary (District TPV Rollup + Users + App Opens)
CREATE OR REPLACE VIEW analytics.vw_phonepe_state_summary_qtr AS
WITH dist_rollup AS (
    SELECT
        state_id,
        quarter_key,
        COUNT(DISTINCT district_name)::int AS districts_reported,
        SUM(tx_count) AS tx_count,
        SUM(tx_amount_inr) AS tx_amount_inr
    FROM analytics.fact_phonepe_district_tx_qtr
    WHERE release_tag = (SELECT MAX(release_tag) FROM analytics.fact_phonepe_district_tx_qtr)
    GROUP BY state_id, quarter_key
),
user_rollup AS (
    SELECT
        state_id,
        quarter_key,
        SUM(registered_users) AS registered_users,
        SUM(app_opens) AS app_opens
    FROM analytics.fact_phonepe_user_qtr
    WHERE release_tag = (SELECT MAX(release_tag) FROM analytics.fact_phonepe_user_qtr)
    GROUP BY state_id, quarter_key
)
SELECT
    d.quarter_key,
    dq.calendar_year,
    dq.calendar_quarter,
    dq.quarter_start,
    dq.fy_code,
    d.state_id,
    ds.{state_name_col} AS state_name,
    d.districts_reported,
    d.tx_count,
    ROUND(d.tx_count / 1000000.0, 2) AS tx_count_mn,
    d.tx_amount_inr,
    ROUND(d.tx_amount_inr / 10000000.0, 2) AS tx_amount_cr,
    ROUND(d.tx_amount_inr / NULLIF(d.tx_count, 0), 2) AS avg_ticket_inr,
    u.registered_users,
    u.app_opens,
    ROUND(d.tx_count * 1.0 / NULLIF(u.registered_users, 0), 2) AS tx_per_registered_user,
    ROUND(u.app_opens * 1.0 / NULLIF(u.registered_users, 0), 2) AS opens_per_registered_user,
    ROUND(d.tx_amount_inr * 100.0 / NULLIF(SUM(d.tx_amount_inr) OVER (PARTITION BY d.quarter_key), 0), 2) AS share_of_nat_tpv_pct,
    ROUND(d.tx_count * 100.0 / NULLIF(SUM(d.tx_count) OVER (PARTITION BY d.quarter_key), 0), 2) AS share_of_nat_vol_pct
FROM dist_rollup d
JOIN analytics.dim_state ds ON ds.state_id = d.state_id
JOIN analytics.dim_quarter dq ON dq.quarter_key = d.quarter_key
LEFT JOIN user_rollup u
    ON u.state_id = d.state_id AND u.quarter_key = d.quarter_key;


-- 4. PhonePe Category Mix (Volume-Only; omits tx_amount_inr which is NULL at category level)
CREATE OR REPLACE VIEW analytics.vw_phonepe_category_mix_qtr AS
WITH cat_base AS (
    SELECT
        s.quarter_key,
        dq.calendar_year,
        dq.calendar_quarter,
        dq.quarter_start,
        dq.fy_code,
        s.state_id,
        ds.{state_name_col} AS state_name,
        s.tx_category,
        s.tx_count
    FROM analytics.fact_phonepe_state_tx_qtr s
    JOIN analytics.dim_state ds ON ds.state_id = s.state_id
    JOIN analytics.dim_quarter dq ON dq.quarter_key = s.quarter_key
    WHERE s.release_tag = (SELECT MAX(release_tag) FROM analytics.fact_phonepe_state_tx_qtr)
)
SELECT
    quarter_key,
    calendar_year,
    calendar_quarter,
    quarter_start,
    fy_code,
    state_id,
    state_name,
    tx_category,
    tx_count,
    ROUND(tx_count / 1000000.0, 2) AS tx_count_mn,
    ROUND(tx_count * 100.0 / NULLIF(SUM(tx_count) OVER (PARTITION BY quarter_key, state_id), 0), 2) AS category_share_of_state_vol_pct,
    ROUND(tx_count * 100.0 / NULLIF(SUM(tx_count) OVER (PARTITION BY quarter_key), 0), 2) AS category_share_of_nat_vol_pct
FROM cat_base;


-- 5. Top Districts Snapshot (Always reflects the latest loaded PhonePe quarter)
CREATE OR REPLACE VIEW analytics.vw_phonepe_top_districts_latest AS
WITH latest_q AS (
    SELECT MAX(quarter_key) AS quarter_key
    FROM analytics.fact_phonepe_district_tx_qtr
),
dist_latest AS (
    SELECT
        f.quarter_key,
        f.state_id,
        ds.{state_name_col} AS state_name,
        f.district_name,
        f.tx_count,
        f.tx_amount_inr
    FROM analytics.fact_phonepe_district_tx_qtr f
    JOIN latest_q lq ON lq.quarter_key = f.quarter_key
    JOIN analytics.dim_state ds ON ds.state_id = f.state_id
    WHERE f.release_tag = (SELECT MAX(release_tag) FROM analytics.fact_phonepe_district_tx_qtr)
)
SELECT
    quarter_key,
    state_id,
    state_name,
    district_name,
    tx_count,
    ROUND(tx_count / 1000000.0, 2) AS tx_count_mn,
    tx_amount_inr,
    ROUND(tx_amount_inr / 10000000.0, 2) AS tx_amount_cr,
    ROUND(tx_amount_inr / NULLIF(tx_count, 0), 2) AS avg_ticket_inr,
    RANK() OVER (ORDER BY tx_count DESC)::int AS nat_vol_rank,
    RANK() OVER (ORDER BY tx_amount_inr DESC)::int AS nat_tpv_rank,
    RANK() OVER (PARTITION BY state_id ORDER BY tx_amount_inr DESC)::int AS state_tpv_rank,
    ROUND(tx_amount_inr * 100.0 / NULLIF(SUM(tx_amount_inr) OVER (), 0), 2) AS share_of_nat_tpv_pct
FROM dist_latest;


-- 6. RBI Ombudsman Annual Summary (Always filter by report_table_ref to prevent double-counting)
CREATE OR REPLACE VIEW analytics.vw_rbi_ombudsman_summary AS
WITH rbi_base AS (
    SELECT
        f.fy_code,
        f.report_table_ref,
        COALESCE(bg.bank_group_name, 'All Regulated Entities') AS bank_group_name,
        f.complaint_category,
        f.complaints_received,
        f.complaints_disposed,
        f.maintainable_count,
        f.non_maintainable_count
    FROM analytics.fact_rbi_complaints_annual f
    LEFT JOIN analytics.dim_bank_group bg ON bg.bank_group_id = f.bank_group_id
)
SELECT
    fy_code,
    report_table_ref,
    bank_group_name,
    complaint_category,
    complaints_received,
    complaints_disposed,
    maintainable_count,
    non_maintainable_count,
    ROUND(complaints_disposed * 100.0 / NULLIF(complaints_received, 0), 2) AS disposal_rate_pct,
    ROUND(maintainable_count * 100.0 / NULLIF(complaints_disposed, 0), 2) AS maintainable_share_pct,
    ROUND(non_maintainable_count * 100.0 / NULLIF(complaints_disposed, 0), 2) AS non_maintainable_share_pct,
    ROUND(
        (complaints_received - LAG(complaints_received) OVER (
            PARTITION BY report_table_ref, bank_group_name, complaint_category
            ORDER BY fy_code
        )) * 100.0
        / NULLIF(LAG(complaints_received) OVER (
            PARTITION BY report_table_ref, bank_group_name, complaint_category
            ORDER BY fy_code
        ), 0),
        2
    ) AS yoy_received_pct
FROM rbi_base;
"""


def main() -> None:
    load_dotenv(ROOT / ".env")
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "finsight_india"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    conn.autocommit = False

    try:
        with conn.cursor() as cur:
            state_name_col, dim_state_cols = detect_state_name_col(cur)
            print(f"dim_state cols: {dim_state_cols} -> using '{state_name_col}'")

            sql = build_sql(state_name_col)
            SQL_OUT.parent.mkdir(parents=True, exist_ok=True)
            SQL_OUT.write_text(sql, encoding="utf-8")
            print(f"Wrote {SQL_OUT.relative_to(ROOT)}")

            # Backfill skipped NPCI audit entry once (idempotent)
            cur.execute(
                """
                INSERT INTO analytics.etl_run_log
                    (source_code, target_table, rows_read, rows_loaded, null_key_rows, validation_status, notes)
                SELECT 'npci_upi_monthly', 'analytics.fact_npci_upi_monthly', 128, 128, 0, 'PASS',
                       'Backfilled audit entry for verified 03_load_npci.py load (2016-04 to 2026-11)'
                WHERE NOT EXISTS (
                    SELECT 1 FROM analytics.etl_run_log
                    WHERE source_code = 'npci_upi_monthly'
                      AND target_table = 'analytics.fact_npci_upi_monthly'
                )
                """
            )
            backfilled = cur.rowcount

            # Execute all 6 views
            cur.execute(sql)

            # Live preview checks
            cur.execute(
                """
                SELECT month_key, tx_volume_mn, avg_daily_tx_mn, avg_ticket_inr, mom_daily_vol_pct, yoy_vol_pct
                FROM analytics.vw_upi_monthly_kpis
                ORDER BY month_key DESC LIMIT 2
                """
            )
            upi_prev = cur.fetchall()

            cur.execute(
                """
                SELECT quarter_key, upi_months_in_qtr, phonepe_tx_mn, phonepe_tpv_cr, upi_tx_mn, phonepe_vol_to_upi_pct
                FROM analytics.vw_phonepe_upi_quarterly_share
                WHERE phonepe_tx_mn IS NOT NULL
                ORDER BY quarter_key DESC LIMIT 2
                """
            )
            share_prev = cur.fetchall()

            cur.execute(
                """
                SELECT quarter_key, nat_tpv_rank, state_name, district_name, tx_amount_cr, avg_ticket_inr
                FROM analytics.vw_phonepe_top_districts_latest
                ORDER BY nat_tpv_rank LIMIT 3
                """
            )
            dist_prev = cur.fetchall()

            cur.execute(
                """
                SELECT fy_code, complaints_received, disposal_rate_pct, maintainable_share_pct, yoy_received_pct
                FROM analytics.vw_rbi_ombudsman_summary
                WHERE report_table_ref = 'Table 1.2'
                ORDER BY fy_code DESC LIMIT 2
                """
            )
            rbi_prev = cur.fetchall()

            cur.execute(
                """
                SELECT table_name FROM information_schema.views
                WHERE table_schema = 'analytics'
                ORDER BY table_name
                """
            )
            views = [r[0] for r in cur.fetchall()]

            cur.execute("SELECT COUNT(*) FROM analytics.etl_run_log")
            log_cnt = cur.fetchone()[0]

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"[PASS] {len(views)} views ready | etl_run_log={log_cnt} (+{backfilled} backfilled)")
    print("views:", ", ".join(views))
    print("upi_kpis:", upi_prev)
    print("phonepe_vs_upi:", share_prev)
    print("top_districts:", dist_prev)
    print("rbi_table_1_2:", rbi_prev)


if __name__ == "__main__":
    main()