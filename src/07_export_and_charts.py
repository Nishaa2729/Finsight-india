from __future__ import annotations

import csv
import math
import os
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # File-only backend: avoids GUI pop-up issues in terminals/servers
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = ROOT / "exports"
CHART_DIR = ROOT / "docs" / "charts"

VIEWS = (
    "vw_upi_monthly_kpis",
    "vw_phonepe_upi_quarterly_share",
    "vw_phonepe_state_summary_qtr",
    "vw_phonepe_category_mix_qtr",
    "vw_phonepe_top_districts_latest",
    "vw_rbi_ombudsman_summary",
)

MONTH_NAMES = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
    7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}

# Unified report palette
PRIMARY = "#0F4C81"    # Deep navy blue
TEAL = "#0D9488"       # Accent teal
AMBER = "#D97706"      # Highlight / secondary metric
CORAL = "#DC2626"      # Drops / warnings / comparison
SLATE = "#64748B"      # Muted baseline / neutral bars
GRID = "#E2E8F0"
BG = "#FFFFFF"


def to_float(value) -> float | None:
    return None if value is None else float(value)


def setup_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": BG,
        "axes.facecolor": BG,
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 9.5,
        "axes.titlesize": 11.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 9.5,
        "figure.titlesize": 13.5,
        "figure.titleweight": "bold",
    })


def save_fig(fig: plt.Figure, filename: str, footnote: str) -> Path:
    fig.text(0.01, 0.01, footnote, fontsize=8, color=SLATE, ha="left", va="bottom")
    fig.tight_layout(rect=[0, 0.035, 1, 0.92])
    out = CHART_DIR / filename
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    return out


def clean_district(name: str) -> str:
    return name.replace(" district", "").replace(" District", "").strip().title()


def wrap_entity(name: str) -> str:
    mapping = {
        "Non-bank Payment System Participants": "Non-bank Payment\nSystem Participants",
        "Credit Information Companies": "Credit Information\nCompanies",
        "Private Sector Banks": "Private Sector Banks",
        "Public Sector Banks": "Public Sector Banks",
    }
    return mapping.get(name, name)


# ---------------------------------------------------------------------------
# Stage 3: Generic CSV exporter for all 6 semantic views
# ---------------------------------------------------------------------------

def export_view_to_csv(cur, view_name: str) -> tuple[Path, int]:
    cur.execute(f"SELECT * FROM analytics.{view_name}")
    headers = [desc[0] for desc in cur.description]
    rows = cur.fetchall()
    out = EXPORT_DIR / f"{view_name}.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
    return out, len(rows)


# ---------------------------------------------------------------------------
# Stage 4: 5 focused chart builders (driven by Phase 5 EDA findings)
# ---------------------------------------------------------------------------

