"""Weekly scanner page: mobile-friendly weekend Nifty 200 swing workflow."""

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


def _render_news_brief(symbol: str, company_name: str) -> None:
    """Render a compact, mobile-friendly critical news brief for one shortlisted stock."""
    brief = get_cached_news_brief(symbol, company_name=company_name, allow_live=True)
    tags_md = " ".join(
        f":{TAG_BADGE_COLOR.get(tag, 'gray')}-badge[{tag}]" for tag in brief.get("top_tags", ["General"])[:3]
    )
    st.markdown(f"**{symbol}** {tags_md}")
    st.caption(brief.get("summary", ""))
    items = brief.get("items", [])
    if items:
        bullets = []
        for it in items:
            tag = it.get("tag", "General")
            title = it.get("title", "")
            source = it.get("source", "News")
            age = it.get("age", "Recent")
            link = it.get("link", "")
            headline_md = f"[{title}]({link})" if link else title
            bullets.append(f"- **{tag}:** {headline_md} — *{source}, {age}*")
        st.markdown("\n".join(bullets))


@st.dialog("Stock setup", width="large", position="right")
def _stock_drawer(row_data: dict, include_partial_week: bool) -> None:
    symbol = str(row_data["Symbol"])
    st.subheader(f"{symbol} — {row_data.get('Sector', 'Nifty 200')}")

    with st.grid(2, min_column_width=130, gap="small"):
        st.metric("Close", f"₹{row_data['Week_Close']:,.2f}", border=True, height="stretch")
        st.metric(
            "Stop-loss",
            f"₹{row_data['Stop_Loss']:,.2f}",
            f"-{row_data['Risk_%']:.1f}% risk",
            delta_color="inverse",
            border=True,
            height="stretch",
        )
        st.metric("10W EMA", f"₹{row_data['EMA10_Trail']:,.2f}", border=True, height="stretch")
        st.metric("Qty", f"{int(row_data['Suggested_Qty']):,}", border=True, height="stretch")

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
                "grid": {"left": 52, "right": 14, "top": 34, "bottom": 26},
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
            "Stop-loss": f"₹{row_data['Stop_Loss']:,.2f} ({row_data['Risk_%']:.1f}% risk)",
            "Trail exit": f"After ₹{r1_target:,.2f} (+1R), exit if Fri < 10W EMA",
            "13W RS": f"{row_data['RS_13W_Excess_%']:+.1f}% vs Nifty 50",
            "Sector RS": f"{row_data.get('Sector_RS_%', 0.0):.0f}th percentile",
            "Earnings": str(row_data.get("Earnings", "Not checked")),
        },
        border="horizontal",
        alt=f"Trade plan and levels for {symbol}",
    )


@st.dialog("Chartink query (Nifty 200)", width="large")
def _chartink_dialog() -> None:
    cfg = StrategyConfig()
    st.caption("Weekly Nifty 200 ({57960}) query — run after Friday close.")
    st.code(build_chartink_query(cfg), language="text", wrap_lines=True)
    st.markdown(
        "**Overlay rules (automatic in this app):**\n"
        "- Nifty 50 > 10W & 20W EMA, and ≥ 50% of Nifty 200 > 20W EMA\n"
        "- Top 50% NSE sector (13W) & stock 13W RS ≥ Nifty 50\n"
        "- Max 3 new entries per week"
    )


# Mobile-friendly stacked header + wrap-friendly action bar
refresh_info = get_last_refresh_info()
refresh_note = (
    f"Backup: {refresh_info['refreshed_at']} · Latest bar: {refresh_info['latest_market_date']}"
    if refresh_info
    else "Nifty 200 weekly swing screener — run after Friday close."
)
st.title("Weekly scanner", anchor=False)
st.caption(refresh_note)

with st.container(horizontal=True, vertical_alignment="center"):
    if st.button("Refresh", icon=":material/sync:", type="primary", key="scanner_refresh_btn"):
        with st.spinner("Updating Nifty 200 prices..."):
            count = refresh_live_data(years=7)
        st.success(f"Updated {count} symbols.", icon=":material/check_circle:")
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
            help="Off by default for instant startup from backup. Enable to query live Yahoo Finance earnings dates.",
        )
    if st.button("Chartink", icon=":material/code:", type="secondary", key="scanner_ci_btn"):
        _chartink_dialog()

ohlcv = load_local_ohlcv()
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

# Responsive KPI cards (2-col on mobile, 3-col on desktop)
market_ok = scan_out.nifty_regime_bull and (scan_out.breadth_pct >= StrategyConfig().min_breadth_pct)
status_text = "Bullish" if market_ok else "Cautious"
skipped_help = (
    "Skipped: " + ", ".join(f"{s} ({r})" for s, r in scan_out.skipped_stocks)
    if scan_out.skipped_stocks
    else "All 200 Nifty 200 stocks evaluated."
)

