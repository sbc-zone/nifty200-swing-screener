"""Dual-timeframe weekly swing backtester with realistic Indian equity delivery costs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from screener.config import BacktestConfig
from screener.data_loader import BENCHMARK_SYMBOL, resample_to_weekly
from screener.market_context import MarketContext, compute_market_context
from screener.strategies import (
    compute_weekly_features,
    signal_baseline_original,
    signal_v1_core_chartink,
    signal_v2_full_python,
)


@dataclass
class Trade:
    strategy: str
    symbol: str
    signal_week: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    entry_price: float
    exit_price: float
    initial_stop: float
    risk_per_share: float
    rank_score: float
    exit_reason: str
    weeks_held: int
    gross_return_pct: float
    net_return_pct: float
    r_multiple: float
    shares: int = 0
    pnl_inr: float = 0.0


@dataclass
class BacktestResult:
    strategy: str
    trades: List[Trade]
    portfolio_trades: List[Trade]
    equity_curve: pd.Series
    benchmark_curve: pd.Series
    metrics: Dict[str, float] = field(default_factory=dict)
    yearly_returns: Dict[int, float] = field(default_factory=dict)


def _compute_initial_stop(
    entry_price: float,
    sig_low: float,
    sig_atr: float,
    cfg: BacktestConfig,
) -> float:
    """Compute initial stop-loss using tighter of swing-low and ATR stop, clamped to [min, max]%."""
    atr_val = sig_atr if (pd.notna(sig_atr) and sig_atr > 0) else entry_price * 0.04
    swing_sl = sig_low - cfg.signal_low_atr_buffer * atr_val
    atr_sl = entry_price - cfg.atr_stop_mult * atr_val
    raw_sl = max(swing_sl, atr_sl)

    min_sl = entry_price * (1.0 - cfg.max_stop_pct)
    max_sl = entry_price * (1.0 - cfg.min_stop_pct)
    return float(np.clip(raw_sl, min_sl, max_sl))


def _simulate_single_trade(
    strategy_name: str,
    symbol: str,
    daily_df: pd.DataFrame,
    feat_df: pd.DataFrame,
    sig_week: pd.Timestamp,
    cfg: BacktestConfig,
) -> Optional[Trade]:
    """Simulate a single swing trade from Friday signal week using daily execution bars."""
    sig_row = feat_df.loc[sig_week]
    future_daily = daily_df.loc[daily_df.index > sig_week]
    if future_daily.empty:
        return None

    # Determine entry date and price (zero look-ahead)
    entry_date: Optional[pd.Timestamp] = None
    entry_price: float = 0.0

    if cfg.entry_mode == "monday_open":
        entry_date = future_daily.index[0]
        entry_price = float(future_daily.iloc[0]["Open"])
    elif cfg.entry_mode == "breakout_prev_high":
        # Buy-stop above signal week high, valid only during the next trading week (T+1)
        next_week_end = sig_week + pd.Timedelta(days=7)
        next_week_days = future_daily.loc[future_daily.index <= next_week_end]
        trigger_high = float(sig_row["High"])
        for dt, row in next_week_days.iterrows():
            if float(row["High"]) >= trigger_high:
                entry_date = dt
                entry_price = max(float(row["Open"]), trigger_high)
                break
        if entry_date is None:
            return None
    else:
        raise ValueError(f"Unknown entry_mode: {cfg.entry_mode}")

    if entry_price <= 0 or np.isnan(entry_price):
        return None

    initial_stop = _compute_initial_stop(
        entry_price=entry_price,
        sig_low=float(sig_row["Low"]),
        sig_atr=float(sig_row["atr14"]) if pd.notna(sig_row["atr14"]) else np.nan,
        cfg=cfg,
    )
    risk_per_share = entry_price - initial_stop
    if risk_per_share <= 0:
        return None

    # Map each daily bar to its W-FRI week end date to detect weekly closes cleanly
    trade_days = future_daily.loc[future_daily.index >= entry_date]
    # Precompute week-end trading day for each W-FRI period
    week_labels = trade_days.index.to_period("W-FRI")
    is_week_end = pd.Series(week_labels != np.roll(week_labels, -1), index=trade_days.index)
    is_week_end.iloc[-1] = True

    current_stop = initial_stop
    peak_high = entry_price
    trail_active = False
    breakeven_active = False
    pending_next_open_exit: Optional[str] = None
    weeks_held = 0

    exit_date: Optional[pd.Timestamp] = None
    exit_price: float = 0.0
    exit_reason: str = "end_of_data"

    for idx_pos, (dt, row) in enumerate(trade_days.iterrows()):
        d_open = float(row["Open"])
        d_high = float(row["High"])
        d_low = float(row["Low"])
        d_close = float(row["Close"])

        # Execute pending weekly-close exit on this trading day's open
        if pending_next_open_exit is not None:
            exit_date = dt
            exit_price = d_open
            exit_reason = pending_next_open_exit
            break

        # Check stop-loss on daily bars (skip opening check only on entry bar if entry == open)
        if idx_pos > 0 and d_open <= current_stop:
            exit_date = dt
            exit_price = d_open
            if breakeven_active and current_stop == entry_price:
                exit_reason = "breakeven_stop_gap"
            else:
                exit_reason = "stop_loss_gap" if not trail_active else "trail_stop_gap"
            break

        if d_low <= current_stop:
            exit_date = dt
            exit_price = current_stop
            if breakeven_active and current_stop == entry_price:
                exit_reason = "breakeven_stop"
            else:
                exit_reason = "stop_loss" if not trail_active else "trail_stop"
            break

        if d_high > peak_high:
            peak_high = d_high

        peak_r = (peak_high - entry_price) / risk_per_share
        if peak_r >= cfg.trail_activate_r:
            trail_active = True

        # Protect green trades: move hard stop to breakeven once +1R is reached
        if cfg.move_to_breakeven_at_r > 0 and not breakeven_active and peak_r >= cfg.move_to_breakeven_at_r:
            breakeven_active = True
            if entry_price > current_stop:
                current_stop = entry_price

        # Weekly close checks
        if bool(is_week_end.iloc[idx_pos]):
            weeks_held += 1
            # Find matching weekly feature row (W-FRI label >= dt)
            w_end_ts = dt + pd.Timedelta(days=(4 - dt.weekday()) % 7)
            if w_end_ts in feat_df.index:
                w_row = feat_df.loc[w_end_ts]
                w_ema10 = float(w_row["ema10"]) if pd.notna(w_row["ema10"]) else np.nan
                w_atr14 = float(w_row["atr14"]) if pd.notna(w_row["atr14"]) else np.nan
            else:
                w_ema10 = np.nan
                w_atr14 = np.nan

            if trail_active:
                if cfg.trail_mode == "ema10" and pd.notna(w_ema10) and d_close < w_ema10:
                    pending_next_open_exit = "ema10_trail_exit"
                elif cfg.trail_mode == "chandelier" and pd.notna(w_atr14):
                    new_stop = peak_high - cfg.chandelier_atr_mult * w_atr14
                    if new_stop > current_stop:
                        current_stop = new_stop

            # Time stop for stagnant trades
            if (
                pending_next_open_exit is None
                and weeks_held >= cfg.max_hold_weeks_flat
                and ((d_close - entry_price) / risk_per_share) <= 0.20
            ):
                pending_next_open_exit = "time_stop"

    if exit_date is None:
        exit_date = trade_days.index[-1]
        exit_price = float(trade_days.iloc[-1]["Close"])
        exit_reason = "open_at_end"

    gross_ret = (exit_price - entry_price) / entry_price
    half_cost = cfg.round_trip_cost_pct / 2.0
    adj_entry = entry_price * (1.0 + half_cost)
    adj_exit = exit_price * (1.0 - half_cost)
    net_ret = (adj_exit - adj_entry) / adj_entry
    r_mult = (adj_exit - adj_entry) / risk_per_share

    return Trade(
        strategy=strategy_name,
        symbol=symbol,
        signal_week=sig_week,
        entry_date=entry_date,
        exit_date=exit_date,
        entry_price=entry_price,
        exit_price=exit_price,
        initial_stop=initial_stop,
        risk_per_share=risk_per_share,
        rank_score=float(sig_row["rank_score"]) if pd.notna(sig_row["rank_score"]) else 0.0,
        exit_reason=exit_reason,
        weeks_held=max(1, weeks_held),
        gross_return_pct=gross_ret,
        net_return_pct=net_ret,
        r_multiple=r_mult,
    )


def _simulate_portfolio(
    all_trades: List[Trade],
    bench_weekly: pd.DataFrame,
    cfg: BacktestConfig,
) -> tuple[List[Trade], pd.Series, pd.Series]:
    """Capital-constrained portfolio simulation with risk-based position sizing."""
    if bench_weekly.empty:
        return [], pd.Series(dtype=float), pd.Series(dtype=float)

    timeline = bench_weekly.index.sort_values()
    bench_curve = (bench_weekly["Close"] / bench_weekly["Close"].iloc[0]) * cfg.initial_capital

    if not all_trades:
        eq = pd.Series(cfg.initial_capital, index=timeline, dtype=float)
        return [], eq, bench_curve

    # Group candidate trades by entry_date, highest rank_score first
    sorted_trades = sorted(all_trades, key=lambda t: (t.entry_date, -t.rank_score))

    cash = cfg.initial_capital
    open_positions: List[Trade] = []
    taken_trades: List[Trade] = []
    equity_points: Dict[pd.Timestamp, float] = {}

    trade_idx = 0
    n_trades = len(sorted_trades)

    for w_date in timeline:
        # 1. Close positions whose exit_date <= w_date
        still_open: List[Trade] = []
        for pos in open_positions:
            if pos.exit_date <= w_date:
                proceeds = pos.shares * pos.entry_price * (1.0 + pos.net_return_pct)
                cash += proceeds
                pos.pnl_inr = proceeds - (pos.shares * pos.entry_price)
                taken_trades.append(pos)
            else:
                still_open.append(pos)
        open_positions = still_open

        # 2. Open new trades whose entry_date <= w_date (capped by max_entries_per_week, top RS first)
        open_symbols = {p.symbol for p in open_positions}
        entries_this_week = 0
        while trade_idx < n_trades and sorted_trades[trade_idx].entry_date <= w_date:
            cand = sorted_trades[trade_idx]
            trade_idx += 1

            # Skip if weekly entry cap reached, already holding symbol, or at max positions
            if cfg.max_entries_per_week > 0 and entries_this_week >= cfg.max_entries_per_week:
                continue
            if cand.symbol in open_symbols or len(open_positions) >= cfg.max_positions:
                continue

            # Approximate current equity = cash + cost basis of open positions
            invested = sum(p.shares * p.entry_price for p in open_positions)
            est_equity = cash + invested

            risk_budget = est_equity * cfg.risk_per_trade_pct
            shares_by_risk = int(risk_budget // cand.risk_per_share)
            max_alloc = min(est_equity * cfg.max_position_pct, cash)
            shares_by_cap = int(max_alloc // cand.entry_price)
            shares = min(shares_by_risk, shares_by_cap)

            if shares <= 0:
                continue

            cost = shares * cand.entry_price
            cash -= cost
            entries_this_week += 1

            taken = Trade(
                strategy=cand.strategy,
                symbol=cand.symbol,
                signal_week=cand.signal_week,
                entry_date=cand.entry_date,
                exit_date=cand.exit_date,
                entry_price=cand.entry_price,
                exit_price=cand.exit_price,
                initial_stop=cand.initial_stop,
                risk_per_share=cand.risk_per_share,
                rank_score=cand.rank_score,
                exit_reason=cand.exit_reason,
                weeks_held=cand.weeks_held,
                gross_return_pct=cand.gross_return_pct,
                net_return_pct=cand.net_return_pct,
                r_multiple=cand.r_multiple,
                shares=shares,
                pnl_inr=0.0,
            )

            # Handle trades that both entered and exited within this same week
            if taken.exit_date <= w_date:
                proceeds = taken.shares * taken.entry_price * (1.0 + taken.net_return_pct)
                cash += proceeds
                taken.pnl_inr = proceeds - cost
                taken_trades.append(taken)
            else:
                open_positions.append(taken)
                open_symbols.add(taken.symbol)

        invested = sum(p.shares * p.entry_price for p in open_positions)
        equity_points[w_date] = cash + invested

    # Settle any remaining open positions at final equity point
    for pos in open_positions:
        proceeds = pos.shares * pos.entry_price * (1.0 + pos.net_return_pct)
        cash += proceeds
        pos.pnl_inr = proceeds - (pos.shares * pos.entry_price)
        taken_trades.append(pos)
    if timeline.size > 0:
        equity_points[timeline[-1]] = cash

    eq_series = pd.Series(equity_points).sort_index()
    return taken_trades, eq_series, bench_curve


def _compute_metrics(
    all_trades: List[Trade],
    port_trades: List[Trade],
    eq_curve: pd.Series,
    bench_curve: pd.Series,
    cfg: BacktestConfig,
) -> tuple[Dict[str, float], Dict[int, float]]:
    """Compute trade-level expectancy and portfolio-level risk/return statistics."""
    n_all = len(all_trades)
    if n_all == 0:
        return {
            "total_signals": 0,
            "portfolio_trades": 0,
            "win_rate_pct": 0.0,
            "avg_win_pct": 0.0,
            "avg_loss_pct": 0.0,
            "profit_factor": 0.0,
            "expectancy_r": 0.0,
            "avg_hold_weeks": 0.0,
            "cagr_pct": 0.0,
            "bench_cagr_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe": 0.0,
            "final_equity": cfg.initial_capital,
        }, {}

    rets = np.array([t.net_return_pct for t in all_trades])
    rs = np.array([t.r_multiple for t in all_trades])
    wins = rets[rets > 0]
    losses = rets[rets <= 0]

    win_rate = (len(wins) / n_all) * 100.0
    avg_win = float(wins.mean() * 100.0) if len(wins) else 0.0
    avg_loss = float(losses.mean() * 100.0) if len(losses) else 0.0
    gross_profit = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")
    expectancy_r = float(rs.mean())
    avg_hold = float(np.mean([t.weeks_held for t in all_trades]))

    # Portfolio metrics
    years = max((eq_curve.index[-1] - eq_curve.index[0]).days / 365.25, 0.25)
    final_eq = float(eq_curve.iloc[-1])
    cagr = ((final_eq / cfg.initial_capital) ** (1.0 / years) - 1.0) * 100.0
    bench_cagr = ((float(bench_curve.iloc[-1]) / float(bench_curve.iloc[0])) ** (1.0 / years) - 1.0) * 100.0

    running_max = eq_curve.cummax()
    dd = (eq_curve - running_max) / running_max
    max_dd = float(dd.min() * 100.0)

    w_rets = eq_curve.pct_change().dropna()
    sharpe = float((w_rets.mean() / w_rets.std()) * np.sqrt(52)) if (len(w_rets) > 2 and w_rets.std() > 0) else 0.0

    # Yearly returns
    yearly: Dict[int, float] = {}
    for yr, grp in eq_curve.groupby(eq_curve.index.year):
        if len(grp) >= 2:
            yearly[int(yr)] = float(((grp.iloc[-1] / grp.iloc[0]) - 1.0) * 100.0)

    return {
        "total_signals": n_all,
        "portfolio_trades": len(port_trades),
        "win_rate_pct": round(win_rate, 2),
        "avg_win_pct": round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2),
        "profit_factor": round(profit_factor, 2),
        "expectancy_r": round(expectancy_r, 3),
        "avg_hold_weeks": round(avg_hold, 2),
        "cagr_pct": round(cagr, 2),
        "bench_cagr_pct": round(bench_cagr, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe": round(sharpe, 2),
        "final_equity": round(final_eq, 2),
    }, yearly


def run_backtest(
    ohlcv_map: Dict[str, pd.DataFrame],
    strategy_name: str,
    cfg: Optional[BacktestConfig] = None,
    precomputed_features: Optional[Dict[str, pd.DataFrame]] = None,
    constituents_df: Optional[pd.DataFrame] = None,
    market_ctx: Optional[MarketContext] = None,
) -> BacktestResult:
    """Run a full historical backtest for one strategy across the Nifty 200 universe."""
    cfg = cfg or BacktestConfig()

    bench_daily = ohlcv_map.get(BENCHMARK_SYMBOL, pd.DataFrame())
    bench_weekly = resample_to_weekly(bench_daily, include_partial_week=False)

    if precomputed_features is None and market_ctx is None and strategy_name == "v2_full_python":
        market_ctx = compute_market_context(
            ohlcv_map,
            constituents_df=constituents_df,
            bench_weekly=bench_weekly,
            cfg=cfg.strategy,
            include_partial_week=False,
        )

    # Restrict simulation window to requested years (keeping earlier data for SMA40/52W warmup)
    if not bench_weekly.empty:
        cutoff = bench_weekly.index[-1] - pd.Timedelta(days=int(cfg.years * 365.25))
        eval_bench_weekly = bench_weekly.loc[bench_weekly.index >= cutoff]
    else:
        cutoff = None
        eval_bench_weekly = bench_weekly

    min_weeks_needed = max(cfg.strategy.high_52w_lookback, cfg.strategy.trend_sma_period + cfg.strategy.trend_slope_lookback)
    all_trades: List[Trade] = []

    for sym, daily_df in ohlcv_map.items():
        if sym == BENCHMARK_SYMBOL or daily_df is None or daily_df.empty:
            continue

        if precomputed_features is not None and sym in precomputed_features:
            feat_df = precomputed_features[sym]
        else:
            weekly_df = resample_to_weekly(daily_df, include_partial_week=False)
            if len(weekly_df) < min_weeks_needed:
                continue
            b_series = market_ctx.breadth_pct_above_ema20 if market_ctx is not None else None
            sec_series = None
            if market_ctx is not None and not market_ctx.sector_rs_rank_df.empty:
                sec_name = market_ctx.sector_map.get(sym, "Unknown")
                if sec_name in market_ctx.sector_rs_rank_df.columns:
                    sec_series = market_ctx.sector_rs_rank_df[sec_name]
            feat_df = compute_weekly_features(
                weekly_df,
                bench_weekly,
                cfg=cfg.strategy,
                breadth_pct_series=b_series,
                sector_rs_series=sec_series,
            )

        if strategy_name == "baseline_original":
            sig_series = signal_baseline_original(feat_df)
        elif strategy_name == "v1_core_chartink":
            sig_series = signal_v1_core_chartink(feat_df, cfg=cfg.strategy)
        elif strategy_name == "v2_full_python":
            sig_series = signal_v2_full_python(feat_df, cfg=cfg.strategy)
        else:
            raise ValueError(f"Unknown strategy: {strategy_name}")

        sig_dates = sig_series[sig_series].index
        if cutoff is not None:
            sig_dates = sig_dates[sig_dates >= cutoff]

        last_exit_date: Optional[pd.Timestamp] = None
        for sig_week in sig_dates:
            # Avoid overlapping signals on the same stock while already in a trade
            if last_exit_date is not None and sig_week < last_exit_date:
                continue

            trade = _simulate_single_trade(
                strategy_name=strategy_name,
                symbol=sym,
                daily_df=daily_df,
                feat_df=feat_df,
                sig_week=sig_week,
                cfg=cfg,
            )
            if trade is not None:
                all_trades.append(trade)
                last_exit_date = trade.exit_date

    port_trades, eq_curve, bench_curve = _simulate_portfolio(all_trades, eval_bench_weekly, cfg)
    metrics, yearly = _compute_metrics(all_trades, port_trades, eq_curve, bench_curve, cfg)

    return BacktestResult(
        strategy=strategy_name,
        trades=all_trades,
        portfolio_trades=port_trades,
        equity_curve=eq_curve,
        benchmark_curve=bench_curve,
        metrics=metrics,
        yearly_returns=yearly,
    )