def plot_upi_trend(cur) -> Path:
    cur.execute(
        """
        SELECT month_key, month_start, tx_volume_mn, avg_daily_tx_mn, avg_ticket_inr, mom_daily_vol_pct
        FROM analytics.vw_upi_monthly_kpis
        ORDER BY month_key
        """
    )
    rows = cur.fetchall()
    dates = [r[1] for r in rows]
    daily_tx = [to_float(r[3]) or 0.0 for r in rows]

    # Ticket size only for active months with positive volume
    t_dates = [r[1] for r in rows if (to_float(r[2]) or 0) > 0 and r[4] is not None]
    t_vals = [to_float(r[4]) for r in rows if (to_float(r[2]) or 0) > 0 and r[4] is not None]

    fig, ax1 = plt.subplots(figsize=(11, 5.4))
    line1, = ax1.plot(dates, daily_tx, color=PRIMARY, linewidth=2.3, label="Avg Daily Volume (Mn tx/day)")
    ax1.fill_between(dates, daily_tx, color=PRIMARY, alpha=0.08)
    ax1.set_ylabel("Avg Daily Transactions (Millions / day)", color=PRIMARY)
    ax1.tick_params(axis="y", labelcolor=PRIMARY)
    ax1.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax1.set_ylim(0, max(daily_tx) * 1.18)

    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.grid(False)
    line2, = ax2.plot(t_dates, t_vals, color=AMBER, linewidth=1.7, linestyle="--", alpha=0.9, label="Avg Ticket Size (Rs)")
    ax2.set_ylabel("Average Ticket Size (Rs)", color=AMBER)
    ax2.tick_params(axis="y", labelcolor=AMBER)
    ax2.yaxis.set_major_formatter(mticker.StrMethodFormatter("Rs {x:,.0f}"))
    ax2.set_ylim(0, max(t_vals) * 1.18)

    # Annotate Apr 2020 COVID shock
    covid_idx = next((i for i, r in enumerate(rows) if r[0] == 202004), None)
    if covid_idx is not None:
        c_date, c_val, c_mom = dates[covid_idx], daily_tx[covid_idx], to_float(rows[covid_idx][5])
        ax1.scatter([c_date], [c_val], color=CORAL, s=36, zorder=5)
        ax1.annotate(
            f"Apr 2020 lockdown\n({c_mom:+.1f}% MoM daily)" if c_mom is not None else "Apr 2020 lockdown",
            xy=(c_date, c_val),
            xytext=(c_date, c_val + max(daily_tx) * 0.24),
            fontsize=8.3,
            color=CORAL,
            ha="center",
            arrowprops={"arrowstyle": "->", "color": CORAL, "lw": 1.0},
        )

    # Annotate latest month peak
    l_date, l_val = dates[-1], daily_tx[-1]
    ax1.scatter([l_date], [l_val], color=PRIMARY, s=42, zorder=5)
    ax1.annotate(
        f"{l_date.strftime('%b %Y')}\n{l_val:,.1f} Mn/day",
        xy=(l_date, l_val),
        xytext=(-78, 12),
        textcoords="offset points",
        fontsize=8.5,
        fontweight="bold",
        color=PRIMARY,
        arrowprops={"arrowstyle": "->", "color": PRIMARY, "lw": 1.0},
    )

    ax1.xaxis.set_major_locator(mdates.YearLocator(1))
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax1.legend([line1, line2], [line1.get_label(), line2.get_label()], loc="upper left", frameon=False)
    fig.suptitle("India UPI Growth: Daily-Adjusted Volume & Average Ticket Size (2016–2026)")
    ax1.set_title("Normalized by calendar days per month to remove 28/30/31-day distortion", fontsize=9.5, color=SLATE, pad=10)

    return save_fig(
        fig,
        "01_upi_monthly_growth.png",
        "Source: analytics.vw_upi_monthly_kpis (NPCI UPI Monthly Product Statistics mirror, CC BY 4.0; 2016-04 to 2026-11).",
    )


def plot_upi_seasonality(cur) -> Path:
    cur.execute(
        """
        SELECT calendar_year, calendar_month, mom_daily_vol_pct
        FROM analytics.vw_upi_monthly_kpis
        WHERE calendar_year >= 2021 AND mom_daily_vol_pct IS NOT NULL
        ORDER BY month_key
        """
    )
    by_month: dict[int, list[float]] = defaultdict(list)
    for _, mo, mom_d in cur.fetchall():
        by_month[int(mo)].append(float(mom_d))

    months = list(range(1, 13))
    labels = [MONTH_NAMES[m] for m in months]
    medians = [statistics.median(by_month[m]) if by_month[m] else 0.0 for m in months]
    top3 = set(sorted(months, key=lambda m: medians[m - 1], reverse=True)[:3])
    colors = [TEAL if m in top3 else SLATE for m in months]

    fig, ax = plt.subplots(figsize=(9.6, 4.9))
    bars = ax.bar(labels, medians, color=colors, width=0.62, edgecolor="none")
    ax.axhline(0, color="#334155", linewidth=0.9)
    ax.set_ylabel("Median MoM Daily Volume Change (%)")
    ax.set_ylim(min(0.0, min(medians) - 0.8), max(medians) + 1.3)
    ax.grid(axis="x", visible=False)

    for bar, m, val in zip(bars, months, medians):
        y_pos = val + 0.14 if val >= 0 else val - 0.28
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y_pos,
            f"{val:+.2f}%",
            ha="center",
            va="bottom" if val >= 0 else "top",
            fontsize=8.3,
            fontweight="bold" if m in top3 else "normal",
            color=TEAL if m in top3 else "#334155",
        )

    fig.suptitle("UPI Seasonality: Median Month-over-Month Daily Volume Change (2021+)")
    ax.set_title("Teal bars highlight the top 3 recurring calendar months (fixed monthly bills lift Feb/day; festive spend lifts Oct)", fontsize=9.2, color=SLATE, pad=10)

    return save_fig(
        fig,
        "02_upi_seasonality.png",
        "Source: analytics.vw_upi_monthly_kpis (2021–2026 observations; median used to stay robust against one-off shock years).",
    )