with st.grid(3, min_column_width=160, gap="small"):
    st.metric(
        "Market",
        status_text,
        f"Nifty {scan_out.nifty_close:,.0f} · {scan_out.breadth_pct:.0f}% breadth",
        delta_color="off",
        help=f"Nifty 50 10W EMA: {scan_out.nifty_ema10:,.0f} | 20W EMA: {scan_out.nifty_ema20:,.0f} | Needs > both EMAs & Breadth >= 50%.",
        border=True,
        height="stretch",
    )
    st.metric(
        "This week",
        f"{len(scan_out.v2_candidates)} picks",
        f"{scan_out.scan_week.strftime('%d %b %Y')} ({scan_out.evaluated_count}/{scan_out.total_universe})",
        delta_color="off",
        help=skipped_help,
        border=True,
        height="stretch",
    )
    st.metric(
        "Sizing",
        f"₹{st.session_state.capital_inr:,.0f}",
        f"{st.session_state.risk_pct:.2f}% risk · Max 3/wk",
        delta_color="off",
        border=True,
        height="stretch",
    )

# This week's watchlist (key columns first for mobile)
picks = scan_out.v2_candidates.copy()
constituents = load_constituents()
sector_map = dict(zip(constituents["symbol"], constituents["industry"]))
company_map = dict(zip(constituents["symbol"], constituents["company"]))

with st.container(border=True):
    st.subheader("This week's picks")

    if picks.empty:
        st.info(
            "No new setups qualified this week. Check active swing positions below.",
            title="No new picks this week",
            icon=":material/info:",
        )
    else:
        display_df = picks[
            [
                "Symbol",
                "Week_Close",
                "Stop_Loss",
                "Risk_%",
                "Suggested_Qty",
                "EMA10_Trail",
                "RS_13W_Excess_%",
                "Sector_RS_%",
                "Sector",
            ]
        ].copy()
        display_df.insert(0, "Chart", ":material/candlestick_chart: View")

        st.dataframe(
            display_df,
            hide_index=True,
            column_config={
                "Chart": st.column_config.ButtonColumn("Chart", key="scanner_inspect_btn", type="secondary"),
                "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                "Week_Close": st.column_config.NumberColumn("Close", format="₹%.1f"),
                "Stop_Loss": st.column_config.NumberColumn("SL", format="₹%.1f"),
                "Risk_%": st.column_config.NumberColumn("Risk", format="%.1f%%"),
                "Suggested_Qty": st.column_config.NumberColumn("Qty", format="%d"),
                "EMA10_Trail": st.column_config.NumberColumn("10W EMA", format="₹%.1f"),
                "RS_13W_Excess_%": st.column_config.NumberColumn("13W RS", format="%+.1f%%"),
                "Sector_RS_%": st.column_config.NumberColumn("Sec %ile", format="%.0f%%"),
            },
            alt="Ranked Nifty 200 weekly swing picks for the latest completed week",
        )

        st.download_button(
            "Export picks CSV",
            data=picks.to_csv(index=False).encode("utf-8"),
            file_name=f"nifty200_picks_{scan_out.scan_week.strftime('%Y-%m-%d')}.csv",
            mime="text/csv",
            icon=":material/download:",
            key="scanner_download_csv",
        )

        click_state = st.session_state.get("scanner_inspect_btn")
        if click_state is not None:
            row_idx = int(click_state["row"])
            if 0 <= row_idx < len(picks):
                _stock_drawer(picks.iloc[row_idx].to_dict(), include_partial_week=bool(include_partial))

# Critical news brief for this week's shortlisted picks
if not picks.empty:
    with st.container(border=True):
        st.subheader("Critical news brief")
        st.caption("Recent 14-day catalysts (FDA/regulatory, earnings, deals, ratings) for shortlisted picks.")
        for idx_n, sym_n in enumerate(picks["Symbol"].tolist()[:5]):
            if idx_n > 0:
                st.divider()
            _render_news_brief(sym_n, company_map.get(sym_n, sym_n))

# Active open swing positions (key numbers first for mobile)
bt_recent = run_cached_backtest(
    years=2,
    capital=float(st.session_state.capital_inr),
    risk_pct=float(st.session_state.risk_pct),
)
open_trades = [t for t in bt_recent.trades if t.exit_reason == "open_at_end"]
open_trades.sort(key=lambda t: t.signal_week, reverse=True)

with st.container(border=True):
    st.subheader(f"Active positions ({len(open_trades)})")
    st.caption("Open signals still above stop-loss and 10W EMA trail.")
    if open_trades:
        open_df = pd.DataFrame(
            [
                {
                    "Symbol": t.symbol,
                    "Return_%": round(t.net_return_pct * 100.0, 1),
                    "Entry": round(t.entry_price, 1),
                    "Latest": round(t.exit_price, 1),
                    "R": round(t.r_multiple, 2),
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
                "R": st.column_config.NumberColumn("R", format="%+.2fR"),
            },
            alt="Currently open Nifty 200 weekly swing trades riding their 10-week EMA trail",
        )
    else:
        st.info("No active open positions right now.", icon=":material/info:")
