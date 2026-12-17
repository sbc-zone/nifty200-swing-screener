"""Unit tests for dual-timeframe backtester (zero look-ahead, gap-down SL, trailing exit)."""

import numpy as np
import pandas as pd
import pytest

from screener.backtester import _simulate_single_trade
from screener.config import BacktestConfig


def _make_daily_and_feat(daily_prices: list[tuple[float, float, float, float]]) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    dates = pd.bdate_range("2025-01-06", periods=len(daily_prices))
    daily = pd.DataFrame(daily_prices, columns=["Open", "High", "Low", "Close"], index=dates)
    daily["Volume"] = 1_000_000.0

    sig_week = pd.Timestamp("2025-01-10")  # Friday of week 1
    w_idx = pd.date_range("2025-01-10", periods=4, freq="W-FRI")
    feat = pd.DataFrame(
        {
            "Open": [100.0, 105.0, 115.0, 108.0],
            "High": [106.0, 116.0, 120.0, 112.0],
            "Low": [98.0, 104.0, 108.0, 105.0],
            "Close": [105.0, 115.0, 109.0, 106.0],
            "atr14": [4.0, 4.0, 4.0, 4.0],
            "ema10": [100.0, 105.0, 112.0, 110.0],
            "rank_score": [0.5, 0.5, 0.5, 0.5],
        },
        index=w_idx,
    )
    return daily, feat, sig_week


def test_monday_open_entry_and_ema10_trail_exit():
    # Week 1 (Jan 6-10): signal week
    # Week 2 (Jan 13-17): enters Monday Jan 13 open at 105, rallies to 118 (> +1R, activates trail)
    # Week 3 (Jan 20-24): Friday Jan 24 closes at 109 < EMA10 (112) -> exits Monday Jan 27 open at 108
    prices = (
        [(100, 106, 98, 105)] * 5
        + [(105, 118, 104, 115)] * 5
        + [(115, 117, 108, 109)] * 5
        + [(108, 110, 106, 107)] * 5
    )
    daily, feat, sig_week = _make_daily_and_feat(prices)
    cfg = BacktestConfig(round_trip_cost_pct=0.003)

    trade = _simulate_single_trade("v1_core_chartink", "TEST", daily, feat, sig_week, cfg)
    assert trade is not None
    assert trade.entry_date == pd.Timestamp("2025-01-13")
    assert trade.entry_price == 105.0
    assert trade.exit_date == pd.Timestamp("2025-01-27")
    assert trade.exit_price == 108.0
    assert trade.exit_reason == "ema10_trail_exit"
    assert trade.net_return_pct < trade.gross_return_pct


def test_gap_down_stop_loss_fills_at_open():
    # Enters Monday Jan 13 at 105 (SL around 97). On Tuesday Jan 14, gaps down to Open=90!
    prices = (
        [(100, 106, 98, 105)] * 5
        + [(105, 106, 104, 105), (90, 92, 89, 91)]
        + [(91, 93, 90, 92)] * 8
    )
    daily, feat, sig_week = _make_daily_and_feat(prices)
    cfg = BacktestConfig(round_trip_cost_pct=0.0)

    trade = _simulate_single_trade("v1_core_chartink", "TEST", daily, feat, sig_week, cfg)
    assert trade is not None
    assert trade.exit_date == pd.Timestamp("2025-01-14")
    assert trade.exit_price == 90.0
    assert trade.exit_reason == "stop_loss_gap"
    assert pytest.approx(trade.gross_return_pct) == (90.0 - 105.0) / 105.0


def test_breakeven_stop_protects_after_1r():
    # Week 2 enters at 105, rallies to 118 (> +1R, SL=97 -> risk=8, +1R=113), stays above 110;
    # Week 3 opens at 114 and drops intraday to 102 -> exits cleanly at breakeven (105.0)
    prices = (
        [(100, 106, 98, 105)] * 5
        + [(105, 118, 104, 115)] + [(114, 118, 110, 115)] * 4
        + [(114, 115, 102, 103)] * 5
        + [(103, 104, 100, 101)] * 5
    )
    daily, feat, sig_week = _make_daily_and_feat(prices)
    cfg = BacktestConfig(round_trip_cost_pct=0.0, move_to_breakeven_at_r=1.0)

    trade = _simulate_single_trade("v1_core_chartink", "TEST", daily, feat, sig_week, cfg)
    assert trade is not None
    assert trade.exit_price == 105.0
    assert trade.exit_reason == "breakeven_stop"
    assert pytest.approx(trade.gross_return_pct) == 0.0
