import logging
from collections import Counter
from typing import Any, Dict, List


logger = logging.getLogger(__name__)
MIN_VALID_TIMESTAMP = 1_000_000_000


def _coerce_float(value: Any, field_name: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric") from exc


def _validate_timestamp(value: Any) -> float:
    timestamp = _coerce_float(value, "timestamp")
    if timestamp < MIN_VALID_TIMESTAMP:
        raise ValueError(f"timestamp must be >= {MIN_VALID_TIMESTAMP}")
    return timestamp


def _parse_candle_row(raw_candle: Any) -> Dict[str, float]:
    if isinstance(raw_candle, dict):
        timestamp = _validate_timestamp(raw_candle.get("timestamp"))
        return {
            "timestamp": timestamp,
            "open": _coerce_float(raw_candle.get("open"), "open"),
            "high": _coerce_float(raw_candle.get("high"), "high"),
            "low": _coerce_float(raw_candle.get("low"), "low"),
            "close": _coerce_float(raw_candle.get("close"), "close"),
            "volume": _coerce_float(raw_candle.get("volume", 0.0), "volume"),
        }

    if isinstance(raw_candle, (list, tuple)) and len(raw_candle) >= 5:
        timestamp = _validate_timestamp(raw_candle[0])
        return {
            "timestamp": timestamp,
            "open": _coerce_float(raw_candle[1], "open"),
            "high": _coerce_float(raw_candle[3], "high"),
            "low": _coerce_float(raw_candle[4], "low"),
            "close": _coerce_float(raw_candle[2], "close"),
            "volume": _coerce_float(raw_candle[5], "volume") if len(raw_candle) >= 6 else 0.0,
        }

    raise ValueError("candle must be a dict or list/tuple with at least 5 values")


def parse_payload_candles(raw_candles: Any) -> List[Dict[str, float]]:
    """Return normalized candle dicts with timestamp/open/high/low/close/volume."""
    if not isinstance(raw_candles, list):
        logger.warning("Rejected candle payload: expected list, got %s", type(raw_candles).__name__)
        return []

    candles: List[Dict[str, float]] = []
    for raw_candle in raw_candles:
        try:
            candles.append(_parse_candle_row(raw_candle))
        except ValueError as exc:
            logger.warning("Rejected candle row: %s (%r)", exc, raw_candle)
    return candles


def aggregate_history_points(points: List[Any], timeframe_min: int) -> List[Dict[str, float]]:
    """Aggregate [timestamp, price] points into OHLCV candles."""
    if not isinstance(points, list):
        logger.warning("Rejected history points payload: expected list, got %s", type(points).__name__)
        return []

    bucket_s = max(1, int(timeframe_min)) * 60
    buckets: Dict[int, Dict[str, float]] = {}

    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            logger.warning("Rejected history point: expected [timestamp, price], got %r", point)
            continue

        try:
            timestamp = _validate_timestamp(point[0])
            price = _coerce_float(point[1], "price")
        except ValueError as exc:
            logger.warning("Rejected history point: %s (%r)", exc, point)
            continue

        bucket_start = int(timestamp // bucket_s) * bucket_s
        candle = buckets.get(bucket_start)
        if candle is None:
            buckets[bucket_start] = {
                "timestamp": float(bucket_start),
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 1.0,
            }
            continue

        candle["high"] = max(candle["high"], price)
        candle["low"] = min(candle["low"], price)
        candle["close"] = price
        candle["volume"] += 1.0

    return [buckets[key] for key in sorted(buckets)]


def detect_timeframe_minutes(candles: List[Dict[str, Any]]) -> int:
    """Detect dominant timeframe from candle timestamp deltas."""
    if len(candles) < 2:
        return 1

    sorted_candles = sorted(candles, key=lambda candle: candle.get("timestamp", 0))
    diffs_s: List[int] = []
    for index in range(1, min(len(sorted_candles), 200)):
        try:
            diff = float(sorted_candles[index].get("timestamp")) - float(sorted_candles[index - 1].get("timestamp"))
        except (TypeError, ValueError):
            continue
        if diff > 0:
            diffs_s.append(int(round(diff)))

    if not diffs_s:
        return 1

    rounded = [max(60, int(round(diff / 60.0)) * 60) for diff in diffs_s]
    seconds = Counter(rounded).most_common(1)[0][0]
    return max(1, int(seconds // 60))
