# Improved Nifty 200 Weekly Swing Screener — Chartink Export

## 1. Ready-to-Use Chartink Query (`v1_core_chartink`)

Universe: **Nifty 200 (`{57960}`)** | Timeframe: **Weekly** | Run after **Friday market close**

```text
( {57960} ( weekly close > weekly sma( weekly close , 40 ) and weekly close <= weekly sma( weekly close , 40 ) * 1.35 and weekly sma( weekly close , 40 ) > 4 weeks ago sma( weekly close , 40 ) and weekly close >= weekly max( 52 , weekly high ) * 0.85 and 1 week ago rsi( 14 ) < 62 and weekly rsi( 14 ) > 45 and weekly rsi( 14 ) < 72 and weekly close > weekly ema( weekly close , 10 ) and 1 week ago low <= 1 week ago ema( weekly close , 10 ) * 1.03 and weekly close > 1 week ago high and weekly close > weekly open and weekly close > 1 week ago close and weekly close >= weekly low + ( ( weekly high - weekly low ) * 0.60 ) and weekly volume >= weekly sma( weekly volume , 20 ) * 1.00 and weekly volume > 1 week ago volume and weekly atr( 14 ) <= weekly close * 0.09 ) )
```

---

## 2. Clause-by-Clause Chartink UI Builder Reference

Select **`Stock passes all of the below filters in Nifty 200 segment`** and add each line:

| Pillar | Chartink Clause | Purpose |
| :--- | :--- | :--- |
| **1. Primary Uptrend** | `Weekly Close > Weekly SMA(Weekly Close, 40)` | Above ~200-day institutional trend line (no falling knives) |
| **1. Primary Uptrend** | `Weekly Close <= Weekly SMA(Weekly Close, 40) * 1.35` | Avoid over-extended parabolic blow-off tops (`> +35%` above 40W SMA) |
| **1. Primary Uptrend** | `Weekly SMA(Weekly Close, 40) > 4 weeks ago SMA(Weekly Close, 40)` | Long-term trend is actively rising (Stage 2) |
| **1. Primary Uptrend** | `Weekly Close >= Weekly Max(52, Weekly High) * 0.85` | Within 15% of 52-week high (avoids overhead supply) |
| **2. Pullback Zone** | `1 week ago Weekly RSI(14) < 62` | Stock pulled back / consolidated prior week |
| **2. Pullback Zone** | `Weekly RSI(14) > 45` and `< 72` | Bull-market support zone (not broken, not overbought) |
| **2. Price Structure** | `Weekly Close > Weekly EMA(Weekly Close, 10)` and `1W ago Low <= 1W ago EMA(10) * 1.03` | Pullback / tight base near 10W EMA followed by reclaim |
| **2. Price Structure** | `Weekly Close > 1 week ago Weekly High` | Decisive breakout above prior week's high |
| **3. Price Action** | `Weekly Close > Weekly Open` and `> 1 week ago Close` | Bullish green weekly candle with net gain |
| **3. Price Action** | `Weekly Close >= Weekly Low + ((Weekly High - Weekly Low) * 0.60)` | Strong close in top 40% of weekly range (no upper-wick rejection) |
| **4. Volume & Volatility** | `Weekly Volume >= Weekly SMA(Weekly Volume, 20) * 1.00` and `> 1 week ago Volume` | Accumulation volume expansion over both 20W avg and pullback week |
| **4. Volume & Volatility** | `Weekly ATR(14) <= Weekly Close * 0.09` | Exclude erratic high-beta stocks (`> 9%` weekly ATR) |

---

## 3. Manual / Python Overlay Checklist (`v2_full_python`)

Chartink cannot compute cross-symbol breadth or ratios natively inside one scan. When reviewing your Chartink results (or running `python cli.py scan`), apply these 4 filters:

1. **Internal Nifty 200 Breadth + Regime:** Confirm `>= 50%` of Nifty 200 stocks are above their 20W EMA **AND** `Nifty 50 Weekly Close > 10W EMA & > 20W EMA`.
2. **Sector Relative Strength:** Focus on stocks in the **top 50% of NSE sectors** by 13-week median return.
3. **Stock Relative Strength & Weekly Cap:** Prioritize candidates whose **13-week return beats Nifty 50** (`RS 13W Excess >= 0%`) and take **at most 2–3 new entries per week**.
4. **Earnings Blackout Guard:** Avoid opening new swing positions within **7 trading days** of quarterly earnings results.
3. **Trade Execution & Exit Plan:**
   - **Entry:** Monday Open (or buy-stop above Friday's Weekly High).
   - **Initial Stop-Loss:** Tighter of `Signal Week Low - 0.25 * Weekly ATR(14)` or `Entry - 2 * Weekly ATR(14)` (max 10% stop).
   - **Breakeven Protection:** Once trade reaches **`+1R`**, move hard stop-loss up to **Breakeven (Entry Price)** to prevent green-to-red reversals.
   - **Trailing Stop:** After `+1R`, exit on Monday Open if a subsequent **Friday closes below the 10-Week EMA**.
