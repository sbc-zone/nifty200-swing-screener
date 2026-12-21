"""Shared cached data, scan, backtest, and chart builders for the simplified Streamlit UI."""

from __future__ import annotations

from typing import Dict

import pandas as pd
import streamlit as st

from screener.backtester import BacktestResult, run_backtest
from screener.backup import create_snapshot_backup, load_quick_bundle
from screener.config import BacktestConfig, CACHE_DIR, StrategyConfig
from screener.data_loader import BENCHMARK_SYMBOL, download_and_cache_ohlcv, resample_to_weekly
from screener.market_context import compute_market_context
from screener.news import fetch_stock_news_brief, load_news_cache
from screener.scanner import ScanOutput, run_weekly_scan
from screener.strategies import compute_weekly_features
from screener.universe import fetch_nifty200_constituents


@st.cache_data(ttl="6h", show_spinner="Loading Nifty 200 universe...")
def load_constituents(force_refresh: bool = False) -> pd.DataFrame:
    if not force_refresh:
        bundle = load_quick_bundle()
        if bundle is not None and isinstance(bundle.get("constituents"), pd.DataFrame) and not bundle["constituents"].empty:
            return bundle["constituents"]
    return fetch_nifty200_constituents(force_refresh=force_refresh)


@st.cache_data(ttl="6h", show_spinner="Loading Nifty 200 price data...")
def load_local_ohlcv() -> Dict[str, pd.DataFrame]:
    """Load Nifty 200 OHLCV instantly from quick-fetch bundle, falling back to per-stock cache."""
    bundle = load_quick_bundle()
    if bundle is not None and bundle.get("ohlcv"):
        return bundle["ohlcv"]

    result: Dict[str, pd.DataFrame] = {}
    if not CACHE_DIR.exists():
        return result

    for fpath in sorted(CACHE_DIR.glob("*.csv.gz")):
        raw_name = fpath.name.replace(".csv.gz", "")
        sym = raw_name.replace("IDX_", "^").replace("_AND_", "&")
        try:
            df = pd.read_csv(fpath, index_col=0, parse_dates=True)
            if not df.empty and {"Open", "High", "Low", "Close", "Volume"}.issubset(df.columns):
                result[sym] = df.sort_index()
        except Exception:
            continue
    return result


def refresh_live_data(years: int = 7) -> int:
    """Download fresh Nifty 200 list and OHLCV data, save backup bundle, and clear caches."""
    constituents = fetch_nifty200_constituents(force_refresh=True)
    ohlcv = download_and_cache_ohlcv(
        constituents["yf_ticker"].tolist(),
        years=years,
        force_refresh=True,
    )
    if ohlcv:
        create_snapshot_backup(ohlcv, constituents)
    load_constituents.clear()
    load_local_ohlcv.clear()
    precompute_nifty200_features.clear()
    run_cached_scan.clear()
    run_cached_backtest.clear()
    get_cached_news_brief.clear()
    return len(ohlcv)


@st.cache_data(ttl="6h", show_spinner=False)
def get_cached_news_brief(symbol: str, company_name: str = "", allow_live: bool = True) -> dict:
    """Return cached news brief from data/news_briefs.json, fetching live if missing."""
    saved = load_news_cache()
    if symbol in saved and saved[symbol].get("items"):
        return saved[symbol]
    if allow_live:
        return fetch_stock_news_brief(symbol=symbol, company_name=company_name, max_items=3)
    return {
        "symbol": symbol,
        "company": company_name or symbol,
        "updated_at": "",
        "top_tags": ["General"],
        "summary": f"No cached news brief for {symbol} yet.",
        "items": [],
    }