def plot_district_concentration(cur) -> Path:
    cur.execute(
        """
        SELECT quarter_key, state_name, district_name, tx_amount_cr, share_of_nat_tpv_pct
        FROM analytics.vw_phonepe_top_districts_latest
        ORDER BY tx_amount_cr DESC
        """
    )
    rows = cur.fetchall()
    q_key = rows[0][0]
    tpv_desc = [to_float(r[3]) or 0.0 for r in rows]
    tpv_asc = sorted(tpv_desc)
    total_tpv = sum(tpv_desc)
    n = len(tpv_desc)

    mean_tpv = statistics.mean(tpv_desc)
    med_tpv = statistics.median(tpv_desc)
    top10_pct = sum(tpv_desc[:10]) * 100.0 / total_tpv
    top20_pct = sum(tpv_desc[:20]) * 100.0 / total_tpv
    bottom50_pct = sum(tpv_asc[: n // 2]) * 100.0 / total_tpv

    # Top 10 horizontal bars
    top10 = rows[:10][::-1]
    t_labels = [f"{clean_district(r[2])} ({r[1][:3].upper()})" for r in top10]
    t_vals = [(to_float(r[3]) or 0.0) / 1000.0 for r in top10]  # ₹ thousand Cr for clean ticks

    # Lorenz-style Pareto curve (sorted largest -> smallest)
    x_pct = [i * 100.0 / n for i in range(1, n + 1)]
    cum = []
    running = 0.0
    for v in tpv_desc:
        running += v
        cum.append(running * 100.0 / total_tpv)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.2), gridspec_kw={"width_ratios": [1.05, 1.0]})

    # Left panel: Top 10 districts
    bar_colors = [PRIMARY if i == len(t_vals) - 1 else TEAL for i in range(len(t_vals))]
    bars = ax1.barh(t_labels, t_vals, color=bar_colors, height=0.66)
    ax1.grid(axis="y", visible=False)
    ax1.set_xlabel("Quarterly TPV (Rs Thousand Crore)")
    ax1.set_title("Top 10 Districts by Transaction Value")
    ax1.set_xlim(0, max(t_vals) * 1.24)
    for bar, v in zip(bars, t_vals):
        ax1.text(v + max(t_vals) * 0.02, bar.get_y() + bar.get_height() / 2, f"Rs {v:.1f}k Cr", va="center", fontsize=8.1, color="#1E293B")

    # Right panel: Pareto cumulative share curve
    ax2.plot([0] + x_pct, [0] + cum, color=PRIMARY, linewidth=2.3, label="Actual cumulative TPV share")
    ax2.plot([0, 100], [0, 100], color=SLATE, linestyle="--", linewidth=1.1, label="Equal share (if uniform)")
    ax2.fill_between([0] + x_pct, [0] + cum, [0] + x_pct, color=PRIMARY, alpha=0.07)

    p10_x = 10 * 100.0 / n
    ax2.scatter([p10_x, 50.0], [top10_pct, 100.0 - bottom50_pct], color=AMBER, s=42, zorder=5)
    ax2.annotate(
        f"Top 10 ({p10_x:.1f}% of districts)\n= {top10_pct:.1f}% of TPV",
        xy=(p10_x, top10_pct),
        xytext=(16, 18),
        fontsize=8.3,
        fontweight="bold",
        color="#92400E",
        arrowprops={"arrowstyle": "->", "color": AMBER, "lw": 1.0},
    )
    ax2.annotate(
        f"Bottom 50% of districts\n= {bottom50_pct:.1f}% of TPV",
        xy=(50.0, 100.0 - bottom50_pct),
        xytext=(54, 62),
        fontsize=8.3,
        color="#334155",
        arrowprops={"arrowstyle": "->", "color": SLATE, "lw": 1.0},
    )

    ax2.text(
        0.96, 0.14,
        f"Mean: Rs {mean_tpv:,.0f} Cr\nMedian: Rs {med_tpv:,.0f} Cr\nRatio: {mean_tpv/med_tpv:.2f}x (skewed)",
        transform=ax2.transAxes,
        ha="right", va="bottom",
        fontsize=8.2,
        bbox={"boxstyle": "round,pad=0.4", "facecolor": "#F8FAFC", "edgecolor": "#CBD5E1"},
    )
    ax2.set_xlim(0, 100)
    ax2.set_ylim(0, 103)
    ax2.set_xlabel("% of Districts (ranked largest to smallest)")
    ax2.set_ylabel("Cumulative % of National TPV")
    ax2.set_title(f"District TPV Concentration (n = {n} districts)")
    ax2.legend(loc="lower right", bbox_to_anchor=(0.98, 0.34), frameon=False, fontsize=8.2)

    fig.suptitle(f"PhonePe Pulse Geography & Skewness — Quarter {q_key} (Top 20 = {top20_pct:.1f}% of TPV)")

    return save_fig(
        fig,
        "03_district_concentration.png",
        "Source: analytics.vw_phonepe_top_districts_latest (PhonePe Pulse district TPV; State code in parentheses). Raw average is distorted by right skew.",
    )


