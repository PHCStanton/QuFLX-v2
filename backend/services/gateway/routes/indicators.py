"""
OPT-1: In-process indicator calculation (no subprocess).

Replaces the previous asyncio.create_subprocess_exec() architecture with:
  1. Direct import of TechnicalIndicatorsPipeline + IndicatorCalculator
  2. CPU-bound work offloaded to asyncio.to_thread() (non-blocking gateway event loop)
  3. Centralized DataFrame caching in backend.utils.indicator_utils so this route
     remains a thin payload validation, calculation, and response adapter.

Expected improvement: ~500ms → ~50ms per cached request without duplicate route cache state.
"""

import asyncio
import logging
import pandas as pd
import numpy as np
from typing import Dict, Any, Iterable, Optional, Set, Tuple
from fastapi import APIRouter, HTTPException, Body

from backend.utils.data_store import get_candle_path
from backend.utils.asset_utils import normalize_asset
from backend.utils.indicator_utils import calculate_indicators_for_asset

router = APIRouter()
logger = logging.getLogger("gateway.indicators")


# ── Series extraction helpers (vectorized — OPT-2 already applied here) ─────

NUMERIC_SERIES_COLUMNS = [
    "sma_20", "ema_16", "ema_89", "wma_20",
    "rsi_14", "rsi_21", "stoch_k", "stoch_d", "williams_r", "roc_10",
    "macd", "macd_signal", "macd_histogram",
    "bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_percent",
    "atr_14", "atr_21", "adx", "plus_di", "minus_di",
    "schaff_tc", "demarker", "cci",
    "supertrend",
    "support_level", "resistance_level",
    "ema_21", "ema_50", "ema_100",
    # INC-4: S/R Enhancement columns (Phases 1-5)
    "resistance_zone_upper", "resistance_zone_lower",
    "support_zone_upper", "support_zone_lower",
    "dist_to_resistance", "dist_to_support",
    "sr_flip_price",
]
STRING_SERIES_COLUMNS = ["supertrend_direction", "resistance_freshness", "support_freshness"]
BOOL_SERIES_COLUMNS = ["sr_flip"]
INT_SERIES_COLUMNS = ["resistance_touch_count", "support_touch_count"]

ALL_SERIES_COLUMNS = (
    NUMERIC_SERIES_COLUMNS
    + STRING_SERIES_COLUMNS
    + BOOL_SERIES_COLUMNS
    + INT_SERIES_COLUMNS
)

# Frontend requests one representative key for grouped indicators. Expand those
# keys to the companion series required for rendering while still omitting
# unrelated indicators from the response payload.
REQUESTED_SERIES_GROUPS = {
    "macd": {"macd", "macd_signal", "macd_histogram"},
    "macd_histogram": {"macd", "macd_signal", "macd_histogram"},
    "bollinger_bands": {"bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_percent"},
    "bb_middle": {"bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_percent"},
    "bb_upper": {"bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_percent"},
    "bb_lower": {"bb_upper", "bb_middle", "bb_lower", "bb_width", "bb_percent"},
    "adx": {"adx", "plus_di", "minus_di"},
    "stoch": {"stoch_k", "stoch_d"},
    "stoch_k": {"stoch_k", "stoch_d"},
    "stoch_d": {"stoch_k", "stoch_d"},
    "supertrend": {"supertrend", "supertrend_direction"},
    "ema_cross": {"ema_21", "ema_50", "ema_100"},
    "ema_21": {"ema_21", "ema_50", "ema_100"},
    "support_resistance": {
        "support_level", "resistance_level",
        "resistance_zone_upper", "resistance_zone_lower",
        "support_zone_upper", "support_zone_lower",
        "dist_to_resistance", "dist_to_support",
        "resistance_freshness", "support_freshness",
        "resistance_touch_count", "support_touch_count",
        "sr_flip", "sr_flip_price",
    },
    "support_level": {
        "support_level", "resistance_level",
        "resistance_zone_upper", "resistance_zone_lower",
        "support_zone_upper", "support_zone_lower",
        "dist_to_resistance", "dist_to_support",
        "resistance_freshness", "support_freshness",
        "resistance_touch_count", "support_touch_count",
        "sr_flip", "sr_flip_price",
    },
    "resistance_level": {
        "support_level", "resistance_level",
        "resistance_zone_upper", "resistance_zone_lower",
        "support_zone_upper", "support_zone_lower",
        "dist_to_resistance", "dist_to_support",
        "resistance_freshness", "support_freshness",
        "resistance_touch_count", "support_touch_count",
        "sr_flip", "sr_flip_price",
    },
    "rsi": {"rsi_14"},
    "atr": {"atr_14"},
    "stc": {"schaff_tc"},
    "roc": {"roc_10"},
}


