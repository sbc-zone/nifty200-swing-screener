"""Friday evening refresh, quick-fetch bundle, and timestamped snapshot backup manager."""

from __future__ import annotations

import gzip
import json
import pickle
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

from screener.config import CACHE_DIR, DATA_DIR


BACKUPS_DIR = DATA_DIR / "backups"
QUICK_BUNDLE_PATH = DATA_DIR / "quick_fetch_bundle.pkl.gz"
METADATA_PATH = DATA_DIR / "last_refresh.json"


def save_quick_bundle(
    ohlcv_map: Dict[str, pd.DataFrame],
    constituents_df: pd.DataFrame,
    bundle_path: Optional[Path] = None,
) -> Path:
    """Save all 201 OHLCV DataFrames + constituents into one compressed bundle for instant loading."""
    target = bundle_path or QUICK_BUNDLE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "constituents": constituents_df,
        "ohlcv": ohlcv_map,
    }
    with gzip.open(target, "wb", compresslevel=4) as fh:
        pickle.dump(payload, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return target


def load_quick_bundle(bundle_path: Optional[Path] = None) -> Optional[dict]:
    """Load the pre-built quick-fetch bundle if present and valid."""
    target = bundle_path or QUICK_BUNDLE_PATH
    if not target.exists():
        return None
    try:
        with gzip.open(target, "rb") as fh:
            payload = pickle.load(fh)
        if isinstance(payload, dict) and "ohlcv" in payload and "constituents" in payload:
            return payload
    except Exception:
        return None
    return None


def create_snapshot_backup(
    ohlcv_map: Dict[str, pd.DataFrame],
    constituents_df: pd.DataFrame,
    keep_last: int = 8,
) -> Path:
    """Create a ready-to-use zip backup in data/backups/ and update quick-fetch bundle + metadata."""
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Update single-file quick-fetch bundle for <1s app startup
    save_quick_bundle(ohlcv_map, constituents_df)

    # 2. Write refresh metadata
    now = datetime.now()
    bench = ohlcv_map.get("^NSEI")
    latest_bar = str(bench.index[-1].date()) if (bench is not None and not bench.empty) else "unknown"
    meta = {
        "refreshed_at": now.strftime("%Y-%m-%d %H:%M:%S IST"),
        "symbols_cached": len(ohlcv_map),
        "constituents_count": len(constituents_df),
        "latest_market_date": latest_bar,
    }
    METADATA_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # 3. Create self-contained timestamped zip snapshot
    tag = now.strftime("%Y-%m-%d")
    zip_path = BACKUPS_DIR / f"nifty200_backup_{tag}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(METADATA_PATH, arcname="last_refresh.json")
        if QUICK_BUNDLE_PATH.exists():
            zf.write(QUICK_BUNDLE_PATH, arcname="quick_fetch_bundle.pkl.gz")
        const_csv = DATA_DIR / "nifty200_constituents.csv"
        if const_csv.exists():
            zf.write(const_csv, arcname="nifty200_constituents.csv")

    # 4. Prune older backups beyond keep_last
    existing = sorted(BACKUPS_DIR.glob("nifty200_backup_*.zip"), reverse=True)
    for old_zip in existing[keep_last:]:
        try:
            old_zip.unlink()
        except Exception:
            pass

    return zip_path


def restore_latest_backup(backup_file: Optional[Path] = None) -> Path:
    """Restore the latest (or specified) backup zip into data/ for immediate offline use."""
    if backup_file is None:
        backups = sorted(BACKUPS_DIR.glob("nifty200_backup_*.zip"), reverse=True)
        if not backups:
            raise FileNotFoundError(f"No backup zips found in {BACKUPS_DIR}")
        backup_file = backups[0]

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(backup_file, "r") as zf:
        for member in ["last_refresh.json", "quick_fetch_bundle.pkl.gz", "nifty200_constituents.csv"]:
            if member in zf.namelist():
                zf.extract(member, path=DATA_DIR)

    return backup_file


def get_last_refresh_info() -> Optional[dict]:
    """Return metadata about the latest Friday/manual refresh, if available."""
    if not METADATA_PATH.exists():
        return None
    try:
        return json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
