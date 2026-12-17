"""Markdown, CSV, and interactive Plotly HTML report generators."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from screener.backtester import BacktestResult
from screener.config import BacktestConfig, REPORTS_DIR
from screener.scanner import ScanOutput


def write_backtest_markdown(
    results: Dict[str, BacktestResult],
    cfg: BacktestConfig,
    alt_entry_results: Optional[Dict[str, BacktestResult]] = None,
    output_path: Optional[Path] = None,
) -> Path:
    """Write side-by-side Markdown comparison report of Baseline vs Improved strategies."""
    out_file = output_path or (REPORTS_DIR / "backtest_comparison.md")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    lines: List[str] = [
        "# Nifty 200 Weekly Swing Backtest Comparison",
        "",
        "## Simulation Assumptions",
        f"- **Lookback Window:** Last `{cfg.years}` years (daily execution bars + NSE `W-FRI` weekly signals)",
        f"- **Starting Capital:** ₹{cfg.initial_capital:,.0f} | **Max Concurrent Positions:** `{cfg.max_positions}` | **Risk / Trade:** `{cfg.risk_per_trade_pct * 100:.1f}%` (max `{cfg.max_position_pct * 100:.0f}%` equity/stock)",
        f"- **Entry Mode:** `{cfg.entry_mode}` (zero look-ahead; Friday close signal -> next trading day entry)",
        f"- **Stop-Loss:** Tighter of `Signal Low - {cfg.signal_low_atr_buffer}×ATR(14)` or `Entry - {cfg.atr_stop_mult}×ATR(14)` (clamped `{cfg.min_stop_pct*100:.0f}%–{cfg.max_stop_pct*100:.0f}%`)",
        f"- **Trailing Stop:** `{cfg.trail_mode}` (activates at `+{cfg.trail_activate_r:.1f}R`; exits next Monday open on weekly close below 10W EMA)",
        f"- **Transaction Costs + Slippage:** `{cfg.round_trip_cost_pct * 100:.2f}%` round-trip (Indian equity delivery STT + charges + slippage)",
        "",
        "> **Survivorship Bias Note:** Backtest uses the current Nifty 200 constituent list. Because all strategies are evaluated on the exact same universe, dates, and cost model, relative performance comparisons remain valid.",
        "",
        "## Strategy Comparison (Primary: Monday Open Entry)",
        "",
        "| Metric | Baseline (Original Chartink) | v1_core_chartink (Chartink-Ready) | v2_full_python (+RS & Regime) |",
        "| :--- | :---: | :---: | :---: |",
    ]

    order = ["baseline_original", "v1_core_chartink", "v2_full_python"]
    metric_rows = [
        ("Total Signal Trades", "total_signals", "{:.0f}"),
        ("Portfolio Trades Taken", "portfolio_trades", "{:.0f}"),
        ("Win Rate (%)", "win_rate_pct", "{:.2f}%"),
        ("Avg Win (%)", "avg_win_pct", "{:.2f}%"),
        ("Avg Loss (%)", "avg_loss_pct", "{:.2f}%"),
        ("Profit Factor", "profit_factor", "{:.2f}"),
        ("Expectancy (R)", "expectancy_r", "{:.3f}R"),
        ("Avg Hold (Weeks)", "avg_hold_weeks", "{:.1f}"),
        ("Portfolio CAGR (%)", "cagr_pct", "{:.2f}%"),
        ("Nifty 50 B&H CAGR (%)", "bench_cagr_pct", "{:.2f}%"),
        ("Max Drawdown (%)", "max_drawdown_pct", "{:.2f}%"),
        ("Sharpe Ratio", "sharpe", "{:.2f}"),
        ("Final Equity (₹)", "final_equity", "₹{:,.0f}"),
    ]

    for label, key, fmt in metric_rows:
        vals = []
        for sname in order:
            res = results.get(sname)
            if res and key in res.metrics:
                vals.append(fmt.format(res.metrics[key]))
            else:
                vals.append("—")
        lines.append(f"| **{label}** | {vals[0]} | {vals[1]} | {vals[2]} |")

    # Yearly breakdown table
    all_years = sorted({yr for r in results.values() for yr in r.yearly_returns.keys()})
    if all_years:
        lines.extend(
            [
                "",
                "## Yearly Portfolio Returns (%)",
                "",
                "| Year | Baseline | v1_core_chartink | v2_full_python |",
                "| :---: | :---: | :---: | :---: |",
            ]
        )
        for yr in all_years:
            row_vals = []
            for sname in order:
                res = results.get(sname)
                val = res.yearly_returns.get(yr) if res else None
                row_vals.append(f"{val:+.2f}%" if val is not None else "—")
            lines.append(f"| {yr} | {row_vals[0]} | {row_vals[1]} | {row_vals[2]} |")

    # Exit reason breakdown for v2_full_python and v1_core_chartink
    lines.extend(["", "## Exit Reason Breakdown (All Signals)", ""])
    for sname in order:
        res = results.get(sname)
        if not res or not res.trades:
            continue
        reasons = pd.Series([t.exit_reason for t in res.trades]).value_counts()
        summary = ", ".join(f"`{k}`: {v}" for k, v in reasons.items())
        lines.append(f"- **{sname}:** {summary}")

    # Optional alternative entry mode comparison (breakout above prior week high)
    if alt_entry_results:
        lines.extend(
            [
                "",
                "## Entry Mode Comparison: Breakout Above Prior Week High",
                "",
                "| Strategy | Signals | Win Rate | Profit Factor | Expectancy (R) | CAGR | Max DD |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for sname in order:
            res = alt_entry_results.get(sname)
            if not res:
                continue
            m = res.metrics
            lines.append(
                f"| `{sname}` | {m['total_signals']:.0f} | {m['win_rate_pct']:.2f}% | "
                f"{m['profit_factor']:.2f} | {m['expectancy_r']:.3f}R | "
                f"{m['cagr_pct']:.2f}% | {m['max_drawdown_pct']:.2f}% |"
            )

    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_file


def write_backtest_html(
    results: Dict[str, BacktestResult],
    output_path: Optional[Path] = None,
) -> Path:
    """Create interactive Plotly HTML dashboard with equity curves, drawdowns, and R-multiples."""
    out_file = output_path or (REPORTS_DIR / "backtest_report.html")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=False,
        vertical_spacing=0.09,
        subplot_titles=(
            "Portfolio Equity Curve (₹) vs Nifty 50 Buy & Hold",
            "Portfolio Drawdown (%)",
            "Trade R-Multiple Distribution (All Signals)",
        ),
        row_heights=[0.42, 0.28, 0.30],
    )

    colors = {
        "baseline_original": "#ef4444",
        "v1_core_chartink": "#2563eb",
        "v2_full_python": "#10b981",
    }
    labels = {
        "baseline_original": "Baseline (Original Chartink)",
        "v1_core_chartink": "v1_core_chartink (Chartink-Ready)",
        "v2_full_python": "v2_full_python (+RS & Regime)",
    }

    bench_plotted = False
    for sname in ["baseline_original", "v1_core_chartink", "v2_full_python"]:
        res = results.get(sname)
        if res is None or res.equity_curve.empty:
            continue

        if not bench_plotted and not res.benchmark_curve.empty:
            fig.add_trace(
                go.Scatter(
                    x=res.benchmark_curve.index,
                    y=res.benchmark_curve.values,
                    name="Nifty 50 Buy & Hold",
                    line=dict(color="#6b7280", width=1.8, dash="dot"),
                ),
                row=1,
                col=1,
            )
            bench_plotted = True

        fig.add_trace(
            go.Scatter(
                x=res.equity_curve.index,
                y=res.equity_curve.values,
                name=labels[sname],
                line=dict(color=colors[sname], width=2.2),
            ),
            row=1,
            col=1,
        )

        dd = ((res.equity_curve - res.equity_curve.cummax()) / res.equity_curve.cummax()) * 100.0
        fig.add_trace(
            go.Scatter(
                x=dd.index,
                y=dd.values,
                name=f"{labels[sname]} DD",
                line=dict(color=colors[sname], width=1.6),
                showlegend=False,
            ),
            row=2,
            col=1,
        )

        if res.trades:
            r_vals = [max(-2.0, min(8.0, t.r_multiple)) for t in res.trades]
            fig.add_trace(
                go.Histogram(
                    x=r_vals,
                    name=labels[sname],
                    marker_color=colors[sname],
                    opacity=0.55,
                    nbinsx=35,
                    showlegend=False,
                ),
                row=3,
                col=1,
            )

    fig.update_layout(
        title="Nifty 200 Weekly Swing Screener — Backtest Comparison",
        template="plotly_white",
        height=1050,
        barmode="overlay",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    fig.update_yaxes(title_text="Equity (₹)", row=1, col=1)
    fig.update_yaxes(title_text="Drawdown (%)", row=2, col=1)
    fig.update_xaxes(title_text="R-Multiple (clipped [-2R, +8R])", row=3, col=1)
    fig.update_yaxes(title_text="Trade Count", row=3, col=1)

    fig.write_html(str(out_file), include_plotlyjs="cdn")
    return out_file


def write_scan_reports(
    scan_out: ScanOutput,
    output_dir: Optional[Path] = None,
) -> tuple[Path, Path]:
    """Write weekend watchlist to Markdown and CSV."""
    out_dir = output_dir or REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    date_tag = scan_out.scan_week.strftime("%Y-%m-%d")

    md_path = out_dir / f"weekly_scan_{date_tag}.md"
    csv_path = out_dir / f"weekly_scan_{date_tag}.csv"

    regime_str = "BULLISH (Above 20W EMA — Full Risk)" if scan_out.nifty_regime_bull else "CAUTIOUS / BEARISH (Below 20W EMA — Reduce/Pause Longs)"

    def _df_to_md(df: pd.DataFrame) -> str:
        if df.empty:
            return "_No stocks qualified this week._"
        cols = [
            "Symbol", "Sector", "Week_Close", "Stop_Loss", "Risk_%",
            "EMA10_Trail", "RSI14", "Vol_Ratio", "RS_13W_Excess_%",
            "Pct_52W_High", "Suggested_Qty",
        ]
        sub = df[[c for c in cols if c in df.columns]]
        header = "| " + " | ".join(sub.columns) + " |"
        sep = "| " + " | ".join(["---"] * len(sub.columns)) + " |"
        body = []
        for _, r in sub.iterrows():
            body.append("| " + " | ".join(str(r[c]) for c in sub.columns) + " |")
        return "\n".join([header, sep] + body)

    md_lines = [
        f"# Nifty 200 Weekly Swing Watchlist — Week Ending {date_tag}",
        "",
        f"- **Nifty 50 Close:** `{scan_out.nifty_close:,.2f}` | **20W EMA:** `{scan_out.nifty_ema20:,.2f}`",
        f"- **Market Regime:** **{regime_str}**",
        "",
        f"## 1. Top Picks — `v2_full_python` ({len(scan_out.v2_candidates)} stocks)",
        "_Chartink Core + Nifty 50 Regime + Positive 13W RS vs Nifty 50 + Volatility Guard (ranked by composite RS score):_",
        "",
        _df_to_md(scan_out.v2_candidates),
        "",
        f"## 2. Chartink-Parity Candidates — `v1_core_chartink` ({len(scan_out.v1_candidates)} stocks)",
        "_Matches the exported Chartink query 1:1 (includes candidates even if Nifty 50 regime is cautious or RS < 0):_",
        "",
        _df_to_md(scan_out.v1_candidates),
        "",
        f"## 3. Original Baseline Candidates — `baseline_original` ({len(scan_out.baseline_candidates)} stocks)",
        "_For comparison only (original unfiltered oscillator query):_",
        "",
        _df_to_md(scan_out.baseline_candidates),
        "",
    ]

    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    # Save v2 if non-empty, else v1, to CSV
    export_df = scan_out.v2_candidates if not scan_out.v2_candidates.empty else scan_out.v1_candidates
    export_df.to_csv(csv_path, index=False)

    return md_path, csv_path
