"""Weekly swing strategies: Baseline (original Chartink), v1_core_chartink, and v2_full_python."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from screener.config import StrategyConfig
from screener.indicators import (
    atr_wilder,
    ema,
    macd,
    relative_strength,
    rsi_wilder,
    slow_stochastic,
    sma,
)


def compute_weekly_features(
    weekly_df: pd.DataFrame,
    bench_weekly_df: Optional[pd.DataFrame] = None,
    cfg: Optional[StrategyConfig] = None,
    breadth_pct_series: Optional[pd.Series] = None,
    sector_rs_series: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """Attach all technical indicators and diagnostic features to a weekly OHLCV DataFrame."""
    cfg = cfg or StrategyConfig()
    df = weekly_df.copy()

    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    open_ = df["Open"]
    volume = df["Volume"]

    # Baseline indicators (exact Chartink parameters)
    macd_l, macd_s, macd_h = macd(close, slow=9, fast=3, signal=5)
    stoch_k, stoch_d = slow_stochastic(high, low, close, k_period=5, smooth=3)
    rsi7 = rsi_wilder(close, cfg.rsi_fast_period)
    rsi7_sma10 = sma(rsi7, cfg.rsi_fast_sma_period)

    df["macd_9_3_5"] = macd_l
    df["macd_sig_9_3_5"] = macd_s
    df["macd_hist_9_3_5"] = macd_h
    df["stoch_k_5_3"] = stoch_k
    df["stoch_d_5_3"] = stoch_d
    df["rsi7"] = rsi7
    df["rsi7_sma10"] = rsi7_sma10

    # Multi-pillar uptrend pullback indicators (100% Chartink-compatible)
    df["sma40"] = sma(close, cfg.trend_sma_period)
    df["ema10"] = ema(close, 10)
    df["ema20"] = ema(close, 20)
    df["high_52w"] = high.rolling(cfg.high_52w_lookback, min_periods=cfg.high_52w_lookback).max()
    df["pct_of_52w_high"] = close / df["high_52w"].replace(0.0, np.nan)

    df["rsi14"] = rsi_wilder(close, cfg.rsi_trend_period)
    df["atr14"] = atr_wilder(high, low, close, cfg.atr_period)
    df["atr14_pct"] = df["atr14"] / close.replace(0.0, np.nan)

    hl_range = (high - low).replace(0.0, np.nan)
    df["close_range_pos"] = (close - low) / hl_range
    df["vol_sma20"] = sma(volume, cfg.vol_sma_period)
    df["vol_ratio"] = volume / df["vol_sma20"].replace(0.0, np.nan)

    # Benchmark / Relative Strength / Regime features (Python overlay)
    if bench_weekly_df is not None and not bench_weekly_df.empty:
        bench_close = bench_weekly_df["Close"]
        bench_ema10 = ema(bench_close, cfg.nifty_regime_fast_ema_period)
        bench_ema20 = ema(bench_close, cfg.nifty_regime_ema_period)
        regime = ((bench_close > bench_ema10) & (bench_close > bench_ema20)).reindex(df.index).ffill().fillna(False)
        df["nifty_regime_bull"] = regime.astype(bool)

        rs_df = relative_strength(close, bench_close, lookback=cfg.rs_lookback_weeks)
        for col in rs_df.columns:
            df[col] = rs_df[col]
    else:
        df["nifty_regime_bull"] = True
        df["rs_ratio"] = np.nan
        df["rs_above_sma10"] = True
        df["rs_excess_ret"] = 0.0
        df["stock_ret"] = close.pct_change(cfg.rs_lookback_weeks)
        df["bench_ret"] = 0.0

    # Internal Nifty 200 Breadth & Sector RS (Python overlay; default 100.0 for isolated single-stock tests)
    if breadth_pct_series is not None and not breadth_pct_series.empty:
        df["breadth_pct"] = breadth_pct_series.reindex(df.index).ffill().fillna(0.0)
    else:
        df["breadth_pct"] = 100.0

    if sector_rs_series is not None and not sector_rs_series.empty:
        df["sector_rs_pct"] = sector_rs_series.reindex(df.index).ffill().fillna(0.0)
    else:
        df["sector_rs_pct"] = 100.0

    # Composite ranking score for selecting top leaders when multiple signals fire
    rs_component = df["rs_excess_ret"].fillna(0.0).clip(-0.30, 0.50)
    sec_component = (df["sector_rs_pct"].fillna(50.0) - 50.0) / 100.0
    vol_component = (df["vol_ratio"].fillna(1.0).clip(0.5, 3.0) - 1.0) / 2.0
    pa_component = df["close_range_pos"].fillna(0.5).clip(0.0, 1.0)
    df["rank_score"] = (0.50 * rs_component) + (0.20 * sec_component) + (0.15 * vol_component) + (0.15 * pa_component)

    return df


def signal_baseline_original(feat_df: pd.DataFrame) -> pd.Series:
    """Exact replica of the user's original Chartink Nifty 200 query.

    All 3 fast weekly oscillators are currently bullish AND at least one crossed over
    this week (<= 1 week ago), while Weekly RSI(7) < 50 and Slow Stoch %K(5,3) < 50.
    """
    c_macd = feat_df["macd_9_3_5"] > feat_df["macd_sig_9_3_5"]
    c_stoch = feat_df["stoch_k_5_3"] > feat_df["stoch_d_5_3"]
    c_rsi = feat_df["rsi7"] > feat_df["rsi7_sma10"]

    x_macd = c_macd & (feat_df["macd_9_3_5"].shift(1) <= feat_df["macd_sig_9_3_5"].shift(1))
    x_stoch = c_stoch & (feat_df["stoch_k_5_3"].shift(1) <= feat_df["stoch_d_5_3"].shift(1))
    x_rsi = c_rsi & (feat_df["rsi7"].shift(1) <= feat_df["rsi7_sma10"].shift(1))

    all_bullish = c_macd & c_stoch & c_rsi
    fresh_cross = x_macd | x_stoch | x_rsi
    zone = (feat_df["rsi7"] < 50.0) & (feat_df["stoch_k_5_3"] < 50.0)

    return (all_bullish & fresh_cross & zone).fillna(False)


def signal_v1_core_chartink(
    feat_df: pd.DataFrame,
    cfg: Optional[StrategyConfig] = None,
) -> pd.Series:
    """100% Chartink-compatible 4-pillar uptrend pullback + price-structure breakout strategy."""
    cfg = cfg or StrategyConfig()
    close = feat_df["Close"]
    open_ = feat_df["Open"]
    high = feat_df["High"]
    low = feat_df["Low"]
    volume = feat_df["Volume"]

    # Pillar 1: Primary Uptrend (Stage 2, near 52W highs, not parabolic/over-extended)
    trend_ok = (
        (close > feat_df["sma40"])
        & (close <= feat_df["sma40"] * cfg.max_sma40_extension)
        & (feat_df["sma40"] > feat_df["sma40"].shift(cfg.trend_slope_lookback))
        & (feat_df["pct_of_52w_high"] >= cfg.min_pct_of_52w_high)
    )

    # Pillar 2: Controlled Pullback / Tight Base + Price-Structure Reclaim
    pullback_ok = (
        (feat_df["rsi14"].shift(1) < cfg.rsi_prev_max)
        & (feat_df["rsi14"] > cfg.rsi_curr_min)
        & (feat_df["rsi14"] < cfg.rsi_curr_max)
    )
    struct_ok = (close > feat_df["ema10"]) & (
        low.shift(1) <= feat_df["ema10"].shift(1) * cfg.pullback_ema_tolerance
    )
    if cfg.require_breakout_prev_high:
        struct_ok = struct_ok & (close > high.shift(1))

    # Pillar 3: Price Action Confirmation
    pa_ok = feat_df["close_range_pos"] >= cfg.min_close_range_pos
    if cfg.require_green_candle:
        pa_ok = pa_ok & (close > open_)
    if cfg.require_higher_close:
        pa_ok = pa_ok & (close > close.shift(1))

    # Pillar 4: Volume Expansion Over Pullback Week & Volatility Guard (Chartink-native)
    vol_ok = (feat_df["vol_ratio"] >= cfg.min_vol_ratio) & (feat_df["atr14_pct"] <= cfg.max_atr_pct)
    if cfg.require_vol_gt_prev_vol:
        vol_ok = vol_ok & (volume > volume.shift(1))

    return (trend_ok & pullback_ok & struct_ok & pa_ok & vol_ok).fillna(False)


def signal_v2_full_python(
    feat_df: pd.DataFrame,
    cfg: Optional[StrategyConfig] = None,
) -> pd.Series:
    """v1_core_chartink + Nifty 200 Internal Breadth + Nifty Dual-EMA + Sector RS + Stock 13W RS."""
    cfg = cfg or StrategyConfig()
    base_v1 = signal_v1_core_chartink(feat_df, cfg=cfg)

    regime_ok = feat_df["nifty_regime_bull"].astype(bool) & (feat_df["breadth_pct"] >= cfg.min_breadth_pct)
    sector_ok = feat_df["sector_rs_pct"] >= cfg.min_sector_rs_pct
    rs_ok = feat_df["rs_excess_ret"] >= cfg.min_rs_excess_pct

    return (base_v1 & regime_ok & sector_ok & rs_ok).fillna(False)


STRATEGY_REGISTRY = {
    "baseline_original": signal_baseline_original,
    "v1_core_chartink": signal_v1_core_chartink,
    "v2_full_python": signal_v2_full_python,
}
