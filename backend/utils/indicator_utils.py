import json
import time
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from backend.services.strategy.indicators import TechnicalIndicatorsPipeline
from backend.utils.asset_utils import normalize_asset
from backend.utils.data_store import get_candle_path, timeframe_to_str

# Longer TTL avoids re-running the full pipeline on rapid Ask AI clicks.
# Cache still invalidates when CSV mtime changes (see calculate_indicators_for_asset).
_INDICATOR_CACHE_TTL_SECONDS = 30.0
_INDICATOR_CACHE: Dict[Tuple[str, int, str], Tuple[float, float, pd.DataFrame, int]] = {}
_INDICATOR_CACHE_LOCK = Lock()

# Ask AI only needs recent structure — full multi-year CSVs (100k+ rows) dominate latency.
# 300 bars covers EMA-50/MACD/BB/S/R warm-up with headroom on 1m–1h charts.
AI_EDGE_MAX_ROWS = 300

# ── AI Edge Pack ──────────────────────────────────────────────────────────────
# Curated essentials for binary-options confluence. Used by Ask AI injection to:
#   1) run a lean pipeline profile (skip low-signal oscillators)
#   2) inject a compact scalar summary + short series tails (not 30 full series)

AI_EDGE_PROFILE = "ai_edge"

# Keys passed through cache signature / family resolution (edge profile is authoritative).
AI_EDGE_REQUESTED_INDICATORS: List[str] = [
    "rsi_14",
    "adx",
    "plus_di",
    "minus_di",
    "supertrend",
    "supertrend_direction",
    "ema_16",
    "ema_21",
    "ema_50",
    "macd",
    "macd_signal",
    "macd_histogram",
    "atr_14",
    "bb_middle",
    "bb_upper",
    "bb_lower",
    "bb_width",
    "bb_percent",
    "support_resistance",
]

# Display-name → column for short series tails sent to the model.
AI_EDGE_SNAPSHOT_MAP: List[Tuple[str, str]] = [
    ("RSI", "rsi_14"),
    ("ADX", "adx"),
    ("Plus DI", "plus_di"),
    ("Minus DI", "minus_di"),
    ("SuperTrend", "supertrend"),
    ("SuperTrend Direction", "supertrend_direction"),
    ("EMA", "ema_16"),
    ("EMA Cross-Over", "ema_21"),
    ("EMA 50", "ema_50"),
    ("MACD", "macd"),
    ("MACD Signal", "macd_signal"),
    ("MACD Histogram", "macd_histogram"),
    ("ATR", "atr_14"),
    ("Bollinger Bands", "bb_middle"),
    ("BB Upper", "bb_upper"),
    ("BB Lower", "bb_lower"),
    ("BB Width", "bb_width"),
    ("Support & Resistance", "support_level"),
    ("Resistance Level", "resistance_level"),
    ("Distance to Resistance %", "dist_to_resistance"),
    ("Distance to Support %", "dist_to_support"),
    ("Resistance Freshness", "resistance_freshness"),
    ("Support Freshness", "support_freshness"),
    ("S/R Flip", "sr_flip"),
]

# Full catalog kept for chart / non-edge callers.
_FULL_INDICATOR_SNAPSHOT_MAP: List[Tuple[str, str]] = [
    ("RSI", "rsi_14"),
    ("CCI", "cci"),
    ("MACD Histogram", "macd_histogram"),
    ("DeMarker", "demarker"),
    ("ADX", "adx"),
    ("ATR", "atr_14"),
    ("Schaff Trend Cycle", "schaff_tc"),
    ("SuperTrend", "supertrend"),
    ("EMA", "ema_16"),
    ("Bollinger Bands", "bb_middle"),
    ("Support & Resistance", "support_level"),
    ("EMA Cross-Over", "ema_21"),
    ("RSI 21", "rsi_21"),
    ("MACD", "macd"),
    ("MACD Signal", "macd_signal"),
    ("BB Upper", "bb_upper"),
    ("BB Lower", "bb_lower"),
    ("BB Width", "bb_width"),
    ("ATR 21", "atr_21"),
    ("Plus DI", "plus_di"),
    ("Minus DI", "minus_di"),
    ("Stochastic %K", "stoch_k"),
    ("Stochastic %D", "stoch_d"),
    ("Williams %R", "williams_r"),
    ("ROC 10", "roc_10"),
    ("EMA 50", "ema_50"),
    ("EMA 100", "ema_100"),
    ("SuperTrend Direction", "supertrend_direction"),
    ("Resistance Level", "resistance_level"),
    ("Distance to Resistance %", "dist_to_resistance"),
    ("Distance to Support %", "dist_to_support"),
    ("Resistance Freshness", "resistance_freshness"),
    ("Support Freshness", "support_freshness"),
    ("S/R Flip", "sr_flip"),
]


