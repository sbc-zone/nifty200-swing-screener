"""OHLCV data downloader, local cache manager, and NSE weekly resampler."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Iterable, Optional

import pandas as pd
import yfinance as yf

from screener.config import CACHE_DIR


BENCHMARK_SYMBOL = "^NSEI"


def resample_to_weekly(
    daily_df: pd.DataFrame,
    include_partial_week: bool = False,
    reference_date: Optional[date] = None,
) -> pd.DataFrame:
    """Resample daily OHLCV to NSE-aligned Monday-Friday weekly candles (W-FRI).

    Chartink weekly bars end on the last trading day of the trading week (Friday,
    or Thursday if Friday is an NSE holiday). Using pandas 'W-FRI' groups Mon-Fri
    correctly and labels each week by its Friday date.
    """
    if daily_df is None or daily_df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    df = daily_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df = df.sort_index()

    weekly = df.resample("W-FRI").agg(
        {
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            "Volume": "sum",
        }
    )
    weekly = weekly.dropna(subset=["Open", "High", "Low", "Close"])

    if not include_partial_week and not weekly.empty:
        today = reference_date or date.today()
        # If the latest weekly label (Friday) is strictly in the future relative to today,
        # the current trading week hasn't finished yet -> drop the incomplete week.
        last_label = weekly.index[-1].date()
        if last_label > today:
            weekly = weekly.iloc[:-1]

    return weekly


def _cache_file(symbol: str, cache_dir: Path) -> Path:
    safe = symbol.replace("^", "IDX_").replace("&", "_AND_").replace("/", "_")
    return cache_dir / f"{safe}.csv.gz"


def _clean_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    out = df[cols].copy()
    out.index = pd.to_datetime(out.index)
    if out.index.tz is not None:
        out.index = out.index.tz_localize(None)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out = out.dropna(subset=["Open", "High", "Low", "Close"])
    out = out[out["Close"] > 0]
    return out


def download_and_cache_ohlcv(
    yf_tickers: Iterable[str],
    years: int = 6,
    cache_dir: Optional[Path] = None,
    force_refresh: bool = False,
    batch_size: int = 40,
) -> Dict[str, pd.DataFrame]:
    """Download daily adjusted OHLCV via yfinance with local gzip-CSV caching.

    Returns a dict mapping clean symbol (without '.NS', except '^NSEI') -> daily OHLCV DataFrame.
    """
    cdir = cache_dir or CACHE_DIR
    cdir.mkdir(parents=True, exist_ok=True)

    start_dt = date.today() - timedelta(days=int(years * 365.25) + 120)
    tickers = list(dict.fromkeys(list(yf_tickers) + [BENCHMARK_SYMBOL]))

    result: Dict[str, pd.DataFrame] = {}
    to_fetch: list[str] = []

    for ticker in tickers:
        sym = ticker[:-3] if ticker.endswith(".NS") else ticker
        cfile = _cache_file(sym, cdir)
        if cfile.exists() and not force_refresh:
            try:
                cached = pd.read_csv(cfile, index_col=0, parse_dates=True)
                cached = _clean_ohlcv(cached)
                if not cached.empty:
                    # Re-fetch if cache is older than 3 days
                    age_days = (date.today() - cached.index[-1].date()).days
                    if age_days <= 3:
                        result[sym] = cached
                        continue
            except Exception:
                pass
        to_fetch.append(ticker)

    for i in range(0, len(to_fetch), batch_size):
        batch = to_fetch[i : i + batch_size]
        try:
            raw = yf.download(
                tickers=batch,
                start=start_dt.isoformat(),
                auto_adjust=True,
                progress=False,
                group_by="ticker",
                threads=True,
            )
        except Exception:
            raw = pd.DataFrame()

        if raw is None or raw.empty:
            continue

        for ticker in batch:
            sym = ticker[:-3] if ticker.endswith(".NS") else ticker
            df_t = pd.DataFrame()
            if isinstance(raw.columns, pd.MultiIndex):
                if ticker in raw.columns.get_level_values(0):
                    df_t = raw[ticker]
                elif ticker in raw.columns.get_level_values(1):
                    df_t = raw.xs(ticker, axis=1, level=1)
            else:
                if len(batch) == 1:
                    df_t = raw

            cleaned = _clean_ohlcv(df_t)
            if not cleaned.empty:
                cleaned.to_csv(_cache_file(sym, cdir), compression="gzip")
                result[sym] = cleaned
            else:
                # Fall back to stale cache if download failed
                cfile = _cache_file(sym, cdir)
                if cfile.exists():
                    try:
                        result[sym] = _clean_ohlcv(pd.read_csv(cfile, index_col=0, parse_dates=True))
                    except Exception:
                        pass

    return result
