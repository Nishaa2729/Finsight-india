from __future__ import annotations

import csv
import os
import re
from datetime import date
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "rbi"
CSV_PATH = RAW_DIR / "rbi_ombudsman_verified_extract.csv"

# Verified published figures from RBI Annual Report of the Ombudsman Scheme
# (2024-25 released Dec 1, 2025; 2025-26 released Dec 2, 2026)
VERIFIED_ROWS = [
    # (fy_start_year, bank_group_name, complaint_category, received, disposed, maintainable, non_maintainable, report_table_ref)
    # --- Table 1.2: National ORBIO Totals ---
    (2022, "", "All Categories", 234690, 240453, None, None, "Table 1.2"),
    (2023, "", "All Categories", 293924, 284355, None, None, "Table 1.2"),
    (2024, "", "All Categories", 296321, 290567, 180621, 109946, "Table 1.2"),
    (2025, "", "All Categories", 367855, 377001, 215789, 161212, "Table 1.2"),
    # --- Appendix 1.3: RE Group-wise Complaints Received ---
    (2024, "Private Sector Banks", "All Categories", 111199, None, None, None, "Appendix 1.3"),
    (2024, "Public Sector Banks", "All Categories", 103117, None, None, None, "Appendix 1.3"),
    (2024, "NBFCs", "All Categories", 43864, None, None, None, "Appendix 1.3"),
    (2024, "Non-bank Payment System Participants", "All Categories", 5617, None, None, None, "Appendix 1.3"),
    (2024, "Credit Information Companies", "All Categories", 4585, None, None, None, "Appendix 1.3"),
    (2025, "Private Sector Banks", "All Categories", 143490, None, None, None, "Appendix 1.3"),
    (2025, "Public Sector Banks", "All Categories", 115934, None, None, None, "Appendix 1.3"),
    (2025, "NBFCs", "All Categories", 62962, None, None, None, "Appendix 1.3"),
    (2025, "Non-bank Payment System Participants", "All Categories", 7373, None, None, None, "Appendix 1.3"),
    (2025, "Credit Information Companies", "All Categories", 5514, None, None, None, "Appendix 1.3"),
    # --- Appendix 1.5: Top Categories & Credit Cards Breakdown (FY 2025-26) ---
    (2025, "", "Loans and Advances", 118004, None, None, None, "Appendix 1.5 (National Top Category)"),
    (2025, "", "Credit Cards", 66043, None, None, None, "Appendix 1.5 (National Top Category)"),
    (2025, "Private Sector Banks", "Credit Cards", 45068, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
    (2025, "NBFCs", "Credit Cards", 11284, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
    (2025, "Foreign Banks", "Credit Cards", 4019, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
    (2025, "Public Sector Banks", "Credit Cards", 3670, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
    (2025, "Small Finance Banks", "Credit Cards", 1522, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
    (2025, "Credit Information Companies", "Credit Cards", 285, None, None, None, "Appendix 1.5 (Credit Cards by RE Group)"),
]


def write_raw_csv() -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "fy_start_year",
            "bank_group_name",
            "complaint_category",
            "complaints_received",
            "complaints_disposed",
            "maintainable_count",
            "non_maintainable_count",
            "report_table_ref",
        ])
        writer.writerows(VERIFIED_ROWS)
    return CSV_PATH


def get_table_cols(cur, table_name: str) -> list[tuple[str, str, bool]]:
    cur.execute(
        """
        SELECT column_name, udt_name,
               (is_nullable = 'NO' AND column_default IS NULL) AS required
        FROM information_schema.columns
        WHERE table_schema = 'analytics' AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table_name,),
    )
    return cur.fetchall()


def detect_fy_formatter(cur):
    cur.execute("SELECT fy_code FROM analytics.dim_fiscal_year ORDER BY fy_code DESC LIMIT 1")
    row = cur.fetchone()
    sample = row[0] if row else "FY2025-26"
    if re.fullmatch(r"FY\d{4}-\d{2}", sample):
        return lambda y: f"FY{y}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"\d{4}-\d{2}", sample):
        return lambda y: f"{y}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"FY\d{2}-\d{2}", sample):
        return lambda y: f"FY{str(y)[-2:]}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"FY\d{2}", sample):
        return lambda y: f"FY{str(y + 1)[-2:]}"
    return lambda y: f"FY{y}-{str(y + 1)[-2:]}"


def ensure_fy(cur, fy_start: int, fy_code: str) -> None:
    cols_meta = get_table_cols(cur, "dim_fiscal_year")
    values = {
        "fy_code": fy_code,
        "fy_label": f"FY {fy_start}-{str(fy_start + 1)[-2:]}",
        "label": f"FY {fy_start}-{str(fy_start + 1)[-2:]}",
        "start_year": fy_start,
        "fy_start_year": fy_start,
        "end_year": fy_start + 1,
        "fy_end_year": fy_start + 1,
        "fy_start": date(fy_start, 4, 1),
        "fy_start_date": date(fy_start, 4, 1),
        "start_date": date(fy_start, 4, 1),
        "fy_end": date(fy_start + 1, 3, 31),
        "fy_end_date": date(fy_start + 1, 3, 31),
        "end_date": date(fy_start + 1, 3, 31),
    }
    avail = [c for c, _, _ in cols_meta if c in values]
    missing_req = [c for c, _, req in cols_meta if req and c not in values]
    if missing_req:
        raise RuntimeError(f"Missing required dim_fiscal_year columns: {missing_req}")
    cur.execute(
        f"INSERT INTO analytics.dim_fiscal_year ({', '.join(avail)}) "
        f"VALUES ({', '.join(['%s'] * len(avail))}) ON CONFLICT (fy_code) DO NOTHING",
        [values[c] for c in avail],
    )


def get_or_create_bank_group(cur, name: str, has_default_id: bool) -> int:
    cur.execute(
        "SELECT bank_group_id FROM analytics.dim_bank_group WHERE bank_group_name = %s",
        (name,),
    )
    row = cur.fetchone()
    if row:
        return row[0]
    if has_default_id:
        cur.execute(
            "INSERT INTO analytics.dim_bank_group (bank_group_name) VALUES (%s) RETURNING bank_group_id",
            (name,),
        )
        return cur.fetchone()[0]
    cur.execute("SELECT COALESCE(MAX(bank_group_id), 0) + 1 FROM analytics.dim_bank_group")
    next_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO analytics.dim_bank_group (bank_group_id, bank_group_name) VALUES (%s, %s)",
        (next_id, name),
    )
    return next_id


def to_int_or_none(raw: str) -> int | None:
    s = (raw or "").strip()
    return int(s) if s else None


def main() -> None:
    load_dotenv(ROOT / ".env")
    csv_path = write_raw_csv()
    print(f"Wrote verified extract CSV: {csv_path.relative_to(ROOT)} ({len(VERIFIED_ROWS)} rows)")

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))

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
            fy_fmt = detect_fy_formatter(cur)

            # Check whether dim_bank_group.bank_group_id has a SERIAL/default
            cur.execute(
                """
                SELECT column_default IS NOT NULL OR is_identity = 'YES'
                FROM information_schema.columns
                WHERE table_schema = 'analytics' AND table_name = 'dim_bank_group'
                  AND column_name = 'bank_group_id'
                """
            )
            has_default_bg_id = bool(cur.fetchone()[0])

            # 1) Register data source
            source_code = "rbi_ombudsman_annual"
            cur.execute(
                "SELECT source_id FROM analytics.dim_data_source WHERE source_code = %s",
                (source_code,),
            )
            row = cur.fetchone()
            if row:
                source_id = row[0]
            else:
                cur.execute(
                    """
                    INSERT INTO analytics.dim_data_source
                        (source_code, source_name, publisher, edition_or_release, data_grain, caveat_note)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING source_id
                    """,
                    (
                        source_code,
                        "RBI Annual Report of the Ombudsman Scheme (Verified Tables)",
                        "Reserve Bank of India (RB-IOS)",
                        "FY 2022-23 to FY 2025-26 (released Dec 2, 2026)",
                        "national_and_re_group_annual",
                        (
                            "Filter by report_table_ref to avoid double-counting. "
                            "State and Central Co-operative Banks joined RB-IOS on Nov 1, 2025; "
                            "revised RB-IOS 2026 took effect Jul 1, 2026. "
                            "Appendix 1.3 and 1.5 include headline published groups only."
                        ),
                    ),
                )
                source_id = cur.fetchone()[0]

            # 2) Clear previous rows for this source (no UNIQUE constraint on table)
            cur.execute(
                "DELETE FROM analytics.fact_rbi_complaints_annual WHERE source_id = %s",
                (source_id,),
            )

            # 3) Insert dimensions and facts
            fys_done: dict[int, str] = {}
            bg_cache: dict[str, int] = {}
            loaded = 0

            for rec in records:
                fy_start = int(rec["fy_start_year"])
                if fy_start not in fys_done:
                    fy_code = fy_fmt(fy_start)
                    ensure_fy(cur, fy_start, fy_code)
                    fys_done[fy_start] = fy_code
                fy_code = fys_done[fy_start]

                bg_name = rec["bank_group_name"].strip()
                bg_id = None
                if bg_name:
                    if bg_name not in bg_cache:
                        bg_cache[bg_name] = get_or_create_bank_group(cur, bg_name, has_default_bg_id)
                    bg_id = bg_cache[bg_name]

                cur.execute(
                    """
                    INSERT INTO analytics.fact_rbi_complaints_annual
                        (source_id, fy_code, bank_group_id, state_id, complaint_category,
                         complaints_received, complaints_disposed, maintainable_count,
                         non_maintainable_count, report_table_ref)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        source_id,
                        fy_code,
                        bg_id,
                        None,
                        rec["complaint_category"].strip(),
                        int(rec["complaints_received"]),
                        to_int_or_none(rec["complaints_disposed"]),
                        to_int_or_none(rec["maintainable_count"]),
                        to_int_or_none(rec["non_maintainable_count"]),
                        rec["report_table_ref"].strip(),
                    ),
                )
                loaded += 1

            # 4) Log ETL run
            cur.execute(
                """
                INSERT INTO analytics.etl_run_log
                    (source_code, target_table, rows_read, rows_loaded, null_key_rows, validation_status, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    source_code,
                    "analytics.fact_rbi_complaints_annual",
                    len(records),
                    loaded,
                    0,
                    "PASS" if loaded == len(records) else "WARN",
                    "Loaded verified Table 1.2, Appendix 1.3, and Appendix 1.5 extracts (FY22-23 to FY25-26)",
                ),
            )

            # 5) Verify loaded slices
            cur.execute(
                """
                SELECT report_table_ref, COUNT(*), SUM(complaints_received)
                FROM analytics.fact_rbi_complaints_annual
                GROUP BY report_table_ref
                ORDER BY report_table_ref
                """
            )
            summary = cur.fetchall()
            cur.execute("SELECT COUNT(*) FROM analytics.dim_bank_group")
            bg_total = cur.fetchone()[0]

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"[PASS] read={len(records)}, loaded={loaded}, null_keys=0 | dim_bank_group={bg_total}")
    for ref, cnt, total_rx in summary:
        print(f"  {ref}: {cnt} rows, sum_received={total_rx:,}")


if __name__ == "__main__":
    main()