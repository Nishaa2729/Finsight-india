from __future__ import annotations

import csv
import os
import re
import shutil
from datetime import date, datetime
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "npci"
TARGET_CSV = RAW_DIR / "upi_monthly.csv"
DOWNLOADS_FALLBACK = Path.home() / "Downloads" / "ds_npci_upi_monthly_product_stats.csv"

QUARTER_END_DAY = {1: 31, 2: 30, 3: 30, 4: 31}
MONTH_FORMATS = (
    "%B-%Y",
    "%b-%Y",
    "%B %Y",
    "%b %Y",
    "%b-%y",
    "%B-%y",
    "%b '%y",
    "%b'%y",
)


def norm_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def resolve_csv_path() -> Path:
    if TARGET_CSV.exists() and TARGET_CSV.stat().st_size > 0:
        return TARGET_CSV
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for cand in sorted(RAW_DIR.glob("*.csv")):
        if cand.stat().st_size > 0:
            return cand
    if DOWNLOADS_FALLBACK.exists() and DOWNLOADS_FALLBACK.stat().st_size > 0:
        shutil.copy2(DOWNLOADS_FALLBACK, TARGET_CSV)
        print(f"Copied {DOWNLOADS_FALLBACK.name} -> {TARGET_CSV.relative_to(ROOT)}")
        return TARGET_CSV
    raise FileNotFoundError(
        f"No non-empty CSV found in {RAW_DIR} or at {DOWNLOADS_FALLBACK}."
    )


def parse_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[,\s₹$%\"']+", "", str(raw))
    cleaned = re.sub(r"(?i)^(inr|rs\.?)", "", cleaned)
    if not cleaned or cleaned.lower() in {"na", "n/a", "null", "none", "-", "--"}:
        return None
    return float(cleaned)


def parse_int(raw: str | None) -> int | None:
    val = parse_float(raw)
    return int(round(val)) if val is not None else None


def parse_year_month(raw: str | None, yr_raw: str | None = None) -> tuple[int, int] | None:
    if raw is None:
        return None
    s = str(raw).strip().strip("\"'")
    if not s:
        return None

    if yr_raw is not None:
        yr_num = parse_int(yr_raw)
        if yr_num is None:
            return None
        if s.isdigit():
            mo = int(s)
            return (yr_num, mo) if 1 <= mo <= 12 else None
        for fmt in ("%B", "%b"):
            try:
                return yr_num, datetime.strptime(s, fmt).month
            except ValueError:
                pass
        return None

    # 202611
    if re.fullmatch(r"\d{6}", s):
        yr, mo = int(s[:4]), int(s[4:])
        return (yr, mo) if 2010 <= yr <= 2035 and 1 <= mo <= 12 else None

    # 2026-11 or 2026-11-01
    m = re.fullmatch(r"(\d{4})[-/\.](\d{1,2})(?:[-/\.](\d{1,2}))?", s)
    if m:
        yr, mo = int(m.group(1)), int(m.group(2))
        return (yr, mo) if 2010 <= yr <= 2035 and 1 <= mo <= 12 else None

    # 01-11-2026 (Indian DD-MM-YYYY)
    m = re.fullmatch(r"(\d{1,2})[-/\.](\d{1,2})[-/\.](\d{4})", s)
    if m:
        mo, yr = int(m.group(2)), int(m.group(3))
        return (yr, mo) if 2010 <= yr <= 2035 and 1 <= mo <= 12 else None

    # November-2026, Nov-26, etc.
    for fmt in MONTH_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            if 2010 <= dt.year <= 2035:
                return dt.year, dt.month
        except ValueError:
            continue
    return None


def find_col(col_map: dict[str, str], include_fn, exclude_tokens=()) -> str | None:
    hits = [
        raw
        for norm, raw in col_map.items()
        if include_fn(norm) and not any(tok in norm for tok in exclude_tokens)
    ]
    return hits[0] if hits else None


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
    sample = row[0] if row else "FY2026-27"
    if re.fullmatch(r"FY\d{4}-\d{2}", sample):
        return lambda y: f"FY{y}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"\d{4}-\d{2}", sample):
        return lambda y: f"{y}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"FY\d{2}-\d{2}", sample):
        return lambda y: f"FY{str(y)[-2:]}-{str(y + 1)[-2:]}"
    if re.fullmatch(r"FY\d{2}", sample):
        return lambda y: f"FY{str(y + 1)[-2:]}"
    return lambda y: f"FY{y}-{str(y + 1)[-2:]}"


