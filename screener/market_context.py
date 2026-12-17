"""Cross-sectional Nifty 200 Breadth, Sector Relative Strength, and live Earnings Blackout Guard."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, Optional, Tuple

import pandas as pd
import yfinance as yf

from screener.config import StrategyConfig
from screener.data_loader import BENCHMARK_SYMBOL, resample_to_weekly
from screener.indicators import ema


@dataclass
class MarketContext:
    """Zero-look-ahead weekly market breadth and sector relative strength tables."""

    breadth_pct_above_ema20: pd.Series      # Index: W-FRI dates, values 0..100
    sector_rs_rank_df: pd.DataFrame         # Index: W-FRI dates, columns: NSE sector names, values 0..100
    sector_map: Dict[str, str]              # symbol -> NSE industry/sector


def compute_market_context(
    ohlcv_map: Dict[str, pd.DataFrame],
    constituents_df: Optional[pd.DataFrame] = None,
    bench_weekly: Optional[pd.DataFrame] = None,
    cfg: Optional[StrategyConfig] = None,
    include_partial_week: bool = False,
) -> MarketContext:
    """Compute weekly internal Nifty 200 breadth and sector 13W RS percentile ranks."""
    cfg = cfg or StrategyConfig()
    sector_map: Dict[str, str] = {}
    if constituents_df is not None and not constituents_df.empty and {"symbol", "industry"}.issubset(constituents_df.columns):
        sector_map = dict(zip(constituents_df["symbol"], constituents_df["industry"]))

    if bench_weekly is None or bench_weekly.empty:
        bench_daily = ohlcv_map.get(BENCHMARK_SYMBOL, pd.DataFrame())
        bench_weekly = resample_to_weekly(bench_daily, include_partial_week=include_partial_week)

    if bench_weekly.empty:
        return MarketContext(
            breadth_pct_above_ema20=pd.Series(dtype=float),
            sector_rs_rank_df=pd.DataFrame(),
            sector_map=sector_map,
        )

    above_ema20_cols: Dict[str, pd.Series] = {}
    ret13_cols: Dict[str, pd.Series] = {}

    for sym, daily_df in ohlcv_map.items():
        if sym == BENCHMARK_SYMBOL or daily_df is None or daily_df.empty:
            continue
        w = resample_to_weekly(daily_df, include_partial_week=include_partial_week)
        if len(w) < 25:
            continue
        c = w["Close"]
        e20 = ema(c, cfg.nifty_regime_ema_period)
        above_ema20_cols[sym] = (c > e20).astype(float)
        ret13_cols[sym] = c.pct_change(cfg.rs_lookback_weeks)

    if not above_ema20_cols:
        return MarketContext(
            breadth_pct_above_ema20=pd.Series(100.0, index=bench_weekly.index),
            sector_rs_rank_df=pd.DataFrame(index=bench_weekly.index),
            sector_map=sector_map,
        )

    breadth_df = pd.DataFrame(above_ema20_cols).reindex(bench_weekly.index)
    breadth_pct = (breadth_df.mean(axis=1) * 100.0).ffill().fillna(0.0)

    ret13_df = pd.DataFrame(ret13_cols).reindex(bench_weekly.index)
    sector_groups: Dict[str, list[str]] = {}
    for sym in ret13_df.columns:
        sec = sector_map.get(sym, "Unknown")
        sector_groups.setdefault(sec, []).append(sym)

    sec_medians = {sec: ret13_df[syms].median(axis=1) for sec, syms in sector_groups.items()}
    sec_med_df = pd.DataFrame(sec_medians, index=bench_weekly.index)
    sec_rank_df = (sec_med_df.rank(axis=1, pct=True) * 100.0).ffill().fillna(50.0)

    return MarketContext(
        breadth_pct_above_ema20=breadth_pct,
        sector_rs_rank_df=sec_rank_df,
        sector_map=sector_map,
    )


def check_earnings_blackout(
    symbol: str,
    blackout_days: int = 7,
    reference_date: Optional[date] = None,
) -> Tuple[bool, str]:
    """Check if an NSE stock has quarterly earnings scheduled within blackout_days.

    Gracefully returns (False, "Clear") if calendar data is unavailable or offline.
    """
    today = reference_date or date.today()
    cutoff = today + timedelta(days=blackout_days + 2)  # ~7 trading days buffer
    try:
        cal = yf.Ticker(f"{symbol}.NS").calendar
        if not cal:
            return False, "Clear"
        edates = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if not edates:
            return False, "Clear"
        if not isinstance(edates, (list, tuple)):
            edates = [edates]
        for dt_val in edates:
            if hasattr(dt_val, "date"):
                d = dt_val.date()
            else:
                d = pd.to_datetime(dt_val).date()
            if today <= d <= cutoff:
                return True, f"Earnings {d.strftime('%d %b')}"
        next_d = edates[0].date() if hasattr(edates[0], "date") else pd.to_datetime(edates[0]).date()
        if next_d > cutoff:
            return False, f"Next {next_d.strftime('%d %b')}"
    except Exception:
        return False, "Unavailable"
    return False, "Clear"
