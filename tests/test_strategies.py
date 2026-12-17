"""Unit tests for baseline_original, v1_core_chartink, and v2_full_python strategies."""

import numpy as np
import pandas as pd

from screener.config import StrategyConfig
from screener.strategies import (
    compute_weekly_features,
    signal_baseline_original,
    signal_v1_core_chartink,
    signal_v2_full_python,
)


def _make_synthetic_uptrend_pullback() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create 70 weekly bars in a realistic oscillating uptrend with a pullback and reversal bar."""
    idx = pd.date_range("2024-01-05", periods=70, freq="W-FRI")
    # Realistic wavy uptrend so RSI(14) oscillates around 55-65 instead of pinning at 100
    t = np.arange(66, dtype=float)
    base_trend = 100.0 + 1.2 * t + 4.5 * np.sin(t * 0.9)
    prices = base_trend.tolist()
    # 3-week controlled pullback, then strong reversal week
    peak = prices[-1]
    prices.extend([peak - 5.0, peak - 10.0, peak - 14.0, peak + 1.0])
    close = np.array(prices)
    open_ = np.roll(close, 1)
    open_[0] = close[0] - 1.0
    # Ensure final bar is strongly bullish
    open_[-1] = prices[-2] + 0.5
    low = np.minimum(open_, close) - 1.0
    high = np.maximum(open_, close) + 0.5
    volume = np.full(70, 1_000_000.0)
    volume[-1] = 1_800_000.0  # Strong volume surge on reversal

    stock_w = pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume},
        index=idx,
    )
    bench_close = np.linspace(20000.0, 22000.0, 70)
    bench_w = pd.DataFrame(
        {
            "Open": bench_close - 50,
            "High": bench_close + 100,
            "Low": bench_close - 100,
            "Close": bench_close,
            "Volume": 10_000_000.0,
        },
        index=idx,
    )
    return stock_w, bench_w


def test_baseline_exact_three_way_or_and_zone():
    idx = pd.date_range("2025-01-03", periods=3, freq="W-FRI")
    feat = pd.DataFrame(
        {
            "macd_9_3_5": [1.0, 1.5, 2.0],
            "macd_sig_9_3_5": [0.5, 1.0, 1.5],     # Already > signal
            "stoch_k_5_3": [30.0, 35.0, 42.0],
            "stoch_d_5_3": [25.0, 30.0, 38.0],     # Already > %D
            "rsi7": [35.0, 40.0, 46.0],
            "rsi7_sma10": [42.0, 42.0, 43.0],      # Crosses > SMA on bar 2!
        },
        index=idx,
    )
    sig = signal_baseline_original(feat)
    assert bool(sig.iloc[1]) is False
    assert bool(sig.iloc[2]) is True

    # If RSI(7) >= 50, baseline must reject
    feat.loc[idx[2], "rsi7"] = 51.0
    assert bool(signal_baseline_original(feat).iloc[2]) is False


def test_v1_rejects_downtrend_and_weak_candle():
    stock_w, bench_w = _make_synthetic_uptrend_pullback()
    feat = compute_weekly_features(stock_w, bench_w)

    # Confirm the engineered reversal bar fires v1_core_chartink
    sig = signal_v1_core_chartink(feat)
    assert bool(sig.iloc[-1]) is True

    # Break price action: make last candle close near its low (upper-wick rejection)
    bad_pa = stock_w.copy()
    bad_pa.iloc[-1, bad_pa.columns.get_loc("High")] = 195.0
    feat_bad_pa = compute_weekly_features(bad_pa, bench_w)
    assert bool(signal_v1_core_chartink(feat_bad_pa).iloc[-1]) is False

    # Break volume: drop last week's volume below 20W average
    bad_vol = stock_w.copy()
    bad_vol.iloc[-1, bad_vol.columns.get_loc("Volume")] = 500_000.0
    feat_bad_vol = compute_weekly_features(bad_vol, bench_w)
    assert bool(signal_v1_core_chartink(feat_bad_vol).iloc[-1]) is False


def test_v2_blocks_bearish_nifty_regime_breadth_and_sector_rs():
    stock_w, bench_w = _make_synthetic_uptrend_pullback()
    feat_bull = compute_weekly_features(stock_w, bench_w)
    assert bool(signal_v2_full_python(feat_bull).iloc[-1]) is True

    # Crash benchmark below 20W EMA on final week
    bear_bench = bench_w.copy()
    bear_bench.iloc[-1, bear_bench.columns.get_loc("Close")] = 18000.0
    feat_bear = compute_weekly_features(stock_w, bear_bench)
    assert bool(signal_v2_full_python(feat_bear).iloc[-1]) is False

    # Low internal Nifty 200 breadth (< 50%) must block v2
    low_breadth = pd.Series(40.0, index=stock_w.index)
    feat_low_b = compute_weekly_features(stock_w, bench_w, breadth_pct_series=low_breadth)
    assert bool(signal_v2_full_python(feat_low_b).iloc[-1]) is False

    # Weak sector RS (< 50%) must block v2
    weak_sec = pd.Series(30.0, index=stock_w.index)
    feat_weak_s = compute_weekly_features(stock_w, bench_w, sector_rs_series=weak_sec)
    assert bool(signal_v2_full_python(feat_weak_s).iloc[-1]) is False