def detect_qtr_label_formatter(cur):
    cols = [c[0] for c in get_table_cols(cur, "dim_quarter")]
    lbl_col = next((c for c in ("quarter_label", "label") if c in cols), None)
    if not lbl_col:
        return lambda y, q: f"{y}-Q{q}"
    cur.execute(f"SELECT {lbl_col} FROM analytics.dim_quarter ORDER BY quarter_key DESC LIMIT 1")
    row = cur.fetchone()
    sample = str(row[0]) if row and row[0] else "2026-Q3"
    if re.fullmatch(r"\d{4}-Q[1-4]", sample):
        return lambda y, q: f"{y}-Q{q}"
    if re.fullmatch(r"\d{4}\s+Q[1-4]", sample):
        return lambda y, q: f"{y} Q{q}"
    if re.fullmatch(r"Q[1-4]\s+\d{4}", sample):
        return lambda y, q: f"Q{q} {y}"
    if re.fullmatch(r"CY\d{4}\s+Q[1-4]", sample):
        return lambda y, q: f"CY{y} Q{q}"
    return lambda y, q: f"{y}-Q{q}"


def safe_dim_insert(cur, table_name: str, conflict_col: str, values: dict):
    cols_meta = get_table_cols(cur, table_name)
    avail = [c for c, _, _ in cols_meta if c in values]
    missing_req = [c for c, _, req in cols_meta if req and c not in values]
    if missing_req:
        raise RuntimeError(
            f"Cannot auto-insert into analytics.{table_name}; missing required columns: {missing_req}"
        )
    placeholders = ", ".join(["%s"] * len(avail))
    col_sql = ", ".join(avail)
    cur.execute(
        f"INSERT INTO analytics.{table_name} ({col_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict_col}) DO NOTHING",
        [values[c] for c in avail],
    )


def log_etl_run(cur, source_id: int, rows_read: int, rows_loaded: int, null_keys: int, status: str, started: datetime):
    cols_meta = get_table_cols(cur, "etl_run_log")
    if not cols_meta:
        return
    finished = datetime.now()
    candidates = {
        "source_id": source_id,
        "pipeline_name": "03_load_npci",
        "script_name": "03_load_npci.py",
        "target_table": "analytics.fact_npci_upi_monthly",
        "rows_read": rows_read,
        "rows_loaded": rows_loaded,
        "null_key_rows": null_keys,
        "validation_status": status,
        "status": status,
        "started_at": started,
        "finished_at": finished,
        "run_started_at": started,
        "run_finished_at": finished,
        "notes": "Loaded NPCI UPI monthly product stats",
        "message": "Loaded NPCI UPI monthly product stats",
    }
    avail = [c for c, _, _ in cols_meta if c in candidates]
    missing_req = [c for c, _, req in cols_meta if req and c not in candidates]
    if missing_req:
        print(f"Skipping etl_run_log insert (missing required columns: {missing_req})")
        return
    cur.execute(
        f"INSERT INTO analytics.etl_run_log ({', '.join(avail)}) "
        f"VALUES ({', '.join(['%s'] * len(avail))})",
        [candidates[c] for c in avail],
    )