def _requested_series_columns(requested_indicators: Optional[Iterable[Any]]) -> Optional[Set[str]]:
    """Return requested output columns, or None to preserve the legacy full payload."""
    if not requested_indicators:
        return None

    if isinstance(requested_indicators, str):
        indicator_values = (requested_indicators,)
    else:
        try:
            indicator_values = iter(requested_indicators)
        except TypeError:
            return None

    requested_columns: Set[str] = set()
    for indicator in indicator_values:
        if not isinstance(indicator, str):
            continue
        key = indicator.strip()
        if not key:
            continue
        requested_columns.update(REQUESTED_SERIES_GROUPS.get(key, {key}))

    return requested_columns or None


def _filter_columns(columns: Iterable[str], requested_columns: Optional[Set[str]]) -> list:
    if requested_columns is None:
        return list(columns)
    return [col for col in columns if col in requested_columns]


def _extract_numeric(result_df: pd.DataFrame, col_name: str) -> list:
    if col_name not in result_df.columns:
        return []
    valid = result_df[["timestamp", col_name]].dropna()
    if valid.empty:
        return []
    times = valid["timestamp"].values.astype("float64").astype("int64")
    values = valid[col_name].values.astype("float64")
    return [{"time": int(t), "value": float(v)} for t, v in zip(times, values)]


def _extract_string(result_df: pd.DataFrame, col_name: str) -> list:
    if col_name not in result_df.columns:
        return []
    valid = result_df[["timestamp", col_name]].dropna()
    if valid.empty:
        return []
    # String columns are small — iterrows acceptable here
    return [
        {"time": int(float(row["timestamp"])), "value": str(row[col_name])}
        for _, row in valid.iterrows()
    ]


def _extract_bool(result_df: pd.DataFrame, col_name: str) -> list:
    if col_name not in result_df.columns:
        return []
    valid = result_df[["timestamp", col_name]].dropna()
    if valid.empty:
        return []
    times = valid["timestamp"].values.astype("float64").astype("int64")
    values = valid[col_name].values
    return [{"time": int(t), "value": bool(v)} for t, v in zip(times, values)]


def _extract_int(result_df: pd.DataFrame, col_name: str) -> list:
    if col_name not in result_df.columns:
        return []
    valid = result_df[["timestamp", col_name]].dropna()
    if valid.empty:
        return []
    times = valid["timestamp"].values.astype("float64").astype("int64")
    values = valid[col_name].values
    return [{"time": int(t), "value": int(v)} for t, v in zip(times, values)]


def _build_series(
    result_df: pd.DataFrame,
    requested_indicators: Optional[Iterable[Any]] = None,
) -> Dict[str, list]:
    """Build a response series dict, filtered to requested indicators when provided."""
    series: Dict[str, list] = {}
    requested_columns = _requested_series_columns(requested_indicators)

    for col in _filter_columns(NUMERIC_SERIES_COLUMNS, requested_columns):
        series[col] = _extract_numeric(result_df, col)
    for col in _filter_columns(STRING_SERIES_COLUMNS, requested_columns):
        series[col] = _extract_string(result_df, col)
    for col in _filter_columns(BOOL_SERIES_COLUMNS, requested_columns):
        series[col] = _extract_bool(result_df, col)
    for col in _filter_columns(INT_SERIES_COLUMNS, requested_columns):
        series[col] = _extract_int(result_df, col)

    return series


# ── CPU-bound calculation (runs in thread pool via asyncio.to_thread) ────────

def _calculate_in_thread(
    asset: str,
    pipeline_params: Dict[str, Any],
    current_candle: Optional[Dict[str, Any]],
    timeframe_min: int = 1,
    requested_indicators: Optional[Iterable[Any]] = None,
) -> Tuple[pd.DataFrame, Dict[str, list], int]:
    """
    Synchronous calculation — safe to run in a thread pool.
    Returns (result_df, series_dict, row_count).

    Fix 2: timeframe_min is forwarded to calculate_indicators() so the pipeline
    resamples to the correct grid (e.g. 5min for a 5m CSV) instead of always
    using the hardcoded 1min grid.
    """
    result_df, row_count = calculate_indicators_for_asset(
        asset=asset,
        timeframe_min=timeframe_min,
        pipeline_params=pipeline_params,
        current_candle=current_candle,
        requested_indicators=requested_indicators,
    )
    series = _build_series(result_df, requested_indicators)
    return result_df, series, row_count


# ── Parameter mapping (frontend key → pipeline key) ─────────────────────────

