import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

PULSE_REPO = Path("data/raw/phonepe_pulse")
DATA_BASE = PULSE_REPO / "data"
SOURCE_CODE = "PHONEPE_PULSE"

# Canonical Indian State / UT lookup: slug -> (display_name, region, entity_type)
STATE_META: dict[str, tuple[str, str, str]] = {
    "andhra-pradesh": ("Andhra Pradesh", "South", "State"),
    "arunachal-pradesh": ("Arunachal Pradesh", "North-East", "State"),
    "assam": ("Assam", "North-East", "State"),
    "bihar": ("Bihar", "East", "State"),
    "chhattisgarh": ("Chhattisgarh", "Central", "State"),
    "goa": ("Goa", "West", "State"),
    "gujarat": ("Gujarat", "West", "State"),
    "haryana": ("Haryana", "North", "State"),
    "himachal-pradesh": ("Himachal Pradesh", "North", "State"),
    "jharkhand": ("Jharkhand", "East", "State"),
    "karnataka": ("Karnataka", "South", "State"),
    "kerala": ("Kerala", "South", "State"),
    "madhya-pradesh": ("Madhya Pradesh", "Central", "State"),
    "maharashtra": ("Maharashtra", "West", "State"),
    "manipur": ("Manipur", "North-East", "State"),
    "meghalaya": ("Meghalaya", "North-East", "State"),
    "mizoram": ("Mizoram", "North-East", "State"),
    "nagaland": ("Nagaland", "North-East", "State"),
    "odisha": ("Odisha", "East", "State"),
    "punjab": ("Punjab", "North", "State"),
    "rajasthan": ("Rajasthan", "North", "State"),
    "sikkim": ("Sikkim", "North-East", "State"),
    "tamil-nadu": ("Tamil Nadu", "South", "State"),
    "telangana": ("Telangana", "South", "State"),
    "tripura": ("Tripura", "North-East", "State"),
    "uttar-pradesh": ("Uttar Pradesh", "Central", "State"),
    "uttarakhand": ("Uttarakhand", "Central", "State"),
    "west-bengal": ("West Bengal", "East", "State"),
    "andaman-and-nicobar-islands": ("Andaman & Nicobar Islands", "UT", "Union Territory"),
    "chandigarh": ("Chandigarh", "UT", "Union Territory"),
    "dadra-and-nagar-haveli-and-daman-and-diu": (
        "Dadra & Nagar Haveli and Daman & Diu",
        "UT",
        "Union Territory",
    ),
    "delhi": ("Delhi", "UT", "Union Territory"),
    "jammu-and-kashmir": ("Jammu & Kashmir", "UT", "Union Territory"),
    "ladakh": ("Ladakh", "UT", "Union Territory"),
    "lakshadweep": ("Lakshadweep", "UT", "Union Territory"),
    "puducherry": ("Puducherry", "UT", "Union Territory"),
}

STATE_ALIASES: dict[str, str] = {
    "orissa": "odisha",
    "uttaranchal": "uttarakhand",
    "pondicherry": "puducherry",
    "nct-of-delhi": "delhi",
    "dadra-and-nagar-haveli": "dadra-and-nagar-haveli-and-daman-and-diu",
    "daman-and-diu": "dadra-and-nagar-haveli-and-daman-and-diu",
}


def normalize_state_slug(raw: str) -> str:
    s = raw.strip().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return STATE_ALIASES.get(s, s)


def normalize_district_name(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip()).lower()


def fy_and_quarter_dates(year: int, quarter: int) -> tuple[int, date, str, date, date]:
    q_key = year * 10 + quarter
    q_start = date(year, (quarter - 1) * 3 + 1, 1)
    if quarter == 1:
        fy_start_yr, fy_end_yr = year - 1, year
    else:
        fy_start_yr, fy_end_yr = year, year + 1
    fy_code = f"FY{fy_start_yr}-{str(fy_end_yr)[-2:]}"
    return q_key, q_start, fy_code, date(fy_start_yr, 4, 1), date(fy_end_yr, 3, 31)