def main() -> None:
    started = datetime.now()
    load_dotenv(ROOT / ".env")
    csv_path = resolve_csv_path()
    print(f"Reading: {csv_path} ({csv_path.stat().st_size} bytes)")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        raw_headers = [h.strip() for h in (reader.fieldnames or [])]
        rows = [
            {k.strip(): v for k, v in r.items() if k is not None}
            for r in reader
            if any((v or "").strip() for v in r.values())
        ]

    print("Headers:", raw_headers)
    if not rows:
        raise RuntimeError("CSV contains 0 data rows.")
    print("Sample row 1:", rows[0])

    col_map = {norm_header(h): h for h in raw_headers}

    # Detect date / year+month columns
    yr_col = find_col(col_map, lambda n: n in {"year", "calendar_year"}, ("fy", "fiscal"))
    mo_num_col = find_col(col_map, lambda n: n in {"month_num", "calendar_month", "month_number"})
    period_col = find_col(
        col_map,
        lambda n: n in {"month", "year_month", "period", "date", "month_year", "report_month"},
    ) or find_col(
        col_map,
        lambda n: any(k in n for k in ("month", "period", "date")),
        ("fy", "fiscal", "quarter", "updated", "loaded", "created", "source"),
    )

    banks_col = find_col(col_map, lambda n: "bank" in n, ("pct", "share", "growth"))
    vol_col = find_col(
        col_map,
        lambda n: any(k in n for k in ("vol", "tx_count", "transaction_count", "count_mn")),
        ("pct", "yoy", "mom", "growth", "share", "change", "avg", "ticket"),
    )
    val_col = find_col(
        col_map,
        lambda n: any(k in n for k in ("val", "amount", "tpv")),
        ("pct", "yoy", "mom", "growth", "share", "change", "avg", "ticket"),
    )
    uptime_col = find_col(col_map, lambda n: "uptime" in n)
    td_col = find_col(col_map, lambda n: "decline" in n and ("tech" in n or "td" in n))
    bd_col = find_col(col_map, lambda n: "decline" in n and ("bus" in n or "bd" in n))

    print(
        f"Mapped -> period={period_col!r}, yr={yr_col!r}, mo_num={mo_num_col!r}, "
        f"banks={banks_col!r}, vol={vol_col!r}, val={val_col!r}"
    )
    if not (period_col or (yr_col and mo_num_col)) or not vol_col or not val_col:
        raise RuntimeError(
            "Could not auto-map required columns (period, volume, value). Share the 'Headers:' output above."
        )

    vol_norm = norm_header(vol_col)
    val_norm = norm_header(val_col)
    vol_scale = 1000.0 if ("bn" in vol_norm or "billion" in vol_norm) else 1.0
    if "cr" in val_norm or "crore" in val_norm:
        val_scale = 1.0
    elif "bn" in val_norm or "billion" in val_norm:
        val_scale = 100.0
    elif "trn" in val_norm or "trillion" in val_norm:
        val_scale = 100000.0
    else:
        val_scale = 1.0

    parsed: dict[int, tuple] = {}
    rows_read = 0
    null_keys = 0
    for r in rows:
        rows_read += 1
        if yr_col and mo_num_col:
            ym = parse_year_month(r.get(mo_num_col), r.get(yr_col))
        elif yr_col and period_col and not re.search(r"\d{4}", str(r.get(period_col, ""))):
            ym = parse_year_month(r.get(period_col), r.get(yr_col))
        else:
            ym = parse_year_month(r.get(period_col))

        vol_raw = parse_float(r.get(vol_col))
        val_raw = parse_float(r.get(val_col))
        if not ym or vol_raw is None or val_raw is None:
            null_keys += 1
            continue

        yr, mo = ym
        month_key = yr * 100 + mo
        banks = parse_int(r.get(banks_col)) if banks_col else None
        tx_vol_mn = round(vol_raw * vol_scale, 4)
        tx_val_cr = round(val_raw * val_scale, 2)
        uptime = parse_float(r.get(uptime_col)) if uptime_col else None
        td = parse_float(r.get(td_col)) if td_col else None
        bd = parse_float(r.get(bd_col)) if bd_col else None
        parsed[month_key] = (yr, mo, banks, tx_vol_mn, tx_val_cr, uptime, td, bd)

    if not parsed:
        raise RuntimeError(
            "Parsed 0 valid rows. Share the 'Headers:' and 'Sample row 1:' lines above."
        )

    # Sanity check if INR (raw rupees) or raw tx count slipped in without unit in header
    latest_mk = max(parsed)
    _, _, _, l_vol, l_val, _, _, _ = parsed[latest_mk]
    if l_val > 1e10:
        print("Note: tx_value looks like raw INR; dividing by 1e7 to convert to Cr.")
        parsed = {
            k: (v[0], v[1], v[2], v[3], round(v[4] / 1e7, 2), v[5], v[6], v[7])
            for k, v in parsed.items()
        }
    if l_vol > 1e8:
        print("Note: tx_volume looks like raw count; dividing by 1e6 to convert to Mn.")
        parsed = {
            k: (v[0], v[1], v[2], round(v[3] / 1e6, 4), v[4], v[5], v[6], v[7])
            for k, v in parsed.items()
        }

    min_mk, max_mk = min(parsed), max(parsed)
    min_lbl = f"{min_mk // 100}-{min_mk % 100:02d}"
    max_lbl = f"{max_mk // 100}-{max_mk % 100:02d}"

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
            q_lbl_fmt = detect_qtr_label_formatter(cur)

            # 1) Register data source
            source_code = "npci_upi_monthly"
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
                        "NPCI UPI Monthly Product Statistics",
                        "NPCI (via IndiaSets CC BY 4.0 mirror)",
                        f"{min_lbl} to {max_lbl}",
                        "national_monthly",
                        "Same-account debit/credit excluded from Aug 2018 onward; bank-level BD/TD tracked separately.",
                    ),
                )
                source_id = cur.fetchone()[0]

            # 2) Ensure dim_fiscal_year, dim_quarter, dim_month entries exist
            fys_seen = set()
            qtrs_seen = set()
            for mk, vals in sorted(parsed.items()):
                yr, mo = vals[0], vals[1]
                fy_start = yr if mo >= 4 else yr - 1
                fy_code = fy_fmt(fy_start)
                q = (mo - 1) // 3 + 1
                q_key = yr * 10 + q

                if fy_code not in fys_seen:
                    safe_dim_insert(
                        cur,
                        "dim_fiscal_year",
                        "fy_code",
                        {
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
                        },
                    )
                    fys_seen.add(fy_code)

                if q_key not in qtrs_seen:
                    q_start = date(yr, (q - 1) * 3 + 1, 1)
                    q_end = date(yr, q * 3, QUARTER_END_DAY[q])
                    safe_dim_insert(
                        cur,
                        "dim_quarter",
                        "quarter_key",
                        {
                            "quarter_key": q_key,
                            "calendar_year": yr,
                            "year": yr,
                            "calendar_quarter": q,
                            "quarter": q,
                            "quarter_num": q,
                            "quarter_number": q,
                            "fy_quarter": ((q - 2) % 4) + 1,
                            "fy_quarter_num": ((q - 2) % 4) + 1,
                            "quarter_label": q_lbl_fmt(yr, q),
                            "label": q_lbl_fmt(yr, q),
                            "quarter_start": q_start,
                            "quarter_start_date": q_start,
                            "start_date": q_start,
                            "quarter_end": q_end,
                            "quarter_end_date": q_end,
                            "end_date": q_end,
                            "fy_code": fy_code,
                        },
                    )
                    qtrs_seen.add(q_key)

                cur.execute(
                    """
                    INSERT INTO analytics.dim_month
                        (month_key, calendar_year, calendar_month, month_start, quarter_key, fy_code)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (month_key) DO NOTHING
                    """,
                    (mk, yr, mo, date(yr, mo, 1), q_key, fy_code),
                )

            # 3) Upsert fact_npci_upi_monthly
            note = f"Loaded from {csv_path.name} ({min_lbl} to {max_lbl})"
            for mk, (yr, mo, banks, vol_mn, val_cr, uptime, td, bd) in sorted(parsed.items()):
                cur.execute(
                    """
                    INSERT INTO analytics.fact_npci_upi_monthly
                        (source_id, month_key, live_banks, tx_volume_mn, tx_value_cr,
                         uptime_pct, technical_decline_pct, business_decline_pct, source_note)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (month_key) DO UPDATE SET
                        source_id = EXCLUDED.source_id,
                        live_banks = EXCLUDED.live_banks,
                        tx_volume_mn = EXCLUDED.tx_volume_mn,
                        tx_value_cr = EXCLUDED.tx_value_cr,
                        uptime_pct = EXCLUDED.uptime_pct,
                        technical_decline_pct = EXCLUDED.technical_decline_pct,
                        business_decline_pct = EXCLUDED.business_decline_pct,
                        source_note = EXCLUDED.source_note,
                        loaded_at = CURRENT_TIMESTAMP
                    """,
                    (source_id, mk, banks, vol_mn, val_cr, uptime, td, bd, note),
                )

            rows_loaded = len(parsed)
            status = "PASS" if rows_loaded > 0 and null_keys == 0 else "WARN"
            log_etl_run(cur, source_id, rows_read, rows_loaded, null_keys, status, started)

            cur.execute(
                """
                SELECT COUNT(*), MIN(month_key), MAX(month_key)
                FROM analytics.fact_npci_upi_monthly
                """
            )
            total_cnt, db_min, db_max = cur.fetchone()
            cur.execute(
                """
                SELECT month_key, live_banks, tx_volume_mn, tx_value_cr
                FROM analytics.fact_npci_upi_monthly
                ORDER BY month_key DESC LIMIT 3
                """
            )
            latest3 = cur.fetchall()

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"[{status}] read={rows_read}, loaded={rows_loaded}, null_keys={null_keys}")
    print(f"DB fact_npci_upi_monthly: {total_cnt} rows ({db_min}..{db_max})")
    print("Latest 3 months:", latest3)


if __name__ == "__main__":
    main()