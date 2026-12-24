from __future__ import annotations

import math
import os
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "docs" / "eda" / "eda_report.md"

MONTH_NAMES = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
    7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}


# ---------------------------------------------------------------------------
# Pure statistical & null-safe formatting helpers (no database logic inside)
# ---------------------------------------------------------------------------

def to_float(value) -> float | None:
    return None if value is None else float(value)


def fmt_num(value, spec: str = ".2f", prefix: str = "", suffix: str = "") -> str:
    num = to_float(value)
    if num is None:
        return "N/A"
    return f"{prefix}{format(num, spec)}{suffix}"


def quantile(sorted_vals: list[float], p: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * p
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def moment_skewness(vals: list[float]) -> float | None:
    if len(vals) < 3:
        return None
    mu = statistics.mean(vals)
    pop_std = statistics.pstdev(vals)
    if pop_std == 0:
        return 0.0
    return sum(((x - mu) / pop_std) ** 3 for x in vals) / len(vals)


def pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den_x = sum((x - mx) ** 2 for x in xs)
    den_y = sum((y - my) ** 2 for y in ys)
    if den_x == 0 or den_y == 0:
        return None
    return num / math.sqrt(den_x * den_y)


# ---------------------------------------------------------------------------
# 5 focused EDA modules (each queries analytics views only)
# ---------------------------------------------------------------------------

def analyze_quality(cur) -> tuple[list[str], str]:
    checks = [
        (
            "vw_upi_monthly_kpis",
            """
            SELECT COUNT(*), COUNT(DISTINCT month_key), MIN(month_key)::text, MAX(month_key)::text,
                   SUM(CASE WHEN tx_volume_mn IS NULL THEN 1 ELSE 0 END),
                   SUM(CASE WHEN uptime_pct IS NULL THEN 1 ELSE 0 END),
                   SUM(CASE WHEN technical_decline_pct IS NULL THEN 1 ELSE 0 END),
                   SUM(CASE WHEN business_decline_pct IS NULL THEN 1 ELSE 0 END)
            FROM analytics.vw_upi_monthly_kpis
            """,
        ),
        (
            "vw_phonepe_upi_quarterly_share",
            """
            SELECT COUNT(*),
                   SUM(CASE WHEN upi_months_in_qtr IS NOT NULL AND upi_months_in_qtr < 3 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN phonepe_tx_mn IS NOT NULL AND upi_months_in_qtr = 3 THEN 1 ELSE 0 END),
                   MIN(quarter_key)::text, MAX(quarter_key)::text
            FROM analytics.vw_phonepe_upi_quarterly_share
            """,
        ),
        (
            "vw_phonepe_state_summary_qtr",
            """
            SELECT COUNT(*), COUNT(DISTINCT state_id), MIN(quarter_key)::text, MAX(quarter_key)::text,
                   SUM(CASE WHEN registered_users IS NULL THEN 1 ELSE 0 END)
            FROM analytics.vw_phonepe_state_summary_qtr
            """,
        ),
        (
            "vw_phonepe_category_mix_qtr",
            """
            SELECT COUNT(*), COUNT(DISTINCT tx_category), MIN(quarter_key)::text, MAX(quarter_key)::text
            FROM analytics.vw_phonepe_category_mix_qtr
            """,
        ),
        (
            "vw_phonepe_top_districts_latest",
            """
            SELECT COUNT(*), MIN(quarter_key)::text, MAX(quarter_key)::text,
                   SUM(CASE WHEN avg_ticket_inr IS NULL THEN 1 ELSE 0 END)
            FROM analytics.vw_phonepe_top_districts_latest
            """,
        ),
        (
            "vw_rbi_ombudsman_summary",
            """
            SELECT COUNT(*), COUNT(DISTINCT report_table_ref), MIN(fy_code), MAX(fy_code)
            FROM analytics.vw_rbi_ombudsman_summary
            """,
        ),
    ]

    results = {}
    for name, sql in checks:
        cur.execute(sql)
        results[name] = cur.fetchone()

    u = results["vw_upi_monthly_kpis"]
    sh = results["vw_phonepe_upi_quarterly_share"]
    st = results["vw_phonepe_state_summary_qtr"]
    ct = results["vw_phonepe_category_mix_qtr"]
    dt = results["vw_phonepe_top_districts_latest"]
    rb = results["vw_rbi_ombudsman_summary"]

    md = [
        "## 1. Data Quality & Completeness Audit",
        "",
        "| View | Rows | Span | Key Quality Check |",
        "| :--- | ---: | :--- | :--- |",
        f"| `vw_upi_monthly_kpis` | {u[0]} | `{u[2]}..{u[3]}` | Distinct months={u[1]}, null_vol={u[4]}, null_uptime={u[5]}, null_td={u[6]}, null_bd={u[7]} |",
        f"| `vw_phonepe_upi_quarterly_share` | {sh[0]} | `{sh[3]}..{sh[4]}` | Partial UPI quarters={sh[1]}, full overlapping quarters={sh[2]} |",
        f"| `vw_phonepe_state_summary_qtr` | {st[0]} | `{st[2]}..{st[3]}` | States/UTs={st[1]}, null_registered_users={st[4]} |",
        f"| `vw_phonepe_category_mix_qtr` | {ct[0]} | `{ct[2]}..{ct[3]}` | Categories={ct[1]} |",
        f"| `vw_phonepe_top_districts_latest` | {dt[0]} | `{dt[1]}` | null_avg_ticket={dt[3]} |",
        f"| `vw_rbi_ombudsman_summary` | {rb[0]} | `{rb[2]}..{rb[3]}` | Distinct report_table_ref slices={rb[1]} |",
        "",
    ]
    summary = (
        f"[1. Quality] upi={u[0]} rows (null_uptime/td/bd={u[5]}/{u[6]}/{u[7]}) | "
        f"overlap_full_qtrs={sh[2]} (partial={sh[1]}) | states={st[1]} | "
        f"latest_districts={dt[0]} | rbi_slices={rb[1]}"
    )
    return md, summary


def analyze_upi(cur) -> tuple[list[str], str]:
    cur.execute(
        """
        SELECT month_key, calendar_year, calendar_month, tx_volume_mn, tx_value_cr,
               avg_daily_tx_mn, avg_ticket_inr, mom_daily_vol_pct, yoy_vol_pct
        FROM analytics.vw_upi_monthly_kpis
        ORDER BY month_key
        """
    )
    rows = cur.fetchall()

    # Seasonality: median calendar-adjusted MoM daily growth from 2021 onward
    by_month: dict[int, list[float]] = defaultdict(list)
    shocks: list[tuple[int, float, float | None]] = []
    tickets_by_year: dict[int, list[float]] = defaultdict(list)

    for mk, yr, mo, vol, val, daily_tx, ticket, mom_d, yoy in rows:
        vol_f = to_float(vol) or 0.0
        t_f = to_float(ticket)
        m_f = to_float(mom_d)
        y_f = to_float(yoy)
        if vol_f > 0 and t_f is not None:
            tickets_by_year[int(yr)].append(t_f)
        if int(yr) >= 2021 and m_f is not None:
            by_month[int(mo)].append(m_f)
        if int(yr) >= 2018 and m_f is not None:
            shocks.append((int(mk), m_f, y_f))

    seasonality = [
        (mo, statistics.median(by_month[mo]), len(by_month[mo]))
        for mo in sorted(by_month)
    ]
    strongest = sorted(seasonality, key=lambda x: x[1], reverse=True)[:3]
    weakest = sorted(seasonality, key=lambda x: x[1])[:3]

    top_drops = sorted(shocks, key=lambda x: x[1])[:3]
    top_jumps = sorted(shocks, key=lambda x: x[1], reverse=True)[:3]

    sample_years = [y for y in (2017, 2021, 2023, 2025, 2026) if y in tickets_by_year]
    ticket_lines = [
        f"| {y} | Rs {statistics.median(tickets_by_year[y]):,.2f} | {len(tickets_by_year[y])} |"
        for y in sample_years
    ]

    md = [
        "## 2. NPCI UPI Seasonality, Shocks & Ticket Size",
        "",
        "### Median MoM Daily Volume % by Calendar Month (2021+)",
        "| Month | Median MoM Daily % | Observations |",
        "| :--- | ---: | ---: |",
        *[f"| {MONTH_NAMES[mo]} | {med:+.2f}% | {n} |" for mo, med, n in seasonality],
        "",
        "### Sharpest Monthly Shocks (2018+, Calendar-Adjusted Daily Volume)",
        "* **Largest drops:** " + ", ".join(f"`{mk}` ({m:+.2f}%)" for mk, m, _ in top_drops),
        "* **Largest jumps:** " + ", ".join(f"`{mk}` ({m:+.2f}%)" for mk, m, _ in top_jumps),
        "",
        "### Average Ticket Size Evolution (Median of Monthly Avg Ticket)",
        "| Calendar Year | Median Avg Ticket | Active Months |",
        "| ---: | ---: | ---: |",
        *ticket_lines,
        "",
    ]
    s_top = ", ".join(f"{MONTH_NAMES[m]}({v:+.2f}%)" for m, v, _ in strongest)
    s_bot = ", ".join(f"{MONTH_NAMES[m]}({v:+.2f}%)" for m, v, _ in weakest)
    d_str = ", ".join(f"{mk}({m:+.2f}%)" for mk, m, _ in top_drops[:2])
    j_str = ", ".join(f"{mk}({m:+.2f}%)" for mk, m, _ in top_jumps[:2])
    summary = f"[2. UPI] top_mo={s_top} | weak_mo={s_bot} | shocks_drop={d_str} | shocks_jump={j_str}"
    return md, summary


def analyze_districts(cur) -> tuple[list[str], str]:
    cur.execute(
        """
        SELECT state_name, district_name, tx_count_mn, tx_amount_cr, avg_ticket_inr, share_of_nat_tpv_pct
        FROM analytics.vw_phonepe_top_districts_latest
        ORDER BY tx_amount_cr DESC
        """
    )
    rows = cur.fetchall()
    tpv_desc = [to_float(r[3]) for r in rows if r[3] is not None]
    if not tpv_desc:
        return ["## 3. PhonePe District Concentration & Skewness", "", "* No district TPV rows found.", ""], "[3. Districts] n=0"

    tpv_asc = sorted(tpv_desc)
    total_tpv = sum(tpv_desc)
    n = len(tpv_asc)
    mean_tpv = statistics.mean(tpv_asc)
    med_tpv = statistics.median(tpv_asc)
    q1 = quantile(tpv_asc, 0.25) or 0.0
    q3 = quantile(tpv_asc, 0.75) or 0.0
    iqr = q3 - q1
    upper_fence = q3 + 1.5 * iqr
    outliers = sum(1 for x in tpv_asc if x > upper_fence)
    skew = moment_skewness(tpv_asc)

    top10_pct = sum(tpv_desc[:10]) * 100.0 / total_tpv if total_tpv else 0.0
    top20_pct = sum(tpv_desc[:20]) * 100.0 / total_tpv if total_tpv else 0.0
    top50_pct = sum(tpv_desc[:50]) * 100.0 / total_tpv if total_tpv else 0.0
    half = n // 2
    bottom50_pct = sum(tpv_asc[:half]) * 100.0 / total_tpv if total_tpv else 0.0

    md = [
        "## 3. PhonePe District Concentration & Skewness (Latest Quarter)",
        "",
        f"* **Districts reported:** {n}",
        f"* **Total TPV:** Rs {total_tpv:,.2f} Cr",
        f"* **Mean vs. Median TPV:** Rs {mean_tpv:,.2f} Cr vs. Rs {med_tpv:,.2f} Cr (mean is {mean_tpv / med_tpv:.2f}x median)" if med_tpv else "",
        f"* **IQR spread:** Q1=Rs {q1:,.2f} Cr, Q3=Rs {q3:,.2f} Cr, upper fence=Rs {upper_fence:,.2f} Cr ({outliers} high-end outliers)",
        f"* **Moment skewness:** {fmt_num(skew, '.2f')} (strongly right-skewed when >> 1)",
        f"* **Pareto concentration:** Top 10 = **{top10_pct:.2f}%**, Top 20 = **{top20_pct:.2f}%**, Top 50 = **{top50_pct:.2f}%**, Bottom 50% of districts = **{bottom50_pct:.2f}%**",
        "",
        "### Top 10 Districts by TPV",
        "| Rank | State | District | TPV (Rs Cr) | Share % | Avg Ticket |",
        "| ---: | :--- | :--- | ---: | ---: | ---: |",
        *[
            f"| {i} | {r[0]} | {r[1]} | {fmt_num(r[3], ',.2f')} | {fmt_num(r[5], '.2f', suffix='%')} | {fmt_num(r[4], ',.2f', prefix='Rs ')} |"
            for i, r in enumerate(rows[:10], start=1)
        ],
        "",
    ]
    summary = (
        f"[3. Districts] n={n} | mean={mean_tpv:,.0f}Cr vs med={med_tpv:,.0f}Cr | "
        f"skew={fmt_num(skew, '.2f')} | outliers={outliers} | "
        f"top10={top10_pct:.1f}% top20={top20_pct:.1f}% bot50={bottom50_pct:.1f}%"
    )
    return [line for line in md if line != ""], summary


def analyze_states(cur) -> tuple[list[str], str]:
    cur.execute(
        """
        SELECT quarter_key, state_name, registered_users, tx_count_mn,
               opens_per_registered_user, tx_per_registered_user, avg_ticket_inr
        FROM analytics.vw_phonepe_state_summary_qtr
        WHERE quarter_key = (SELECT MAX(quarter_key) FROM analytics.vw_phonepe_state_summary_qtr)
        """
    )
    rows = cur.fetchall()
    q_key = rows[0][0] if rows else None

    null_opens = sum(1 for r in rows if r[4] is None)
    null_tx_user = sum(1 for r in rows if r[5] is None)
    null_ticket = sum(1 for r in rows if r[6] is None)

    paired_eng = [
        (to_float(r[4]), to_float(r[5]))
        for r in rows
        if r[4] is not None and r[5] is not None
    ]
    paired_scale = [
        (to_float(r[2]), to_float(r[3]))
        for r in rows
        if r[2] is not None and r[3] is not None
    ]
    r_eng = pearson_r([x for x, _ in paired_eng], [y for _, y in paired_eng])
    r_scale = pearson_r([x for x, _ in paired_scale], [y for _, y in paired_scale])

    valid_tx_user = sorted(
        [(r[1], to_float(r[5]), to_float(r[4]), to_float(r[6])) for r in rows if r[5] is not None],
        key=lambda x: x[1],
        reverse=True,
    )

    md = [
        f"## 4. State User Engagement Correlation (Quarter `{q_key}`)",
        "",
        f"* **Missing fields in latest quarter (out of {len(rows)} states/UTs):** null_opens_per_user={null_opens}, null_tx_per_user={null_tx_user}, null_avg_ticket={null_ticket}",
        f"* **Pearson r (`opens_per_registered_user` vs `tx_per_registered_user`):** {fmt_num(r_eng, '.3f')} (n={len(paired_eng)})",
        f"* **Pearson r (`registered_users` vs `tx_count_mn`):** {fmt_num(r_scale, '.3f')} (n={len(paired_scale)})",
        "",
        "| Extreme | State | Tx / User | Opens / User | Avg Ticket |",
        "| :--- | :--- | ---: | ---: | ---: |",
        *[
            f"| Top | {s} | {fmt_num(tu, '.2f')} | {fmt_num(ou, '.2f')} | {fmt_num(tk, ',.2f', prefix='Rs ')} |"
            for s, tu, ou, tk in valid_tx_user[:3]
        ],
        *[
            f"| Bottom | {s} | {fmt_num(tu, '.2f')} | {fmt_num(ou, '.2f')} | {fmt_num(tk, ',.2f', prefix='Rs ')} |"
            for s, tu, ou, tk in valid_tx_user[-3:]
        ],
        "",
    ]
    top_s = ", ".join(f"{s}({fmt_num(tu, '.1f')})" for s, tu, _, _ in valid_tx_user[:2])
    bot_s = ", ".join(f"{s}({fmt_num(tu, '.1f')})" for s, tu, _, _ in valid_tx_user[-2:])
    summary = (
        f"[4. States {q_key}] r(opens,tx/user)={fmt_num(r_eng, '.3f')} (n={len(paired_eng)}) | "
        f"r(users,tx_mn)={fmt_num(r_scale, '.3f')} | "
        f"nulls(o/tu/tk)={null_opens}/{null_tx_user}/{null_ticket} | "
        f"top={top_s} | bot={bot_s}"
    )
    return md, summary


def analyze_reconciliation_categories_rbi(cur) -> tuple[list[str], str]:
    # A) PhonePe vs NPCI across full 3-month quarters
    cur.execute(
        """
        SELECT quarter_key, phonepe_tx_mn, upi_tx_mn, phonepe_vol_to_upi_pct, phonepe_val_to_upi_pct
        FROM analytics.vw_phonepe_upi_quarterly_share
        WHERE phonepe_tx_mn IS NOT NULL AND upi_months_in_qtr = 3
        ORDER BY quarter_key
        """
    )
    rec_rows = cur.fetchall()
    vol_ratios = [to_float(r[3]) for r in rec_rows if r[3] is not None]
    val_ratios = [to_float(r[4]) for r in rec_rows if r[4] is not None]

    # B) Category timeline continuity
    cur.execute(
        """
        SELECT tx_category, COUNT(DISTINCT quarter_key), MIN(quarter_key), MAX(quarter_key),
               ROUND(SUM(tx_count_mn), 2)
        FROM analytics.vw_phonepe_category_mix_qtr
        GROUP BY tx_category
        ORDER BY SUM(tx_count_mn) DESC
        """
    )
    cat_rows = cur.fetchall()

    # C) RBI slices & Credit Card reconciliation
    cur.execute(
        """
        SELECT fy_code, report_table_ref, bank_group_name, complaint_category,
               complaints_received, yoy_received_pct
        FROM analytics.vw_rbi_ombudsman_summary
        WHERE fy_code = 'FY2025-26'
        ORDER BY report_table_ref, complaints_received DESC
        """
    )
    rbi_rows = cur.fetchall()
    nat_cc = sum(
        int(r[4]) for r in rbi_rows
        if r[1] == "Appendix 1.5 (National Top Category)" and r[3] == "Credit Cards"
    )
    re_cc = sum(
        int(r[4]) for r in rbi_rows
        if r[1] == "Appendix 1.5 (Credit Cards by RE Group)"
    )
    cc_gap = nat_cc - re_cc

    md = [
        "## 5. Reconciliation, Category Continuity & RBI Slice Check",
        "",
        "### PhonePe Pulse vs. NPCI UPI (Full 3-Month Quarters)",
        f"* **Full quarters analyzed:** {len(rec_rows)} (`{rec_rows[0][0]}..{rec_rows[-1][0]}`)" if rec_rows else "* No full overlapping quarters.",
        f"* **Volume ratio range:** min={min(vol_ratios):.2f}%, median={statistics.median(vol_ratios):.2f}%, max={max(vol_ratios):.2f}% (latest={vol_ratios[-1]:.2f}%)" if vol_ratios else "",
        f"* **Value ratio range:** min={min(val_ratios):.2f}%, median={statistics.median(val_ratios):.2f}%, max={max(val_ratios):.2f}% (latest={val_ratios[-1]:.2f}%)" if val_ratios else "",
        "",
        "### PhonePe Category Timeline Continuity",
        "| Category | Quarters Present | Span | Total Tx (Mn) |",
        "| :--- | ---: | :--- | ---: |",
        *[f"| {c} | {q} | `{mn}..{mx}` | {fmt_num(t, ',.2f')} |" for c, q, mn, mx, t in cat_rows],
        "",
        "### RBI Ombudsman FY2025-26 Credit Card Slice Check",
        f"* National Credit Cards (`Appendix 1.5`): **{nat_cc:,}** vs. sum of 6 published RE groups: **{re_cc:,}** (gap = **{cc_gap:,}** smaller/unlisted entities).",
        "",
    ]
    cat_note = f"cats={len(cat_rows)} (qtrs:{min(r[1] for r in cat_rows)}..{max(r[1] for r in cat_rows)})" if cat_rows else "cats=0"
    rec_note = f"vol_ratio={min(vol_ratios):.1f}%..{max(vol_ratios):.1f}% (latest {vol_ratios[-1]:.1f}%)" if vol_ratios else "vol_ratio=n/a"
    summary = f"[5. Reconcile] {rec_note} | {cat_note} | rbi_cc_gap={cc_gap}"
    return [line for line in md if line != ""], summary


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def main() -> None:
    load_dotenv(ROOT / ".env")
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "finsight_india"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    conn.set_session(readonly=True)

    try:
        with conn.cursor() as cur:
            sections = [
                analyze_quality(cur),
                analyze_upi(cur),
                analyze_districts(cur),
                analyze_states(cur),
                analyze_reconciliation_categories_rbi(cur),
            ]
    finally:
        conn.close()

    header = [
        "# FinSight India — Formal EDA Report (Phase 5)",
        "",
        f"Generated: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}` from PostgreSQL `analytics.vw_*` views (read-only).",
        "",
    ]
    report_lines = header + [line for md, _ in sections for line in md]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    print(f"[PASS] Wrote {REPORT_PATH.relative_to(ROOT)} ({len(report_lines)} lines)")
    for _, summary_line in sections:
        print(summary_line)


if __name__ == "__main__":
    main()