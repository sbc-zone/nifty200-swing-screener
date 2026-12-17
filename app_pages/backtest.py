"""Performance page: single-strategy backtest vs Nifty 50 and year-filterable trade log."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from screener.ui_cache import load_constituents, load_local_ohlcv, run_cached_backtest

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.title("Performance", anchor=False)
        st.caption("6-year Nifty 200 backtest vs Nifty 50 Buy & Hold (0.30% Indian delivery costs).")
    with st.container(horizontal=True, horizontal_alignment="right", width="content"):
        with st.popover("Backtest settings", icon=":material/tune:"):
            years = st.number_input("Years", min_value=2, max_value=7, value=6, step=1, key="bt_years")
            entry_mode = st.selectbox(
                "Entry mode",
                options=["monday_open", "breakout_prev_high"],
                format_func=lambda x: "Monday open" if x == "monday_open" else "Breakout > prev high",
                key="bt_entry_mode",
            )
            max_positions = st.number_input("Max open slots", min_value=3, max_value=15, value=8, step=1, key="bt_slots")
            max_per_wk = st.selectbox(
                "Max entries / week",
                options=[2, 3, 0],
                index=1,
                format_func=lambda x: "Unlimited" if x == 0 else str(x),
                key="bt_max_wk",
            )

ohlcv = load_local_ohlcv()
if not ohlcv:
    st.warning(
        "No cached data found. Open **Weekly scanner** and click **Refresh data** first.",
        title="Data cache empty",
        icon=":material/cloud_download:",
    )
    st.stop()

res = run_cached_backtest(
    years=int(years),
    capital=float(st.session_state.capital_inr),
    max_positions=int(max_positions),
    risk_pct=float(st.session_state.risk_pct),
    entry_mode=str(entry_mode),
    max_entries_per_week=int(max_per_wk),
)
m = res.metrics

# 4 clean KPI cards
with st.grid(4, gap="medium"):
    st.metric(
        "Strategy CAGR",
        f"{m['cagr_pct']:.2f}%",
        f"{m['cagr_pct'] - m['bench_cagr_pct']:+.2f}% vs Nifty 50 ({m['bench_cagr_pct']:.1f}%)",
        border=True,
        height="stretch",
    )
    st.metric(
        "Win rate",
        f"{m['win_rate_pct']:.1f}%",
        f"Avg win +{m['avg_win_pct']:.1f}% / loss {m['avg_loss_pct']:.1f}%",
        delta_color="off",
        border=True,
        height="stretch",
    )
    st.metric(
        "Profit factor",
        f"{m['profit_factor']:.2f}",
        f"Expectancy {m['expectancy_r']:+.2f}R ({int(m['total_signals'])} signals)",
        delta_color="off",
        border=True,
        height="stretch",
    )
    st.metric(
        "Max drawdown",
        f"{m['max_drawdown_pct']:.2f}%",
        f"Final equity ₹{m['final_equity']:,.0f}",
        delta_color="off",
        border=True,
        height="stretch",
    )

# Charts row: Equity Curve + Yearly Returns
c_eq, c_yr = st.columns([1.6, 1.0])

eq_df = pd.DataFrame(
    {
        "Strategy": res.equity_curve,
        "Nifty 50 B&H": res.benchmark_curve,
    }
).dropna().round(0).reset_index()
eq_df.columns = ["Date", "Strategy", "Nifty 50 B&H"]
eq_df["Date"] = pd.to_datetime(eq_df["Date"]).dt.strftime("%Y-%m-%d")

with c_eq:
    with st.container(border=True):
        st.subheader("Equity curve (₹)")
        st.echarts_chart(
            {
                "legend": {"top": 0},
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": eq_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "scale": True},
                "dataZoom": [{"type": "inside"}, {"type": "slider"}],
                "series": [
                    {"type": "line", "name": "Strategy", "showSymbol": False, "encode": {"x": "Date", "y": "Strategy"}},
                    {
                        "type": "line",
                        "name": "Nifty 50 B&H",
                        "showSymbol": False,
                        "lineStyle": {"type": "dashed"},
                        "encode": {"x": "Date", "y": "Nifty 50 B&H"},
                    },
                ],
            },
            height=340,
            alt="Strategy portfolio equity curve steadily outperforming Nifty 50 Buy and Hold",
        )

yr_df = pd.DataFrame(
    [
        {"Year": str(yr), "Return (%)": round(ret, 2)}
        for yr, ret in sorted(res.yearly_returns.items())
    ]
)

with c_yr:
    with st.container(border=True):
        st.subheader("Yearly returns (%)")
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": yr_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value"},
                "series": [{"type": "bar", "name": "Return (%)", "encode": {"x": "Year", "y": "Return (%)"}}],
            },
            height=340,
            alt="Calendar-year portfolio return percentages for the strategy",
        )

# Searchable, year-filterable trade log
constituents = load_constituents()
sector_map = dict(zip(constituents["symbol"], constituents["industry"]))

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("Shortlisted trades")
        avail_years = sorted({t.signal_week.year for t in res.trades}, reverse=True)
        year_opts = ["All"] + [str(y) for y in avail_years]
        selected_yr = st.segmented_control(
            "Filter year",
            options=year_opts[:5],
            default=str(avail_years[0]) if avail_years else "All",
            label_visibility="collapsed",
            key="bt_trade_year",
        )
        if selected_yr is None:
            selected_yr = "All"

    filtered = [
        t for t in res.trades if (selected_yr == "All" or str(t.signal_week.year) == selected_yr)
    ]
    filtered.sort(key=lambda t: (t.signal_week, -t.rank_score), reverse=True)

    if filtered:
        t_df = pd.DataFrame(
            [
                {
                    "Triggered": t.signal_week.strftime("%Y-%m-%d"),
                    "Symbol": t.symbol,
                    "Sector": sector_map.get(t.symbol, "Nifty 200"),
                    "Entry": round(t.entry_price, 2),
                    "Exit": round(t.exit_price, 2),
                    "Return_%": round(t.net_return_pct * 100.0, 2),
                    "R": round(t.r_multiple, 2),
                    "Weeks": t.weeks_held,
                    "Status": "OPEN" if t.exit_reason == "open_at_end" else t.exit_reason,
                }
                for t in filtered
            ]
        )
        st.dataframe(
            t_df,
            hide_index=True,
            height=360,
            column_config={
                "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                "Entry": st.column_config.NumberColumn("Entry", format="₹%.2f"),
                "Exit": st.column_config.NumberColumn("Exit / Latest", format="₹%.2f"),
                "Return_%": st.column_config.NumberColumn("Net %", format="%+.2f%%"),
                "R": st.column_config.NumberColumn("R", format="%+.2fR"),
            },
            alt=f"Historical shortlisted trades for {selected_yr}",
        )
    else:
        st.info("No trades in the selected year.", icon=":material/info:")
