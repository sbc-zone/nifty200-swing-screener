# Nifty 200 Weekly Swing Trading Screener

A clean, 3-page **Streamlit** web app, dual-timeframe backtester, and Chartink exporter for **weekly uptrend-pullback swing trading** on **NSE Nifty 200** stocks.

## Strategy Rules (`v3`)
- **Primary Uptrend:** `Close > 40W SMA`, `Close <= 1.35× 40W SMA`, rising `40W SMA (4W)`, within `15%` of `52W High`.
- **Price-Structure Pullback & Breakout:** Prior week `RSI(14) < 62`, current `RSI(14)` in `45–72`, prior week pullback near `10W EMA` (`Low <= 1.03× 10W EMA`), decisive close above `10W EMA` and above prior week's `High`.
- **Candle & Volume Quality:** Green weekly candle closing in top `40%` of range, `Volume >= 20W Avg` & `> Prior Week Volume`, `Weekly ATR(14) <= 9%`.
- **Market Breadth & Leadership Overlay:** Nifty 50 `> 10W & 20W EMA`, `>= 50%` of Nifty 200 `> 20W EMA`, top `50%` NSE sector by 13W return, stock 13W RS `>= Nifty 50`, max `3` new entries/week.

## Run Locally

Double-click **`Launch Stock Screener.bat`** (or your Desktop shortcut), or run:

```powershell
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Deploy Remotely (Free on Streamlit Community Cloud)

1. Push this repository to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and click **New app**.
3. Select your repository, branch **`main`**, and main file path **`streamlit_app.py`**, then click **Deploy**.
4. **Automatic Friday Updates:** Included [friday_refresh.yml](.github/workflows/friday_refresh.yml) runs every **Friday at 4:15 PM IST** via GitHub Actions to refresh `data/quick_fetch_bundle.pkl.gz` and push it automatically — keeping your remote app up to date every weekend.

## CLI Commands

```powershell
python cli.py friday-refresh           # Live refresh + quick-fetch bundle + zip backup + weekend scan
python cli.py scan                     # Weekend scan from local data
python cli.py backtest --compare-breakout
python cli.py export-chartink
pytest -v
```