def plot_reconciliation_and_depth(cur) -> Path:
    # Left panel: full 3-month quarters only
    cur.execute(
        """
        SELECT quarter_key, quarter_start, phonepe_vol_to_upi_pct, phonepe_val_to_upi_pct
        FROM analytics.vw_phonepe_upi_quarterly_share
        WHERE phonepe_tx_mn IS NOT NULL AND upi_months_in_qtr = 3
        ORDER BY quarter_key
        """
    )
    rec = cur.fetchall()
    q_dates = [r[1] for r in rec]
    vol_r = [to_float(r[2]) or 0.0 for r in rec]
    val_r = [to_float(r[3]) or 0.0 for r in rec]

    # Right panel: Top 5 and Bottom 5 states by tx_per_registered_user (latest quarter)
    cur.execute(
        """
        SELECT quarter_key, state_name, tx_per_registered_user
        FROM analytics.vw_phonepe_state_summary_qtr
        WHERE quarter_key = (SELECT MAX(quarter_key) FROM analytics.vw_phonepe_state_summary_qtr)
          AND tx_per_registered_user IS NOT NULL
        ORDER BY tx_per_registered_user DESC
        """
    )
    st_rows = cur.fetchall()
    latest_q = st_rows[0][0]
    selected = st_rows[:5] + st_rows[-5:]
    selected = selected[::-1]
    s_labels = [r[1] for r in selected]
    s_vals = [to_float(r[2]) or 0.0 for r in selected]
    s_colors = [CORAL if i < 5 else TEAL for i in range(len(selected))]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.1))

    ax1.plot(q_dates, vol_r, color=PRIMARY, linewidth=2.2, label="Volume ratio (%)")
    ax1.plot(q_dates, val_r, color=AMBER, linewidth=1.8, linestyle="--", label="Value ratio (%)")
    ax1.scatter([q_dates[-1]], [vol_r[-1]], color=PRIMARY, s=36, zorder=5)
    ax1.annotate(
        f"Latest Q{str(rec[-1][0])[-1]} {str(rec[-1][0])[:4]}\n{vol_r[-1]:.1f}%",
        xy=(q_dates[-1], vol_r[-1]),
        xytext=(-65, -28),
        textcoords="offset points",
        fontsize=8.2,
        fontweight="bold",
        color=PRIMARY,
        arrowprops={"arrowstyle": "->", "color": PRIMARY, "lw": 1.0},
    )
    ax1.set_ylim(0, max(max(vol_r), max(val_r)) * 1.18)
    ax1.set_ylabel("PhonePe Pulse / NPCI UPI (%)")
    ax1.set_title("PhonePe Pulse vs. NPCI UPI Ratio (Full Quarters Only)")
    ax1.xaxis.set_major_locator(mdates.YearLocator(1))
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax1.legend(loc="lower right", frameon=False, fontsize=8.4)

    bars = ax2.barh(s_labels, s_vals, color=s_colors, height=0.66)
    ax2.axhline(4.5, color="#CBD5E1", linestyle=":", linewidth=1.1)
    ax2.grid(axis="y", visible=False)
    ax2.set_xlim(0, max(s_vals) * 1.2)
    ax2.set_xlabel("Transactions per Registered User (Quarterly)")
    ax2.set_title(f"Top 5 vs. Bottom 5 States — Usage Depth (Q{str(latest_q)[-1]} {str(latest_q)[:4]})")
    for bar, v in zip(bars, s_vals):
        ax2.text(v + max(s_vals) * 0.015, bar.get_y() + bar.get_height() / 2, f"{v:.1f}", va="center", fontsize=8.2, color="#1E293B")

    fig.suptitle("Platform Benchmark & State Engagement Depth (app_opens omitted: 100% NULL)")

    return save_fig(
        fig,
        "04_phonepe_reconciliation_and_depth.png",
        "Source: vw_phonepe_upi_quarterly_share (35 full 3-mo quarters; partial Q4 2026 gated) & vw_phonepe_state_summary_qtr. PhonePe Pulse spans broader instruments than UPI-only app share.",
    )