def _map_params(custom_params: Dict[str, Any]) -> Dict[str, Any]:
    """Map frontend indicator params to TechnicalIndicatorsPipeline param names."""
    pipeline_params: Dict[str, Any] = {}
    for ind_key, p in custom_params.items():
        if ind_key == "rsi":
            if "period" in p: pipeline_params["rsi_period"] = p["period"]
        elif ind_key == "cci":
            if "period" in p: pipeline_params["cci_period"] = p["period"]
        elif ind_key == "demarker":
            if "period" in p: pipeline_params["demarker_period"] = p["period"]
        elif ind_key in ("macd_histogram", "macd"):
            if "fast" in p: pipeline_params["macd_fast"] = p["fast"]
            if "slow" in p: pipeline_params["macd_slow"] = p["slow"]
            if "signal" in p: pipeline_params["macd_signal"] = p["signal"]
        elif ind_key == "supertrend":
            if "period" in p: pipeline_params["supertrend_period"] = p["period"]
            if "multiplier" in p: pipeline_params["supertrend_multiplier"] = p["multiplier"]
        elif ind_key in ("ema", "ema_16"):
            if "period" in p: pipeline_params["ema_fast"] = p["period"]
        elif ind_key == "adx":
            if "period" in p: pipeline_params["adx_period"] = p["period"]
        elif ind_key in ("atr", "atr_14"):
            if "period" in p: pipeline_params["atr_period"] = p["period"]
        elif ind_key == "atr_21":
            if "period" in p: pipeline_params["atr_period_2"] = p["period"]
        elif ind_key in ("stc", "schaff_tc"):
            if "fast" in p: pipeline_params["schaff_fast"] = p["fast"]
            if "slow" in p: pipeline_params["schaff_slow"] = p["slow"]
            if "period" in p:
                pipeline_params["schaff_d_macd"] = p["period"]
                pipeline_params["schaff_d_pf"] = p["period"]
        elif ind_key in ("bollinger_bands", "bb_middle"):
            if "period" in p: pipeline_params["bb_period"] = p["period"]
            if "stdDev" in p: pipeline_params["bb_std"] = p["stdDev"]
            elif "std" in p: pipeline_params["bb_std"] = p["std"]
        elif ind_key == "support_resistance":
            if "period" in p: pipeline_params["support_resistance_period"] = p["period"]
        elif ind_key == "ema_cross":
            if "fast" in p: pipeline_params["ema_cross_fast"] = p["fast"]
            if "med" in p: pipeline_params["ema_cross_med"] = p["med"]
            if "slow" in p: pipeline_params["ema_cross_slow"] = p["slow"]
    return pipeline_params


# ── Route ────────────────────────────────────────────────────────────────────

@router.post("")
async def calculate_indicators(payload: Dict[str, Any] = Body(...)):
    """
    Calculate technical indicators for a given asset and timeframe.

    OPT-1: Runs TechnicalIndicatorsPipeline in-process via asyncio.to_thread().
    No subprocess spawn — ~10x faster than the previous architecture.
    """
    asset = payload.get("asset")
    if not asset:
        raise HTTPException(status_code=400, detail="asset required")
    # Normalize immediately — ensures consistent cache keys regardless of input format
    asset = normalize_asset(asset)

    timeframe = payload.get("timeframe", "1m")
    indicators = payload.get("indicators", [])
    params = payload.get("params", {})
    current_candle = payload.get("current_candle")

    # ── Resolve timeframe to minutes ─────────────────────────────────────────
    timeframe_min = 1
    if isinstance(timeframe, str):
        tf = timeframe.strip().lower()
        if tf == "ticks":
            raise HTTPException(
                status_code=400,
                detail="Indicators are not supported for 'ticks' timeframe",
            )
        if tf.endswith("s"):
            raise HTTPException(
                status_code=400,
                detail=f"Indicators are not supported for seconds timeframe: {timeframe}",
            )
        if tf.endswith("m"):
            try:
                timeframe_min = max(1, int(tf[:-1]))
            except Exception:
                timeframe_min = 1
        elif tf.endswith("h"):
            try:
                timeframe_min = max(1, int(tf[:-1]) * 60)
            except Exception:
                timeframe_min = 1
        elif tf.isdigit():
            timeframe_min = max(1, int(tf))

    # ── Locate history CSV ────────────────────────────────────────────────────
    csv_path = get_candle_path(asset, f"{timeframe_min}m")
    if not csv_path or not csv_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"History not found for {asset} @ {timeframe_min}m",
        )

    # ── Map frontend params → pipeline params ─────────────────────────────────
    pipeline_params = _map_params(params or {})

    try:
        # Run calculation in thread pool (non-blocking). Indicator DataFrame
        # caching is owned by backend.utils.indicator_utils.calculate_indicators_for_asset().
        result_df, series, row_count = await asyncio.to_thread(
            _calculate_in_thread,
            asset,
            pipeline_params,
            current_candle,
            timeframe_min,  # Fix 2: pass actual timeframe to pipeline
            indicators,
        )

        return {
            "ok": True,
            "asset": asset,
            "timeframe": timeframe_min,
            "series": series,
            "count": row_count,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Indicators failed for {asset}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
