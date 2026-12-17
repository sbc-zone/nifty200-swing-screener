"""Nifty 200 universe loader with NSE download, local caching, and fallback."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

from screener.config import DATA_DIR


NSE_NIFTY200_URLS = [
    "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
    "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

# Fallback core Nifty 200 constituents (used only if live NSE fetch fails and no cache exists)
FALLBACK_NIFTY200 = [
    ("RELIANCE", "Oil Gas & Consumable Fuels"), ("TCS", "Information Technology"),
    ("HDFCBANK", "Financial Services"), ("ICICIBANK", "Financial Services"),
    ("BHARTIARTL", "Telecommunication"), ("INFY", "Information Technology"),
    ("SBIN", "Financial Services"), ("ITC", "Fast Moving Consumer Goods"),
    ("HINDUNILVR", "Fast Moving Consumer Goods"), ("LT", "Construction"),
    ("BAJFINANCE", "Financial Services"), ("HCLTECH", "Information Technology"),
    ("MARUTI", "Automobile and Auto Components"), ("SUNPHARMA", "Healthcare"),
    ("ADANIENT", "Metals & Mining"), ("KOTAKBANK", "Financial Services"),
    ("TITAN", "Consumer Durables"), ("ONGC", "Oil Gas & Consumable Fuels"),
    ("TATAMOTORS", "Automobile and Auto Components"), ("NTPC", "Power"),
    ("AXISBANK", "Financial Services"), ("ULTRACEMCO", "Construction Materials"),
    ("ASIANPAINT", "Consumer Durables"), ("WIPRO", "Information Technology"),
    ("M&M", "Automobile and Auto Components"), ("POWERGRID", "Power"),
    ("COALINDIA", "Oil Gas & Consumable Fuels"), ("BAJAJFINSV", "Financial Services"),
    ("NESTLEIND", "Fast Moving Consumer Goods"), ("JSWSTEEL", "Metals & Mining"),
    ("TATASTEEL", "Metals & Mining"), ("GRASIM", "Construction Materials"),
    ("TECHM", "Information Technology"), ("HINDALCO", "Metals & Mining"),
    ("SBILIFE", "Financial Services"), ("DRREDDY", "Healthcare"),
    ("CIPLA", "Healthcare"), ("EICHERMOT", "Automobile and Auto Components"),
    ("DIVISLAB", "Healthcare"), ("BPCL", "Oil Gas & Consumable Fuels"),
    ("BRITANNIA", "Fast Moving Consumer Goods"), ("APOLLOHOSP", "Healthcare"),
    ("HEROMOTOCO", "Automobile and Auto Components"), ("TATACONSUM", "Fast Moving Consumer Goods"),
    ("INDUSINDBK", "Financial Services"), ("HDFCLIFE", "Financial Services"),
    ("ADANIPORTS", "Services"), ("BAJAJ-AUTO", "Automobile and Auto Components"),
    ("BEL", "Capital Goods"), ("TRENT", "Consumer Services"),
    ("HAL", "Capital Goods"), ("SIEMENS", "Capital Goods"),
    ("ABB", "Capital Goods"), ("DLF", "Realty"),
    ("VBL", "Fast Moving Consumer Goods"), ("INDIGO", "Services"),
    ("ZOMATO", "Consumer Services"), ("JIOFIN", "Financial Services"),
    ("PIDILITIND", "Chemicals"), ("GODREJCP", "Fast Moving Consumer Goods"),
    ("HAVELLS", "Consumer Durables"), ("DABUR", "Fast Moving Consumer Goods"),
    ("AMBUJACEM", "Construction Materials"), ("SHREECEM", "Construction Materials"),
    ("CHOLAFIN", "Financial Services"), ("GAIL", "Oil Gas & Consumable Fuels"),
    ("IOC", "Oil Gas & Consumable Fuels"), ("VEDL", "Metals & Mining"),
    ("BANKBARODA", "Financial Services"), ("PNB", "Financial Services"),
    ("CANBK", "Financial Services"), ("UNIONBANK", "Financial Services"),
    ("PFC", "Financial Services"), ("RECLTD", "Financial Services"),
    ("IRFC", "Financial Services"), ("TVSMOTOR", "Automobile and Auto Components"),
    ("MOTHERSON", "Automobile and Auto Components"), ("BOSCHLTD", "Automobile and Auto Components"),
    ("CUMMINSIND", "Capital Goods"), ("BHEL", "Capital Goods"),
    ("CGPOWER", "Capital Goods"), ("POLYCAB", "Capital Goods"),
    ("DIXON", "Consumer Durables"), ("VOLTAS", "Consumer Durables"),
    ("PERSISTENT", "Information Technology"), ("COFORGE", "Information Technology"),
    ("LTIM", "Information Technology"), ("MPHASIS", "Information Technology"),
    ("LUPIN", "Healthcare"), ("AUROPHARMA", "Healthcare"),
    ("TORNTPHARM", "Healthcare"), ("ALKEM", "Healthcare"),
    ("MAXHEALTH", "Healthcare"), ("ZYDUSLIFE", "Healthcare"),
    ("OBEROIRLTY", "Realty"), ("GODREJPROP", "Realty"),
    ("LODHA", "Realty"), ("PHOENIXLTD", "Realty"),
    ("COLPAL", "Fast Moving Consumer Goods"), ("MARICO", "Fast Moving Consumer Goods"),
    ("UNITDSPR", "Fast Moving Consumer Goods"), ("NAUKRI", "Consumer Services"),
    ("DMART", "Consumer Services"), ("INDHOTEL", "Consumer Services"),
    ("ICICIGI", "Financial Services"), ("ICICIPRULI", "Financial Services"),
    ("MUTHOOTFIN", "Financial Services"), ("SHRIRAMFIN", "Financial Services"),
    ("SBICARD", "Financial Services"), ("FEDERALBNK", "Financial Services"),
    ("IDFCFIRSTB", "Financial Services"), ("AUBANK", "Financial Services"),
    ("HDFCAMC", "Financial Services"), ("BSE", "Financial Services"),
    ("SRF", "Chemicals"), ("PIIND", "Chemicals"),
    ("UPL", "Chemicals"), ("TATAPOWER", "Power"),
    ("ADANIPOWER", "Power"), ("ADANIGREEN", "Power"),
    ("JSWENERGY", "Power"), ("NHPC", "Power"),
    ("TORNTPOWER", "Power"), ("JINDALSTEL", "Metals & Mining"),
    ("SAIL", "Metals & Mining"), ("NMDC", "Metals & Mining"),
    ("NATIONALUM", "Metals & Mining"), ("ASHOKLEY", "Automobile and Auto Components"),
    ("BHARATFORG", "Automobile and Auto Components"), ("BALKRISIND", "Automobile and Auto Components"),
    ("MRF", "Automobile and Auto Components"), ("TIINDIA", "Automobile and Auto Components"),
    ("SUPREMEIND", "Capital Goods"), ("ASTRAL", "Capital Goods"),
    ("TIINDIA", "Automobile and Auto Components"), ("CONCOR", "Services"),
    ("IRCTC", "Consumer Services"), ("PAGEIND", "Textiles"),
    ("ACC", "Construction Materials"), ("DALBHARAT", "Construction Materials"),
    ("PETRONET", "Oil Gas & Consumable Fuels"), ("HINDPETRO", "Oil Gas & Consumable Fuels"),
    ("IGL", "Oil Gas & Consumable Fuels"), ("ATGL", "Oil Gas & Consumable Fuels"),
    ("OFSS", "Information Technology"), ("KPITTECH", "Information Technology"),
    ("TATAELXSI", "Information Technology"), ("LTTS", "Information Technology"),
    ("BIOCON", "Healthcare"), ("GLENMARK", "Healthcare"),
    ("FORTIS", "Healthcare"), ("SYNGENE", "Healthcare"),
    ("LAURUSLABS", "Healthcare"), ("PRESTIGE", "Realty"),
    ("JUBLFOOD", "Consumer Services"), ("TATACOMM", "Telecommunication"),
    ("INDUSTOWER", "Telecommunication"), ("IDEA", "Telecommunication"),
    ("YESBANK", "Financial Services"), ("BANDHANBNK", "Financial Services"),
    ("LICHSGFIN", "Financial Services"), ("M&MFIN", "Financial Services"),
    ("MANAPPURAM", "Financial Services"), ("ABCAPITAL", "Financial Services"),
    ("LTF", "Financial Services"), ("BAJAJHLDNG", "Financial Services"),
    ("SOLARINDS", "Chemicals"), ("DEEPAKNTR", "Chemicals"),
    ("TATACHEM", "Chemicals"), ("COROMANDEL", "Chemicals"),
    ("ESCORTS", "Automobile and Auto Components"), ("EXIDEIND", "Automobile and Auto Components"),
    ("APOLLOTYRE", "Automobile and Auto Components"), ("SONACOMS", "Automobile and Auto Components"),
    ("THERMAX", "Capital Goods"), ("KEI", "Capital Goods"),
    ("APLAPOLLO", "Capital Goods"), ("SCHAEFFLER", "Automobile and Auto Components"),
    ("CROMPTON", "Consumer Durables"), ("BLUESTARCO", "Consumer Durables"),
    ("KALYANKJIL", "Consumer Durables"), ("PATANJALI", "Fast Moving Consumer Goods"),
    ("NYKAA", "Consumer Services"), ("POLICYBZR", "Financial Services"),
    ("PAYTM", "Financial Services"), ("DELHIVERY", "Services"),
    ("GMRAIRPORT", "Services"), ("RVNL", "Construction"),
    ("IRB", "Construction"), ("NBCC", "Construction"),
    ("HUDCO", "Financial Services"), ("MAZAGON", "Capital Goods"),
    ("COCHINSHIP", "Capital Goods"), ("BDL", "Capital Goods"),
    ("SJVN", "Power"), ("OIL", "Oil Gas & Consumable Fuels"),
    ("SUZLON", "Capital Goods"), ("KPIL", "Construction"),
    ("EXIDEIND", "Automobile and Auto Components"),
]


def _normalize_nse_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize NSE constituent CSV into standard columns: symbol, yf_ticker, company, industry."""
    col_map = {c.strip().lower(): c for c in df.columns}
    sym_col = col_map.get("symbol")
    if not sym_col:
        raise ValueError(f"Expected 'Symbol' column in NSE CSV, got: {list(df.columns)}")

    company_col = col_map.get("company name") or col_map.get("company")
    ind_col = col_map.get("industry") or col_map.get("sector")

    out = pd.DataFrame()
    out["symbol"] = df[sym_col].astype(str).str.strip().str.upper()
    out["company"] = df[company_col].astype(str).str.strip() if company_col else out["symbol"]
    out["industry"] = df[ind_col].astype(str).str.strip() if ind_col else "Unknown"

    # Drop invalid or dummy rows (e.g., DUMMY symbols NSE occasionally inserts during demergers)
    out = out[~out["symbol"].str.startswith("DUMMY") & (out["symbol"] != "") & (out["symbol"] != "NAN")]
    out = out.drop_duplicates(subset=["symbol"]).reset_index(drop=True)
    out["yf_ticker"] = out["symbol"] + ".NS"
    return out[["symbol", "yf_ticker", "company", "industry"]]


