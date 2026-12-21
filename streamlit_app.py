"""Streamlit entrypoint for the Nifty 200 Weekly Swing Screener."""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    layout="centered",
    page_icon=":material/candlestick_chart:",
)

# Shared session state defaults
if "capital_inr" not in st.session_state:
    st.session_state.capital_inr = 1_000_000.0
if "risk_pct" not in st.session_state:
    st.session_state.risk_pct = 1.5

pages = [
    st.Page(
        "app_pages/scanner.py",
        title="Weekly brief",
        icon=":material/radar:",
        default=True,
        help="This week's Nifty 200 swing picks, critical news brief, market status, and active positions.",
    ),
    st.Page(
        "app_pages/backtest.py",
        title="Track record",
        icon=":material/monitoring:",
        help="6-year strategy equity curve vs Nifty 50, yearly returns, and shortlisted history.",
    ),
    st.Page(
        "app_pages/inspector.py",
        title="Stock check",
        icon=":material/candlestick_chart:",
        help="Inspect any Nifty 200 stock's weekly chart and 12-rule checklist.",
    ),
]

page = st.navigation(pages, position="top")
page.run()
