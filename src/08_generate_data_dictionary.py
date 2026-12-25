from __future__ import annotations

from datetime import datetime

from db_utils import ROOT, get_connection, get_table_cols, validate_identifier

OUT_PATH = ROOT / "docs" / "data_dictionaries" / "data_dictionary.md"

OBJECT_NOTES: dict[str, tuple[str, str, str]] = {
    "dim_data_source": (
        "Dimension",
        "1 row = 1 ingested dataset/source",
        "Tracks publisher, release edition, grain, and caveat notes for lineage.",
    ),
    "dim_fiscal_year": (
        "Dimension",
        "1 row = 1 Indian financial year (Apr-Mar)",
        "Bridges RBI annual reporting with calendar quarters and months.",
    ),
    "dim_quarter": (
        "Dimension",
        "1 row = 1 calendar quarter (YYYYQ)",
        "Links PhonePe quarterly grain to dim_fiscal_year.",
    ),
    "dim_month": (
        "Dimension",
        "1 row = 1 calendar month (YYYYMM)",
        "Links NPCI monthly grain upward to quarter and fiscal year.",
    ),
    "dim_state": (
        "Dimension",
        "1 row = 1 Indian State or Union Territory",
        "Conformed numeric state_id shared across PhonePe facts.",
    ),
    "dim_bank_group": (
        "Dimension",
        "1 row = 1 RBI Regulated Entity (RE) group",
        "Standardizes entity names for Appendix 1.3 and 1.5 slices.",
    ),
    "etl_run_log": (
        "Audit Log",
        "1 row = 1 ETL execution or backfill entry",
        "Tracks rows_read, rows_loaded, null_key_rows, and PASS/WARN/FAIL status.",
    ),
    "fact_phonepe_user_qtr": (
        "Fact",
        "1 row = state x quarter x release_tag",
        "Separates user counts from transactions to avoid fan-out. Caveat: app_opens is NULL across all loaded rows.",
    ),
    "fact_phonepe_state_tx_qtr": (
        "Fact",
        "1 row = state x quarter x tx_category x release_tag",
        "Category-level counts only; tx_amount_inr allows NULL because rupee amounts were absent in this extract.",
    ),
    "fact_phonepe_district_tx_qtr": (
        "Fact",
        "1 row = state x district x quarter x release_tag",
        "Source of truth for PhonePe rupee TPV (tx_amount_inr is NOT NULL). Right-skewed distribution (skew 10.70 in latest Q3 2026).",
    ),
    "fact_phonepe_merchant_qtr": (
        "Fact",
        "1 row = state x district x quarter x release_tag",
        "Tracks registered_merchants at district-quarter grain, separated from transaction facts to prevent fan-out. Populated in PostgreSQL; not yet surfaced in the 6 analytics views.",
    ),
    "fact_npci_upi_monthly": (
        "Fact",
        "1 row = 1 calendar month (201604..202611)",
        "Loaded via UPSERT on month_key. uptime_pct, technical_decline_pct, and business_decline_pct are NULL in the CSV mirror.",
    ),
    "fact_rbi_complaints_annual": (
        "Fact",
        "1 row = FY x report_table_ref x bank_group x category",
        "Filter by report_table_ref to prevent double-counting. Reloaded via transactional DELETE + INSERT per source_id.",
    ),
    "fact_findex_india_survey": (
        "Fact (Placeholder)",
        "1 row = survey_year x respondent_key",
        "Schema placeholder for respondent-level Findex India survey microdata (sampling_weight, strata_code, psu_code, demographics, account/digital-payment flags). Currently unpopulated (0 rows).",
    ),
    "vw_upi_monthly_kpis": (
        "SQL View",
        "1 row = 1 calendar month",
        "Adds days_in_month, daily averages, avg_ticket_inr, and exact date-interval MoM/YoY comparisons.",
    ),
    "vw_phonepe_upi_quarterly_share": (
        "SQL View",
        "1 row = 1 calendar quarter with PhonePe or NPCI data",
        "Populates ratio columns only when upi_months_in_qtr = 3; represents volume/value ratio (not pure UPI app share).",
    ),
    "vw_phonepe_state_summary_qtr": (
        "SQL View",
        "1 row = state x quarter",
        "Pre-aggregates district TPV and user counts separately before joining to prevent fan-out.",
    ),
    "vw_phonepe_category_mix_qtr": (
        "SQL View",
        "1 row = state x quarter x tx_category",
        "Volume-only view; omits NULL tx_amount_inr to avoid fake Rs 0 charts.",
    ),
    "vw_phonepe_top_districts_latest": (
        "SQL View",
        "1 row = district in MAX(quarter_key)",
        "Dynamic latest-quarter snapshot with national and within-state TPV/volume rankings.",
    ),
    "vw_rbi_ombudsman_summary": (
        "SQL View",
        "1 row = FY x report_table_ref x entity group x category",
        "Slice-safe YoY LAG() partitioned by report_table_ref. disposal_rate_pct uses disposed/received (backlog-clearance ratio).",
    ),
}


