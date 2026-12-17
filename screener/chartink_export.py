"""Generate ready-to-use Chartink query syntax and visual UI builder instructions."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from screener.config import REPORTS_DIR, StrategyConfig


def build_chartink_query(cfg: Optional[StrategyConfig] = None) -> str:
    """Build exact Chartink scanner expression for v1_core_chartink on Nifty 200 ({57960})."""
    cfg = cfg or StrategyConfig()
    clauses = [
        f"weekly close > weekly sma( weekly close , {cfg.trend_sma_period} )",
        f"weekly close <= weekly sma( weekly close , {cfg.trend_sma_period} ) * {cfg.max_sma40_extension:.2f}",
        f"weekly sma( weekly close , {cfg.trend_sma_period} ) > {cfg.trend_slope_lookback} weeks ago sma( weekly close , {cfg.trend_sma_period} )",
        f"weekly close >= weekly max( {cfg.high_52w_lookback} , weekly high ) * {cfg.min_pct_of_52w_high:.2f}",
        f"1 week ago rsi( {cfg.rsi_trend_period} ) < {cfg.rsi_prev_max:.0f}",
        f"weekly rsi( {cfg.rsi_trend_period} ) > {cfg.rsi_curr_min:.0f}",
        f"weekly rsi( {cfg.rsi_trend_period} ) < {cfg.rsi_curr_max:.0f}",
        f"weekly close > weekly ema( weekly close , {cfg.pullback_ema_period} )",
        f"1 week ago low <= 1 week ago ema( weekly close , {cfg.pullback_ema_period} ) * {cfg.pullback_ema_tolerance:.2f}",
    ]
    if cfg.require_breakout_prev_high:
        clauses.append("weekly close > 1 week ago high")
    if cfg.require_green_candle:
        clauses.append("weekly close > weekly open")
    if cfg.require_higher_close:
        clauses.append("weekly close > 1 week ago close")
    clauses.append(
        f"weekly close >= weekly low + ( ( weekly high - weekly low ) * {cfg.min_close_range_pos:.2f} )"
    )
    clauses.append(
        f"weekly volume >= weekly sma( weekly volume , {cfg.vol_sma_period} ) * {cfg.min_vol_ratio:.2f}"
    )
    if cfg.require_vol_gt_prev_vol:
        clauses.append("weekly volume > 1 week ago volume")
    clauses.append(
        f"weekly atr( {cfg.atr_period} ) <= weekly close * {cfg.max_atr_pct:.2f}"
    )

    joined = " and ".join(clauses)
    return f"( {{57960}} ( {joined} ) )"


def export_chartink_markdown(
    cfg: Optional[StrategyConfig] = None,
    output_path: Optional[Path] = None,
) -> Path:
    """Write Chartink query + step-by-step UI guide to reports/chartink_query.md."""
    cfg = cfg or StrategyConfig()
    out_file = output_path or (REPORTS_DIR / "chartink_query.md")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    query_str = build_chartink_query(cfg)

    md = f"""# Improved Nifty 200 Weekly Swing Screener — Chartink Export

## 1. Ready-to-Use Chartink Query (`v1_core_chartink`)

Universe: **Nifty 200 (`{{57960}}`)** | Timeframe: **Weekly** | Run after **Friday market close**

```text
{query_str}
```

---

## 2. Clause-by-Clause Chartink UI Builder Reference

Select **`Stock passes all of the below filters in Nifty 200 segment`** and add each line:

