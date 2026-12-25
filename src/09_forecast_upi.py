from __future__ import annotations

import calendar
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from db_utils import get_connection  # noqa: E402

CHARTS_DIR = ROOT / "docs" / "charts"
EXPORTS_DIR = ROOT / "exports"
CHARTS_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

NAVY = "#0F172A"
SLATE = "#475569"
MUTED = "#94A3B8"
TEAL = "#0D9488"
TEAL_DARK = "#0F766E"
AMBER = "#D97706"
GRID = "#E2E8F0"

TEST_MONTHS = 12
FORECAST_MONTHS = 6
START_YEAR = 2021


def load_upi_monthly() -> pd.DataFrame:
    sql = """
        SELECT month_key, month_start, calendar_year, calendar_month,
               days_in_month, tx_volume_mn, avg_daily_tx_mn,
               tx_value_cr, avg_daily_value_cr
        FROM analytics.vw_upi_monthly_kpis
        WHERE avg_daily_tx_mn IS NOT NULL
        ORDER BY month_key
    """
    conn = get_connection(readonly=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]
    finally:
        conn.close()

    df = pd.DataFrame(rows, columns=cols)
    df["month_start"] = pd.to_datetime(df["month_start"], errors="coerce")
    num_cols = [
        "month_key", "calendar_year", "calendar_month", "days_in_month",
        "tx_volume_mn", "avg_daily_tx_mn", "tx_value_cr", "avg_daily_value_cr",
    ]
    for col in num_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["month_start", "avg_daily_tx_mn"]).copy()
    return df.sort_values("month_start").reset_index(drop=True)


def build_features(t_idx: np.ndarray, months: np.ndarray) -> np.ndarray:
    angle = 2.0 * np.pi * months / 12.0
    return np.column_stack(
        [
            t_idx,
            np.sin(angle),
            np.cos(angle),
            np.sin(2.0 * angle),
            np.cos(2.0 * angle),
        ]
    )


def calc_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    err = y_true - y_pred
    return {
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "mape_pct": float(np.mean(np.abs(err) / np.abs(y_true)) * 100.0),
        "bias": float(np.mean(y_pred - y_true)),
    }


def make_ridge_model(alpha: float = 1.0):
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha))


def build_year_month_lookup(frame: pd.DataFrame) -> dict[tuple[int, int], float]:
    return {
        (int(row.calendar_year), int(row.calendar_month)): float(row.avg_daily_tx_mn)
        for row in frame.itertuples(index=False)
    }


def style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.grid(axis="y", color=GRID, linestyle="--", linewidth=0.75, alpha=0.9)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SLATE, labelsize=9)