def md_cell(value: str | None) -> str:
    if value is None or value == "":
        return "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def get_constraints(cur, table_name: str) -> list[tuple[str, str, str]]:
    cur.execute(
        """
        SELECT
            tc.constraint_type,
            tc.constraint_name,
            STRING_AGG(kcu.column_name, ', ' ORDER BY kcu.ordinal_position) AS cols
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_schema = kcu.constraint_schema
         AND tc.table_schema = kcu.table_schema
         AND tc.constraint_name = kcu.constraint_name
         AND tc.table_name = kcu.table_name
        WHERE tc.table_schema = 'analytics'
          AND tc.table_name = %s
          AND tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY')
        GROUP BY tc.constraint_type, tc.constraint_name
        ORDER BY tc.constraint_type, tc.constraint_name
        """,
        (table_name,),
    )
    return cur.fetchall()


def main() -> None:
    conn = get_connection(readonly=True)
    summary_rows: list[str] = []
    detail_blocks: list[str] = []
    table_cnt = 0
    view_cnt = 0

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name, table_type
                FROM information_schema.tables
                WHERE table_schema = 'analytics'
                ORDER BY table_type, table_name
                """
            )
            objects = cur.fetchall()

            for obj_name, obj_type in objects:
                validate_identifier(obj_name)
                cur.execute(f"SELECT COUNT(*) FROM analytics.{obj_name}")
                row_cnt = cur.fetchone()[0]

                cols = get_table_cols(cur, obj_name, schema="analytics")
                constraints = get_constraints(cur, obj_name) if obj_type == "BASE TABLE" else []

                if obj_type == "BASE TABLE":
                    table_cnt += 1
                else:
                    view_cnt += 1

                default_role = "Table" if obj_type == "BASE TABLE" else "SQL View"
                role, grain, caveat = OBJECT_NOTES.get(
                    obj_name, (default_role, "Inspect definition", "-")
                )

                summary_rows.append(
                    f"| `analytics.{obj_name}` | {role} | {row_cnt:,} | {md_cell(grain)} |"
                )

                detail_blocks.extend([
                    f"### `analytics.{obj_name}` ({role}, {row_cnt:,} rows)",
                    f"* **Grain:** {grain}",
                    f"* **Notes / Caveats:** {caveat}",
                ])
                if constraints:
                    c_str = "; ".join(f"{ctype} (`{cols_str}`)" for ctype, _, cols_str in constraints)
                    detail_blocks.append(f"* **Constraints:** {c_str}")
                detail_blocks.extend([
                    "",
                    "| Column | Data Type | Nullable | Default |",
                    "| :--- | :--- | :---: | :--- |",
                ])
                for c in cols:
                    nullable_str = "YES" if c.is_nullable else "NO"
                    detail_blocks.append(
                        f"| `{c.name}` | `{c.data_type}` | {nullable_str} | {md_cell(c.default)} |"
                    )
                detail_blocks.append("")
    finally:
        conn.close()

    doc = [
        "# FinSight India - Live Data Dictionary (`analytics` schema)",
        "",
        f"Auto-generated from PostgreSQL `information_schema` on `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}` by `src/08_generate_data_dictionary.py`.",
        "",
        "## Object Inventory",
        "",
        "| Object | Role | Live Rows | Grain |",
        "| :--- | :--- | ---: | :--- |",
        *summary_rows,
        "",
        "## Detailed Schema & Constraints",
        "",
        *detail_blocks,
    ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(doc), encoding="utf-8")
    print(
        f"[PASS] Wrote {OUT_PATH.relative_to(ROOT)} "
        f"({table_cnt} tables, {view_cnt} views, {len(doc)} lines)"
    )


if __name__ == "__main__":
    main()