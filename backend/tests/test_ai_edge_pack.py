"""Tests for AI Edge Pack builders and lean pipeline profile."""

import numpy as np
import pandas as pd
import pytest

from backend.services.strategy.indicators import TechnicalIndicatorsPipeline
from backend.utils.indicator_utils import (
    AI_EDGE_PROFILE,
    AI_EDGE_REQUESTED_INDICATORS,
    build_ai_edge_pack,
    build_indicator_snapshots,
)


def _sample_ohlc(n: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    close = 1.1000 + np.cumsum(rng.normal(0, 0.0003, size=n))
    high = close + rng.uniform(0.0001, 0.0005, size=n)
    low = close - rng.uniform(0.0001, 0.0005, size=n)
    open_ = close + rng.normal(0, 0.0001, size=n)
    ts = np.arange(1_700_000_000, 1_700_000_000 + n * 60, 60, dtype=float)
    return pd.DataFrame(
        {
            "timestamp": ts,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
        }
    )


def test_ai_edge_profile_produces_essentials_not_full_catalog():
    df = _sample_ohlc()
    pipeline = TechnicalIndicatorsPipeline()
    result = pipeline.calculate_indicators(df, timeframe_min=1, profile=AI_EDGE_PROFILE)

    for col in (
        "rsi_14",
        "adx",
        "plus_di",
        "minus_di",
        "macd_histogram",
        "ema_16",
        "ema_21",
        "ema_50",
        "atr_14",
        "bb_width",
        "supertrend_direction",
        "support_level",
        "resistance_level",
    ):
        assert col in result.columns, f"missing edge column: {col}"

    # Low-signal oscillators must not be computed on the edge path.
    for col in ("williams_r", "roc_10", "schaff_tc", "demarker", "cci", "stoch_k", "wma_20", "rsi_21"):
        assert col not in result.columns, f"unexpected non-edge column: {col}"


def test_build_indicator_snapshots_edge_only_filters_series():
    df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "rsi_14": [40.0, 41.0, 42.0],
            "cci": [100.0, 110.0, 120.0],
            "williams_r": [-20.0, -30.0, -40.0],
            "macd_histogram": [0.1, 0.2, 0.3],
        }
    )
    snaps = build_indicator_snapshots(df, tail_count=2, edge_only=True)
    assert "RSI" in snaps
    assert "MACD Histogram" in snaps
    assert "CCI" not in snaps
    assert "Williams %R" not in snaps
    assert len(snaps["RSI"]) == 2


def test_build_ai_edge_pack_derives_regime_bias_and_side():
    df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3, 4],
            "close": [1.1, 1.11, 1.12, 1.13],
            "adx": [20.0, 24.0, 28.0, 30.0],
            "plus_di": [10.0, 14.0, 22.0, 28.0],
            "minus_di": [25.0, 20.0, 15.0, 12.0],
            "supertrend_direction": ["down", "down", "up", "up"],
            "rsi_14": [55.0, 52.0, 48.0, 45.0],
            "macd_histogram": [-0.2, -0.1, 0.05, 0.15],
            "ema_16": [1.10, 1.11, 1.12, 1.13],
            "ema_21": [1.09, 1.10, 1.11, 1.12],
            "ema_50": [1.08, 1.09, 1.10, 1.11],
            "atr_14": [0.001, 0.001, 0.0012, 0.0013],
            "bb_width": [0.02, 0.02, 0.03, 0.035],
            "bb_percent": [0.5, 0.55, 0.6, 0.65],
            "support_level": [1.05, 1.05, 1.06, 1.06],
            "resistance_level": [1.15, 1.15, 1.16, 1.16],
            "dist_to_support": [5.0, 5.5, 5.7, 6.0],
            "dist_to_resistance": [4.0, 3.5, 3.2, 2.8],
            "support_freshness": ["fresh", "fresh", "tested", "tested"],
            "resistance_freshness": ["stale", "stale", "tested", "fresh"],
            "sr_flip": [False, False, False, False],
        }
    )
    pack = build_ai_edge_pack(df)
    assert pack["regime"] == "trending"
    assert pack["bias"] == "bullish"
    assert pack["ema_stack"] == "bullish"
    assert pack["macd_hist_slope"] == pytest.approx(0.1)
    assert pack["suggested_side"] in {"CALL", "PUT", "WAIT"}
    assert pack["confluence_score"] >= 1
    assert pack["rsi_14"] == 45.0


def test_ai_edge_requested_list_is_non_empty_essentials():
    assert "rsi_14" in AI_EDGE_REQUESTED_INDICATORS
    assert "adx" in AI_EDGE_REQUESTED_INDICATORS
    assert "support_resistance" in AI_EDGE_REQUESTED_INDICATORS
    assert "williams_r" not in AI_EDGE_REQUESTED_INDICATORS


def test_ai_edge_max_rows_is_bounded():
    from backend.utils.indicator_utils import AI_EDGE_MAX_ROWS

    assert 100 <= AI_EDGE_MAX_ROWS <= 1000


def test_resolve_htf_stack_ladder():
    from backend.utils.indicator_utils import resolve_htf_stack, suggest_expiry_options, timeframe_label

    assert resolve_htf_stack(1) == {"entry": 1, "mid": 5, "htf": 15}
    assert resolve_htf_stack(5) == {"entry": 5, "mid": 15, "htf": 30}
    assert resolve_htf_stack(15)["htf"] == 60
    assert resolve_htf_stack(60)["mid"] == 240
    assert timeframe_label(60) == "1h"
    assert timeframe_label(15) == "15m"

    exp_1m = suggest_expiry_options(1, regime="trending")
    assert "1m" in exp_1m["options_labels"] or "60s" in exp_1m["options_labels"] or 60 in exp_1m["options_seconds"]
    exp_15m = suggest_expiry_options(15)
    assert 900 in exp_15m["options_seconds"]
    assert exp_15m["suggested_seconds"] >= 300


def test_aggregate_ohlc_dataframe_builds_higher_tf():
    from backend.utils.indicator_utils import aggregate_ohlc_dataframe

    # 10 one-minute bars aligned to a 5m bucket → exactly 2 five-minute bars
    rows = []
    base = 1_700_000_000
    base = base - (base % 300)  # align to 5m
    for i in range(10):
        price = 1.0 + i * 0.01
        rows.append(
            {
                "timestamp": base + i * 60,
                "open": price,
                "high": price + 0.005,
                "low": price - 0.005,
                "close": price + 0.002,
                "volume": 1.0,
            }
        )
    df = pd.DataFrame(rows)
    agg = aggregate_ohlc_dataframe(df, timeframe_min=5)
    assert len(agg) == 2
    assert agg.iloc[0]["open"] == pytest.approx(1.0)
    assert agg.iloc[0]["high"] == pytest.approx(1.0 + 4 * 0.01 + 0.005)
    assert agg.iloc[0]["close"] == pytest.approx(1.0 + 4 * 0.01 + 0.002)
    assert agg.iloc[1]["open"] == pytest.approx(1.0 + 5 * 0.01)