def main() -> None:
    full_df = load_upi_monthly()
    model_df = (
        full_df[full_df["calendar_year"] >= START_YEAR]
        .copy()
        .reset_index(drop=True)
    )

    if len(model_df) < TEST_MONTHS + 24:
        raise ValueError(
            f"Need at least {TEST_MONTHS + 24} monthly rows from {START_YEAR}+; found {len(model_df)}."
        )
    if (model_df["avg_daily_tx_mn"] <= 0).any():
        raise ValueError("avg_daily_tx_mn must be strictly positive for log-linear modeling.")

    # Warn if any monthly gap exists in the modeling window
    month_diffs = (
        (model_df["month_start"].dt.year * 12 + model_df["month_start"].dt.month)
        .diff()
        .dropna()
    )
    if not (month_diffs == 1).all():
        print("WARNING: Non-consecutive monthly gap detected in modeling window.")

    # Strict chronological train / 12-month holdout split (zero future leakage)
    train = model_df.iloc[:-TEST_MONTHS].copy().reset_index(drop=True)
    test = model_df.iloc[-TEST_MONTHS:].copy().reset_index(drop=True)

    t_train = np.arange(len(train), dtype=float)
    t_test = np.arange(len(train), len(train) + len(test), dtype=float)
    m_train = train["calendar_month"].to_numpy(dtype=float)
    m_test = test["calendar_month"].to_numpy(dtype=float)
    y_train = train["avg_daily_tx_mn"].to_numpy(dtype=float)
    y_test = test["avg_daily_tx_mn"].to_numpy(dtype=float)

    X_train = build_features(t_train, m_train)
    X_test = build_features(t_test, m_test)

    train_lookup = build_year_month_lookup(train)
    snaive_test = np.array(
        [
            train_lookup.get(
                (int(row.calendar_year) - 1, int(row.calendar_month)),
                float(y_train[-1]),
            )
            for row in test.itertuples(index=False)
        ],
        dtype=float,
    )

    lin_model = make_ridge_model(alpha=1.0)
    lin_model.fit(X_train, y_train)
    lin_test = lin_model.predict(X_test)

    log_model = make_ridge_model(alpha=1.0)
    log_model.fit(X_train, np.log(y_train))
    log_test = np.exp(log_model.predict(X_test))

    candidate_preds = {
        "Naive (Last Value)": np.full(len(test), float(y_train[-1])),
        "Seasonal Naive (YoY)": snaive_test,
        "Ridge: Linear Trend + Seasonality": lin_test,
        "Ridge: Log-Linear Trend + Seasonality": log_test,
    }

    metric_rows = []
    for name, preds in candidate_preds.items():
        m = calc_metrics(y_test, preds)
        metric_rows.append({"model": name, **m})

    metrics_df = (
        pd.DataFrame(metric_rows)
        .sort_values("mape_pct")
        .reset_index(drop=True)
    )
    winner_name = str(metrics_df.iloc[0]["model"])
    winner_rmse = float(metrics_df.iloc[0]["rmse"])
    winner_mape = float(metrics_df.iloc[0]["mape_pct"])
    winner_test_preds = candidate_preds[winner_name]

    # Refit winning approach on full 2021+ history to forecast next 6 months
    last_dt = model_df["month_start"].max()
    future_dates = [
        last_dt + pd.DateOffset(months=k) for k in range(1, FORECAST_MONTHS + 1)
    ]
    future_months = np.array([d.month for d in future_dates], dtype=float)
    future_days = np.array(
        [calendar.monthrange(d.year, d.month)[1] for d in future_dates], dtype=int
    )

    t_full = np.arange(len(model_df), dtype=float)
    m_full = model_df["calendar_month"].to_numpy(dtype=float)
    y_full = model_df["avg_daily_tx_mn"].to_numpy(dtype=float)
    X_full = build_features(t_full, m_full)

    t_future = np.arange(
        len(model_df), len(model_df) + FORECAST_MONTHS, dtype=float
    )
    X_future = build_features(t_future, future_months)

    if winner_name == "Naive (Last Value)":
        y_future = np.full(FORECAST_MONTHS, float(y_full[-1]))
    elif winner_name == "Seasonal Naive (YoY)":
        full_lookup = build_year_month_lookup(model_df)
        y_future = np.array(
            [
                full_lookup.get((d.year - 1, d.month), float(y_full[-1]))
                for d in future_dates
            ],
            dtype=float,
        )
    elif winner_name == "Ridge: Linear Trend + Seasonality":
        final_model = make_ridge_model(alpha=1.0)
        final_model.fit(X_full, y_full)
        y_future = final_model.predict(X_future)
    else:
        final_model = make_ridge_model(alpha=1.0)
        final_model.fit(X_full, np.log(y_full))
        y_future = np.exp(final_model.predict(X_future))

    # Approximate empirical band (+/- 1.96 * holdout RMSE)
    half_band = 1.96 * winner_rmse
    lower_daily = np.maximum(0.0, y_future - half_band)
    upper_daily = y_future + half_band
    implied_monthly_mn = y_future * future_days

    forecast_df = pd.DataFrame(
        {
            "month_key": [int(d.year * 100 + d.month) for d in future_dates],
            "month_start": [d.strftime("%Y-%m-%d") for d in future_dates],
            "days_in_month": future_days,
            "model": winner_name,
            "forecast_avg_daily_tx_mn": np.round(y_future, 2),
            "approx_lower_daily_mn": np.round(lower_daily, 2),
            "approx_upper_daily_mn": np.round(upper_daily, 2),
            "implied_monthly_tx_mn": np.round(implied_monthly_mn, 2),
        }
    )

    metrics_path = EXPORTS_DIR / "upi_forecast_backtest_metrics.csv"
    forecast_path = EXPORTS_DIR / "upi_volume_forecast_6m.csv"
    chart_path = CHARTS_DIR / "06_upi_volume_forecast.png"

    metrics_out = metrics_df.copy()
    for c in ["mae", "rmse", "mape_pct", "bias"]:
        metrics_out[c] = metrics_out[c].round(2)
    metrics_out.to_csv(metrics_path, index=False)
    forecast_df.to_csv(forecast_path, index=False)

    # ------------------------------------------------------------------
    # Plot: Backtest + 6-month forecast & model MAPE comparison
    # ------------------------------------------------------------------
    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(10.5, 7.2), gridspec_kw={"height_ratios": [2.2, 1.0]}
    )
    fig.patch.set_facecolor("white")

    style_axes(ax_top)
    ax_top.plot(
        train["month_start"],
        train["avg_daily_tx_mn"],
        color=NAVY,
        linewidth=2.2,
        label=f"Train Actuals ({train['month_start'].min().strftime('%b %Y')} - {train['month_start'].max().strftime('%b %Y')})",
    )
    ax_top.plot(
        test["month_start"],
        test["avg_daily_tx_mn"],
        color=TEAL_DARK,
        linewidth=2.4,
        marker="o",
        markersize=4,
        label="Holdout Actuals (Last 12 Months)",
    )
    ax_top.plot(
        test["month_start"],
        winner_test_preds,
        color=AMBER,
        linewidth=2.0,
        linestyle="--",
        label=f"Holdout Backtest ({winner_name})",
    )

    # Connect last observed point to forecast line for continuity
    fc_plot_dates = [last_dt] + future_dates
    fc_plot_vals = np.concatenate(([float(y_full[-1])], y_future))
    fc_plot_lo = np.concatenate(([float(y_full[-1])], lower_daily))
    fc_plot_hi = np.concatenate(([float(y_full[-1])], upper_daily))

    ax_top.axvline(last_dt, color=MUTED, linestyle=":", linewidth=1.3)
    ax_top.plot(
        fc_plot_dates,
        fc_plot_vals,
        color=TEAL,
        linewidth=2.5,
        marker="s",
        markersize=4.5,
        label="6-Month Forecast (Refit on Full 2021+)",
    )
    ax_top.fill_between(
        fc_plot_dates,
        fc_plot_lo,
        fc_plot_hi,
        color=TEAL,
        alpha=0.14,
        label="Approx. residual band (+/- 1.96 holdout RMSE)",
    )
    ax_top.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax_top.set_ylabel("Avg Daily Volume (Mn / day)", color=SLATE, fontsize=9.5, fontweight="bold")
    ax_top.set_title(
        f"FinSight India — NPCI UPI Daily Volume Forecast ({FORECAST_MONTHS}-Month Horizon)",
        loc="left",
        fontsize=12.5,
        fontweight="bold",
        color=NAVY,
        pad=14,
    )
    ax_top.text(
        0.0,
        1.02,
        f"Selected by 12-month holdout MAPE: {winner_name} (MAPE = {winner_mape:.2f}%, RMSE = {winner_rmse:.2f} Mn/day)",
        transform=ax_top.transAxes,
        fontsize=8.6,
        color=SLATE,
    )
    ax_top.legend(loc="upper left", frameon=False, fontsize=8.1, ncol=2)

    # Bottom bar chart: model MAPE comparison
    style_axes(ax_bot)
    ax_bot.grid(axis="x", color=GRID, linestyle="--", linewidth=0.75)
    ax_bot.grid(axis="y", visible=False)
    plot_m = metrics_df.iloc[::-1].copy()
    bar_colors = [TEAL if n == winner_name else "#64748B" for n in plot_m["model"]]
    bars = ax_bot.barh(plot_m["model"], plot_m["mape_pct"], color=bar_colors, height=0.58)
    ax_bot.set_xlabel("12-Month Holdout MAPE (%) — Lower is Better", color=SLATE, fontsize=9)
    max_mape = float(plot_m["mape_pct"].max())
    for bar, val in zip(bars, plot_m["mape_pct"]):
        ax_bot.text(
            bar.get_width() + max_mape * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{val:.2f}%",
            va="center",
            fontsize=8.4,
            color=NAVY,
            fontweight="bold",
        )
    ax_bot.set_xlim(0, max_mape * 1.18)

    fig.text(
        0.01,
        0.005,
        "Note: Forecast targets calendar-adjusted avg_daily_tx_mn to avoid 28/30/31-day distortion. Residual band is illustrative and assumes stable error variance.",
        fontsize=7.6,
        color=MUTED,
    )
    fig.tight_layout(rect=[0, 0.025, 1, 1])
    fig.savefig(chart_path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)

    print(
        f"\nTrain window: {train['month_start'].min().strftime('%Y-%m')} to "
        f"{train['month_start'].max().strftime('%Y-%m')} ({len(train)} months)"
    )
    print(
        f"Test window : {test['month_start'].min().strftime('%Y-%m')} to "
        f"{test['month_start'].max().strftime('%Y-%m')} ({len(test)} months)"
    )
    print("\n=== 12-Month Holdout Backtest Metrics ===")
    print(metrics_out.to_string(index=False))
    print(f"\nWinner: {winner_name} (MAPE={winner_mape:.2f}%, RMSE={winner_rmse:.2f} Mn/day)")
    print("\n=== Next 6-Month Forecast ===")
    print(forecast_df.to_string(index=False))
    print(f"\nSaved chart  : {chart_path}")
    print(f"Saved metrics: {metrics_path}")
    print(f"Saved CSV    : {forecast_path}")


if __name__ == "__main__":
    main()