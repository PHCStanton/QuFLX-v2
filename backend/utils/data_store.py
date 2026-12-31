import os
import json
import uuid
import logging
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd
from backend.utils.asset_utils import normalize_asset

# Define base paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
SUPABASE_DATA_DIR = BASE_DIR / "data" / "supabase_migration_data"
CANDLES_DIR = SUPABASE_DATA_DIR / "candles"
SESSIONS_DIR = SUPABASE_DATA_DIR / "sessions"

# Ensure directories exist
CANDLES_DIR.mkdir(parents=True, exist_ok=True)
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger(__name__)

CANDLE_COLUMNS = [
    "timestamp", "open", "high", "low", "close", "volume", 
    "session_id", "source", "created_at"
]

def normalize_timeframe_str(timeframe_str: str) -> str:
    """
    Canonical candle filename timeframe token.

    History writers and the indicators route always use minute form (`60m`, `240m`,
    `1440m`). UI may send `1h` / `4h` / `1d` — normalize so path lookup never misses
    an existing CSV solely due to label aliasing.
    """
    tf = str(timeframe_str).strip().lower()
    if not tf:
        raise ValueError(f"Invalid timeframe string: {timeframe_str!r}")

    # Explicit aliases first (covers odd legacy labels).
    aliases = {
        "1h": "60m",
        "60m": "60m",
        "4h": "240m",
        "240m": "240m",
        "1d": "1440m",
        "1440m": "1440m",
        "d": "1440m",
    }
    if tf in aliases:
        return aliases[tf]

    if tf.endswith("h") and tf[:-1].isdigit():
        return f"{max(1, int(tf[:-1]) * 60)}m"
    if tf.endswith("d") and tf[:-1].isdigit():
        return f"{max(1, int(tf[:-1]) * 1440)}m"
    if tf.endswith("m") and tf[:-1].isdigit():
        return f"{max(1, int(tf[:-1]))}m"
    if tf.isdigit():
        return f"{max(1, int(tf))}m"

    return tf


def timeframe_path_candidates(timeframe_str: str) -> list:
    """
    Ordered path suffixes to try when resolving a candle CSV.

    Canonical minute form is preferred for reads/writes. Legacy aliases
    (`1h`, `4h`, `1d`) are tried as fallbacks for older files if present.
    """
    canonical = normalize_timeframe_str(timeframe_str)
    candidates = [canonical]

    reverse_aliases = {
        "60m": ["1h"],
        "240m": ["4h"],
        "1440m": ["1d"],
    }
    for alt in reverse_aliases.get(canonical, []):
        if alt not in candidates:
            candidates.append(alt)

    # If caller already passed a non-canonical form, include it too.
    raw = str(timeframe_str).strip().lower()
    if raw and raw not in candidates:
        candidates.append(raw)

    return candidates


def get_candle_path(asset: str, timeframe_str: str) -> Path:
    """
    Get the file path for a specific asset and timeframe.

    Returns the first existing candidate path when aliases differ (e.g. `1h` vs
    `60m`). If none exist, returns the canonical minute-form path (used for writes).
    """
    asset_clean = normalize_asset(asset)
    if not asset_clean:
        raise ValueError(f"Cannot normalize asset: {asset!r}")

    candidates = timeframe_path_candidates(timeframe_str)
    canonical_path = CANDLES_DIR / f"{asset_clean}_{candidates[0]}.csv"

    for token in candidates:
        path = CANDLES_DIR / f"{asset_clean}_{token}.csv"
        if path.exists():
            return path

    return canonical_path

def get_session_path() -> Path:
    """Get the path to the sessions JSONL file."""
    return SESSIONS_DIR / "sessions.jsonl"

def generate_session_id() -> str:
    """Generate a unique session ID."""
    return f"sess_{uuid.uuid4().hex[:8]}"

def timeframe_to_str(minutes: int) -> str:
    """
    Convert integer minutes to canonical storage timeframe string.

    Always `{N}m` so history, indicators, and Ask AI share one filename scheme
    (`60m` not `1h`, `240m` not `4h`, `1440m` not `1d`).
    """
    return f"{max(1, int(minutes))}m"

def log_session(session_data: Dict[str, Any]) -> None:
    """Log a collection session to the sessions JSONL file."""
    session_path = get_session_path()
    with open(session_path, "a", encoding="utf-8") as f:
        json.dump(session_data, f)
        f.write("\n")