def iter_quarter_files(folder: Path) -> list[tuple[int, int, Path]]:
    if not folder.exists():
        return []
    out: list[tuple[int, int, Path]] = []
    for ydir in sorted(folder.iterdir()):
        if ydir.is_dir() and ydir.name.isdigit() and len(ydir.name) == 4:
            yr = int(ydir.name)
            for qfile in sorted(ydir.glob("*.json")):
                if qfile.stem.isdigit():
                    q = int(qfile.stem)
                    if 1 <= q <= 4:
                        out.append((yr, q, qfile))
    return out


def extract_total_metric(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not items:
        return None
    for item in items:
        if str(item.get("type", "")).upper() == "TOTAL":
            return item
    return items[0]


def get_pulse_sha() -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(PULSE_REPO), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip() or "nosha"
    except Exception:
        return "nosha"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_merchant_entries(data_node: dict[str, Any]) -> list[tuple[str, int]]:
    rows: list[tuple[str, int]] = []
    hover_map = data_node.get("hoverData")
    if isinstance(hover_map, dict):
        for name, val in hover_map.items():
            count = None
            if isinstance(val, dict):
                for key in ("registeredCount", "registeredMerchants", "count"):
                    if val.get(key) is not None:
                        count = val[key]
                        break
            elif isinstance(val, (int, float)):
                count = val
            if name and count is not None:
                rows.append((name, int(round(float(count)))))
        return rows

    hover_list = data_node.get("hoverDataList")
    if isinstance(hover_list, list):
        for item in hover_list:
            name = item.get("name")
            count = item.get("registeredCount")
            if count is None and isinstance(item.get("metric"), list):
                m = extract_total_metric(item["metric"])
                if m:
                    count = m.get("count") or m.get("registeredCount")
            if name and count is not None:
                rows.append((name, int(round(float(count)))))
    return rows


def main() -> None:
    load_dotenv()
    if not DATA_BASE.exists():
        raise FileNotFoundError(f"PhonePe Pulse folder not found: {DATA_BASE}")

    state_tx_root = DATA_BASE / "aggregated/transaction/country/india/state"
    dist_tx_root = DATA_BASE / "map/transaction/hover/country/india/state"
    state_user_root = DATA_BASE / "map/user/hover/country/india"
    state_merch_root = DATA_BASE / "map/merchant/hover/country/india"
    dist_merch_root = DATA_BASE / "map/merchant/hover/country/india/state"

    seen_states: set[str] = set()
    unknown_states: set[str] = set()
    seen_quarters: dict[int, tuple[int, int, date, str, date, date]] = {}
    distinct_categories: set[str] = set()

    # Raw keyed dicts prevent duplicate-key errors inside a single batch upsert
    state_tx_rows: dict[tuple[str, int, str], tuple[str, int, str, int, float]] = {}
    dist_tx_rows: dict[tuple[str, str, int], tuple[str, str, int, int, float]] = {}
    state_user_rows: dict[tuple[str, int], tuple[str, int, int, int | None]] = {}
    merchant_rows: dict[tuple[str, str | None, int], tuple[str, str | None, int, int]] = {}

    counters = {
        "state_tx": {"read": 0, "null_keys": 0},
        "dist_tx": {"read": 0, "null_keys": 0},
        "state_user": {"read": 0, "null_keys": 0},
        "merchant": {"read": 0, "null_keys": 0},
    }

    def register_period(year: int, quarter: int) -> int:
        q_key, q_start, fy_code, fy_start, fy_end = fy_and_quarter_dates(year, quarter)
        seen_quarters[q_key] = (year, quarter, q_start, fy_code, fy_start, fy_end)
        return q_key

    def register_state(raw_name: str) -> str:
        slug = normalize_state_slug(raw_name)
        seen_states.add(slug)
        if slug not in STATE_META:
            unknown_states.add(slug)
        return slug

    # 1) State-level aggregated transactions by category
    if state_tx_root.exists():
        for st_dir in sorted(p for p in state_tx_root.iterdir() if p.is_dir()):
            slug = register_state(st_dir.name)
            for yr, q, fpath in iter_quarter_files(st_dir):
                q_key = register_period(yr, q)
                tx_list = (load_json(fpath).get("data") or {}).get("transactionData") or []
                for item in tx_list:
                    counters["state_tx"]["read"] += 1
                    cat = (item.get("name") or "").strip()
                    metric = extract_total_metric(item.get("paymentInstruments") or [])
                    if not cat or not metric:
                        counters["state_tx"]["null_keys"] += 1
                        continue
                    count = int(round(float(metric.get("count", 0))))
                    raw_amt = metric.get("amount")
                    amount = round(float(raw_amt), 2) if raw_amt is not None else None
                    distinct_categories.add(cat)
                    state_tx_rows[(slug, q_key, cat)] = (slug, q_key, cat, count, amount)

    # 2) District-level transaction totals
    if dist_tx_root.exists():
        for st_dir in sorted(p for p in dist_tx_root.iterdir() if p.is_dir()):
            slug = register_state(st_dir.name)
            for yr, q, fpath in iter_quarter_files(st_dir):
                q_key = register_period(yr, q)
                hlist = (load_json(fpath).get("data") or {}).get("hoverDataList") or []
                for item in hlist:
                    counters["dist_tx"]["read"] += 1
                    d_raw = item.get("name")
                    metric = extract_total_metric(item.get("metric") or [])
                    if not d_raw or not metric:
                        counters["dist_tx"]["null_keys"] += 1
                        continue
                    d_name = normalize_district_name(d_raw)
                    count = int(round(float(metric.get("count", 0))))
                    amount = round(float(metric.get("amount", 0.0)), 2)
                    dist_tx_rows[(slug, d_name, q_key)] = (slug, d_name, q_key, count, amount)

    # 3) State-level registered users & app opens
    for yr, q, fpath in iter_quarter_files(state_user_root):
        q_key = register_period(yr, q)
        hover_map = (load_json(fpath).get("data") or {}).get("hoverData") or {}
        if isinstance(hover_map, dict):
            for st_raw, vals in hover_map.items():
                counters["state_user"]["read"] += 1
                reg_val = None
                if isinstance(vals, dict):
                    reg_val = (
                        vals.get("registeredCount")
                        if vals.get("registeredCount") is not None
                        else vals.get("registeredUsers")
                    )
                if not st_raw or reg_val is None:
                    counters["state_user"]["null_keys"] += 1
                    continue
                slug = register_state(st_raw)
                reg_users = int(round(float(reg_val)))
                app_opens = (
                    int(round(float(vals["appOpens"])))
                    if vals.get("appOpens") is not None
                    else None
                )
                state_user_rows[(slug, q_key)] = (slug, q_key, reg_users, app_opens)

    # 4a) State-level registered merchants (district_name = NULL)
    state_merch_loaded = 0
    for yr, q, fpath in iter_quarter_files(state_merch_root):
        q_key = register_period(yr, q)
        data_node = load_json(fpath).get("data") or {}
        for st_raw, count in parse_merchant_entries(data_node):
            counters["merchant"]["read"] += 1
            slug = register_state(st_raw)
            merchant_rows[(slug, None, q_key)] = (slug, None, q_key, count)
            state_merch_loaded += 1

    # 4b) District-level registered merchants (if present)
    dist_merch_loaded = 0
    if dist_merch_root.exists():
        for st_dir in sorted(p for p in dist_merch_root.iterdir() if p.is_dir()):
            slug = register_state(st_dir.name)
            for yr, q, fpath in iter_quarter_files(st_dir):
                q_key = register_period(yr, q)
                data_node = load_json(fpath).get("data") or {}
                for d_raw, count in parse_merchant_entries(data_node):
                    counters["merchant"]["read"] += 1
                    d_name = normalize_district_name(d_raw)
                    merchant_rows[(slug, d_name, q_key)] = (slug, d_name, q_key, count)
                    dist_merch_loaded += 1

    if not seen_quarters:
        raise RuntimeError("No PhonePe Pulse quarter files found.")

    min_qk, max_qk = min(seen_quarters), max(seen_quarters)
    sha = get_pulse_sha()
    release_tag = f"pulse-{min_qk // 10}Q{min_qk % 10}-{max_qk // 10}Q{max_qk % 10}-{sha}"[:40]

    print(f"Release tag     : {release_tag}")
    print(f"States/UTs seen : {len(seen_states)}")
    if unknown_states:
        print(f"WARN unmapped   : {sorted(unknown_states)}")
    print(f"Quarters seen   : {len(seen_quarters)} ({min_qk} -> {max_qk})")
    print(f"Tx categories   : {sorted(distinct_categories)}")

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
            # Update lineage metadata and grab source_id
            cur.execute(
                """
                UPDATE analytics.dim_data_source
                   SET edition_or_release = %s
                 WHERE source_code = %s
                RETURNING source_id;
                """,
                (release_tag, SOURCE_CODE),
            )
            source_id = cur.fetchone()[0]

            # Upsert dim_state
            state_dim_rows = [
                (
                    slug,
                    *STATE_META.get(slug, (slug.replace("-", " ").title(), "Unknown", "State")),
                )
                for slug in sorted(seen_states)
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.dim_state (state_slug, state_name, region, entity_type)
                VALUES %s
                ON CONFLICT (state_slug) DO UPDATE
                    SET state_name = EXCLUDED.state_name,
                        region = EXCLUDED.region,
                        entity_type = EXCLUDED.entity_type;
                """,
                state_dim_rows,
            )
            cur.execute("SELECT state_slug, state_id FROM analytics.dim_state;")
            state_id_map = {r[0]: r[1] for r in cur.fetchall()}

            # Upsert dim_fiscal_year
            fy_map: dict[str, tuple[str, date, date]] = {}
            for _, _, _, fy_code, fy_start, fy_end in seen_quarters.values():
                fy_map[fy_code] = (fy_code, fy_start, fy_end)
            execute_values(
                cur,
                """
                INSERT INTO analytics.dim_fiscal_year (fy_code, fy_start_date, fy_end_date)
                VALUES %s
                ON CONFLICT (fy_code) DO NOTHING;
                """,
                list(fy_map.values()),
            )

            # Upsert dim_quarter
            q_dim_rows = [
                (qk, yr, q, q_start, fy_code)
                for qk, (yr, q, q_start, fy_code, _, _) in sorted(seen_quarters.items())
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.dim_quarter
                    (quarter_key, calendar_year, calendar_quarter, quarter_start, fy_code)
                VALUES %s
                ON CONFLICT (quarter_key) DO NOTHING;
                """,
                q_dim_rows,
            )

            # Load fact_phonepe_state_tx_qtr
            p_state_tx = [
                (source_id, state_id_map[slug], qk, cat, cnt, amt, release_tag)
                for (slug, qk, cat, cnt, amt) in state_tx_rows.values()
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.fact_phonepe_state_tx_qtr
                    (source_id, state_id, quarter_key, tx_category, tx_count, tx_amount_inr, release_tag)
                VALUES %s
                ON CONFLICT (state_id, quarter_key, tx_category, release_tag) DO UPDATE
                    SET tx_count = EXCLUDED.tx_count,
                        tx_amount_inr = EXCLUDED.tx_amount_inr,
                        loaded_at = CURRENT_TIMESTAMP;
                """,
                p_state_tx,
                page_size=1000,
            )

            # Load fact_phonepe_district_tx_qtr
            p_dist_tx = [
                (source_id, state_id_map[slug], d_name, qk, cnt, amt, release_tag)
                for (slug, d_name, qk, cnt, amt) in dist_tx_rows.values()
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.fact_phonepe_district_tx_qtr
                    (source_id, state_id, district_name, quarter_key, tx_count, tx_amount_inr, release_tag)
                VALUES %s
                ON CONFLICT (state_id, district_name, quarter_key, release_tag) DO UPDATE
                    SET tx_count = EXCLUDED.tx_count,
                        tx_amount_inr = EXCLUDED.tx_amount_inr,
                        loaded_at = CURRENT_TIMESTAMP;
                """,
                p_dist_tx,
                page_size=1000,
            )

            # Load fact_phonepe_user_qtr
            p_user = [
                (source_id, state_id_map[slug], qk, reg_u, app_o, release_tag)
                for (slug, qk, reg_u, app_o) in state_user_rows.values()
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.fact_phonepe_user_qtr
                    (source_id, state_id, quarter_key, registered_users, app_opens, release_tag)
                VALUES %s
                ON CONFLICT (state_id, quarter_key, release_tag) DO UPDATE
                    SET registered_users = EXCLUDED.registered_users,
                        app_opens = EXCLUDED.app_opens,
                        loaded_at = CURRENT_TIMESTAMP;
                """,
                p_user,
                page_size=1000,
            )

            # Load fact_phonepe_merchant_qtr (NULLS NOT DISTINCT handles state-level NULLs)
            p_merch = [
                (source_id, state_id_map[slug], d_name, qk, cnt, release_tag)
                for (slug, d_name, qk, cnt) in merchant_rows.values()
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.fact_phonepe_merchant_qtr
                    (source_id, state_id, district_name, quarter_key, registered_merchants, release_tag)
                VALUES %s
                ON CONFLICT (state_id, district_name, quarter_key, release_tag) DO UPDATE
                    SET registered_merchants = EXCLUDED.registered_merchants,
                        loaded_at = CURRENT_TIMESTAMP;
                """,
                p_merch,
                page_size=1000,
            )

            # Write ETL validation audit log
            log_entries = [
                (
                    SOURCE_CODE,
                    "analytics.fact_phonepe_state_tx_qtr",
                    counters["state_tx"]["read"],
                    len(p_state_tx),
                    counters["state_tx"]["null_keys"],
                    "PASS" if p_state_tx and counters["state_tx"]["null_keys"] == 0 else "WARN",
                    f"release={release_tag}; categories={sorted(distinct_categories)}",
                ),
                (
                    SOURCE_CODE,
                    "analytics.fact_phonepe_district_tx_qtr",
                    counters["dist_tx"]["read"],
                    len(p_dist_tx),
                    counters["dist_tx"]["null_keys"],
                    "PASS" if p_dist_tx and counters["dist_tx"]["null_keys"] == 0 else "WARN",
                    f"release={release_tag}; unique_districts_per_state_qtr",
                ),
                (
                    SOURCE_CODE,
                    "analytics.fact_phonepe_user_qtr",
                    counters["state_user"]["read"],
                    len(p_user),
                    counters["state_user"]["null_keys"],
                    "PASS" if p_user and counters["state_user"]["null_keys"] == 0 else "WARN",
                    f"release={release_tag}",
                ),
                (
                    SOURCE_CODE,
                    "analytics.fact_phonepe_merchant_qtr",
                    counters["merchant"]["read"],
                    len(p_merch),
                    counters["merchant"]["null_keys"],
                    "PASS" if p_merch and counters["merchant"]["null_keys"] == 0 else "WARN",
                    f"release={release_tag}; state_rows={state_merch_loaded}; dist_rows={dist_merch_loaded}",
                ),
            ]
            execute_values(
                cur,
                """
                INSERT INTO analytics.etl_run_log
                    (source_code, target_table, rows_read, rows_loaded, null_key_rows, validation_status, notes)
                VALUES %s;
                """,
                log_entries,
            )

        conn.commit()
        print("\n=== LOAD COMPLETE ===")
        for _, tbl, r_read, r_load, n_null, status, note in log_entries:
            print(f"  [{status}] {tbl:<40} read={r_read:<6} loaded={r_load:<6} null_keys={n_null} | {note}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()