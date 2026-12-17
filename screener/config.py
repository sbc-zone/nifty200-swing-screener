"""Central configuration dataclasses for strategies, data, and backtesting."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CACHE_DIR = DATA_DIR / "ohlcv_cache"
REPORTS_DIR = PROJECT_ROOT / "reports"


@dataclass
class StrategyConfig:
    """Parameters for v1_core_chartink and v2_full_python strategies."""

    # Pillar 1: Primary Uptrend (Chartink-compatible)
    trend_sma_period: int = 40          # ~200-day institutional trend line
    trend_slope_lookback: int = 4       # 40W SMA must be higher than 4 weeks ago
    max_sma40_extension: float = 1.35   # Cap at +35% above 40W SMA (avoid blow-off tops)
    high_52w_lookback: int = 52
    min_pct_of_52w_high: float = 0.85   # Within 15% of 52-week high (avoid overhead supply)

    # Pillar 2: Controlled Pullback / Base + Price-Structure Reclaim (Chartink-compatible)
    rsi_trend_period: int = 14
    rsi_prev_max: float = 62.0          # Prior week RSI(14) < 62 (pulled back / consolidated)
    rsi_curr_min: float = 45.0          # Current RSI(14) > 45 (bull-market support)
    rsi_curr_max: float = 72.0          # Avoid chasing overbought spikes
    pullback_ema_period: int = 10       # Pullback / tight base near 10W EMA
    pullback_ema_tolerance: float = 1.03  # 1W ago Low <= 1.03 * 10W EMA
    require_breakout_prev_high: bool = True  # Weekly Close > 1W ago Weekly High
    rsi_fast_period: int = 7            # Retained for baseline_original replica
    rsi_fast_sma_period: int = 10

    # Pillar 3: Price Action Confirmation (Chartink-compatible)
    require_green_candle: bool = True
    require_higher_close: bool = True
    min_close_range_pos: float = 0.60   # Close in top 40% of weekly H-L range

    # Pillar 4: Volume Expansion & Volatility Guard (Chartink-compatible)
    vol_sma_period: int = 20
    min_vol_ratio: float = 1.0          # Weekly volume >= 1.0x 20W avg volume
    require_vol_gt_prev_vol: bool = True  # Weekly volume > 1W ago volume (accumulation)
    max_atr_pct: float = 0.09           # Exclude erratic >9% weekly ATR stocks
    atr_period: int = 14

    # Python Overlay (v2_full_python only)
    nifty_regime_fast_ema_period: int = 10  # Nifty 50 Close > 10W EMA
    nifty_regime_ema_period: int = 20       # AND Nifty 50 Close > 20W EMA
    min_breadth_pct: float = 50.0           # Internal Nifty 200 breadth: >= 50% stocks > 20W EMA
    min_sector_rs_pct: float = 50.0         # Top 50% of NSE sectors by 13W median return
    rs_lookback_weeks: int = 13             # ~1 quarter Relative Strength vs Nifty 50
    min_rs_excess_pct: float = 0.0          # Stock 13W return >= Nifty 50 13W return
    earnings_blackout_days: int = 7         # Flag/skip live entries within 7 trading days of results


@dataclass
class BacktestConfig:
    """Simulation and risk-management settings for the weekly swing backtester."""

    years: int = 6
    initial_capital: float = 1_000_000.0  # INR 10,00,000
    max_positions: int = 8
    max_entries_per_week: int = 3         # Cap new entries/week (top RS only; 0 = unlimited)
    risk_per_trade_pct: float = 0.015     # 1.5% capital risk per trade
    max_position_pct: float = 0.20        # Cap single position at 20% of equity

    # Entry & Exit mechanics
    entry_mode: str = "monday_open"       # "monday_open" or "breakout_prev_high"
    atr_stop_mult: float = 2.0            # Initial SL = max(signal_low - 0.25*ATR, entry - 2*ATR)
    signal_low_atr_buffer: float = 0.25
    max_stop_pct: float = 0.10            # Hard cap on stop distance (10%)
    min_stop_pct: float = 0.02            # Minimum 2% stop distance to avoid noise

    trail_mode: str = "ema10"             # "ema10" or "chandelier"
    trail_ema_period: int = 10            # Exit Monday open if Friday closes below 10W EMA
    trail_activate_r: float = 1.0         # Activate trailing stop once >= +1R in profit
    move_to_breakeven_at_r: float = 0.0   # Optional: move hard stop to entry at +1R (0 = off by default)
    chandelier_atr_mult: float = 2.0
    max_hold_weeks_flat: int = 8          # Time stop if <= 0.2R after 8 weeks

    # Realistic Indian equity delivery costs (STT 0.1% each side + exchange/SEBI/stamp + slippage)
    round_trip_cost_pct: float = 0.0030   # 0.30% total round-trip (0.15% per side)

    strategy: StrategyConfig = field(default_factory=StrategyConfig)
