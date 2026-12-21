"""Command-line interface for the Nifty 200 Weekly Swing Screener & Backtester."""

from __future__ import annotations

import argparse
from dataclasses import replace

from screener.backtester import run_backtest
from screener.backup import create_snapshot_backup, restore_latest_backup
from screener.chartink_export import build_chartink_query, export_chartink_markdown
from screener.config import BacktestConfig, REPORTS_DIR
from screener.data_loader import download_and_cache_ohlcv
from screener.news import fetch_stock_news_brief, save_news_cache
from screener.reports import write_backtest_html, write_backtest_markdown, write_scan_reports
from screener.scanner import run_weekly_scan
from screener.universe import fetch_nifty200_constituents


def cmd_update_data(args: argparse.Namespace) -> None:
    print("Fetching Nifty 200 constituents...")
    constituents = fetch_nifty200_constituents(force_refresh=args.force)
    print(f"Loaded {len(constituents)} Nifty 200 constituents.")

    print(f"Downloading {args.years} years of daily OHLCV data (+ ^NSEI)...")
    ohlcv = download_and_cache_ohlcv(
        constituents["yf_ticker"].tolist(),
        years=args.years,
        force_refresh=args.force,
    )
    print(f"Cached daily OHLCV for {len(ohlcv)} symbols (including ^NSEI).")


def cmd_backtest(args: argparse.Namespace) -> None:
    cfg = BacktestConfig(
        years=args.years,
        initial_capital=args.capital,
        max_positions=args.max_positions,
        risk_per_trade_pct=args.risk_pct / 100.0,
        trail_mode=args.trail_mode,
    )

    constituents = fetch_nifty200_constituents()
    print(f"Universe: {len(constituents)} Nifty 200 stocks. Loading cached/live OHLCV...")
    ohlcv = download_and_cache_ohlcv(
        constituents["yf_ticker"].tolist(),
        years=cfg.years + 1,
        force_refresh=args.refresh,
    )
    print(f"Loaded OHLCV for {len(ohlcv)} symbols. Running backtests...")

    results = {}
    for sname in ["baseline_original", "v1_core_chartink", "v2_full_python"]:
        res = run_backtest(ohlcv, sname, cfg=cfg, constituents_df=constituents)
        results[sname] = res
        m = res.metrics
        print(
            f"  [{sname:18s}] Signals={m['total_signals']:4.0f} | "
            f"WinRate={m['win_rate_pct']:5.1f}% | PF={m['profit_factor']:4.2f} | "
            f"Exp={m['expectancy_r']:+.3f}R | CAGR={m['cagr_pct']:5.2f}% | "
            f"MaxDD={m['max_drawdown_pct']:6.2f}%"
        )

    alt_results = None
    if args.compare_breakout:
        print("\nComparing alternative entry mode: breakout_prev_high...")
        alt_cfg = replace(cfg, entry_mode="breakout_prev_high")
        alt_results = {}
        for sname in ["baseline_original", "v1_core_chartink", "v2_full_python"]:
            res = run_backtest(ohlcv, sname, cfg=alt_cfg, constituents_df=constituents)
            alt_results[sname] = res
            m = res.metrics
            print(
                f"  [{sname:18s}] Signals={m['total_signals']:4.0f} | "
                f"WinRate={m['win_rate_pct']:5.1f}% | PF={m['profit_factor']:4.2f} | "
                f"Exp={m['expectancy_r']:+.3f}R | CAGR={m['cagr_pct']:5.2f}% | "
                f"MaxDD={m['max_drawdown_pct']:6.2f}%"
            )

    md_path = write_backtest_markdown(results, cfg, alt_entry_results=alt_results)
    html_path = write_backtest_html(results)
    print(f"\nReports written:\n  - {md_path}\n  - {html_path}")


def cmd_scan(args: argparse.Namespace) -> None:
    cfg = BacktestConfig(
        initial_capital=args.capital,
        risk_per_trade_pct=args.risk_pct / 100.0,
    )
    constituents = fetch_nifty200_constituents()
    ohlcv = download_and_cache_ohlcv(
        constituents["yf_ticker"].tolist(),
        years=3,
        force_refresh=args.refresh,
    )

    scan_out = run_weekly_scan(
        ohlcv,
        constituents,
        cfg=cfg,
        include_partial_week=args.include_partial_week,
    )
    md_path, csv_path = write_scan_reports(scan_out)

    regime_txt = "BULLISH" if scan_out.nifty_regime_bull else "CAUTIOUS / BEARISH"
    print(f"\nScan Week Ending: {scan_out.scan_week.strftime('%Y-%m-%d')}")
    print(f"Nifty 50 Close: {scan_out.nifty_close:,.2f} | 20W EMA: {scan_out.nifty_ema20:,.2f} | Regime: {regime_txt}")
    print(f"Matches -> v2_full_python: {len(scan_out.v2_candidates)} | v1_core_chartink: {len(scan_out.v1_candidates)} | baseline: {len(scan_out.baseline_candidates)}")

    if not scan_out.v2_candidates.empty:
        print("\nTop v2_full_python Candidates:")
        print(
            scan_out.v2_candidates[
                ["Symbol", "Week_Close", "Stop_Loss", "Risk_%", "RSI14", "Vol_Ratio", "RS_13W_Excess_%", "Suggested_Qty"]
            ].to_string(index=False)
        )
    elif not scan_out.v1_candidates.empty:
        print("\nv1_core_chartink Candidates (filtered out by Nifty regime or RS):")
        print(
            scan_out.v1_candidates[
                ["Symbol", "Week_Close", "Stop_Loss", "Risk_%", "RSI14", "Vol_Ratio", "RS_13W_Excess_%", "Suggested_Qty"]
            ].to_string(index=False)
        )

    print(f"\nWatchlist saved:\n  - {md_path}\n  - {csv_path}")