def fetch_nifty200_constituents(
    cache_path: Optional[Path] = None,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load Nifty 200 constituents from cache, live NSE CSV, or fallback snapshot."""
    cache_file = cache_path or (DATA_DIR / "nifty200_constituents.csv")
    cache_file.parent.mkdir(parents=True, exist_ok=True)

    if cache_file.exists() and not force_refresh:
        df = pd.read_csv(cache_file)
        if {"symbol", "yf_ticker", "industry"}.issubset(df.columns) and len(df) >= 150:
            return df

    for url in NSE_NIFTY200_URLS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            raw_df = pd.read_csv(io.StringIO(resp.text))
            norm_df = _normalize_nse_df(raw_df)
            if len(norm_df) >= 150:
                norm_df.to_csv(cache_file, index=False)
                return norm_df
        except Exception:
            continue

    if cache_file.exists():
        return pd.read_csv(cache_file)

    # Fallback snapshot
    fb = pd.DataFrame(FALLBACK_NIFTY200, columns=["symbol", "industry"]).drop_duplicates("symbol")
    fb["company"] = fb["symbol"]
    fb["yf_ticker"] = fb["symbol"] + ".NS"
    fb = fb[["symbol", "yf_ticker", "company", "industry"]].reset_index(drop=True)
    fb.to_csv(cache_file, index=False)
    return fb
