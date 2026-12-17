"""Unit tests for Chartink-matched indicator formulas and weekly resampling."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from screener.data_loader import resample_to_weekly
from screener.indicators import atr_wilder, ema, macd, relative_strength, rsi_wilder, slow_stochastic, sma


def test_sma_and_ema_basic():
    s = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    assert np.isnan(sma(s, 3).iloc[1])
    assert pytest.approx(sma(s, 3).iloc[2]) == 20.0
    assert pytest.approx(sma(s, 3).iloc[4]) == 40.0

    e = ema(s, 3)
    assert np.isnan(e.iloc[1])
    assert e.iloc[4] > sma(s, 3).iloc[4]  # EMA reacts faster in an uptrend


def test_rsi_wilder_bounds_and_monotonic():
    up = pd.Series(np.linspace(100.0, 200.0, 30))
    down = pd.Series(np.linspace(200.0, 100.0, 30))

    r_up = rsi_wilder(up, 7)
    r_down = rsi_wilder(down, 7)

    assert pytest.approx(r_up.iloc[-1], abs=1e-6) == 100.0
    assert pytest.approx(r_down.iloc[-1], abs=1e-6) == 0.0


def test_macd_chartink_param_order():
    # Chartink macd(9, 3, 5) = EMA(3) - EMA(9), signal = EMA(macd, 5)
    close = pd.Series(np.linspace(100.0, 150.0, 30))
    m_line, m_sig, m_hist = macd(close, slow=9, fast=3, signal=5)
    assert m_line.iloc[-1] > 0  # Fast(3) > Slow(9) in steady uptrend
    assert pytest.approx(m_hist.iloc[-1]) == m_line.iloc[-1] - m_sig.iloc[-1]


def test_slow_stochastic_range():
    idx = pd.date_range("2024-01-05", periods=20, freq="W-FRI")
    low = pd.Series(np.linspace(90.0, 110.0, 20), index=idx)
    high = low + 10.0
    close = high - 1.0  # Consistently closing near highs

    k, d = slow_stochastic(high, low, close, k_period=5, smooth=3)
    assert k.iloc[-1] > 80.0
    assert d.iloc[-1] > 80.0
    assert (k.dropna() >= 0.0).all() and (k.dropna() <= 100.0).all()


def test_atr_wilder_constant_range():
    n = 30
    high = pd.Series([105.0] * n)
    low = pd.Series([95.0] * n)
    close = pd.Series([100.0] * n)
    atr = atr_wilder(high, low, close, period=14)
    assert pytest.approx(atr.iloc[-1], abs=1e-6) == 10.0


def test_resample_to_weekly_drops_partial_week():
    # Mon Jan 1 to Wed Jan 10, 2024 (2nd week is partial relative to Jan 10)
    dates = pd.bdate_range("2024-01-01", "2024-01-10")
    daily = pd.DataFrame(
        {
            "Open": 100.0,
            "High": 110.0,
            "Low": 95.0,
            "Close": 105.0,
            "Volume": 1000.0,
        },
        index=dates,
    )
    w_closed = resample_to_weekly(daily, include_partial_week=False, reference_date=date(2024, 1, 10))
    w_partial = resample_to_weekly(daily, include_partial_week=True, reference_date=date(2024, 1, 10))

    assert len(w_closed) == 1
    assert len(w_partial) == 2
    assert w_closed.iloc[0]["Volume"] == 5000.0


def test_relative_strength_outperformance():
    idx = pd.date_range("2024-01-05", periods=20, freq="W-FRI")
    stock = pd.Series(np.linspace(100.0, 140.0, 20), index=idx)
    bench = pd.Series(np.linspace(100.0, 110.0, 20), index=idx)
    rs = relative_strength(stock, bench, lookback=13)
    assert rs["rs_excess_ret"].iloc[-1] > 0.10
    assert bool(rs["rs_above_sma10"].iloc[-1]) is True