def cmd_export_chartink(args: argparse.Namespace) -> None:
    cfg = BacktestConfig().strategy
    out_path = export_chartink_markdown(cfg)
    print(f"Chartink export saved to: {out_path}\n")
    print("Query:")
    print(build_chartink_query(cfg))


def cmd_friday_refresh(args: argparse.Namespace) -> None:
    """Refresh live Nifty 200 data, build quick-fetch bundle + zip backup, and save weekend scan."""
    print("Starting Friday evening Nifty 200 refresh & backup...")
    constituents = fetch_nifty200_constituents(force_refresh=not args.offline_backup_only)
    print(f"Universe: {len(constituents)} Nifty 200 constituents.")

    if args.offline_backup_only:
        from screener.config import CACHE_DIR
        import pandas as pd

        ohlcv = {}
        for fpath in sorted(CACHE_DIR.glob("*.csv.gz")):
            sym = fpath.name.replace(".csv.gz", "").replace("IDX_", "^").replace("_AND_", "&")
            try:
                df = pd.read_csv(fpath, index_col=0, parse_dates=True)
                if not df.empty:
                    ohlcv[sym] = df.sort_index()
            except Exception:
                continue
    else:
        ohlcv = download_and_cache_ohlcv(
            constituents["yf_ticker"].tolist(),
            years=args.years,
            force_refresh=True,
        )
    print(f"Loaded OHLCV for {len(ohlcv)} symbols (including ^NSEI).")

    zip_path = create_snapshot_backup(ohlcv, constituents, keep_last=args.keep_backups)
    print(f"Ready-to-use backup saved: {zip_path}")

    cfg = BacktestConfig(initial_capital=args.capital, risk_per_trade_pct=args.risk_pct / 100.0)
    scan_out = run_weekly_scan(ohlcv, constituents, cfg=cfg, include_partial_week=False, check_earnings=not args.offline_backup_only)
    md_path, csv_path = write_scan_reports(scan_out)
    print(
        f"Weekend scan ({scan_out.scan_week.strftime('%Y-%m-%d')}): "
        f"{len(scan_out.v2_candidates)} picks | Saved to {md_path.name} & {csv_path.name}"
    )

    if not args.offline_backup_only and not scan_out.v2_candidates.empty:
        comp_map = dict(zip(constituents["symbol"], constituents["company"]))
        briefs = {}
        for sym in scan_out.v2_candidates["Symbol"].tolist()[:8]:
            briefs[sym] = fetch_stock_news_brief(sym, company_name=comp_map.get(sym, sym), max_items=3)
        news_path = save_news_cache(briefs)
        print(f"Saved critical news briefs for {len(briefs)} picks to {news_path}")


def cmd_restore_backup(args: argparse.Namespace) -> None:
    restored = restore_latest_backup()
    print(f"Restored quick-fetch bundle & constituents from: {restored}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Nifty 200 Weekly Swing Trading Screener & Backtester"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_upd = sub.add_parser("update-data", help="Refresh Nifty 200 list and OHLCV cache")
    p_upd.add_argument("--years", type=int, default=7, help="Years of daily history to fetch")
    p_upd.add_argument("--force", action="store_true", help="Force re-download ignoring cache")
    p_upd.set_defaults(func=cmd_update_data)

    p_bt = sub.add_parser("backtest", help="Compare Baseline vs v1_core_chartink vs v2_full_python")
    p_bt.add_argument("--years", type=int, default=6, help="Evaluation window in years")
    p_bt.add_argument("--capital", type=float, default=1_000_000.0, help="Starting capital in INR")
    p_bt.add_argument("--max-positions", type=int, default=8, help="Max concurrent swing positions")
    p_bt.add_argument("--risk-pct", type=float, default=1.5, help="Risk per trade as % of equity")
    p_bt.add_argument("--trail-mode", choices=["ema10", "chandelier"], default="ema10")
    p_bt.add_argument("--compare-breakout", action="store_true", help="Also test prev-week-high breakout entry")
    p_bt.add_argument("--refresh", action="store_true", help="Force refresh OHLCV data")
    p_bt.set_defaults(func=cmd_backtest)

    p_scan = sub.add_parser("scan", help="Run weekend scan on latest completed weekly bar")
    p_scan.add_argument("--capital", type=float, default=1_000_000.0, help="Portfolio capital in INR")
    p_scan.add_argument("--risk-pct", type=float, default=1.5, help="Risk per trade as % of equity")
    p_scan.add_argument("--include-partial-week", action="store_true", help="Include current in-progress week")
    p_scan.add_argument("--refresh", action="store_true", help="Force refresh OHLCV data")
    p_scan.set_defaults(func=cmd_scan)

    p_ci = sub.add_parser("export-chartink", help="Export Chartink query and UI builder guide")
    p_ci.set_defaults(func=cmd_export_chartink)

    p_fri = sub.add_parser("friday-refresh", help="Friday evening refresh, zip backup, quick-fetch bundle, and weekend scan")
    p_fri.add_argument("--years", type=int, default=7, help="Years of daily history to fetch")
    p_fri.add_argument("--capital", type=float, default=1_000_000.0, help="Portfolio capital in INR")
    p_fri.add_argument("--risk-pct", type=float, default=1.5, help="Risk per trade as % of equity")
    p_fri.add_argument("--keep-backups", type=int, default=8, help="Number of weekly zip backups to retain")
    p_fri.add_argument("--offline-backup-only", action="store_true", help="Package existing local cache without network download")
    p_fri.set_defaults(func=cmd_friday_refresh)

    p_rest = sub.add_parser("restore-backup", help="Restore latest weekly zip backup into data/")
    p_rest.set_defaults(func=cmd_restore_backup)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
