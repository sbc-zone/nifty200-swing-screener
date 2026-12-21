"""Weekly brief page: calm, minimal Nifty 200 swing cards with news & active positions."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from screener.backup import get_last_refresh_info
from screener.chartink_export import build_chartink_query
from screener.config import StrategyConfig
from screener.ui_cache import (
    build_stock_weekly_chart_df,
    get_cached_news_brief,
    load_constituents,
    load_local_ohlcv,
    refresh_live_data,
    run_cached_backtest,
    run_cached_scan,
)

TAG_BADGE_COLOR = {
    "Regulatory / FDA": "orange",
    "Earnings / Results": "blue",
    "Deal / Order / M&A": "green",
    "Brokerage / Rating": "violet",
    "Price / Volume Move": "primary",
    "General": "gray",
}


@st.dialog("Weekly setup", width="large", position="right")
def _stock_drawer(row_data: dict, include_partial_week: bool) -> None:
    symbol = str(row_data["Symbol"])
    st.subheader(f"{symbol} · {row_data.get('Sector', 'Nifty 200')}")

    with st.grid(2, min_column_width=130, gap="small"):
        st.metric("Close", f"₹{row_data['Week_Close']:,.1f}", border=True, height="stretch")
        st.metric(
            "Stop-loss",
            f"₹{row_data['Stop_Loss']:,.1f}",
            f"-{row_data['Risk_%']:.1f}% risk",
            delta_color="inverse",
            border=True,
            height="stretch",
        )
        st.metric("10W EMA trail", f"₹{row_data['EMA10_Trail']:,.1f}", border=True, height="stretch")
        st.metric("Suggested qty", f"{int(row_data['Suggested_Qty']):,}", border=True, height="stretch")

    feat = build_stock_weekly_chart_df(symbol, include_partial_week=include_partial_week, weeks=60)
    if not feat.empty:
        chart_df = (
            feat[["Close", "ema10", "sma40"]]
            .rename(columns={"ema10": "10W EMA", "sma40": "40W SMA"})
            .round(2)
            .reset_index()
        )
        chart_df.columns = ["Week", "Close", "10W EMA", "40W SMA"]
        chart_df["Week"] = pd.to_datetime(chart_df["Week"]).dt.strftime("%Y-%m-%d")

        st.echarts_chart(
            {
                "legend": {"top": 0},
                "grid": {"left": 50, "right": 12, "top": 34, "bottom": 26},
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": chart_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "scale": True},
                "dataZoom": [{"type": "inside"}],
                "series": [
                    {"type": "line", "name": "Close", "showSymbol": False, "encode": {"x": "Week", "y": "Close"}},
                    {"type": "line", "name": "10W EMA", "showSymbol": False, "encode": {"x": "Week", "y": "10W EMA"}},
                    {"type": "line", "name": "40W SMA", "showSymbol": False, "encode": {"x": "Week", "y": "40W SMA"}},
                ],
            },
            height=260,
            alt=f"{symbol} weekly close with 10-week EMA and 40-week SMA over the last 60 weeks",
        )

    risk_per_share = max(float(row_data["Week_Close"]) - float(row_data["Stop_Loss"]), 0.01)
    r1_target = float(row_data["Week_Close"]) + risk_per_share

    st.table(
        {
            "Entry": "Monday open (or > Friday high)",
            "Stop-loss": f"₹{row_data['Stop_Loss']:,.1f} ({row_data['Risk_%']:.1f}% risk)",
            "Trail exit": f"After ₹{r1_target:,.1f} (+1R), exit if Fri < 10W EMA",
            "13W RS": f"{row_data['RS_13W_Excess_%']:+.1f}% vs Nifty 50",
            "Sector rank": f"{row_data.get('Sector_RS_%', 0.0):.0f}th percentile",
        },
        border="horizontal",
        alt=f"Trade execution levels for {symbol}",
    )


@st.dialog("Chartink query", width="large")
def _chartink_dialog() -> None:
    cfg = StrategyConfig()
    st.caption("Nifty 200 ({57960}) weekly scan — run after Friday close.")
    st.code(build_chartink_query(cfg), language="text", wrap_lines=True)
    st.caption(
        "Overlay handled automatically here: Nifty 50 > 10W & 20W EMA, breadth ≥ 50%, "
        "top 50% sector (13W), stock RS ≥ Nifty 50, max 3 entries/week."
    )


def _render_pick_card(row: dict, company_name: str, idx: int, include_partial_week: bool) -> None:
    """Render one calm, self-contained editorial card for a shortlisted stock."""
    symbol = str(row["Symbol"])
    brief = get_cached_news_brief(symbol, company_name=company_name, allow_live=True)

    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            with st.container(gap=None):
                st.markdown(
                    f"### {symbol}  :green-badge[{row['RS_13W_Excess_%']:+.1f}% RS] "
                    f":gray-badge[{row.get('Sector', 'Nifty 200')}]"
                )
                st.caption(
                    f"Sector {row.get('Sector_RS_%', 0.0):.0f}th %ile · "
                    f"Vol {row.get('Vol_Ratio', 1.0):.1f}× avg · "
                    f"{row.get('Pct_52W_High', 0.0):.0f}% of 52W high"
                )
            with st.container(horizontal=True, horizontal_alignment="right", width="content"):
                if st.button("Chart", icon=":material/candlestick_chart:", key=f"pick_chart_{idx}_{symbol}"):
                    _stock_drawer(row, include_partial_week=include_partial_week)

        with st.grid(4, min_column_width=130, gap="small"):
            st.metric("Close", f"₹{row['Week_Close']:,.1f}", border=True, height="stretch")
            st.metric("Stop-loss", f"₹{row['Stop_Loss']:,.1f}", f"-{row['Risk_%']:.1f}%", delta_color="inverse", border=True, height="stretch")
            st.metric("10W EMA", f"₹{row['EMA10_Trail']:,.1f}", border=True, height="stretch")
            st.metric("Qty", f"{int(row['Suggested_Qty']):,}", border=True, height="stretch")

        items = brief.get("items", [])
        tags_md = " ".join(
            f":{TAG_BADGE_COLOR.get(t, 'gray')}-badge[{t}]" for t in brief.get("top_tags", ["General"])[:2]
        )
        st.markdown(f"**Critical news** {tags_md}")
        if items:
            lines = []
            for it in items:
                title = it.get("title", "")
                link = it.get("link", "")
                source = it.get("source", "News")
                age = it.get("age", "Recent")
                headline = f"[{title}]({link})" if link else title
                lines.append(f"- {headline} — *{source}, {age}*")
            st.markdown("\n".join(lines))
        else:
            st.caption(f"No major news catalysts found for {symbol} in the last 14 days.")


# Quiet editorial header
ohlcv = load_local_ohlcv()
refresh_info = get_last_refresh_info()

st.title("Weekly brief", anchor=False)
if refresh_info:
    st.caption(f"Nifty 200 swing desk · Updated {refresh_info['refreshed_at']} · Latest bar {refresh_info['latest_market_date']}")
else:
    st.caption("Nifty 200 weekly swing desk · Run after Friday market close")

with st.container(horizontal=True, vertical_alignment="center"):
    if st.button("Refresh", icon=":material/sync:", type="secondary", key="scanner_refresh_btn"):
        with st.spinner("Updating Nifty 200 prices..."):
            count = refresh_live_data(years=7)
        st.toast(f"Updated {count} symbols", icon=":material/check_circle:")
    with st.popover("Settings", icon=":material/tune:"):
        capital = st.number_input(
            "Capital (₹)",
            min_value=50_000.0,
            max_value=100_000_000.0,
            value=float(st.session_state.capital_inr),
            step=100_000.0,
            key="scanner_capital",
        )
        st.session_state.capital_inr = capital
        risk_pct = st.number_input(
            "Risk per trade (%)",
            min_value=0.25,
            max_value=5.0,
            value=float(st.session_state.risk_pct),
            step=0.25,
            key="scanner_risk_pct",
        )
        st.session_state.risk_pct = risk_pct
        include_partial = st.toggle(
            "Include in-progress week",
            value=False,
            key="scanner_include_partial",
        )
        check_earnings = st.toggle(
            "Live earnings check (network)",
            value=False,
            key="scanner_check_earnings",
        )
    if st.button("Chartink", icon=":material/code:", type="tertiary", key="scanner_ci_btn"):
        _chartink_dialog()

if not ohlcv:
    st.warning(
        "No cached data found. Tap **Refresh** above to download Nifty 200 prices.",
        title="Data cache empty",
        icon=":material/cloud_download:",
    )
    st.stop()

scan_out = run_cached_scan(
    capital=float(st.session_state.capital_inr),
    risk_pct=float(st.session_state.risk_pct),
    include_partial_week=bool(include_partial),
    check_earnings=bool(check_earnings),
)

# Calm 3-card status strip
market_ok = scan_out.nifty_regime_bull and (scan_out.breadth_pct >= StrategyConfig().min_breadth_pct)
skipped_help = (
    "Skipped: " + ", ".join(f"{s} ({r})" for s, r in scan_out.skipped_stocks)
    if scan_out.skipped_stocks
    else "All 200 Nifty 200 stocks evaluated."
)

with st.grid(3, min_column_width=160, gap="small"):
    st.metric(
        "Market posture",
        "Bullish" if market_ok else "Cautious",
        f"Nifty {scan_out.nifty_close:,.0f} · {scan_out.breadth_pct:.0f}% breadth",
        delta_color="off",
        help=f"Nifty 10W EMA: {scan_out.nifty_ema10:,.0f} | 20W EMA: {scan_out.nifty_ema20:,.0f}",
        border=True,
        height="stretch",
    )
    st.metric(
        "Shortlisted",
        f"{len(scan_out.v2_candidates)} pick" if len(scan_out.v2_candidates) == 1 else f"{len(scan_out.v2_candidates)} picks",
        f"{scan_out.scan_week.strftime('%d %b %Y')} · {scan_out.evaluated_count}/{scan_out.total_universe}",
        delta_color="off",
        help=skipped_help,
        border=True,
        height="stretch",
    )
    st.metric(
        "Risk budget",
        f"₹{st.session_state.capital_inr * (st.session_state.risk_pct / 100.0):,.0f}",
        f"{st.session_state.risk_pct:.2f}% of ₹{st.session_state.capital_inr/1e5:.1f}L · max 3/wk",
        delta_color="off",
        border=True,
        height="stretch",
    )

# Shortlisted pick cards (self-contained: price + levels + news brief)
picks = scan_out.v2_candidates.copy()
constituents = load_constituents()
sector_map = dict(zip(constituents["symbol"], constituents["industry"]))
company_map = dict(zip(constituents["symbol"], constituents["company"]))

st.subheader("This week's shortlist")
if picks.empty:
    with st.container(border=True):
        st.markdown("**No new setups this week.**")
        st.caption("Stay patient and manage active positions below.")
else:
    for idx_p, (_, p_row) in enumerate(picks.head(5).iterrows()):
        _render_pick_card(
            p_row.to_dict(),
            company_name=company_map.get(str(p_row["Symbol"]), str(p_row["Symbol"])),
            idx=idx_p,
            include_partial_week=bool(include_partial),
        )
    st.download_button(
        "Download shortlist CSV",
        data=picks.to_csv(index=False).encode("utf-8"),
        file_name=f"nifty200_picks_{scan_out.scan_week.strftime('%Y-%m-%d')}.csv",
        mime="text/csv",
        icon=":material/download:",
        type="tertiary",
        key="scanner_download_csv",
    )

# Active swing positions (minimal 5-column table)
bt_recent = run_cached_backtest(
    years=2,
    capital=float(st.session_state.capital_inr),
    risk_pct=float(st.session_state.risk_pct),
)
open_trades = [t for t in bt_recent.trades if t.exit_reason == "open_at_end"]
open_trades.sort(key=lambda t: t.signal_week, reverse=True)

st.subheader(f"Active positions ({len(open_trades)})")
st.caption("Open trades still riding above stop-loss and 10W EMA trail.")
if open_trades:
    open_df = pd.DataFrame(
        [
            {
                "Symbol": t.symbol,
                "Return_%": round(t.net_return_pct * 100.0, 1),
                "Entry": round(t.entry_price, 1),
                "Latest": round(t.exit_price, 1),
                "Triggered": t.signal_week.strftime("%d %b"),
                "Sector": sector_map.get(t.symbol, "Nifty 200"),
            }
            for t in open_trades
        ]
    )
    st.dataframe(
        open_df,
        hide_index=True,
        column_config={
            "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
            "Return_%": st.column_config.NumberColumn("Return", format="%+.1f%%"),
            "Entry": st.column_config.NumberColumn("Entry", format="₹%.1f"),
            "Latest": st.column_config.NumberColumn("Now", format="₹%.1f"),
        },
        alt="Currently open Nifty 200 weekly swing positions riding their 10-week EMA trail",
    )
else:
    st.caption("No active open positions right now.")