def plot_rbi_overview(cur) -> Path:
    # Left panel: Table 1.2 national totals
    cur.execute(
        """
        SELECT fy_code, complaints_received, complaints_disposed, disposal_rate_pct
        FROM analytics.vw_rbi_ombudsman_summary
        WHERE report_table_ref = 'Table 1.2'
        ORDER BY fy_code
        """
    )
    t12 = cur.fetchall()
    fys = [r[0] for r in t12]
    rx = [(to_float(r[1]) or 0.0) / 1000.0 for r in t12]
    dp = [(to_float(r[2]) or 0.0) / 1000.0 for r in t12]

    # Right panel: Appendix 1.3 RE groups FY24-25 vs FY25-26
    cur.execute(
        """
        SELECT bank_group_name, fy_code, complaints_received
        FROM analytics.vw_rbi_ombudsman_summary
        WHERE report_table_ref = 'Appendix 1.3'
        """
    )
    app_map: dict[str, dict[str, float]] = defaultdict(dict)
    for bg, fy, cnt in cur.fetchall():
        app_map[bg][fy] = (to_float(cnt) or 0.0) / 1000.0

    groups = sorted(app_map.keys(), key=lambda g: app_map[g].get("FY2025-26", 0.0))
    g_labels = [wrap_entity(g) for g in groups]
    g_2425 = [app_map[g].get("FY2024-25", 0.0) for g in groups]
    g_2526 = [app_map[g].get("FY2025-26", 0.0) for g in groups]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.2), gridspec_kw={"width_ratios": [1.0, 1.1]})

    # Left: grouped vertical bars
    x = list(range(len(fys)))
    w = 0.36
    b1 = ax1.bar([i - w / 2 for i in x], rx, width=w, color=PRIMARY, label="Received")
    b2 = ax1.bar([i + w / 2 for i in x], dp, width=w, color=TEAL, label="Disposed")
    ax1.set_xticks(x)
    ax1.set_xticklabels(fys)
    ax1.grid(axis="x", visible=False)
    ax1.set_ylabel("Complaints (Thousands)")
    ax1.set_ylim(0, max(max(rx), max(dp)) * 1.24)
    ax1.set_title("National Totals (Table 1.2)")
    ax1.legend(loc="upper left", frameon=False, fontsize=8.5)
    for bars_grp in (b1, b2):
        for bar in bars_grp:
            val = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, val + 5, f"{val:.0f}k", ha="center", va="bottom", fontsize=7.9, color="#1E293B")

    ax1.annotate(
        "+24.1% YoY\n(Co-op banks added\nNov 1, 2025)",
        xy=(len(fys) - 1 - w / 2, rx[-1]),
        xytext=(len(fys) - 1.95, max(dp) * 1.07),
        fontsize=7.8,
        color=CORAL,
        arrowprops={"arrowstyle": "->", "color": CORAL, "lw": 0.9},
    )

    # Right: grouped horizontal bars
    y = list(range(len(groups)))
    h = 0.36
    ax2.barh([i - h / 2 for i in y], g_2425, height=h, color=SLATE, label="FY2024-25")
    b25 = ax2.barh([i + h / 2 for i in y], g_2526, height=h, color=PRIMARY, label="FY2025-26")
    ax2.set_yticks(y)
    ax2.set_yticklabels(g_labels, fontsize=8.5)
    ax2.grid(axis="y", visible=False)
    ax2.set_xlabel("Complaints Received (Thousands)")
    ax2.set_xlim(0, max(g_2526) * 1.22)
    ax2.set_title("By Regulated Entity Group (Appendix 1.3)")
    ax2.legend(loc="lower right", frameon=False, fontsize=8.5)
    for bar in b25:
        val = bar.get_width()
        ax2.text(val + max(g_2526) * 0.015, bar.get_y() + bar.get_height() / 2, f"{val:.1f}k", va="center", fontsize=8.0, color=PRIMARY, fontweight="bold")

    fig.suptitle("RBI Ombudsman Complaints (Panels Separated by report_table_ref to Avoid Double-Counting)")

    return save_fig(
        fig,
        "05_rbi_ombudsman_overview.png",
        "Source: analytics.vw_rbi_ombudsman_summary (RBI Annual Reports of the Ombudsman Scheme). FY25-26 disposed/received = 102.5% (backlog clearance); RBI report cites 96.4% incl. opening pending.",
    )


# ---------------------------------------------------------------------------
# Stage 5: Orchestrator
# ---------------------------------------------------------------------------

def main() -> None:
    load_dotenv(ROOT / ".env")
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    setup_style()

    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "finsight_india"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
    )
    conn.set_session(readonly=True)

    exported = []
    charts = []
    try:
        with conn.cursor() as cur:
            for view_name in VIEWS:
                exported.append(export_view_to_csv(cur, view_name))

            charts.append(plot_upi_trend(cur))
            charts.append(plot_upi_seasonality(cur))
            charts.append(plot_district_concentration(cur))
            charts.append(plot_reconciliation_and_depth(cur))
            charts.append(plot_rbi_overview(cur))
    finally:
        conn.close()

    print(f"[PASS] Exported {len(exported)} CSVs -> {EXPORT_DIR.relative_to(ROOT)}\\")
    for p, cnt in exported:
        print(f"  CSV {p.name}: {cnt} rows")
    print(f"[PASS] Generated {len(charts)} PNG charts -> {CHART_DIR.relative_to(ROOT)}\\")
    for p in charts:
        print(f"  PNG {p.name}: {math.ceil(p.stat().st_size / 1024)} KB")


if __name__ == "__main__":
    main()