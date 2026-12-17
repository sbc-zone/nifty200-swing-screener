"""Weekend live scanner generating actionable Nifty 200 swing watchlists."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np
import pandas as pd

from screener.backtester import _compute_initial_stop
from screener.config import BacktestConfig
from screener.data_loader import BENCHMARK_SYMBOL, resample_to_weekly
from screener.indicators import ema
from screener.market_context import check_earnings_blackout, compute_market_context
from screener.strategies import (
    compute_weekly_features,
    signal_baseline_original,
    signal_v1_core_chartink,
    signal_v2_full_python,
)


@dataclass
class ScanOutput:
    scan_week: pd.Timestamp
    nifty_close: float
    nifty_ema20: float
    nifty_regime_bull: bool
    v2_candidates: pd.DataFrame
    v1_candidates: pd.DataFrame
    baseline_candidates: pd.DataFrame
    nifty_ema10: float = 0.0
    breadth_pct: float = 0.0
    total_universe: int = 0
    evaluated_count: int = 0
    skipped_stocks: list[tuple[str, str]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.skipped_stocks is None:
            self.skipped_stocks = []


def run_weekly_scan(
    ohlcv_map: Dict[str, pd.DataFrame],
    constituents_df: pd.DataFrame,
    cfg: Optional[BacktestConfig] = None,
    include_partial_week: bool = False,
    check_earnings: bool = True,
    skip_earnings_blackout: bool = False,
) -> ScanOutput:
    """Scan Nifty 200 for the latest weekly bar and rank actionable swing candidates."""
    cfg = cfg or BacktestConfig()
    sector_map = dict(zip(constituents_df["symbol"], constituents_df["industry"]))
    min_weeks_needed = max(cfg.strategy.high_52w_lookback, cfg.strategy.trend_sma_period + cfg.strategy.trend_slope_lookback)

    bench_daily = ohlcv_map.get(BENCHMARK_SYMBOL, pd.DataFrame())
    bench_weekly = resample_to_weekly(bench_daily, include_partial_week=include_partial_week)
    if bench_weekly.empty:
        raise RuntimeError("Nifty 50 (^NSEI) benchmark data is missing.")

    market_ctx = compute_market_context(
        ohlcv_map,
        constituents_df=constituents_df,
        bench_weekly=bench_weekly,
        cfg=cfg.strategy,
        include_partial_week=include_partial_week,
    )

    scan_week = bench_weekly.index[-1]
    bench_ema10 = ema(bench_weekly["Close"], cfg.strategy.nifty_regime_fast_ema_period)
    bench_ema20 = ema(bench_weekly["Close"], cfg.strategy.nifty_regime_ema_period)
    nifty_close = float(bench_weekly["Close"].iloc[-1])
    nifty_ema10_val = float(bench_ema10.iloc[-1])
    nifty_ema20_val = float(bench_ema20.iloc[-1])
    latest_breadth = float(market_ctx.breadth_pct_above_ema20.iloc[-1]) if not market_ctx.breadth_pct_above_ema20.empty else 0.0
    nifty_regime_bull = bool(
        (nifty_close > nifty_ema10_val)
        and (nifty_close > nifty_ema20_val)
        and (latest_breadth >= cfg.strategy.min_breadth_pct)
    )

    rows_v2 = []
    rows_v1 = []
    rows_base = []
    evaluated_count = 0
    skipped_stocks: list[tuple[str, str]] = []

    universe_symbols = list(constituents_df["symbol"])
    for sym in universe_symbols:
        daily_df = ohlcv_map.get(sym)
        if daily_df is None or daily_df.empty:
            skipped_stocks.append((sym, "No OHLCV data"))
            continue

        weekly_df = resample_to_weekly(daily_df, include_partial_week=include_partial_week)
        if len(weekly_df) < min_weeks_needed:
            skipped_stocks.append((sym, f"Only {len(weekly_df)}W history (< {min_weeks_needed}W required)"))
            continue

        # Ensure stock has data for the latest scan week
        if weekly_df.index[-1] < scan_week - pd.Timedelta(days=7):
            skipped_stocks.append((sym, f"Stale data (last week {weekly_df.index[-1].date()})"))
            continue

        evaluated_count += 1

        sec_name = sector_map.get(sym, "Unknown")
        sec_series = (
            market_ctx.sector_rs_rank_df[sec_name]
            if (not market_ctx.sector_rs_rank_df.empty and sec_name in market_ctx.sector_rs_rank_df.columns)
            else None
        )
        feat_df = compute_weekly_features(
            weekly_df,
            bench_weekly,
            cfg=cfg.strategy,
            breadth_pct_series=market_ctx.breadth_pct_above_ema20,
            sector_rs_series=sec_series,
        )
        sig_base = bool(signal_baseline_original(feat_df).iloc[-1])
        sig_v1 = bool(signal_v1_core_chartink(feat_df, cfg=cfg.strategy).iloc[-1])
        sig_v2 = bool(signal_v2_full_python(feat_df, cfg=cfg.strategy).iloc[-1])

        if not (sig_base or sig_v1 or sig_v2):
            continue

        is_blackout, earnings_note = (
            check_earnings_blackout(sym, blackout_days=cfg.strategy.earnings_blackout_days)
            if check_earnings
            else (False, "Not checked")
        )
        if skip_earnings_blackout and is_blackout:
            sig_v2 = False

        last = feat_df.iloc[-1]
        close = float(last["Close"])
        sig_low = float(last["Low"])
        sig_atr = float(last["atr14"]) if pd.notna(last["atr14"]) else np.nan
        stop_loss = _compute_initial_stop(close, sig_low, sig_atr, cfg)
        risk_per_share = max(close - stop_loss, 0.01)
        risk_pct = (risk_per_share / close) * 100.0

        risk_budget = cfg.initial_capital * cfg.risk_per_trade_pct
        max_alloc = cfg.initial_capital * cfg.max_position_pct
        qty = int(min(risk_budget // risk_per_share, max_alloc // close))

        record = {
            "Symbol": sym,
            "Sector": sec_name,
            "Sector_RS_%": round(float(last["sector_rs_pct"]), 1) if pd.notna(last["sector_rs_pct"]) else np.nan,
            "Week_Close": round(close, 2),
            "Week_Low": round(sig_low, 2),
            "Stop_Loss": round(stop_loss, 2),
            "Risk_%": round(risk_pct, 2),
            "EMA10_Trail": round(float(last["ema10"]), 2) if pd.notna(last["ema10"]) else np.nan,
            "RSI14": round(float(last["rsi14"]), 1) if pd.notna(last["rsi14"]) else np.nan,
            "Vol_Ratio": round(float(last["vol_ratio"]), 2) if pd.notna(last["vol_ratio"]) else np.nan,
            "RS_13W_Excess_%": round(float(last["rs_excess_ret"]) * 100.0, 2)
            if pd.notna(last["rs_excess_ret"])
            else np.nan,
            "Pct_52W_High": round(float(last["pct_of_52w_high"]) * 100.0, 1)
            if pd.notna(last["pct_of_52w_high"])
            else np.nan,
            "Earnings": earnings_note,
            "Suggested_Qty": qty,
            "Rank_Score": round(float(last["rank_score"]), 4) if pd.notna(last["rank_score"]) else 0.0,
        }

        if sig_v2:
            rows_v2.append(record)
        if sig_v1:
            rows_v1.append(record)
        if sig_base:
            rows_base.append(record)

    def _to_df(rows: list) -> pd.DataFrame:
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame(rows).sort_values("Rank_Score", ascending=False).reset_index(drop=True)

    return ScanOutput(
        scan_week=scan_week,
        nifty_close=round(nifty_close, 2),
        nifty_ema20=round(nifty_ema20_val, 2),
        nifty_regime_bull=nifty_regime_bull,
        v2_candidates=_to_df(rows_v2),
        v1_candidates=_to_df(rows_v1),
        baseline_candidates=_to_df(rows_base),
        nifty_ema10=round(nifty_ema10_val, 2),
        breadth_pct=round(latest_breadth, 1),
        total_universe=len(universe_symbols),
        evaluated_count=evaluated_count,
        skipped_stocks=skipped_stocks,
    )
