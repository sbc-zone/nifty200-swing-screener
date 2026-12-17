# Nifty 200 Weekly Swing Backtest Comparison

## Simulation Assumptions
- **Lookback Window:** Last `6` years (daily execution bars + NSE `W-FRI` weekly signals)
- **Starting Capital:** ₹1,000,000 | **Max Concurrent Positions:** `8` | **Risk / Trade:** `1.5%` (max `20%` equity/stock)
- **Entry Mode:** `monday_open` (zero look-ahead; Friday close signal -> next trading day entry)
- **Stop-Loss:** Tighter of `Signal Low - 0.25×ATR(14)` or `Entry - 2.0×ATR(14)` (clamped `2%–10%`)
- **Trailing Stop:** `ema10` (activates at `+1.0R`; exits next Monday open on weekly close below 10W EMA)
- **Transaction Costs + Slippage:** `0.30%` round-trip (Indian equity delivery STT + charges + slippage)

> **Survivorship Bias Note:** Backtest uses the current Nifty 200 constituent list. Because all strategies are evaluated on the exact same universe, dates, and cost model, relative performance comparisons remain valid.

## Strategy Comparison (Primary: Monday Open Entry)

| Metric | Baseline (Original Chartink) | v1_core_chartink (Chartink-Ready) | v2_full_python (+RS & Regime) |
| :--- | :---: | :---: | :---: |
| **Total Signal Trades** | 1214 | 1212 | 410 |
| **Portfolio Trades Taken** | 313 | 251 | 143 |
| **Win Rate (%)** | 43.99% | 44.72% | 48.54% |
| **Avg Win (%)** | 14.04% | 22.18% | 28.91% |
| **Avg Loss (%)** | -5.95% | -6.52% | -6.22% |
| **Profit Factor** | 1.85 | 2.75 | 4.38 |
| **Expectancy (R)** | 0.493R | 0.773R | 1.231R |
| **Avg Hold (Weeks)** | 6.2 | 9.4 | 10.4 |
| **Portfolio CAGR (%)** | 5.16% | 16.86% | 33.09% |
| **Nifty 50 B&H CAGR (%)** | 11.47% | 11.47% | 11.47% |
| **Max Drawdown (%)** | -22.79% | -20.11% | -11.70% |
| **Sharpe Ratio** | 0.38 | 0.95 | 0.82 |
| **Final Equity (₹)** | ₹1,352,182 | ₹2,546,473 | ₹5,556,371 |

## Yearly Portfolio Returns (%)

| Year | Baseline | v1_core_chartink | v2_full_python |
| :---: | :---: | :---: | :---: |
| 2020 | -1.05% | -2.30% | +0.00% |
| 2021 | +8.67% | +16.09% | +23.76% |
| 2022 | +12.26% | +8.08% | -1.35% |
| 2023 | +14.98% | +10.30% | +27.64% |
| 2024 | -3.12% | +49.00% | +186.40% |
| 2025 | -7.63% | +14.21% | +13.47% |
| 2026 | +9.79% | +13.39% | +9.65% |

## Exit Reason Breakdown (All Signals)

- **baseline_original:** `ema10_trail_exit`: 601, `stop_loss`: 422, `stop_loss_gap`: 64, `time_stop`: 56, `open_at_end`: 35, `trail_stop`: 32, `trail_stop_gap`: 4
- **v1_core_chartink:** `ema10_trail_exit`: 574, `stop_loss`: 372, `time_stop`: 153, `stop_loss_gap`: 44, `open_at_end`: 41, `trail_stop`: 25, `trail_stop_gap`: 3
- **v2_full_python:** `ema10_trail_exit`: 202, `stop_loss`: 102, `time_stop`: 72, `open_at_end`: 15, `stop_loss_gap`: 10, `trail_stop`: 8, `trail_stop_gap`: 1

## Entry Mode Comparison: Breakout Above Prior Week High

| Strategy | Signals | Win Rate | Profit Factor | Expectancy (R) | CAGR | Max DD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_original` | 870 | 42.64% | 2.09 | 0.545R | 11.84% | -17.80% |
| `v1_core_chartink` | 981 | 44.14% | 2.89 | 0.795R | 24.09% | -17.39% |
| `v2_full_python` | 336 | 47.62% | 4.35 | 1.214R | 35.71% | -14.99% |
