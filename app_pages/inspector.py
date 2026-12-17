"""Stock check page: inspect any Nifty 200 stock's weekly chart and pass/fail rules."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from screener.config import StrategyConfig
from screener.strategies import signal_v2_full_python
from screener.ui_cache import build_stock_weekly_chart_df, load_constituents, load_local_ohlcv

st.title("Stock check", anchor=False)
st.caption("Pick any Nifty 200 stock to view its weekly trend and exact filter checklist.")

ohlcv = load_local_ohlcv()
constituents = load_constituents()
if not ohlcv:
    st.warning(
        "No cached data found. Open **Weekly scanner** and click **Refresh data** first.",
        title="Data cache empty",
        icon=":material/cloud_download:",
    )
    st.stop()

symbols = sorted([s for s in ohlcv.keys() if s != "^NSEI"])
sector_map = dict(zip(constituents["symbol"], constituents["industry"]))

with st.container(horizontal=True, vertical_alignment="bottom"):
    default_sym = "ZYDUSLIFE" if "ZYDUSLIFE" in symbols else ("MCX" if "MCX" in symbols else symbols[0])
    symbol = st.selectbox(
        "Nifty 200 stock",
        options=symbols,
        index=symbols.index(default_sym),
        key="inspector_symbol",
    )
    lookback_weeks = st.segmented_control(
        "Window",
        options=[52, 78, 104],
        default=78,
        format_func=lambda w: f"{w}W",
        key="inspector_weeks",
    )
    if lookback_weeks is None:
        lookback_weeks = 78

feat = build_stock_weekly_chart_df(symbol, include_partial_week=False, weeks=int(lookback_weeks))
if feat.empty or len(feat) < 5:
    st.error(f"Insufficient weekly history for {symbol}.")
    st.stop()

last = feat.iloc[-1]
prev = feat.iloc[-2]
cfg = StrategyConfig()
is_pass = bool(signal_v2_full_python(feat, cfg).iloc[-1])

# 3 clean summary KPIs
with st.grid(3, gap="medium"):
    st.metric(
        f"{symbol} close",
        f"₹{float(last['Close']):,.2f}",
        f"{((float(last['Close']) - float(prev['Close'])) / float(prev['Close'])) * 100:+.2f}% this week",
        border=True,
        height="stretch",
    )
    st.metric(
        "Strength",
        f"{float(last['rs_excess_ret']) * 100:+.1f}% 13W RS",
        f"{sector_map.get(symbol, 'Nifty 200')} ({float(last['sector_rs_pct']):.0f}th %ile)",
        delta_color="off",
        border=True,
        height="stretch",
    )
    st.metric(
        "Filter verdict",
        "PASS — Qualified" if is_pass else "WAIT — Not triggered",
        f"{float(last['pct_of_52w_high']) * 100:.1f}% of 52W high",
        delta_color="off",
        border=True,
        height="stretch",
    )

# Chart + Checklist side by side
c_chart, c_rules = st.columns([1.45, 1.0])

price_df = (
    feat[["Close", "ema10", "sma40"]]
    .rename(columns={"ema10": "10W EMA", "sma40": "40W SMA"})
    .round(2)
    .reset_index()
)
price_df.columns = ["Week", "Close", "10W EMA", "40W SMA"]
price_df["Week"] = pd.to_datetime(price_df["Week"]).dt.strftime("%Y-%m-%d")

with c_chart:
    with st.container(border=True):
        st.subheader(f"{symbol} weekly chart")
        st.echarts_chart(
            {
                "legend": {"top": 0},
                "tooltip": {"trigger": "axis"},
                "dataset": {"source": price_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "scale": True},
                "dataZoom": [{"type": "inside"}, {"type": "slider"}],
                "series": [
                    {"type": "line", "name": "Close", "showSymbol": False, "encode": {"x": "Week", "y": "Close"}},
                    {"type": "line", "name": "10W EMA", "showSymbol": False, "encode": {"x": "Week", "y": "10W EMA"}},
                    {"type": "line", "name": "40W SMA", "showSymbol": False, "encode": {"x": "Week", "y": "40W SMA"}},
                ],
            },
            height=420,
            alt=f"{symbol} weekly close alongside 10-week EMA and 40-week SMA",
        )

sma40_4w_ago = float(feat["sma40"].iloc[-5]) if len(feat) >= 5 and pd.notna(feat["sma40"].iloc[-5]) else float("nan")
ext_sma40_pct = (float(last["Close"]) / float(last["sma40"]) - 1.0) * 100.0
checks = [
    ("Above 40W SMA & <= +35%", (float(last["Close"]) > float(last["sma40"])) and (float(last["Close"]) <= float(last["sma40"]) * cfg.max_sma40_extension), f"{ext_sma40_pct:+.1f}%"),
    ("40W SMA rising (4W)", float(last["sma40"]) > sma40_4w_ago, f"₹{last['sma40']:.0f} vs ₹{sma40_4w_ago:.0f}"),
    ("Within 15% of 52W high", float(last["pct_of_52w_high"]) >= cfg.min_pct_of_52w_high, f"{last['pct_of_52w_high']*100:.1f}%"),
    ("RSI(14) pullback (prev < 62, 45–72)", (float(prev["rsi14"]) < cfg.rsi_prev_max) and (cfg.rsi_curr_min < float(last["rsi14"]) < cfg.rsi_curr_max), f"{prev['rsi14']:.0f} → {last['rsi14']:.0f}"),
    ("10W EMA pullback & reclaim", (float(last["Close"]) > float(last["ema10"])) and (float(prev["Low"]) <= float(prev["ema10"]) * cfg.pullback_ema_tolerance), f"₹{last['Close']:.0f} vs ₹{last['ema10']:.0f}"),
    ("Breakout > prior week high", float(last["Close"]) > float(prev["High"]), f"₹{last['Close']:.0f} vs ₹{prev['High']:.0f}"),
    ("Strong green candle (top 40%)", (float(last["Close"]) > float(last["Open"])) and (float(last["close_range_pos"]) >= cfg.min_close_range_pos), f"{last['close_range_pos']*100:.0f}% pos"),
    ("Volume >= 20W avg & > prev wk", (float(last["vol_ratio"]) >= cfg.min_vol_ratio) and (float(last["Volume"]) > float(prev["Volume"])), f"{last['vol_ratio']:.2f}x"),
    ("Weekly ATR(14) <= 9%", float(last["atr14_pct"]) <= cfg.max_atr_pct, f"{last['atr14_pct']*100:.1f}%"),
    ("Nifty 50 > 10W & 20W EMA", bool(last["nifty_regime_bull"]), "Bullish" if bool(last["nifty_regime_bull"]) else "Bearish"),
    ("Nifty 200 breadth >= 50%", float(last["breadth_pct"]) >= cfg.min_breadth_pct, f"{last['breadth_pct']:.0f}%"),
    ("Sector RS top 50% & Stock RS >= 0%", (float(last["sector_rs_pct"]) >= cfg.min_sector_rs_pct) and (float(last["rs_excess_ret"]) >= 0.0), f"{last['sector_rs_pct']:.0f}% | {last['rs_excess_ret']*100:+.1f}%"),
]
chk_df = pd.DataFrame(
    {
        "Rule": [r for r, _, _ in checks],
        "Status": ["PASS" if ok else "FAIL" for _, ok, _ in checks],
        "Value": [v for _, _, v in checks],
    }
)

with c_rules:
    with st.container(border=True):
        st.subheader("Filter checklist")
        st.dataframe(
            chk_df,
            hide_index=True,
            height=420,
            alt=f"Pass and fail status of each strategy filter for {symbol}",
        )