@st.cache_data(ttl="6h", show_spinner="Preparing Nifty 200 indicators...")
def precompute_nifty200_features() -> Dict[str, pd.DataFrame]:
    """Compute weekly indicators + breadth + sector RS once per stock."""
    ohlcv = load_local_ohlcv()
    constituents = load_constituents()
    bench_daily = ohlcv.get(BENCHMARK_SYMBOL, pd.DataFrame())
    bench_weekly = resample_to_weekly(bench_daily, include_partial_week=False)
    market_ctx = compute_market_context(ohlcv, constituents_df=constituents, bench_weekly=bench_weekly)

    features: Dict[str, pd.DataFrame] = {}
    for sym, daily_df in ohlcv.items():
        if sym == BENCHMARK_SYMBOL or daily_df is None or daily_df.empty:
            continue
        weekly_df = resample_to_weekly(daily_df, include_partial_week=False)
        if len(weekly_df) < 52:
            continue
        sec_name = market_ctx.sector_map.get(sym, "Unknown")
        sec_series = (
            market_ctx.sector_rs_rank_df[sec_name]
            if (not market_ctx.sector_rs_rank_df.empty and sec_name in market_ctx.sector_rs_rank_df.columns)
            else None
        )
        features[sym] = compute_weekly_features(
            weekly_df,
            bench_weekly,
            breadth_pct_series=market_ctx.breadth_pct_above_ema20,
            sector_rs_series=sec_series,
        )
    return features


@st.cache_data(ttl="1h", show_spinner="Scanning Nifty 200...")
def run_cached_scan(
    capital: float,
    risk_pct: float,
    include_partial_week: bool = False,
    check_earnings: bool = True,
) -> ScanOutput:
    ohlcv = load_local_ohlcv()
    constituents = load_constituents()
    cfg = BacktestConfig(
        initial_capital=capital,
        risk_per_trade_pct=risk_pct / 100.0,
        strategy=StrategyConfig(),
    )
    return run_weekly_scan(
        ohlcv,
        constituents,
        cfg=cfg,
        include_partial_week=include_partial_week,
        check_earnings=check_earnings,
        skip_earnings_blackout=True,
    )


@st.cache_data(ttl="1h", show_spinner="Running backtest...")
def run_cached_backtest(
    years: int = 6,
    capital: float = 1_000_000.0,
    max_positions: int = 8,
    risk_pct: float = 1.5,
    entry_mode: str = "monday_open",
    max_entries_per_week: int = 3,
) -> BacktestResult:
    ohlcv = load_local_ohlcv()
    precomputed = precompute_nifty200_features()
    cfg = BacktestConfig(
        years=years,
        initial_capital=capital,
        max_positions=max_positions,
        max_entries_per_week=max_entries_per_week,
        risk_per_trade_pct=risk_pct / 100.0,
        entry_mode=entry_mode,
        trail_mode="ema10",
    )
    return run_backtest(ohlcv, "v2_full_python", cfg=cfg, precomputed_features=precomputed)


def build_stock_weekly_chart_df(
    symbol: str,
    include_partial_week: bool = False,
    weeks: int = 78,
) -> pd.DataFrame:
    """Return weekly OHLCV + indicators + breadth + sector RS for a single stock."""
    if not include_partial_week:
        pre = precompute_nifty200_features()
        if symbol in pre:
            return pre[symbol].tail(weeks).copy()

    ohlcv = load_local_ohlcv()
    constituents = load_constituents()
    daily = ohlcv.get(symbol)
    bench_daily = ohlcv.get(BENCHMARK_SYMBOL)
    if daily is None or daily.empty:
        return pd.DataFrame()

    w_df = resample_to_weekly(daily, include_partial_week=include_partial_week)
    b_df = resample_to_weekly(bench_daily, include_partial_week=include_partial_week) if bench_daily is not None else None
    market_ctx = compute_market_context(ohlcv, constituents_df=constituents, bench_weekly=b_df, include_partial_week=include_partial_week)
    sec_name = market_ctx.sector_map.get(symbol, "Unknown")
    sec_series = (
        market_ctx.sector_rs_rank_df[sec_name]
        if (not market_ctx.sector_rs_rank_df.empty and sec_name in market_ctx.sector_rs_rank_df.columns)
        else None
    )
    feat = compute_weekly_features(
        w_df,
        b_df,
        breadth_pct_series=market_ctx.breadth_pct_above_ema20,
        sector_rs_series=sec_series,
    )
    return feat.tail(weeks).copy()
