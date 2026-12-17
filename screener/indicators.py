"""Chartink-matched technical indicator calculations in pure pandas/numpy."""

from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd


def sma(series: pd.Series, period: int) -> pd.Series:
    """Simple Moving Average."""
    return series.rolling(window=period, min_periods=period).mean()


def ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential Moving Average (standard span-based EMA matching Chartink)."""
    return series.ewm(span=period, adjust=False, min_periods=period).mean()


def rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI (RMA smoothing, alpha = 1/period), matching Chartink & TradingView."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where avg_loss == 0 and avg_gain > 0 -> RSI = 100; both 0 -> RSI = 50
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))
    return rsi


def macd(
    close: pd.Series,
    slow: int = 26,
    fast: int = 12,
    signal: int = 9,
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """MACD matching Chartink's parameter order: macd(slow, fast, signal).

    Example: Chartink `macd line(9, 3, 5)` -> EMA(3) - EMA(9), signal = EMA(macd, 5).
    """
    fast_ema = ema(close, fast)
    slow_ema = ema(close, slow)
    macd_line = fast_ema - slow_ema
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def slow_stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    k_period: int = 5,
    smooth: int = 3,
) -> Tuple[pd.Series, pd.Series]:
    """Slow Stochastic matching Chartink's `slow stochastic %k(k_period, smooth)`.

    Fast %K = 100 * (Close - LowestLow(k_period)) / (HighestHigh(k_period) - LowestLow(k_period))
    Slow %K = SMA(Fast %K, smooth)
    Slow %D = SMA(Slow %K, smooth)
    """
    lowest_low = low.rolling(window=k_period, min_periods=k_period).min()
    highest_high = high.rolling(window=k_period, min_periods=k_period).max()
    denom = (highest_high - lowest_low).replace(0.0, np.nan)
    fast_k = 100.0 * (close - lowest_low) / denom
    fast_k = fast_k.fillna(50.0).where(lowest_low.notna(), np.nan)

    slow_k = sma(fast_k, smooth)
    slow_d = sma(slow_k, smooth)
    return slow_k, slow_d


def atr_wilder(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14,
) -> pd.Series:
    """Wilder's Average True Range."""
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def relative_strength(
    close: pd.Series,
    bench_close: pd.Series,
    lookback: int = 13,
) -> pd.DataFrame:
    """Compute Relative Strength metrics vs Nifty 50 benchmark on aligned weekly index."""
    aligned_bench = bench_close.reindex(close.index).ffill()
    rs_ratio = close / aligned_bench
    rs_sma10 = sma(rs_ratio, 10)

    stock_ret = close.pct_change(lookback)
    bench_ret = aligned_bench.pct_change(lookback)
    rs_excess_ret = stock_ret - bench_ret

    return pd.DataFrame(
        {
            "rs_ratio": rs_ratio,
            "rs_above_sma10": rs_ratio > rs_sma10,
            "rs_excess_ret": rs_excess_ret,
            "stock_ret": stock_ret,
            "bench_ret": bench_ret,
        },
        index=close.index,
    )