def _build_cache_key(
    normalized_asset: str,
    timeframe_min: int,
    pipeline_params: Optional[Dict[str, Any]],
    requested_indicators: Optional[Any] = None,
    profile: Optional[str] = None,
) -> Tuple[str, int, str]:
    params_signature = json.dumps(
        {
            "params": pipeline_params or {},
            "requested": requested_indicators or [],
            "profile": profile or "",
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return normalized_asset, timeframe_min, params_signature


def calculate_indicators_for_asset(
    asset: str,
    timeframe_min: int,
    pipeline_params: Optional[Dict[str, Any]] = None,
    current_candle: Optional[Dict[str, Any]] = None,
    requested_indicators: Optional[Any] = None,
    profile: Optional[str] = None,
    max_rows: Optional[int] = None,
) -> Tuple[pd.DataFrame, int]:
    """
    Calculate indicators for one asset/timeframe using the in-process pipeline.
    Safe to call from asyncio.to_thread().

    profile:
      - None / "" → full or family-filtered pipeline (chart path)
      - "ai_edge" → lean essential set for Ask AI (also defaults max_rows to AI_EDGE_MAX_ROWS)
    max_rows:
      - When set, only the last N bars are used after sort/dedupe (major Ask AI speed win).
    """
    normalized_asset = normalize_asset(asset)
    profile_key = str(profile or "").strip().lower() or None
    if max_rows is None and profile_key == AI_EDGE_PROFILE:
        max_rows = AI_EDGE_MAX_ROWS

    cache_key = _build_cache_key(
        normalized_asset,
        timeframe_min,
        pipeline_params,
        requested_indicators,
        f"{profile_key or ''}|mr={max_rows or 0}",
    )
    csv_path = get_candle_path(normalized_asset, timeframe_to_str(timeframe_min))
    if not csv_path or not csv_path.exists():
        raise FileNotFoundError(f"History not found for {normalized_asset} @ {timeframe_min}m")

    if current_candle is None:
        csv_mtime = float(csv_path.stat().st_mtime)
        now = time.monotonic()
        with _INDICATOR_CACHE_LOCK:
            cached = _INDICATOR_CACHE.get(cache_key)
            if cached and cached[0] == csv_mtime and (now - cached[1]) < _INDICATOR_CACHE_TTL_SECONDS:
                return cached[2], cached[3]

    df = pd.read_csv(csv_path)
    df.columns = [str(col).lower() for col in df.columns]

    # Ensure chronological order and unique timestamps before any append/pipeline work.
    # Out-of-order or duplicate bars produce garbage multi-period indicators (RSI/MACD/etc).
    if not df.empty and "timestamp" in df.columns:
        df = df.sort_values("timestamp", kind="mergesort")
        df = df.drop_duplicates(subset=["timestamp"], keep="last")
        df = df.reset_index(drop=True)

    # Tail window before live-candle append so the open bar still lands at the end.
    if max_rows is not None and max_rows > 0 and len(df) > max_rows:
        df = df.iloc[-int(max_rows):].reset_index(drop=True)

    if current_candle:
        if not isinstance(current_candle, dict):
            raise TypeError("current_candle must be a mapping")

        def _required_float(field_name: str) -> float:
            raw_value = current_candle.get(field_name)
            if raw_value is None:
                raise ValueError(f"current_candle is missing required field: {field_name}")
            try:
                return float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"current_candle field '{field_name}' must be numeric") from exc

        ts = current_candle.get("time") or current_candle.get("timestamp")
        if ts is None:
            raise ValueError("current_candle is missing required field: timestamp")

        try:
            timestamp = float(ts)
        except (TypeError, ValueError) as exc:
            raise ValueError("current_candle field 'timestamp' must be numeric") from exc

        new_row = {
            "timestamp": timestamp,
            "open": _required_float("open"),
            "high": _required_float("high"),
            "low": _required_float("low"),
            "close": _required_float("close"),
        }
        if not df.empty and float(df.iloc[-1]["timestamp"]) == float(ts):
            for key, value in new_row.items():
                df.loc[df.index[-1], key] = value
        else:
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
            # Re-sort/dedupe if the live candle arrived out of order.
            df = df.sort_values("timestamp", kind="mergesort")
            df = df.drop_duplicates(subset=["timestamp"], keep="last")
            df = df.reset_index(drop=True)

    if df.empty:
        raise ValueError(f"History file is empty: {csv_path}")

    pipeline = TechnicalIndicatorsPipeline(config={"indicator_params": pipeline_params or {}})
    result_df = pipeline.calculate_indicators(
        df,
        timeframe_min=timeframe_min,
        requested_indicators=requested_indicators,
        profile=profile_key,
    )

    if current_candle is None:
        with _INDICATOR_CACHE_LOCK:
            _INDICATOR_CACHE[cache_key] = (
                csv_mtime,
                time.monotonic(),
                result_df,
                len(result_df),
            )

    return result_df, len(result_df)


def build_indicator_snapshots(
    result_df: pd.DataFrame,
    tail_count: int = 50,
    edge_only: bool = False,
) -> Dict[str, list]:
    """
    Build AI-friendly indicator snapshots keyed to align with frontend labels
    where possible, while still supplementing with additional backend-only series.

    edge_only=True restricts to the AI Edge Pack series (Ask AI path).
    """
    indicator_map = AI_EDGE_SNAPSHOT_MAP if edge_only else _FULL_INDICATOR_SNAPSHOT_MAP
    snapshots: Dict[str, list] = {}

    for display_name, column_name in indicator_map:
        points = _extract_points(result_df, column_name, tail_count)
        if points:
            snapshots[display_name] = points

    return snapshots


def build_ai_edge_pack(result_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compact scalar summary for Ask AI — high signal, low tokens.

    Models should prefer this over long series tails when both are present.
    """
    def last(col: str) -> Any:
        return _last_scalar(result_df, col)

    def slope(col: str) -> Optional[float]:
        if col not in result_df.columns:
            return None
        series = result_df[col].dropna()
        if len(series) < 2:
            return None
        try:
            return float(series.iloc[-1] - series.iloc[-2])
        except (TypeError, ValueError):
            return None

    adx = last("adx")
    plus_di = last("plus_di")
    minus_di = last("minus_di")
    st_dir = last("supertrend_direction")
    rsi = last("rsi_14")
    macd_hist = last("macd_histogram")
    macd_hist_slope = slope("macd_histogram")
    ema_16 = last("ema_16")
    ema_21 = last("ema_21")
    ema_50 = last("ema_50")
    atr_14 = last("atr_14")
    bb_width = last("bb_width")
    bb_percent = last("bb_percent")
    support = last("support_level")
    resistance = last("resistance_level")
    dist_s = last("dist_to_support")
    dist_r = last("dist_to_resistance")
    support_fresh = last("support_freshness")
    resistance_fresh = last("resistance_freshness")
    sr_flip = last("sr_flip")
    close = last("close")

    # Regime from ADX
    regime = "unknown"
    if isinstance(adx, (int, float)):
        regime = "trending" if float(adx) >= 25 else "ranging"

    # Bias: SuperTrend first, then DI / EMA stack
    bias = "neutral"
    st_norm = str(st_dir).strip().lower() if st_dir is not None else ""
    if st_norm in {"up", "long", "bull", "bullish", "1"}:
        bias = "bullish"
    elif st_norm in {"down", "short", "bear", "bearish", "-1"}:
        bias = "bearish"
    elif isinstance(plus_di, (int, float)) and isinstance(minus_di, (int, float)):
        if float(plus_di) > float(minus_di):
            bias = "bullish"
        elif float(minus_di) > float(plus_di):
            bias = "bearish"

    ema_stack = "mixed"
    if all(isinstance(v, (int, float)) for v in (ema_16, ema_21, ema_50)):
        if float(ema_16) > float(ema_21) > float(ema_50):
            ema_stack = "bullish"
        elif float(ema_16) < float(ema_21) < float(ema_50):
            ema_stack = "bearish"

    # Simple confluence tally for CALL / PUT / WAIT
    bull_votes = 0
    bear_votes = 0
    if bias == "bullish":
        bull_votes += 1
    elif bias == "bearish":
        bear_votes += 1
    if ema_stack == "bullish":
        bull_votes += 1
    elif ema_stack == "bearish":
        bear_votes += 1
    if isinstance(macd_hist_slope, float):
        if macd_hist_slope > 0:
            bull_votes += 1
        elif macd_hist_slope < 0:
            bear_votes += 1
    if isinstance(rsi, (int, float)):
        if float(rsi) < 35:
            bull_votes += 1  # oversold bounce bias in trend context
        elif float(rsi) > 75:
            bear_votes += 1
    if isinstance(plus_di, (int, float)) and isinstance(minus_di, (int, float)):
        if float(plus_di) > float(minus_di):
            bull_votes += 1
        elif float(minus_di) > float(plus_di):
            bear_votes += 1

    if bull_votes >= 3 and bull_votes > bear_votes:
        suggested_side = "CALL"
    elif bear_votes >= 3 and bear_votes > bull_votes:
        suggested_side = "PUT"
    else:
        suggested_side = "WAIT"

    confluence_score = max(bull_votes, bear_votes)

    return {
        "regime": regime,
        "bias": bias,
        "ema_stack": ema_stack,
        "suggested_side": suggested_side,
        "confluence_score": confluence_score,
        "bull_votes": bull_votes,
        "bear_votes": bear_votes,
        "adx": adx,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "supertrend_direction": st_dir,
        "rsi_14": rsi,
        "macd_histogram": macd_hist,
        "macd_hist_slope": macd_hist_slope,
        "ema_16": ema_16,
        "ema_21": ema_21,
        "ema_50": ema_50,
        "atr_14": atr_14,
        "bb_width": bb_width,
        "bb_percent": bb_percent,
        "close": close,
        "support": support,
        "resistance": resistance,
        "dist_to_support": dist_s,
        "dist_to_resistance": dist_r,
        "support_freshness": support_fresh,
        "resistance_freshness": resistance_fresh,
        "sr_flip": sr_flip,
    }


# ── Multi-timeframe stack + HTF aggregation ───────────────────────────────────

# Standard ladder for HTF context (minutes).
TF_LADDER_MINUTES: List[int] = [1, 5, 15, 30, 60, 240]


def timeframe_label(minutes: int) -> str:
    """Human/UI label: 60 → 1h, 240 → 4h, else Nm."""
    m = max(1, int(minutes))
    if m % 1440 == 0:
        return f"{m // 1440}d"
    if m % 60 == 0 and m >= 60:
        return f"{m // 60}h"
    return f"{m}m"


def resolve_htf_stack(entry_min: int) -> Dict[str, int]:
    """
    Map entry timeframe to mid + higher TF roles.

    Examples:
      1  → entry=1, mid=5, htf=15
      5  → entry=5, mid=15, htf=60
      15 → entry=15, mid=30, htf=60
      30 → entry=30, mid=60, htf=240
      60 → entry=60, mid=240 (htf omitted if no higher)
    """
    entry = max(1, int(entry_min))
    higher = [t for t in TF_LADDER_MINUTES if t > entry]
    mid = higher[0] if higher else None
    htf = higher[1] if len(higher) > 1 else None
    stack: Dict[str, int] = {"entry": entry}
    if mid is not None:
        stack["mid"] = mid
    if htf is not None:
        stack["htf"] = htf
    return stack


def suggest_expiry_options(entry_min: int, regime: Optional[str] = None) -> Dict[str, Any]:
    """
    Scale binary expiry suggestions with chart/entry timeframe.

    Returns labels suitable for AI + seconds for UI presets.
    """
    entry = max(1, int(entry_min))
    regime_key = str(regime or "").strip().lower()

    # Base ladders by entry TF (seconds).
    if entry <= 1:
        options_s = [15, 30, 60, 180, 300]
        default_s = 60 if regime_key == "trending" else 180
    elif entry <= 5:
        options_s = [60, 180, 300, 900]
        default_s = 300 if regime_key == "trending" else 900
    elif entry <= 15:
        options_s = [300, 900, 1800]
        default_s = 900
    elif entry <= 30:
        options_s = [900, 1800, 3600]
        default_s = 1800
    else:
        options_s = [1800, 3600]
        default_s = 3600

    def _label(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds}s"
        if seconds < 3600:
            return f"{seconds // 60}m"
        return f"{seconds // 3600}h"

    return {
        "options_seconds": options_s,
        "options_labels": [_label(s) for s in options_s],
        "suggested_seconds": default_s,
        "suggested_label": _label(default_s),
        "entry_tf": timeframe_label(entry),
    }


def aggregate_ohlc_dataframe(df: pd.DataFrame, timeframe_min: int) -> pd.DataFrame:
    """Aggregate lower-TF OHLCV bars into higher-TF candles."""
    if df is None or df.empty:
        return pd.DataFrame()

    work = df.copy()
    work.columns = [str(c).lower() for c in work.columns]
    if "timestamp" not in work.columns:
        raise ValueError("aggregate_ohlc_dataframe requires a timestamp column")

    bucket_s = max(1, int(timeframe_min)) * 60
    work["timestamp"] = pd.to_numeric(work["timestamp"], errors="coerce")
    work = work.dropna(subset=["timestamp", "open", "high", "low", "close"])
    if work.empty:
        return pd.DataFrame()

    work["bucket"] = (work["timestamp"].astype("int64") // bucket_s) * bucket_s
    if "volume" not in work.columns:
        work["volume"] = 1.0
    out = (
        work.groupby("bucket", sort=True)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        )
        .reset_index()
        .rename(columns={"bucket": "timestamp"})
    )
    out["timestamp"] = out["timestamp"].astype(float)
    return out


def _read_ohlc_csv(csv_path, max_rows: Optional[int] = None) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df.columns = [str(c).lower() for c in df.columns]
    if not df.empty and "timestamp" in df.columns:
        df = df.sort_values("timestamp", kind="mergesort")
        df = df.drop_duplicates(subset=["timestamp"], keep="last")
        df = df.reset_index(drop=True)
    if max_rows is not None and max_rows > 0 and len(df) > max_rows:
        df = df.iloc[-int(max_rows) :].reset_index(drop=True)
    return df


def load_ohlc_for_timeframe(
    asset: str,
    timeframe_min: int,
    max_rows: int = AI_EDGE_MAX_ROWS,
    allow_aggregate: bool = True,
) -> Tuple[pd.DataFrame, str]:
    """
    Load OHLCV for asset@TF.

    Returns (df, source) where source is ``native`` or ``aggregated_from_1m``.
    When native HTF CSV is missing and allow_aggregate is True, builds bars from 1m.
    """
    normalized_asset = normalize_asset(asset)
    tf_min = max(1, int(timeframe_min))
    csv_path = get_candle_path(normalized_asset, timeframe_to_str(tf_min))

    if csv_path and csv_path.exists():
        df = _read_ohlc_csv(csv_path, max_rows=max_rows)
        if df.empty:
            raise ValueError(f"History file is empty: {csv_path}")
        return df, "native"

    if not allow_aggregate or tf_min <= 1:
        raise FileNotFoundError(f"History not found for {normalized_asset} @ {tf_min}m")

    # Aggregate from denser base: prefer 1m, then 5m if 1m missing.
    base_candidates = [1] + [t for t in TF_LADDER_MINUTES if 1 < t < tf_min]
    last_error: Optional[Exception] = None
    for base_min in base_candidates:
        base_path = get_candle_path(normalized_asset, timeframe_to_str(base_min))
        if not base_path or not base_path.exists():
            continue
        try:
            # Need enough base bars to form max_rows HTF candles.
            base_need = max(max_rows * max(1, tf_min // max(1, base_min)) + 50, max_rows * 2)
            base_df = _read_ohlc_csv(base_path, max_rows=base_need)
            if base_df.empty:
                continue
            ratio = max(1, tf_min // max(1, base_min))
            agg = aggregate_ohlc_dataframe(base_df, timeframe_min=tf_min)
            if max_rows > 0 and len(agg) > max_rows:
                agg = agg.iloc[-int(max_rows) :].reset_index(drop=True)
            if len(agg) < 30:
                last_error = ValueError(
                    f"Not enough aggregated bars for {normalized_asset} @ {tf_min}m from {base_min}m"
                )
                continue
            source = f"aggregated_from_{timeframe_label(base_min)}"
            return agg, source
        except Exception as exc:  # noqa: BLE001 — try next base TF
            last_error = exc
            continue

    if last_error:
        raise FileNotFoundError(
            f"History not found for {normalized_asset} @ {tf_min}m (aggregate failed: {last_error})"
        ) from last_error
    raise FileNotFoundError(f"History not found for {normalized_asset} @ {tf_min}m")


def calculate_indicators_from_df(
    df: pd.DataFrame,
    timeframe_min: int,
    pipeline_params: Optional[Dict[str, Any]] = None,
    requested_indicators: Optional[Any] = None,
    profile: Optional[str] = None,
) -> pd.DataFrame:
    """Run the pipeline on an in-memory OHLCV frame (used for aggregated HTF)."""
    if df is None or df.empty:
        raise ValueError("calculate_indicators_from_df requires non-empty DataFrame")
    profile_key = str(profile or "").strip().lower() or None
    pipeline = TechnicalIndicatorsPipeline(config={"indicator_params": pipeline_params or {}})
    return pipeline.calculate_indicators(
        df.copy(),
        timeframe_min=timeframe_min,
        requested_indicators=requested_indicators,
        profile=profile_key,
    )


def calculate_edge_for_timeframe(
    asset: str,
    timeframe_min: int,
    allow_aggregate: bool = True,
) -> Dict[str, Any]:
    """
    Compute AI edge pack for one TF. Uses native CSV when present; otherwise aggregates.

    Cached via calculate_indicators_for_asset for native paths; aggregated paths use a
    short in-process compute (no disk write).
    """
    normalized_asset = normalize_asset(asset)
    tf_min = max(1, int(timeframe_min))
    csv_path = get_candle_path(normalized_asset, timeframe_to_str(tf_min))

    source = "native"
    if csv_path and csv_path.exists():
        result_df, row_count = calculate_indicators_for_asset(
            normalized_asset,
            tf_min,
            requested_indicators=AI_EDGE_REQUESTED_INDICATORS,
            profile=AI_EDGE_PROFILE,
        )
    else:
        df, source = load_ohlc_for_timeframe(
            normalized_asset,
            tf_min,
            max_rows=AI_EDGE_MAX_ROWS,
            allow_aggregate=allow_aggregate,
        )
        result_df = calculate_indicators_from_df(
            df,
            timeframe_min=tf_min,
            requested_indicators=AI_EDGE_REQUESTED_INDICATORS,
            profile=AI_EDGE_PROFILE,
        )
        row_count = len(result_df)

    pack = build_ai_edge_pack(result_df)
    pack["tf"] = timeframe_label(tf_min)
    pack["tf_min"] = tf_min
    pack["source"] = source
    pack["rows"] = row_count
    return {"pack": pack, "result_df": result_df, "source": source, "rows": row_count}


def build_ai_edge_stack(
    asset: str,
    entry_timeframe_min: int,
    include_higher: bool = True,
) -> Dict[str, Any]:
    """
    Build multi-TF edge context: entry (+ mid + htf when available).

    Safe to call from asyncio.to_thread().
    """
    roles = resolve_htf_stack(entry_timeframe_min)
    layers: Dict[str, Any] = {}
    errors: Dict[str, str] = {}
    entry_df: Optional[pd.DataFrame] = None
    entry_source = "native"

    role_order = ["entry"]
    if include_higher:
        if "mid" in roles:
            role_order.append("mid")
        if "htf" in roles:
            role_order.append("htf")

    for role in role_order:
        tf_min = roles[role]
        try:
            # Entry: prefer native only first; allow aggregate for higher TFs always.
            allow_agg = role != "entry" or tf_min > 1
            computed = calculate_edge_for_timeframe(
                asset,
                tf_min,
                allow_aggregate=allow_agg,
            )
            layers[role] = computed["pack"]
            if role == "entry":
                entry_df = computed["result_df"]
                entry_source = computed["source"]
        except Exception as exc:  # noqa: BLE001 — layer optional except entry
            errors[role] = str(exc)
            if role == "entry":
                raise

    entry_pack = layers["entry"]
    biases = [
        str(layers[r].get("bias") or "neutral")
        for r in ("htf", "mid", "entry")
        if r in layers
    ]
    directional = [b for b in biases if b in ("bullish", "bearish")]
    if directional and all(b == directional[0] for b in directional):
        alignment = directional[0]
    elif directional:
        # HTF wins when mid/entry disagree with it
        htf_bias = str((layers.get("htf") or {}).get("bias") or "neutral")
        mid_bias = str((layers.get("mid") or {}).get("bias") or "neutral")
        if htf_bias in ("bullish", "bearish") and mid_bias == htf_bias:
            alignment = htf_bias
        else:
            alignment = "mixed"
    else:
        alignment = "unknown"

    # Stack-aware side: WAIT if HTF fights entry, else prefer entry suggestion when aligned.
    entry_side = entry_pack.get("suggested_side") or "WAIT"
    htf_bias = str((layers.get("htf") or layers.get("mid") or {}).get("bias") or "neutral")
    if alignment == "mixed" and htf_bias in ("bullish", "bearish"):
        entry_bias = str(entry_pack.get("bias") or "neutral")
        if entry_bias in ("bullish", "bearish") and entry_bias != htf_bias:
            stack_side = "WAIT"
        else:
            stack_side = entry_side
    elif alignment in ("bullish", "bearish"):
        stack_side = "CALL" if alignment == "bullish" and entry_side != "PUT" else (
            "PUT" if alignment == "bearish" and entry_side != "CALL" else entry_side
        )
        if entry_side == "WAIT":
            # Soft lean from alignment only when entry confluence is weak
            stack_side = "WAIT"
    else:
        stack_side = entry_side

    expiry = suggest_expiry_options(entry_timeframe_min, regime=entry_pack.get("regime"))

    return {
        "entry_tf": timeframe_label(roles["entry"]),
        "roles": {k: timeframe_label(v) for k, v in roles.items()},
        "layers": layers,
        "alignment": alignment,
        "suggested_side": stack_side,
        "expiry": expiry,
        "errors": errors or None,
        "entry_source": entry_source,
        "entry_df": entry_df,
    }


def warm_ai_edge_cache(asset: str, timeframe_min: int) -> bool:
    """
    Best-effort precompute of entry TF edge pack (and mid if cheap) to warm the cache.
    Returns True if entry warmed successfully.
    """
    try:
        calculate_edge_for_timeframe(asset, timeframe_min, allow_aggregate=True)
        roles = resolve_htf_stack(timeframe_min)
        mid = roles.get("mid")
        if mid:
            try:
                calculate_edge_for_timeframe(asset, mid, allow_aggregate=True)
            except Exception:
                pass
        return True
    except Exception:
        return False


def _last_scalar(result_df: pd.DataFrame, column_name: str) -> Any:
    if column_name not in result_df.columns:
        return None
    series = result_df[column_name].dropna()
    if series.empty:
        return None
    return _coerce_value(series.iloc[-1])


def _extract_points(result_df: pd.DataFrame, column_name: str, tail_count: int) -> list:
    if column_name not in result_df.columns:
        return []

    valid = result_df[["timestamp", column_name]].dropna()
    if valid.empty:
        return []

    tail = valid.tail(tail_count)
    points = []
    for _, row in tail.iterrows():
        points.append(
            {
                "time": int(float(row["timestamp"])),
                "value": _coerce_value(row[column_name]),
            }
        )
    return points


def _coerce_value(value: Any) -> Any:
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value
    return str(value)
