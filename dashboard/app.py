from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from db_utils import get_connection, validate_identifier  # noqa: E402

# ---------------------------------------------------------------------------
# Page config & visual theme (Deep Navy / Slate / Royal Teal / Warm Amber)
# ---------------------------------------------------------------------------
NAVY = "#0F172A"
SLATE = "#475569"
MUTED = "#94A3B8"
TEAL = "#0D9488"
TEAL_DARK = "#0F766E"
AMBER = "#D97706"
ROSE = "#E11D48"
GRID = "#E2E8F0"
BG_SOFT = "#F8FAFC"

MONTH_ABBR = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr",
    5: "May", 6: "Jun", 7: "Jul", 8: "Aug",
    9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}

st.set_page_config(
    page_title="FinSight India | Digital Payments Analytics",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .hero-banner {
          background: linear-gradient(120deg, #0F172A 0%, #0F766E 100%);
          padding: 1.4rem 1.8rem;
          border-radius: 14px;
          margin-bottom: 1.2rem;
          color: #FFFFFF;
      }
      .hero-banner h1 {
          margin: 0;
          font-size: 1.85rem;
          font-weight: 700;
          letter-spacing: -0.02em;
          color: #FFFFFF;
      }
      .hero-banner p {
          margin: 0.35rem 0 0 0;
          font-size: 0.96rem;
          color: #CCFBF1;
      }
      .kpi-card {
          background: #FFFFFF;
          border: 1px solid #E2E8F0;
          border-left: 4px solid #0D9488;
          border-radius: 10px;
          padding: 0.85rem 1.05rem;
          box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
          height: 100%;
      }
      .kpi-card.amber { border-left-color: #D97706; }
      .kpi-card.navy  { border-left-color: #0F172A; }
      .kpi-card.rose  { border-left-color: #E11D48; }
      .kpi-label {
          font-size: 0.78rem;
          font-weight: 600;
          text-transform: uppercase;
          letter-spacing: 0.04em;
          color: #64748B;
          margin-bottom: 0.2rem;
      }
      .kpi-value {
          font-size: 1.48rem;
          font-weight: 700;
          color: #0F172A;
          line-height: 1.2;
      }
      .kpi-sub {
          font-size: 0.80rem;
          color: #475569;
          margin-top: 0.22rem;
      }
      .caveat-box {
          background: #FFFBEB;
          border: 1px solid #FDE68A;
          border-left: 4px solid #D97706;
          border-radius: 8px;
          padding: 0.7rem 0.95rem;
          font-size: 0.86rem;
          color: #78350F;
          margin: 0.6rem 0 0.8rem 0;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


def style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.grid(axis="y", color=GRID, linestyle="--", linewidth=0.75, alpha=0.9)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SLATE, labelsize=9)


def kpi_card(label: str, value: str, sub: str = "", accent: str = "") -> None:
    cls = f"kpi-card {accent}".strip()
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    st.markdown(
        f'<div class="{cls}">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f"{sub_html}</div>",
        unsafe_allow_html=True,
    )


def fmt_num(val: float | int | None, decimals: int = 2, suffix: str = "") -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):,.{decimals}f}{suffix}"


def fmt_signed_pct(val: float | int | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val):+.{decimals}f}%"


def fmt_qtr(qkey: int | float | None) -> str:
    if qkey is None or pd.isna(qkey):
        return "N/A"
    qi = int(qkey)
    return f"{qi // 10} Q{qi % 10}"


def to_numeric_cols(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ---------------------------------------------------------------------------
# Cached read-only database loaders (psycopg2 -> DataFrame, zero SQLAlchemy)
# ---------------------------------------------------------------------------
def _query_df(sql: str) -> pd.DataFrame:
    conn = get_connection(readonly=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]
        return pd.DataFrame(rows, columns=cols)
    finally:
        conn.close()


@st.cache_data(ttl=300, show_spinner=False)
def load_all_views() -> dict[str, pd.DataFrame]:
    upi = _query_df(
        "SELECT * FROM analytics.vw_upi_monthly_kpis ORDER BY month_key"
    )
    upi["month_start"] = pd.to_datetime(upi["month_start"], errors="coerce")
    upi = to_numeric_cols(
        upi,
        [
            "month_key", "calendar_year", "calendar_month", "quarter_key",
            "days_in_month", "live_banks", "tx_volume_mn", "tx_value_cr",
            "avg_daily_tx_mn", "avg_daily_value_cr", "avg_ticket_inr",
            "mom_vol_pct", "mom_val_pct", "mom_daily_vol_pct",
            "mom_daily_val_pct", "yoy_vol_pct", "yoy_val_pct",
            "uptime_pct", "technical_decline_pct", "business_decline_pct",
        ],
    )

    share = _query_df(
        "SELECT * FROM analytics.vw_phonepe_upi_quarterly_share ORDER BY quarter_key"
    )
    share["quarter_start"] = pd.to_datetime(share["quarter_start"], errors="coerce")
    share = to_numeric_cols(
        share,
        [
            "quarter_key", "calendar_year", "calendar_quarter", "upi_months_in_qtr",
            "phonepe_tx_count", "phonepe_tx_mn", "phonepe_tpv_inr", "phonepe_tpv_cr",
            "phonepe_avg_ticket_inr", "upi_tx_mn", "upi_val_cr",
            "upi_avg_ticket_inr", "phonepe_vol_to_upi_pct", "phonepe_val_to_upi_pct",
        ],
    )

    state_sum = _query_df(
        "SELECT * FROM analytics.vw_phonepe_state_summary_qtr ORDER BY quarter_key, state_name"
    )
    state_sum["quarter_start"] = pd.to_datetime(state_sum["quarter_start"], errors="coerce")
    state_sum = to_numeric_cols(
        state_sum,
        [
            "quarter_key", "calendar_year", "calendar_quarter", "state_id",
            "districts_reported", "tx_count", "tx_count_mn", "tx_amount_inr",
            "tx_amount_cr", "avg_ticket_inr", "registered_users", "app_opens",
            "tx_per_registered_user", "opens_per_registered_user",
            "share_of_nat_tpv_pct", "share_of_nat_vol_pct",
        ],
    )

    cat_mix = _query_df(
        "SELECT * FROM analytics.vw_phonepe_category_mix_qtr ORDER BY quarter_key, state_name, tx_category"
    )
    cat_mix["quarter_start"] = pd.to_datetime(cat_mix["quarter_start"], errors="coerce")
    cat_mix = to_numeric_cols(
        cat_mix,
        [
            "quarter_key", "calendar_year", "calendar_quarter", "state_id",
            "tx_count", "tx_count_mn",
            "category_share_of_state_vol_pct", "category_share_of_nat_vol_pct",
        ],
    )

    districts = _query_df(
        "SELECT * FROM analytics.vw_phonepe_top_districts_latest ORDER BY nat_tpv_rank"
    )
    districts = to_numeric_cols(
        districts,
        [
            "quarter_key", "state_id", "tx_count", "tx_count_mn",
            "tx_amount_inr", "tx_amount_cr", "avg_ticket_inr",
            "nat_vol_rank", "nat_tpv_rank", "state_tpv_rank", "share_of_nat_tpv_pct",
        ],
    )

    rbi = _query_df(
        "SELECT * FROM analytics.vw_rbi_ombudsman_summary ORDER BY fy_code, report_table_ref"
    )
    rbi = to_numeric_cols(
        rbi,
        [
            "complaints_received", "complaints_disposed",
            "maintainable_count", "non_maintainable_count",
            "disposal_rate_pct", "maintainable_share_pct",
            "non_maintainable_share_pct", "yoy_received_pct",
        ],
    )

    audit = _query_df(
        """
        SELECT run_id, source_code, target_table, rows_read, rows_loaded,
               null_key_rows, validation_status, notes, executed_at
        FROM analytics.etl_run_log
        ORDER BY run_id DESC
        """
    )

    tables_df = _query_df(
        """
        SELECT table_name, table_type
        FROM information_schema.tables
        WHERE table_schema = 'analytics'
        ORDER BY table_type, table_name
        """
    )
    inv_rows = []
    conn = get_connection(readonly=True)
    try:
        with conn.cursor() as cur:
            for tname, ttype in tables_df.itertuples(index=False):
                validate_identifier(tname)
                cur.execute(f"SELECT COUNT(*) FROM analytics.{tname}")
                inv_rows.append(
                    {
                        "object": f"analytics.{tname}",
                        "type": "Table" if ttype == "BASE TABLE" else "SQL View",
                        "live_rows": int(cur.fetchone()[0]),
                    }
                )
    finally:
        conn.close()

    return {
        "upi": upi,
        "share": share,
        "state_sum": state_sum,
        "cat_mix": cat_mix,
        "districts": districts,
        "rbi": rbi,
        "audit": audit,
        "inventory": pd.DataFrame(inv_rows),
    }


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### FinSight India")
    st.caption("PostgreSQL Galaxy Schema • Read-only live session")
    if st.button("Refresh Live Data"):
        st.cache_data.clear()
        st.rerun()

    st.divider()
    st.markdown("**Data Sources**")
    st.markdown(
        "- **NPCI UPI** (monthly macro totals)\n"
        "- **PhonePe Pulse** (quarterly geo & mix)\n"
        "- **RBI Ombudsman** (annual complaints)"
    )
    st.divider()
    st.caption(
        "Built strictly on `analytics.vw_*` SQL views via `src/db_utils.py` "
        "to keep KPI logic centralized and prevent join fan-out."
    )


# ---------------------------------------------------------------------------
# Load data safely
# ---------------------------------------------------------------------------
try:
    data = load_all_views()
except Exception as exc:
    st.error(
        "Could not connect to PostgreSQL (`finsight_india`). "
        "Confirm the PostgreSQL service is running and `.env` credentials are set."
    )
    st.exception(exc)
    st.stop()

upi_df = data["upi"]
share_df = data["share"]
state_df = data["state_sum"]
cat_df = data["cat_mix"]
dist_df = data["districts"]
rbi_df = data["rbi"]
audit_df = data["audit"]
inv_df = data["inventory"]

# ---------------------------------------------------------------------------
# Hero header
# ---------------------------------------------------------------------------
fact_rows_total = int(
    inv_df.loc[inv_df["object"].str.startswith("analytics.fact_"), "live_rows"].sum()
)
latest_upi_lbl = (
    upi_df["month_start"].max().strftime("%b %Y")
    if not upi_df.empty and pd.notna(upi_df["month_start"].max())
    else "N/A"
)
latest_qtr_lbl = fmt_qtr(dist_df["quarter_key"].max()) if not dist_df.empty else "N/A"

st.markdown(
    f"""
    <div class="hero-banner">
      <h1>FinSight India — Digital Payments &amp; Consumer Trust</h1>
      <p>Live PostgreSQL analytics dashboard • {fact_rows_total:,} fact rows • UPI through {latest_upi_lbl} • PhonePe through {latest_qtr_lbl}</p>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_upi, tab_phonepe, tab_dist, tab_rbi, tab_lineage = st.tabs(
    [
        "1. Macro UPI Growth",
        "2. PhonePe & States",
        "3. District Concentration",
        "4. RBI Consumer Trust",
        "5. Data Quality & Lineage",
    ]
)

# ---------------------------------------------------------------------------
# TAB 1: Macro UPI Growth
# ---------------------------------------------------------------------------
with tab_upi:
    if upi_df.empty:
        st.info("No rows found in `analytics.vw_upi_monthly_kpis`.")
    else:
        latest = upi_df.iloc[-1]
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            kpi_card(
                f"Avg Daily Volume ({latest['month_start'].strftime('%b %Y')})",
                fmt_num(latest["avg_daily_tx_mn"], 2, " Mn/day"),
                f"YoY: {fmt_signed_pct(latest['yoy_vol_pct'])} • MoM daily: {fmt_signed_pct(latest['mom_daily_vol_pct'])}",
            )
        with c2:
            kpi_card(
                "Avg Daily Value",
                f"₹{fmt_num(latest['avg_daily_value_cr'], 0, ' Cr/day')}",
                f"Monthly total: ₹{fmt_num(latest['tx_value_cr'] / 1e5, 2, ' Lakh Cr')}",
                accent="navy",
            )
        with c3:
            kpi_card(
                "Average Ticket Size",
                f"₹{fmt_num(latest['avg_ticket_inr'], 0)}",
                f"Days in month: {int(latest['days_in_month'])} • YoY val: {fmt_signed_pct(latest['yoy_val_pct'])}",
                accent="amber",
            )
        with c4:
            kpi_card(
                "Live UPI Banks",
                fmt_num(latest["live_banks"], 0),
                f"{len(upi_df)} monthly observations loaded",
                accent="navy",
            )

        st.markdown("")
        min_yr = int(upi_df["calendar_year"].min())
        max_yr = int(upi_df["calendar_year"].max())
        yr_range = st.slider(
            "Filter UPI Year Range",
            min_value=min_yr,
            max_value=max_yr,
            value=(max(min_yr, 2020), max_yr),
            key="upi_year_slider",
        )
        u_filt = upi_df[
            (upi_df["calendar_year"] >= yr_range[0])
            & (upi_df["calendar_year"] <= yr_range[1])
        ].copy()

        col_l, col_r = st.columns([1.35, 1])
        with col_l:
            st.markdown("#### Calendar-Adjusted Daily UPI Volume & Value")
            fig, ax1 = plt.subplots(figsize=(8.2, 4.1), dpi=130)
            style_axes(ax1)
            ax1.plot(
                u_filt["month_start"], u_filt["avg_daily_tx_mn"],
                color=TEAL, linewidth=2.3, label="Avg Daily Volume (Mn/day)",
            )
            ax1.fill_between(
                u_filt["month_start"], u_filt["avg_daily_tx_mn"],
                color=TEAL, alpha=0.09,
            )
            ax1.set_ylabel("Volume (Mn / day)", color=TEAL_DARK, fontsize=9.5, fontweight="bold")
            ax1.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))

            ax2 = ax1.twinx()
            ax2.spines["top"].set_visible(False)
            ax2.spines["right"].set_color("#CBD5E1")
            ax2.plot(
                u_filt["month_start"], u_filt["avg_daily_value_cr"] / 1000.0,
                color=NAVY, linewidth=1.8, linestyle="--", label="Avg Daily Value (₹'000 Cr/day)",
            )
            ax2.set_ylabel("Value (₹'000 Cr / day)", color=NAVY, fontsize=9.5, fontweight="bold")
            ax2.tick_params(colors=SLATE, labelsize=9)

            h1, l1 = ax1.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax1.legend(h1 + h2, l1 + l2, loc="upper left", frameon=False, fontsize=8.5)
            fig.tight_layout()
            st.pyplot(fig)
            plt.close(fig)

        with col_r:
            st.markdown("#### Median Monthly Seasonality (2021+)")
            seas_src = upi_df[upi_df["calendar_year"] >= 2021].dropna(subset=["mom_daily_vol_pct"])
            if not seas_src.empty:
                seas = (
                    seas_src.groupby("calendar_month")["mom_daily_vol_pct"]
                    .median()
                    .reindex(range(1, 13))
                )
                labels = [MONTH_ABBR[m] for m in seas.index]
                top3 = set(seas.nlargest(3).index)
                colors = [TEAL if m in top3 else "#64748B" for m in seas.index]

                fig, ax = plt.subplots(figsize=(6.2, 4.1), dpi=130)
                style_axes(ax)
                bars = ax.bar(labels, seas.values, color=colors, width=0.68)
                ax.set_ylabel("Median MoM Daily Vol %", color=SLATE, fontsize=9)
                ax.axhline(0, color=SLATE, linewidth=0.8)
                for bar, val in zip(bars, seas.values):
                    if pd.notna(val):
                        ax.text(
                            bar.get_x() + bar.get_width() / 2,
                            val + (0.12 if val >= 0 else -0.25),
                            f"{val:+.1f}%",
                            ha="center", va="bottom" if val >= 0 else "top",
                            fontsize=7.3, color=NAVY, fontweight="bold",
                        )
                ax.set_ylim(min(0, float(seas.min()) - 0.8), float(seas.max()) + 1.0)
                fig.tight_layout()
                st.pyplot(fig)
                plt.close(fig)
            else:
                st.info("Not enough observations for seasonality chart.")

        st.markdown("#### Raw Monthly MoM vs. Calendar-Adjusted Daily MoM (Last 18 Months)")
        tail18 = upi_df.tail(18).copy()
        tail18["label"] = tail18["month_start"].dt.strftime("%b '%y")
        x = np.arange(len(tail18))
        fig, ax = plt.subplots(figsize=(11, 3.2), dpi=130)
        style_axes(ax)
        ax.bar(x - 0.19, tail18["mom_vol_pct"], width=0.38, color=MUTED, label="Raw Monthly MoM %")
        ax.bar(x + 0.19, tail18["mom_daily_vol_pct"], width=0.38, color=TEAL, label="Daily-Adjusted MoM %")
        ax.axhline(0, color=SLATE, linewidth=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels(tail18["label"], rotation=30, ha="right", fontsize=8.5)
        ax.set_ylabel("MoM Change (%)", color=SLATE, fontsize=9)
        ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=2)
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

        st.markdown(
            '<div class="caveat-box"><strong>Data caveat:</strong> '
            '<code>uptime_pct</code>, <code>technical_decline_pct</code>, and '
            '<code>business_decline_pct</code> are absent (NULL) in the ingested NPCI CSV mirror and '
            'are intentionally preserved as NULL rather than imputed as zeros. '
            'Raw monthly MoM dips in 28/30-day months reflect calendar length—use daily-adjusted MoM for true momentum.</div>',
            unsafe_allow_html=True,
        )

        with st.expander("Inspect filtered NPCI table"):
            show_cols = [
                "month_key", "fy_code", "days_in_month", "live_banks",
                "tx_volume_mn", "avg_daily_tx_mn", "tx_value_cr",
                "avg_ticket_inr", "mom_vol_pct", "mom_daily_vol_pct", "yoy_vol_pct",
            ]
            st.dataframe(u_filt[show_cols].sort_values("month_key", ascending=False), hide_index=True)

# ---------------------------------------------------------------------------
# TAB 2: PhonePe & States
# ---------------------------------------------------------------------------
with tab_phonepe:
    if state_df.empty:
        st.info("No rows found in `analytics.vw_phonepe_state_summary_qtr`.")
    else:
        qtrs = sorted(state_df["quarter_key"].dropna().astype(int).unique().tolist(), reverse=True)
        col_f1, col_f2 = st.columns([1, 2])
        with col_f1:
            sel_qtr = st.selectbox(
                "Select Quarter",
                options=qtrs,
                format_func=fmt_qtr,
                key="pp_qtr_sel",
            )
        st_q = state_df[state_df["quarter_key"] == sel_qtr].copy()
        st_q_sorted = st_q.sort_values("tx_amount_cr", ascending=False)

        with col_f2:
            state_opts = sorted(st_q["state_name"].dropna().unique().tolist())
            default_idx = state_opts.index("Maharashtra") if "Maharashtra" in state_opts else 0
            sel_state = st.selectbox("Inspect State Category Mix", options=state_opts, index=default_idx)

        total_pp_tpv = float(st_q["tx_amount_cr"].sum())
        total_pp_vol = float(st_q["tx_count_mn"].sum())
        total_users = float(st_q["registered_users"].sum())
        top_state_name = st_q_sorted.iloc[0]["state_name"] if not st_q_sorted.empty else "N/A"
        top_state_share = st_q_sorted.iloc[0]["share_of_nat_tpv_pct"] if not st_q_sorted.empty else None

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            kpi_card(
                f"PhonePe Total TPV ({fmt_qtr(sel_qtr)})",
                f"₹{fmt_num(total_pp_tpv / 1e5, 2, ' Lakh Cr')}",
                f"{len(st_q)} states / UTs reporting",
            )
        with k2:
            kpi_card(
                "PhonePe Tx Volume",
                fmt_num(total_pp_vol / 1000.0, 2, " Bn"),
                f"{fmt_num(total_pp_vol, 0, ' Mn')} transactions",
                accent="navy",
            )
        with k3:
            kpi_card(
                "Registered Users",
                fmt_num(total_users / 1e7, 2, " Cr"),
                "app_opens preserved as NULL",
                accent="amber",
            )
        with k4:
            kpi_card(
                "Leading State by TPV",
                str(top_state_name),
                f"{fmt_num(top_state_share, 2, '%')} of national TPV",
                accent="navy",
            )

        st.markdown("")
        c_left, c_right = st.columns([1.2, 1])

        with c_left:
            st.markdown(f"#### Top 10 States by TPV — {fmt_qtr(sel_qtr)}")
            top10 = st_q_sorted.head(10).iloc[::-1]
            fig, ax = plt.subplots(figsize=(7.6, 4.3), dpi=130)
            style_axes(ax)
            ax.grid(axis="x", color=GRID, linestyle="--", linewidth=0.75)
            ax.grid(axis="y", visible=False)
            bar_cols = [TEAL if i == len(top10) - 1 else "#475569" for i in range(len(top10))]
            bars = ax.barh(top10["state_name"], top10["tx_amount_cr"] / 1e5, color=bar_cols, height=0.68)
            ax.set_xlabel("Transaction Value (₹ Lakh Cr)", color=SLATE, fontsize=9)
            for bar, pct in zip(bars, top10["share_of_nat_tpv_pct"]):
                ax.text(
                    bar.get_width() + (top10["tx_amount_cr"].max() / 1e5) * 0.015,
                    bar.get_y() + bar.get_height() / 2,
                    f"{pct:.1f}%",
                    va="center", fontsize=8, color=NAVY, fontweight="bold",
                )
            ax.set_xlim(0, (top10["tx_amount_cr"].max() / 1e5) * 1.16)
            fig.tight_layout()
            st.pyplot(fig)
            plt.close(fig)

        with c_right:
            st.markdown(f"#### Payment Category Mix — {sel_state} ({fmt_qtr(sel_qtr)})")
            cm = cat_df[(cat_df["quarter_key"] == sel_qtr) & (cat_df["state_name"] == sel_state)].copy()
            cm = cm.sort_values("tx_count_mn", ascending=True)
            if not cm.empty:
                fig, ax = plt.subplots(figsize=(6.4, 4.3), dpi=130)
                style_axes(ax)
                ax.grid(axis="x", color=GRID, linestyle="--", linewidth=0.75)
                ax.grid(axis="y", visible=False)
                bars = ax.barh(cm["tx_category"], cm["category_share_of_state_vol_pct"], color=TEAL_DARK, height=0.58)
                ax.set_xlabel("Share of State Volume (%)", color=SLATE, fontsize=9)
                for bar, val in zip(bars, cm["category_share_of_state_vol_pct"]):
                    ax.text(
                        bar.get_width() + 1.0,
                        bar.get_y() + bar.get_height() / 2,
                        f"{val:.1f}%",
                        va="center", fontsize=8.3, color=NAVY, fontweight="bold",
                    )
                ax.set_xlim(0, max(100.0, float(cm["category_share_of_state_vol_pct"].max()) * 1.18))
                fig.tight_layout()
                st.pyplot(fig)
                plt.close(fig)
            else:
                st.info("No category mix rows available for that selection.")

        # Complete-quarter ratio view
        sh_full = share_df[
            (share_df["upi_months_in_qtr"] == 3)
            & share_df["phonepe_vol_to_upi_pct"].notna()
        ].copy()
        if not sh_full.empty:
            st.markdown("#### Quarterly PhonePe-to-UPI Ratio (Complete 3-Month Quarters Only)")
            sh_full["q_lbl"] = sh_full["quarter_key"].apply(fmt_qtr)
            fig, ax = plt.subplots(figsize=(11, 3.4), dpi=130)
            style_axes(ax)
            ax.plot(
                sh_full["q_lbl"], sh_full["phonepe_vol_to_upi_pct"],
                marker="o", markersize=4.5, linewidth=2.2, color=TEAL,
                label="PhonePe / UPI Volume Ratio (%)",
            )
            ax.plot(
                sh_full["q_lbl"], sh_full["phonepe_val_to_upi_pct"],
                marker="s", markersize=4, linewidth=2.0, linestyle="--", color=AMBER,
                label="PhonePe / UPI Value Ratio (%)",
            )
            ax.set_ylabel("Ratio (%)", color=SLATE, fontsize=9)
            step = max(1, len(sh_full) // 12)
            ax.set_xticks(range(0, len(sh_full), step))
            ax.set_xticklabels(sh_full["q_lbl"].iloc[::step], rotation=30, ha="right", fontsize=8.5)
            ax.legend(loc="best", frameon=False, fontsize=8.5, ncol=2)
            fig.tight_layout()
            st.pyplot(fig)
            plt.close(fig)

        st.markdown(
            '<div class="caveat-box"><strong>Scope &amp; null caveats:</strong> '
            'The PhonePe-to-UPI ratio compares all PhonePe Pulse categories (including wallet/cards/bill payments) '
            'against NPCI UPI totals, so it is a <em>cross-source activity ratio</em> rather than pure UPI app market share. '
            '<code>app_opens</code> is NULL in this Pulse extract; category mix reports volume only because rupee amounts are absent at category grain.</div>',
            unsafe_allow_html=True,
        )

# ---------------------------------------------------------------------------
# TAB 3: District Concentration
# ---------------------------------------------------------------------------
with tab_dist:
    if dist_df.empty:
        st.info("No rows found in `analytics.vw_phonepe_top_districts_latest`.")
    else:
        latest_q = fmt_qtr(dist_df["quarter_key"].max())
        tpv_series = dist_df["tx_amount_cr"].dropna()
        total_nat_tpv = float(tpv_series.sum())
        mean_tpv = float(tpv_series.mean())
        median_tpv = float(tpv_series.median())
        skew_val = float(tpv_series.skew()) if len(tpv_series) >= 3 else float("nan")
        top10_share = float(dist_df.nsmallest(10, "nat_tpv_rank")["share_of_nat_tpv_pct"].sum())

        sorted_asc = np.sort(tpv_series.values)
        n_dist = len(sorted_asc)
        bot50_share = (
            float(sorted_asc[: n_dist // 2].sum() / total_nat_tpv * 100.0)
            if total_nat_tpv > 0 and n_dist >= 2
            else 0.0
        )

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            kpi_card(
                f"Districts Reported ({latest_q})",
                f"{n_dist:,}",
                f"National TPV: ₹{fmt_num(total_nat_tpv / 1e5, 2, ' Lakh Cr')}",
            )
        with k2:
            kpi_card(
                "Top 10 Districts Share",
                fmt_num(top10_share, 1, "%"),
                f"Bottom 50% share: {fmt_num(bot50_share, 1, '%')}",
                accent="amber",
            )
        with k3:
            kpi_card(
                "Mean vs. Median TPV",
                f"₹{fmt_num(mean_tpv, 0, ' Cr')}",
                f"Median: ₹{fmt_num(median_tpv, 0, ' Cr')} (heavy right tail)",
                accent="navy",
            )
        with k4:
            kpi_card(
                "Distribution Skewness",
                fmt_num(skew_val, 2),
                "Why median beats mean here",
                accent="rose",
            )

        st.markdown("")
        f1, f2 = st.columns([1.4, 1])
        with f1:
            st_opts = ["All India"] + sorted(dist_df["state_name"].dropna().unique().tolist())
            sel_dist_state = st.selectbox("Filter Districts by State / UT", options=st_opts, key="dist_state")
        with f2:
            top_n = st.slider("Top N Districts to Plot", min_value=5, max_value=25, value=12)

        d_view = (
            dist_df.copy()
            if sel_dist_state == "All India"
            else dist_df[dist_df["state_name"] == sel_dist_state].copy()
        )
        d_plot = d_view.sort_values("tx_amount_cr", ascending=False).head(top_n).iloc[::-1]

        c_l, c_r = st.columns([1.25, 1])
        with c_l:
            st.markdown(f"#### Top {len(d_plot)} Districts by TPV — {sel_dist_state} ({latest_q})")
            fig, ax = plt.subplots(figsize=(7.6, 4.5), dpi=130)
            style_axes(ax)
            ax.grid(axis="x", color=GRID, linestyle="--", linewidth=0.75)
            ax.grid(axis="y", visible=False)
            y_labels = (
                d_plot["district_name"].str.title() + " (" + d_plot["state_name"].str[:3].str.upper() + ")"
                if sel_dist_state == "All India"
                else d_plot["district_name"].str.title()
            )
            bars = ax.barh(y_labels, d_plot["tx_amount_cr"] / 1000.0, color=TEAL, height=0.68)
            ax.set_xlabel("District TPV (₹ '000 Cr)", color=SLATE, fontsize=9)
            for bar, val in zip(bars, d_plot["tx_amount_cr"] / 1000.0):
                ax.text(
                    bar.get_width() + (float((d_plot["tx_amount_cr"] / 1000.0).max()) * 0.015),
                    bar.get_y() + bar.get_height() / 2,
                    f"₹{val:,.1f}k",
                    va="center", fontsize=7.8, color=NAVY, fontweight="bold",
                )
            ax.set_xlim(0, float((d_plot["tx_amount_cr"] / 1000.0).max()) * 1.18)
            fig.tight_layout()
            st.pyplot(fig)
            plt.close(fig)

        with c_r:
            st.markdown(f"#### National Lorenz Curve ({latest_q})")
            if total_nat_tpv > 0 and n_dist > 0:
                cum_pop = np.concatenate(([0.0], np.arange(1, n_dist + 1) / n_dist * 100.0))
                cum_tpv = np.concatenate(([0.0], np.cumsum(sorted_asc) / total_nat_tpv * 100.0))
                gini = 1.0 - float(np.trapezoid(cum_tpv / 100.0, cum_pop / 100.0)) * 2.0

                fig, ax = plt.subplots(figsize=(6.2, 4.5), dpi=130)
                style_axes(ax)
                ax.plot([0, 100], [0, 100], linestyle="--", color=MUTED, linewidth=1.2, label="Perfect Equality")
                ax.plot(cum_pop, cum_tpv, color=NAVY, linewidth=2.3, label=f"Actual TPV (Gini ≈ {gini:.2f})")
                ax.fill_between(cum_pop, cum_tpv, cum_pop, color=TEAL, alpha=0.14)
                ax.scatter([50], [bot50_share], color=AMBER, zorder=5, s=42)
                ax.annotate(
                    f"Bottom 50% of districts\n= {bot50_share:.1f}% of TPV",
                    xy=(50, bot50_share), xytext=(14, max(bot50_share + 24, 34)),
                    arrowprops={"arrowstyle": "->", "color": AMBER, "lw": 1.1},
                    fontsize=8.2, color=NAVY, fontweight="bold",
                )
                ax.set_xlabel("Cumulative % of Districts (ranked low → high)", color=SLATE, fontsize=9)
                ax.set_ylabel("Cumulative % of National TPV", color=SLATE, fontsize=9)
                ax.set_xlim(0, 100)
                ax.set_ylim(0, 100)
                ax.legend(loc="upper left", frameon=False, fontsize=8.5)
                fig.tight_layout()
                st.pyplot(fig)
                plt.close(fig)

        with st.expander("Explore ranked districts table"):
            cols_d = [
                "nat_tpv_rank", "state_tpv_rank", "state_name", "district_name",
                "tx_count_mn", "tx_amount_cr", "avg_ticket_inr", "share_of_nat_tpv_pct",
            ]
            st.dataframe(d_view[cols_d].sort_values("nat_tpv_rank"), hide_index=True)

# ---------------------------------------------------------------------------
# TAB 4: RBI Consumer Trust
# ---------------------------------------------------------------------------
with tab_rbi:
    if rbi_df.empty:
        st.info("No rows found in `analytics.vw_rbi_ombudsman_summary`.")
    else:
        slices = sorted(rbi_df["report_table_ref"].dropna().unique().tolist())
        sel_slice = st.selectbox(
            "Select RBI Report Slice (`report_table_ref` — kept isolated to prevent double-counting)",
            options=slices,
            key="rbi_slice_sel",
        )
        r_slice = rbi_df[rbi_df["report_table_ref"] == sel_slice].copy()
        r_slice["bank_group_label"] = r_slice["bank_group_name"].fillna("All / Aggregate")
        r_slice["category_label"] = r_slice["complaint_category"].fillna("All / Aggregate")

        fy_opts = sorted(r_slice["fy_code"].dropna().unique().tolist())
        sel_fy = st.selectbox("Select Financial Year", options=fy_opts, index=len(fy_opts) - 1, key="rbi_fy_sel")
        r_fy = r_slice[r_slice["fy_code"] == sel_fy].copy()

        # Pick label dimension that actually varies inside the chosen slice
        if r_fy["bank_group_label"].nunique() > 1:
            lbl_col = "bank_group_label"
        else:
            lbl_col = "category_label"

        tot_recv = float(r_fy["complaints_received"].sum())
        tot_disp = float(r_fy["complaints_disposed"].sum())
        disp_ratio = (tot_disp / tot_recv * 100.0) if tot_recv > 0 else float("nan")
        maint_vals = r_fy["maintainable_share_pct"].dropna()
        avg_maint = float(maint_vals.mean()) if not maint_vals.empty else float("nan")

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            kpi_card(
                f"Complaints Received ({sel_fy})",
                f"{tot_recv:,.0f}",
                f"Slice: {sel_slice}",
                accent="rose",
            )
        with k2:
            kpi_card(
                "Complaints Disposed",
                f"{tot_disp:,.0f}",
                "Includes prior-year backlog clearances",
                accent="navy",
            )
        with k3:
            kpi_card(
                "Disposed / Received Ratio",
                fmt_num(disp_ratio, 1, "%"),
                "Can exceed 100% during backlog clearing",
            )
        with k4:
            kpi_card(
                "Mean Maintainable Share",
                fmt_num(avg_maint, 1, "%"),
                f"{len(r_fy)} row(s) in this FY slice",
                accent="amber",
            )

        st.markdown("")
        c_l, c_r = st.columns([1.2, 1])

        with c_l:
            st.markdown(f"#### Received vs. Disposed — {sel_fy} ({sel_slice})")
            grouped = (
                r_fy.groupby(lbl_col, as_index=False)[["complaints_received", "complaints_disposed"]]
                .sum()
                .sort_values("complaints_received", ascending=False)
            )
            if not grouped.empty:
                x = np.arange(len(grouped))
                fig, ax = plt.subplots(figsize=(7.6, 4.2), dpi=130)
                style_axes(ax)
                ax.bar(x - 0.19, grouped["complaints_received"], width=0.38, color=AMBER, label="Received")
                ax.bar(x + 0.19, grouped["complaints_disposed"], width=0.38, color=TEAL, label="Disposed")
                ax.set_xticks(x)
                ax.set_xticklabels(grouped[lbl_col], rotation=22, ha="right", fontsize=8.3)
                ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
                ax.set_ylabel("Complaints", color=SLATE, fontsize=9)
                ax.legend(loc="best", frameon=False, fontsize=8.5, ncol=2)
                fig.tight_layout()
                st.pyplot(fig)
                plt.close(fig)

        with c_r:
            st.markdown(f"#### Annual Total Trend ({sel_slice})")
            trend = (
                r_slice.groupby("fy_code", as_index=False)[["complaints_received", "complaints_disposed"]]
                .sum()
                .sort_values("fy_code")
            )
            if not trend.empty:
                fig, ax = plt.subplots(figsize=(6.2, 4.2), dpi=130)
                style_axes(ax)
                ax.plot(
                    trend["fy_code"], trend["complaints_received"],
                    marker="o", linewidth=2.3, color=AMBER, label="Received",
                )
                ax.plot(
                    trend["fy_code"], trend["complaints_disposed"],
                    marker="s", linewidth=2.1, linestyle="--", color=TEAL, label="Disposed",
                )
                ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
                ax.set_ylabel("Complaints", color=SLATE, fontsize=9)
                ax.legend(loc="best", frameon=False, fontsize=8.5)
                fig.tight_layout()
                st.pyplot(fig)
                plt.close(fig)

        st.markdown(
            '<div class="caveat-box"><strong>Regulatory &amp; metric caveat:</strong> '
            'RBI Ombudsman slices are intentionally isolated via <code>report_table_ref</code> so totals are not double-counted. '
            'Note the structural break in <strong>FY 2025-26</strong> (expanded co-operative bank coverage effective Nov 2025), '
            'which contributes to headline YoY complaint jumps, and remember that '
            '<code>disposal_rate_pct</code> measures <em>disposed ÷ received</em> (so values above 100% reflect backlog clearance).</div>',
            unsafe_allow_html=True,
        )

        st.dataframe(
            r_slice[
                [
                    "fy_code", "bank_group_label", "category_label",
                    "complaints_received", "complaints_disposed",
                    "disposal_rate_pct", "maintainable_share_pct", "yoy_received_pct",
                ]
            ].rename(columns={"bank_group_label": "bank_group", "category_label": "category"}),
            hide_index=True,
        )

# ---------------------------------------------------------------------------
# TAB 5: Data Quality & Lineage
# ---------------------------------------------------------------------------
with tab_lineage:
    n_tables = int((inv_df["type"] == "Table").sum())
    n_views = int((inv_df["type"] == "SQL View").sum())
    n_pass = int((audit_df["validation_status"].str.upper() == "PASS").sum()) if not audit_df.empty else 0

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Warehouse Objects", f"{n_tables} tables / {n_views} views", "Live PostgreSQL `analytics` schema")
    with k2:
        kpi_card("Total Fact Rows", f"{fact_rows_total:,}", "6 populated fact tables + 1 stub", accent="navy")
    with k3:
        kpi_card("ETL Audit Runs", f"{len(audit_df)}", f"{n_pass} PASS entries logged", accent="amber")
    with k4:
        kpi_card("Connection Mode", "Read-Only", "Session-locked via `db_utils.py`", accent="navy")

    st.markdown("")
    cl, cr = st.columns([1, 1.45])
    with cl:
        st.markdown("#### Live Schema Inventory")
        st.dataframe(inv_df, hide_index=True)
    with cr:
        st.markdown("#### Recent ETL Audit Log (`analytics.etl_run_log`)")
        st.dataframe(audit_df, hide_index=True)