| Pillar | Chartink Clause | Purpose |
| :--- | :--- | :--- |
| **1. Primary Uptrend** | `Weekly Close > Weekly SMA(Weekly Close, {cfg.trend_sma_period})` | Above ~200-day institutional trend line (no falling knives) |
| **1. Primary Uptrend** | `Weekly Close <= Weekly SMA(Weekly Close, {cfg.trend_sma_period}) * {cfg.max_sma40_extension:.2f}` | Avoid over-extended parabolic blow-off tops (`> +{int(round((cfg.max_sma40_extension - 1)*100))}%` above 40W SMA) |
| **1. Primary Uptrend** | `Weekly SMA(Weekly Close, {cfg.trend_sma_period}) > {cfg.trend_slope_lookback} weeks ago SMA(Weekly Close, {cfg.trend_sma_period})` | Long-term trend is actively rising (Stage 2) |
| **1. Primary Uptrend** | `Weekly Close >= Weekly Max({cfg.high_52w_lookback}, Weekly High) * {cfg.min_pct_of_52w_high:.2f}` | Within {int(round((1 - cfg.min_pct_of_52w_high) * 100))}% of 52-week high (avoids overhead supply) |
| **2. Pullback Zone** | `1 week ago Weekly RSI({cfg.rsi_trend_period}) < {cfg.rsi_prev_max:.0f}` | Stock pulled back / consolidated prior week |
| **2. Pullback Zone** | `Weekly RSI({cfg.rsi_trend_period}) > {cfg.rsi_curr_min:.0f}` and `< {cfg.rsi_curr_max:.0f}` | Bull-market support zone (not broken, not overbought) |
| **2. Price Structure** | `Weekly Close > Weekly EMA(Weekly Close, {cfg.pullback_ema_period})` and `1W ago Low <= 1W ago EMA({cfg.pullback_ema_period}) * {cfg.pullback_ema_tolerance:.2f}` | Pullback / tight base near 10W EMA followed by reclaim |
| **2. Price Structure** | `Weekly Close > 1 week ago Weekly High` | Decisive breakout above prior week's high |
| **3. Price Action** | `Weekly Close > Weekly Open` and `> 1 week ago Close` | Bullish green weekly candle with net gain |
| **3. Price Action** | `Weekly Close >= Weekly Low + ((Weekly High - Weekly Low) * {cfg.min_close_range_pos:.2f})` | Strong close in top {int(round((1 - cfg.min_close_range_pos) * 100))}% of weekly range (no upper-wick rejection) |
| **4. Volume & Volatility** | `Weekly Volume >= Weekly SMA(Weekly Volume, {cfg.vol_sma_period}) * {cfg.min_vol_ratio:.2f}` and `> 1 week ago Volume` | Accumulation volume expansion over both 20W avg and pullback week |
| **4. Volume & Volatility** | `Weekly ATR({cfg.atr_period}) <= Weekly Close * {cfg.max_atr_pct:.2f}` | Exclude erratic high-beta stocks (`> {cfg.max_atr_pct*100:.0f}%` weekly ATR) |

---

## 3. Manual / Python Overlay Checklist (`v2_full_python`)

Chartink cannot compute cross-symbol breadth or ratios natively inside one scan. When reviewing your Chartink results (or running `python cli.py scan`), apply these 4 filters:

1. **Internal Nifty 200 Breadth + Regime:** Confirm `>= {cfg.min_breadth_pct:.0f}%` of Nifty 200 stocks are above their 20W EMA **AND** `Nifty 50 Weekly Close > 10W EMA & > 20W EMA`.
2. **Sector Relative Strength:** Focus on stocks in the **top {int(round(100 - cfg.min_sector_rs_pct))}% of NSE sectors** by 13-week median return.
3. **Stock Relative Strength & Weekly Cap:** Prioritize candidates whose **13-week return beats Nifty 50** (`RS 13W Excess >= 0%`) and take **at most 2–3 new entries per week**.
4. **Earnings Blackout Guard:** Avoid opening new swing positions within **{cfg.earnings_blackout_days} trading days** of quarterly earnings results.
3. **Trade Execution & Exit Plan:**
   - **Entry:** Monday Open (or buy-stop above Friday's Weekly High).
   - **Initial Stop-Loss:** Tighter of `Signal Week Low - 0.25 * Weekly ATR(14)` or `Entry - 2 * Weekly ATR(14)` (max 10% stop).
   - **Breakeven Protection:** Once trade reaches **`+1R`**, move hard stop-loss up to **Breakeven (Entry Price)** to prevent green-to-red reversals.
   - **Trailing Stop:** After `+1R`, exit on Monday Open if a subsequent **Friday closes below the 10-Week EMA**.
"""
    out_file.write_text(md, encoding="utf-8")
    return out_file
