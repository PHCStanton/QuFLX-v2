# History & Indicator Pipeline Cleanup — Implementation Plan

**Based on:** [History & Indicator Alignment Audit v2026-05](file:///C:/Users/piete/.gemini/antigravity-ide/brain/de0c338d-d3b8-4d6d-bf25-c81d47c57a61/history_indicator_audit.md)  
**Core Principles Reference:** [CORE_PRINCIPLES.md](file:///c:/QuFLX/v2/.agents/CORE_PRINCIPLES.md)  
**Date:** 2026-05-31

---

## User Review Required

> [!IMPORTANT]
> **Breaking change potential:** Removing the `data` and `file` response keys from the history endpoint (Phase 2, Step 6) and removing the `limit` query parameter (Phase 2, Step 7) could break any external consumers we don't know about. The frontend is confirmed safe — `marketStore.js` uses `hist.candles || hist.data` so it works with `candles` alone. But confirm no other tooling (Postman collections, scripts, etc.) depends on these keys.

> [!WARNING]
> **`otc_alert_dispatch.py` dependency:** This script imports `get_recent_history_file` from `history_utils.py`. The plan migrates it to use `data_store.read_candles()` directly. This is a simple 1-line import swap but should be verified with the alert dispatch flow.

## Open Questions

1. **Are there any external consumers** (Postman, CLI scripts, other services) that call `GET /api/v1/history/{asset}` and depend on the `data` or `file` response keys? If unsure, I will keep them as deprecated aliases with a log warning.

2. **Do you want the dual-cache consolidation (Phase 3)** included in this round, or deferred? It's the most complex change (~45 min) but has the highest memory savings.

---

## Proposed Changes

Changes are organized into **4 sequential phases** per Core Principle #2 (Sequential Logic). Each phase has an explicit test gate per Core Principle #3 (Incremental Testing).

---

### Phase 1: Bug Fixes (Core Principle #8 — Zero Silent Failures)

Three surgical fixes that eliminate error swallowing and resource leaks.

---

#### [MODIFY] [history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py)

**Change 1 — Fix `append-candle` error swallowing (Audit BUG-2, ~L459-463)**

Currently, if `upsert_candles()` throws a non-recoverable error (disk full, permission denied), the code silently falls through to the deprecated `append_candle_to_history()` which itself calls `upsert_candles()` again — hitting the same error.

```diff
 # Current (violates Core Principle #8)
 except Exception as e:
     logger.error(f"Error appending candle via new data store: {e}")
-# Fallback to legacy
-success = append_candle_to_history(...)
+    raise HTTPException(
+        status_code=500,
+        detail=f"Failed to persist candle: {e}"
+    )
```

**Rationale:** Core Principle #8 says "Every error must be either handled meaningfully or propagated upward." A disk I/O failure is not recoverable by calling the same function again through a different wrapper. Propagate as HTTP 500 with clear error detail.

**Change 2 — Fix `collect-history` file handle leak (Audit BUG-1, ~L519)**

```diff
-log_f = open(log_path, "w", encoding="utf-8")
-process = await asyncio.create_subprocess_exec(
-    ..., stdout=log_f, stderr=log_f
-)
+with open(log_path, "w", encoding="utf-8") as log_f:
+    process = await asyncio.create_subprocess_exec(
+        ..., stdout=log_f, stderr=log_f
+    )
```

**Rationale:** Core Principle #8 — if `create_subprocess_exec` raises, the file handle leaks. Context manager ensures cleanup. The subprocess inherits the file descriptor, so the `with` block can close after `Popen` — the OS dup'd handle keeps writing.

**Change 3 — Use `_parse_timeframe_minutes()` in `append-candle` (Audit OPT-3, ~L422-443)**

Replace the inline timeframe parser with the existing `_parse_timeframe_minutes()` function. The inline version silently defaults to `1` on failure instead of raising 400.

```diff
-# Inline parser (duplicated logic, silent failure)
-tf_raw = str(timeframe).strip().lower()
-...
-timeframe_min = max(1, int(timeframe))
+timeframe_min = _parse_timeframe_minutes(timeframe)
+if timeframe_min is None:
+    raise HTTPException(status_code=400, detail=f"Invalid timeframe: {timeframe}")
```

**Rationale:** Core Principle #6 (Separation of Concerns) — one parsing function, used everywhere. Core Principle #9 (Fail Fast) — invalid timeframe should be a 400, not a silent default.

---

**🧪 Test Gate 1:** Run `test_data_store.py`, `test_history_delete_routes.py`, `test_indicator_routes.py`. All must pass before proceeding.

---

### Phase 2: Legacy Removal & Response Cleanup (Core Principle #1 — Functional Simplicity)

Remove dead code paths and redundant response fields.

---

#### [MODIFY] [history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py)

**Change 4 — Remove legacy `history_utils.py` fallback from `get_history` (Audit OPT-1, ~L243-257)**

The `get_history` route falls back to `get_recent_history_file()` when the new data store returns empty. This is a transitional bridge that's no longer needed since all writes go through `data_store.upsert_candles()`.

```diff
-# Legacy fallback
-if not candles:
-    file_path = get_recent_history_file(...)
-    if file_path:
-        ...
-        candles = df.head(target_limit).to_dict("records")
+# No legacy fallback — data_store is the single source of truth
+if not candles:
+    return {"candles": [], "count": 0, "timeframe": timeframe_min}
```

**Rationale:** Core Principle #1 (Simplicity) — the fallback path uses `df.head()` which returns the OLDEST candles (wrong sort order for a chart), making it actively harmful. Removing it eliminates confusion.

**Change 5 — Remove `append_candle_to_history` import and usage (depends on Change 1)**

After Change 1 removes the fallback-to-legacy in `append_candle`, the import of `append_candle_to_history` from `history_utils` is dead code. Remove it.

```diff
-from backend.utils.history_utils import get_recent_history_file, append_candle_to_history
```

**Change 6 — Remove duplicate `data`/`file` response keys (Audit OPT-6, ~L264-273)**

```diff
 return {
     "candles": candles,
-    "data": candles,       # ← remove
     "file_path": file_name,
-    "file": file_name,     # ← remove
     "count": len(candles),
     "timeframe": timeframe_min
 }
```

**Rationale:** Core Principle #1 — redundant data doubles the HTTP response payload. Frontend already handles `candles` as primary key.

**Change 7 — Deprecate `limit` parameter (Audit INCONSISTENCY-1, ~L225)**

Remove `limit` query parameter. Standardize on `num_candles`.

```diff
-async def get_history(asset: str, timeframe: int = 1, num_candles: int = 100, limit: Optional[int] = None):
-    target_limit = limit if limit is not None else num_candles
+async def get_history(asset: str, timeframe: int = 1, num_candles: int = 100):
+    target_limit = num_candles
```

---

#### [MODIFY] [otc_alert_dispatch.py](file:///c:/QuFLX/v2/backend/scripts/otc_alert_dispatch.py)

**Change 8 — Migrate `otc_alert_dispatch.py` off `history_utils.py`**

Replace import of `get_recent_history_file` with `data_store.read_candles`. This script imports it but grep shows it is only used in the import block fallback — it may not actually call it in the runtime flow. Regardless, the import should be cleaned up.

```diff
-from backend.utils.history_utils import get_recent_history_file
+# Removed: history_utils is deprecated. Use data_store.read_candles() directly.
```

---

**🧪 Test Gate 2:** Run `test_data_store.py`, `test_history_delete_routes.py`, `test_indicator_routes.py`, `test_bug_fixes.py`. Verify frontend `loadHistory` still works with the cleaned response shape.

---

### Phase 3: Cache Consolidation (Core Principle #1 — Simplicity + Core Principle #6 — SoC)

Consolidate the dual indicator cache layers into one.

---

#### [MODIFY] [indicators.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py)

**Change 9 — Remove route-level `_df_cache`, rely on `indicator_utils.py` cache (Audit OPT-4)**

The route currently maintains its own `_df_cache` (keyed by `asset + mtime + params_hash`) AND the utility layer maintains `_INDICATOR_CACHE` (keyed by `asset + timeframe + params + mtime` with 5s TTL). Both store the full DataFrame — ~2× memory.

Remove:
- `_df_cache` dict (L35)
- `_params_hash()` function (L38-42)
- `_get_cache_key()` function (L45-51)
- `_get_cached_df()` function (L54-60)
- `_set_cached_df()` function (L63-64)
- `_invalidate_cache()` function (L67-69)
- Cache check/set logic in the route handler (L290-316)

The route becomes a thin wrapper:
1. Validate inputs
2. Resolve timeframe
3. Check CSV exists
4. Map params
5. Call `calculate_indicators_for_asset()` via `asyncio.to_thread()` (the utility cache handles caching internally)
6. Build series from result
7. Return response

```python
# Simplified route handler (after removing _df_cache)
@router.post("")
async def calculate_indicators(payload: Dict[str, Any] = Body(...)):
    asset = normalize_asset(payload.get("asset", ""))
    if not asset:
        raise HTTPException(status_code=400, detail="asset required")

    # ... timeframe validation (unchanged) ...

    csv_path = get_candle_path(asset, f"{timeframe_min}m")
    if not csv_path or not csv_path.exists():
        raise HTTPException(status_code=404, detail=f"History not found for {asset} @ {timeframe_min}m")

    pipeline_params = _map_params(params or {})
    current_candle = payload.get("current_candle")

    try:
        result_df, series, row_count = await asyncio.to_thread(
            _calculate_in_thread, asset, pipeline_params, current_candle, timeframe_min
        )
        return {"ok": True, "asset": asset, "timeframe": timeframe_min, "series": series, "count": row_count}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Indicators failed for {asset}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
```

**Rationale:** Core Principle #6 (SoC) — caching is the responsibility of the utility layer, not the route layer. Core Principle #1 (Simplicity) — one cache instead of two, one invalidation mechanism instead of two.

> [!NOTE]
> The `indicator_utils.py` TTL cache already handles: mtime invalidation, params-based keying, thread safety (via `threading.Lock`), and live candle bypass. Everything the route-level cache does is a strict subset.

---

**🧪 Test Gate 3:** Run `test_indicator_routes.py`. Manually verify indicator loading in the UI still works (cache hit → cache miss → parameter change → live candle). Observe memory usage with a single cache vs two.

---

### Phase 4: Frontend Correctness (Core Principle #9 — Fail Fast)

---

#### [MODIFY] [useChartWorkspaceIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js)

**Change 10 — Pass `currentCandle` in `onNewCandle` indicator reload (Audit BUG-5, ~L142-147)**

When a new candle closes, `onNewCandle` calls `loadIndicators()` without passing the candle as `currentCandle`. This creates a race condition: the candle must be persisted to disk (via `appendCandle` → backend → CSV flush) before `loadIndicators` reads it. In practice the `await appendCandle()` call at L118 usually completes in time, but it's a fragile timing assumption.

```diff
 loadIndicators({
     asset: selectedAsset,
     timeframe: selectedTimeframe,
     indicators: indicatorRequest.indicators,
     params: indicatorRequest.params,
+    currentCandle: candle,
 });
```

And in `marketStore.js` at [L435](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L435), `loadIndicators` already supports `currentCandle` via the `current_candle` payload field (L474). So this change just connects the existing plumbing.

**Rationale:** Core Principle #9 (Fail Fast) — don't rely on timing assumptions between I/O operations. Pass the data directly instead of hoping the disk write finishes before the read starts.

---

**🧪 Test Gate 4:** Start the gateway + frontend. Switch assets, verify indicators load. Toggle timeframes, verify refresh. Watch the indicator response for `current_candle` being applied (the last data point should reflect the live candle rather than the last persisted one).

---

## Verification Plan

### Automated Tests

```powershell
# From project root, with conda activate QuFLX-v2
cd c:\QuFLX\v2

# Phase 1 gate
python -m pytest backend/tests/test_data_store.py backend/tests/test_history_delete_routes.py backend/tests/test_indicator_routes.py -v

# Phase 2 gate (+ bug fixes test)
python -m pytest backend/tests/test_data_store.py backend/tests/test_history_delete_routes.py backend/tests/test_indicator_routes.py backend/tests/test_bug_fixes.py -v

# Phase 3 gate
python -m pytest backend/tests/test_indicator_routes.py -v

# Full regression
python -m pytest backend/tests/ -v --ignore=backend/tests/test_ssid_service.py
```

### Manual Verification

1. **Start backend:** `python -m backend.services.gateway.main`
2. **Start frontend:** `npm run dev` in `gui/Dashboard`
3. **Test cycle:**
   - Select an asset → history loads → indicators render
   - Change timeframe → history reloads → indicators update
   - Change indicator params (e.g. EMA period) → indicators refresh with new values
   - Let a candle close → verify live candle triggers indicator reload
   - Try an asset with no CSV → verify clean 404 error (no legacy fallback)

---

## Core Principles Compliance Matrix

| Change | P1 Simplicity | P2 Sequential | P3 Testing | P5 Compat | P6 SoC | P8 Error | P9 Fail Fast |
|--------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1. append-candle error fix | | | | ✅ | | ✅ | ✅ |
| 2. File handle leak fix | | | | ✅ | | ✅ | |
| 3. Timeframe parser dedup | ✅ | | | ✅ | ✅ | | ✅ |
| 4. Remove legacy fallback | ✅ | | | ✅ | ✅ | | |
| 5. Remove dead import | ✅ | | | ✅ | | | |
| 6. Remove duplicate keys | ✅ | | | ⚠️ | | | |
| 7. Deprecate `limit` param | ✅ | | | ⚠️ | | | |
| 8. Migrate alert dispatch | ✅ | | | ✅ | ✅ | | |
| 9. Cache consolidation | ✅ | | | ✅ | ✅ | | |
| 10. Pass currentCandle | | | | ✅ | | | ✅ |

Legend: ✅ = enforces principle, ⚠️ = minor backward-compat risk (addressed in review section)

---

## Files Modified (Summary)

| File | Changes | Phase |
|------|---------|-------|
| [history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py) | 1, 2, 3, 4, 5, 6, 7 | 1-2 |
| [indicators.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py) | 9 | 3 |
| [otc_alert_dispatch.py](file:///c:/QuFLX/v2/backend/scripts/otc_alert_dispatch.py) | 8 | 2 |
| [useChartWorkspaceIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js) | 10 | 4 |

**Total estimated effort:** ~2-3 hours (including test runs between phases)