def read_candles(asset: str, timeframe_str: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Read candles from CSV, sorted ascending by timestamp. Returns oldest to newest."""
    path = get_candle_path(asset, timeframe_str)
    if not path.exists():
        return []
        
    try:
        df = pd.read_csv(path)
        if df.empty:
            return []
            
        # Ensure it's sorted by timestamp ascending
        df = df.sort_values(by="timestamp", ascending=True)
        
        if limit is not None and limit > 0:
            df = df.tail(limit)
            
        # Replace NaNs with None/null for JSON serialization
        df = df.where(pd.notnull(df), None)
            
        return df.to_dict(orient="records")
    except Exception as e:
        raise RuntimeError(f"Failed to read candles for {asset} {timeframe_str}: {e}") from e


@contextmanager
def _candle_file_lock(path: Path, timeout_s: float = 10.0, poll_s: float = 0.05):
    """Acquire an inter-process sidecar lock for a candle CSV file."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    deadline = time.monotonic() + timeout_s
    fd = None

    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for candle file lock: {lock_path}")
            time.sleep(poll_s)

    try:
        yield
    finally:
        os.close(fd)
        try:
            os.unlink(lock_path)
        except FileNotFoundError:
            pass

def upsert_candles(asset: str, timeframe_str: str, candles: List[Dict[str, Any]], session_id: str, source: str) -> int:
    """
    Upsert candles into the CSV file.
    Deduplicates by timestamp (new values overwrite old).
    Maintains ascending sort order.
    Returns the number of candles written.
    """
    if not candles:
        return 0
        
    asset_clean = normalize_asset(asset)
    if not asset_clean:
        raise ValueError(f"Cannot normalize asset: {asset!r}")

    # Prefer get_candle_path (tests may patch it). If resolution landed on a legacy
    # alias file (1h/4h/1d), redirect the write to the canonical minute form so new
    # data always consolidates into *_60m.csv / *_240m.csv / *_1440m.csv.
    tf = normalize_timeframe_str(timeframe_str)
    path = get_candle_path(asset_clean, tf)
    legacy_by_canonical = {
        "60m": "_1h.csv",
        "240m": "_4h.csv",
        "1440m": "_1d.csv",
    }
    legacy_suffix = legacy_by_canonical.get(tf)
    if legacy_suffix and path.name.endswith(legacy_suffix):
        path = path.parent / f"{asset_clean}_{tf}.csv"
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    
    # Format incoming candles
    new_rows = []
    for c in candles:
        try:
            ts_raw = c.get("timestamp", c.get("time"))
            if ts_raw is None:
                raise ValueError("missing timestamp")

            ts_val = int(float(ts_raw))
            if ts_val < 1000000000:
                raise ValueError(f"invalid timestamp: {ts_val}")

            new_rows.append({
                "timestamp": ts_val,
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
                "volume": float(c.get("volume", 0.0)),
                "session_id": session_id,
                "source": source,
                "created_at": created_at
            })
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Skipping malformed candle for %s %s: %r (%s)", asset_clean, tf, c, exc)
            continue

    if not new_rows:
        return 0
        
    new_df = pd.DataFrame(new_rows)

    try:
        with _candle_file_lock(path):
            if path.exists():
                existing_df = pd.read_csv(path)
                combined_df = pd.concat([existing_df, new_df], ignore_index=True)
            else:
                combined_df = new_df.copy()

            # Sanitize numeric columns to prevent comparison or typing errors.
            for col in ["timestamp", "open", "high", "low", "close", "volume"]:
                if col in combined_df.columns:
                    combined_df[col] = pd.to_numeric(combined_df[col], errors="coerce")

            # Drop invalid critical OHLC rows rather than propagating impossible candles.
            combined_df = combined_df.dropna(subset=["timestamp", "open", "high", "low", "close"])
            if "volume" in combined_df.columns:
                combined_df["volume"] = combined_df["volume"].fillna(0.0)

            combined_df["timestamp"] = combined_df["timestamp"].astype(int)

            # Deduplicate by timestamp, keeping the last (newest) entry
            combined_df = combined_df.drop_duplicates(subset=["timestamp"], keep="last")

            # Sort ascending
            combined_df = combined_df.sort_values(by="timestamp", ascending=True)

            # Atomic write: write to temp file then rename
            temp_path = path.with_suffix(".csv.tmp")
            combined_df.to_csv(temp_path, index=False, columns=CANDLE_COLUMNS)
            os.replace(temp_path, path)

        return len(new_df)
    except Exception as e:
        raise RuntimeError(f"Failed to upsert candles for {asset} {timeframe_str}: {e}") from e


def delete_candles(asset: str, timeframe_str: Optional[str] = None) -> int:
    """
    Delete candle CSV files for a given asset.
    If timeframe_str is specified, deletes only that timeframe's file.
    Otherwise, deletes all timeframes for the asset.
    Returns the number of files deleted.
    """
    asset_clean = normalize_asset(asset)
    if not asset_clean:
        raise ValueError(f"Cannot normalize asset: {asset!r}")

    files_deleted = 0
    if timeframe_str:
        # Delete every alias candidate so legacy 1h/4h/1d files do not linger.
        seen = set()
        for token in timeframe_path_candidates(timeframe_str):
            path = CANDLES_DIR / f"{asset_clean}_{token}.csv"
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            if path.exists():
                path.unlink()
                files_deleted += 1
    else:
        for path in CANDLES_DIR.glob(f"{asset_clean}_*.csv"):
            if path.exists():
                path.unlink()
                files_deleted += 1
    return files_deleted
