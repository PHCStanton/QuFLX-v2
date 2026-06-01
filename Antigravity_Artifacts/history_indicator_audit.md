# QuFLX-v2 History & Indicator Alignment Audit v2026-05

`[MEMORY SYSTEM: ACTIVE]`

**Auditor:** Antigravity (Claude Opus 4.6)  
**Date:** 2026-05-31  
**Scope:** History capture → persistence → serving → chart rendering → indicator pipeline  
**Mode:** Pure analysis — no code changes made

---

## 1. Review of Latest Changes — Current Data Flow

### 1.1 End-to-End Architecture

```mermaid
graph TD
    A["PocketOption WebSocket<br/>(tick stream)"] --> B["Collector Service<br/>(interceptor)"]
    B --> C["Redis pub/sub<br/>market_data channel"]
    C --> D["Gateway SocketIO<br/>(real-time broadcast)"]
    D --> E["Frontend marketStore<br/>(tick buffer)"]
    E --> F["useTickAggregation<br/>(OHLCV builder)"]
    F --> G["Lightweight Charts<br/>(candleSeries.update)"]
    
    H["bootstrap-history<br/>POST /api/v1/history"] --> I["_select_asset_in_ui<br/>(asset_control.py)"]
    I --> J["_poll_for_fresh_candles<br/>(signature-based)"]
    J --> K["data_store.read_candles<br/>(CSV → DataFrame)"]
    K --> L["Frontend historyCandles<br/>(Zustand store)"]
    L --> F
    
    L --> M["POST /api/v1/indicators<br/>(in-process pipeline)"]
    M --> N["indicator_utils.py<br/>(TTL cache + pipeline)"]
    N --> O["TechnicalIndicatorsPipeline<br/>(calculate_indicators)"]
    O --> P["indicators.py route<br/>(_build_series)"]
    P --> Q["Frontend indicatorSeries<br/>(Zustand store)"]
    Q --> R["useOverlayIndicators<br/>+ OscillatorPanel"]
    
    F -->|"onNewCandle"| S["useChartWorkspaceIndicators<br/>(candle-close gate)"]
    S -->|"append-candle"| T["data_store.upsert_candles"]
    S -->|"loadIndicators"| M
```

### 1.2 Key Improvements Already in Place

| Component | What Changed | Status |
|-----------|-------------|--------|
| [data_store.py](file:///c:/QuFLX/v2/backend/utils/data_store.py) | Atomic CSV writes, timestamp validation (≥1B), NaN handling, dedup by timestamp | ✅ Solid |
| [history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py) | Signature-based poll, on-demand fallback, structured error codes | ✅ Solid |
| [indicators.py route](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py) | In-process pipeline via `asyncio.to_thread()`, dual-layer cache (mtime + params hash) | ✅ Solid |
| [indicator_utils.py](file:///c:/QuFLX/v2/backend/utils/indicator_utils.py) | 5s mtime-aware TTL cache with thread lock, `current_candle` overlay support | ✅ Solid |
| [useTickAggregation.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useTickAggregation.js) | Epoch normalization, back-tick rejection, volume tracking, timeout guard | ✅ Solid |
| [useChartWorkspaceIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js) | BUG-1 candle-close gate, `resolveIndicatorType()` recovery, `assetHistoryLoaded` dependency | ✅ Solid |
| [history_collector.py](file:///c:/QuFLX/v2/capabilities_v2/history_collector.py) | Background collector detection, data_store integration, fuzzy asset matching | ✅ Solid |

### 1.3 Assessment: Foundation is Strong

The History & Indicator pipeline is architecturally sound. The `data_store.py` Single Source of Truth pattern, atomic CSV writes, signature-based polling, and the dual-layer indicator cache are well-designed. The recent `num_candles=100` standardization ensures consistent payloads across the stack.

---

## 2. Optimization & Simplification Opportunities

### OPT-1: Remove Legacy Fallback Code in `get_history` (Impact: Medium, Effort: Low)

**File:** [history.py L243-257](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L243-L257)

The `get_history` route still falls back to `get_recent_history_file()` from the deprecated `history_utils.py` when the new data store returns empty. This was a transitional bridge from the old file-per-session CSV layout. Given that:
- All new writes go through `data_store.upsert_candles()`
- The bootstrap process writes to the new store
- The legacy path uses a different sort order (head vs tail)

**Recommendation:** Remove the `get_recent_history_file` fallback entirely. If the new store is empty, return 404 immediately. This eliminates a confusing code path and a subtle sort-order bug (line 252: `df.head()` vs `df.tail()` depends on old CSV sort order — easy to get wrong).

---

### OPT-2: Eliminate Redundant `timeframe` field decoration (Impact: Low, Effort: Low)

**File:** [history.py L218-222](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L218-L222) and [L260-262](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L260-L262) and [L389](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L389)

The `timeframe` field is injected into every candle row in three places via `_decorate_history_rows()` and inline loops. The timeframe is already in the response envelope (`"timeframe": timeframe_min`), so injecting it per-candle is redundant payload bloat (~10 bytes × 100 candles = 1KB per request).

**Recommendation:** If no frontend code depends on `candle.timeframe`, remove per-candle injection and rely on the envelope field.

---

### OPT-3: Deduplicate `append_candle` timeframe parsing (Impact: Low, Effort: Low)

**File:** [history.py L422-443](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L422-L443)

The `append_candle` route has its own inline timeframe parser that duplicates the logic in `_parse_timeframe_minutes()`. It also has a subtle difference: on parse failure it silently defaults to 1 instead of raising 400.

**Recommendation:** Use `_parse_timeframe_minutes()` instead of the inline parser. This is a direct Core Principle #6 (Separation of Concerns) violation.

---

### OPT-4: Consolidate dual cache layers in indicator pipeline (Impact: Medium, Effort: Medium)

**Files:** [indicators.py route](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py#L30-L70) and [indicator_utils.py](file:///c:/QuFLX/v2/backend/utils/indicator_utils.py#L12-L14)

There are **two independent caches** for indicator results:
1. `_df_cache` in `indicators.py` (route-level, keyed by `asset + mtime + params_hash`)
2. `_INDICATOR_CACHE` in `indicator_utils.py` (utility-level, keyed by `asset + timeframe + params + mtime`, with 5s TTL)

Both caches store the full result DataFrame. When the route calls `calculate_indicators_for_asset()`, the utility cache may hit and return early. But the route also independently checks its own `_df_cache` before even calling the utility. This means:
- Memory usage is ~2× what it needs to be (two copies of the same DataFrame)
- Cache invalidation logic is duplicated and could diverge
- The TTL in `indicator_utils.py` (5s) and the mtime-check in `indicators.py` (instant) use different staleness semantics

**Recommendation:** Pick ONE cache layer. The `indicator_utils.py` TTL cache is the better one because it's centralized, thread-safe, and has explicit TTL. Remove `_df_cache` from `indicators.py` and let the utility handle all caching.

---

### OPT-5: Reduce `_history_signature` overhead (Impact: Low, Effort: Low)

**File:** [history.py L82-119](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L82-L119)

The signature function hashes ALL candles including metadata (`created_at`, `session_id`, `source`). This SHA-256 computation runs on every poll iteration (every 250ms during bootstrap). For 100 candles, this is roughly:
- 100 dict constructions + JSON serialization + SHA-256 per poll

A simpler signature of `(count, latest_timestamp)` would be sufficient to detect "fresh candles arrived" — the metadata fields are overkill for change detection.

**Recommendation:** Simplify to `(len(candles), candles[-1]["timestamp"])` as a fast-path. Only use the full SHA-256 when exact dedup is needed (which it isn't for polling).

---

### OPT-6: History response returns BOTH `candles` and `data` keys (Impact: Low, Effort: Trivial)

**File:** [history.py L264-273](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L264-L273)

```python
return {
    "candles": candles,
    "data": candles,        # ← redundant, doubles payload
    "file_path": file_name,
    "file": file_name,      # ← redundant
}
```

Both `data` and `file` are backward-compat aliases. The frontend already checks `hist.candles || hist.data` ([marketStore.js L647-649](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L647-L649)).

**Recommendation:** After confirming no other consumer uses `data` or `file`, remove the duplicates. This halves the HTTP response payload size for history requests.

---

## 3. Bugs, Inconsistencies & Architectural Issues

### BUG-1 (Severity: Medium): `collect-history` leaks file handle on error

**File:** [history.py L519](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L519)

```python
log_f = open(log_path, "w", encoding="utf-8")
```

This file handle is passed to `subprocess.Popen(stdout=log_f)` but never explicitly closed. If `Popen` raises (e.g., path doesn't exist), the file handle leaks. Even on success, the handle is never closed after the process finishes.

**Fix:** Wrap in `try/finally` or use a context manager. Alternatively, since the process is detached (fire-and-forget), the handle will eventually be GC'd, but this violates Core Principle #8.

---

### BUG-2 (Severity: Medium): `append-candle` swallows data store errors and falls through to legacy

**File:** [history.py L459-463](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L459-L463)

```python
except Exception as e:
    logger.error(f"Error appending candle via new data store: {e}")
# Fallback to legacy
success = append_candle_to_history(...)
```

If `upsert_candles()` throws (e.g., disk full, permission error), the route silently falls through to the deprecated `append_candle_to_history()` which itself calls `upsert_candles()` again — likely hitting the same error. This masks real I/O failures behind a misleading "no history file found" 404.

**Fix:** If `upsert_candles()` throws a non-recoverable error (disk/permission), propagate it as 500 instead of falling through.

---

### BUG-3 (Severity: Low): `history_collector.py` duplicates `_collect_only` and `_collect_and_save` logic

**File:** [history_collector.py](file:///c:/QuFLX/v2/capabilities_v2/history_collector.py)

`_collect_only()` (L103-264) and `_collect_and_save()` (L266-460) share ~80% of their code — polling logic, tick aggregation, background collector detection, and merging. This is a Core Principle #7 candidate: the duplication makes it hard to maintain both paths consistently.

**Recommendation:** Extract a shared `_poll_and_collect()` method that both actions call. `_collect_and_save` adds the `_save_csv()` call at the end.

---

### BUG-4 (Severity: Low): Indicator cache can serve stale data across assets with identical filenames

**File:** [indicators.py route L54-59](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py#L54-L59)

The route-level `_df_cache` is keyed by `asset` (string), not by `(asset, timeframe)`. If two timeframes for the same asset are requested, only the most recent one is cached. This is correct behavior but subtle — the cache evicts on any timeframe change for the same asset.

The `indicator_utils.py` cache IS keyed by `(asset, timeframe, params)`, which is more correct. This is another reason to consolidate to one cache (see OPT-4).

---

### BUG-5 (Severity: Low): `onNewCandle` fires indicator reload without `current_candle` param

**File:** [useChartWorkspaceIndicators.js L142-147](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js#L142-L147)

When a new candle closes, `onNewCandle` calls `loadIndicators()` WITHOUT passing `currentCandle`. This means the indicator pipeline reads from disk (the appended CSV) rather than overlaying the live candle in-memory. In theory, `appendCandle` should have already persisted the candle, but there's a race condition:

1. `appendCandle` is `await`ed (L118-123), so it should complete before `loadIndicators` fires
2. But `appendCandle` calls `fetch()` to the backend — the backend `upsert_candles` must complete + flush CSV before `loadIndicators` reads it

In practice this likely works due to the `await` and because the indicator TTL cache (5s) will see the new mtime. But it's a fragile timing assumption.

**Recommendation:** Pass the completed candle as `currentCandle` in `loadIndicators` when triggered by `onNewCandle`. This bypasses the disk race entirely and the indicator cache correctly skips caching for live candles.

---

### INCONSISTENCY-1: `num_candles` vs `limit` query parameter overlap

**File:** [history.py L225](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L225)

```python
async def get_history(asset: str, timeframe: int = 1, num_candles: int = 100, limit: Optional[int] = None):
    target_limit = limit if limit is not None else num_candles
```

Both `num_candles` and `limit` control the same behavior. The frontend always sends `num_candles=100&limit=100` ([marketStore.js L642](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L642)). Having two params is confusing.

**Recommendation:** Deprecate `limit` and standardize on `num_candles` everywhere, or vice versa.

---

### INCONSISTENCY-2: `timeframe` parameter type varies across endpoints

| Endpoint | Parameter | Type | Format |
|----------|-----------|------|--------|
| `GET /history/{asset}` | `timeframe` | `int` | Minutes (e.g. `1`) |
| `POST /bootstrap-history` | `timeframe` | `str` | String (e.g. `"1m"`, `"1"`) |
| `POST /append-candle` | `timeframe` | `int\|str` | Mixed |
| `POST /indicators` | `timeframe` | `str` | String (e.g. `"1m"`) |

The frontend sends `timeframe` as a string in `bootstrapHistoryForAsset` ([marketStore.js L737](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L737)) but as an integer-string in `get_history` ([marketStore.js L642](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L642)).

**Recommendation:** Standardize ALL history/indicator endpoints to accept `str` and parse consistently with `_parse_timeframe_minutes()`.

---

## 4. Efficiency & Performance Enhancements

### PERF-1: CSV I/O is the hot path bottleneck (Impact: High, Effort: High)

Every indicator request ultimately calls `pd.read_csv()` in `indicator_utils.py` L50. For a 100-candle file this is ~5-10ms, but for a growing CSV (candles accumulate over days), read time scales linearly. The `upsert_candles` path also reads + concatenates + rewrites the entire CSV on every append.

**Short-term mitigation (already in place):** The 5s TTL cache avoids re-reading during the cache window.

**Medium-term recommendation:**
- Use Parquet instead of CSV for the candle store. Parquet is columnar, compressed, and supports efficient tail reads. A 10,000-candle Parquet file reads in <1ms vs ~50ms for CSV.
- Alternatively, use SQLite with a single `candles` table indexed on `(asset, timeframe, timestamp)`. This would eliminate the read-concat-write cycle in `upsert_candles` and enable efficient `LIMIT/OFFSET` queries.

> [!TIP]
> This is the single highest-impact performance improvement available. The current CSV approach works fine for 100-candle payloads but will degrade as historical data accumulates over weeks of operation.

---

### PERF-2: `_poll_for_fresh_candles` reads entire CSV every 250ms (Impact: Medium, Effort: Low)

**File:** [history.py L187-206](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L187-L206)

During bootstrap, the poll loop calls `read_candles()` every 250ms. Each call reads the entire CSV and sorts it. Combined with the signature hash (OPT-5), this is ~20ms of CPU per poll iteration.

**Recommendation:** Use file mtime as the fast-path check — if the CSV's mtime hasn't changed since last poll, skip the full read entirely. Only read when mtime changes.

---

### PERF-3: `prepareChartData` dedup runs on every history render (Impact: Low, Effort: Low)

The `useTickAggregation` hook calls `prepareChartData(candles)` which likely includes dedup/sort logic. Since `data_store.read_candles()` already returns sorted, deduped data, the frontend dedup is redundant.

**Recommendation:** Verify and document that `prepareChartData` can trust the backend's sort/dedup guarantees. If so, simplify the function.

---

### PERF-4: Indicator extraction creates per-row dicts via list comprehension (Impact: Low, Effort: Low)

**File:** [indicators.py route L74-82](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py#L74-L82)

```python
return [{"time": int(t), "value": float(v)} for t, v in zip(times, values)]
```

This creates N dicts for N valid rows. For 100 candles × 40+ indicators, that's ~4,000 dict allocations per request. This is already fast (~1ms) but could be further optimized by returning raw arrays and letting the frontend construct dicts.

**Recommendation:** Low priority — only pursue if profiling shows this as a bottleneck.

---

## 5. Strategic Recommendations

### STRAT-1: Data Store Migration Path — CSV → SQLite (Impact: High, Effort: Medium)

The CSV-as-database approach is reaching its ceiling. Key pain points:
- **No concurrent write safety**: Two processes writing to the same CSV simultaneously can corrupt it (the `os.replace` atomic write helps but doesn't prevent concurrent readers getting partial data)
- **No efficient range queries**: Reading 100 candles from a 10,000-row CSV requires reading all 10,000 rows
- **No schema enforcement**: Columns are validated at write time but the file can be manually edited

**Recommended approach:** Migrate `data_store.py` to use a single SQLite database with a `candles` table:
```sql
CREATE TABLE candles (
    asset TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL DEFAULT 0,
    session_id TEXT,
    source TEXT,
    created_at TEXT,
    PRIMARY KEY (asset, timeframe, timestamp)
);
```

This gives you:
- Native UPSERT (`INSERT OR REPLACE`) — no read-concat-write cycle
- Efficient `LIMIT` / `ORDER BY` for tail queries
- WAL mode for concurrent readers + single writer
- Zero file proliferation (one DB file vs hundreds of CSVs)

The API surface of `data_store.py` (`read_candles`, `upsert_candles`, `delete_candles`) wouldn't change — only the internal implementation.

---

### STRAT-2: Formalize the Candle Contract Between Backend and Frontend

Currently, candle data flows through multiple transformations:
1. PocketOption WebSocket → `Candle` dataclass in `history_collector.py`
2. `to_ohlc()` → dict → `upsert_candles()` → CSV
3. CSV → `pd.read_csv()` → `dict` → JSON response
4. JSON → frontend `prepareChartData()` → Lightweight Charts

Each stage has its own timestamp handling (`time` vs `timestamp`, epoch seconds vs milliseconds), its own field naming, and its own validation. There is no shared schema.

**Recommendation:** Define a `CandleDTO` Pydantic model used for ALL candle serialization:
```python
class CandleDTO(BaseModel):
    timestamp: int  # Unix epoch seconds, always
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
```

Use it in:
- History route responses
- Indicator pipeline input validation
- `data_store.read_candles()` return type
- Frontend TypeScript type (mirrored)

---

### STRAT-3: Remove All Deprecated `history_utils.py` Consumers

**File:** [history_utils.py](file:///c:/QuFLX/v2/backend/utils/history_utils.py)

This file contains three deprecated wrappers that all redirect to `data_store.py`. It's still imported by:
- [history.py L14](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py#L14): `get_recent_history_file`, `append_candle_to_history`

**Recommendation:** Remove all imports of `history_utils.py` from production code. The file itself can remain temporarily for any scripts that might still use it, with a TODO to delete entirely.

---

### STRAT-4: Frontend History Cache Key Stabilization

The `getHistoryKey(assetKey, timeframe)` function creates composite cache keys like `AUDNZDOTC|1m`. The `clearHistoryCache` function ([marketStore.js L556-584](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L556-L584)) has complex logic to also clear legacy key formats. This suggests there were multiple key formats in the past.

**Recommendation:** Once you're confident all persisted state has been migrated, remove the `getLegacyHistoryKeys()` handling and simplify `clearHistoryCache` to a single key lookup.

---

### STRAT-5: Indicator Hot-Reload Without Full Recalculation

Currently, when a user changes indicator parameters (e.g., EMA period 16→20), the entire pipeline recalculates ALL indicators from the full CSV. For 100 candles × 20+ indicators, this is fast enough (~50ms), but as the indicator suite grows, this will become wasteful.

**Future consideration:** Implement selective indicator recalculation — only recompute the indicators whose parameters actually changed. The cache could store per-indicator results and compose the final `series` dict from cached + fresh calculations.

---

### STRAT-6: Test Coverage Gap — Integration Tests for History→Indicator Flow

The existing test suite covers:
- `test_data_store.py` — unit tests for CSV CRUD
- `test_indicator_routes.py` — route-level indicator tests
- `test_history_delete_routes.py` — deletion tests

**Missing:**
- No integration test that exercises the full flow: write candles → request indicators → verify series output
- No test for the `append-candle` → indicator cache invalidation race
- No test for the bootstrap polling loop with signature detection

**Recommendation:** Add a small integration test module (`test_history_indicator_integration.py`) that:
1. Writes known candles via `upsert_candles()`
2. Calls the indicator route
3. Verifies specific indicator values (e.g., known RSI for a fixed price series)
4. Appends a candle and verifies indicator cache invalidation

---

## 6. Prioritized Next Actions Task List

| # | Action | Category | Impact | Effort | Priority |
|---|--------|----------|--------|--------|----------|
| 1 | **Remove legacy `history_utils.py` fallback** from `get_history` route | Simplification | Medium | Low (30 min) | 🔴 High |
| 2 | **Consolidate dual indicator caches** — remove `_df_cache` from route, keep `indicator_utils.py` TTL cache | Performance/Simplification | Medium | Medium (1-2h) | 🔴 High |
| 3 | **Fix `append-candle` error swallowing** — propagate data store errors as 500 | Bug Fix | Medium | Low (15 min) | 🔴 High |
| 4 | **Fix `collect-history` file handle leak** | Bug Fix | Medium | Low (10 min) | 🟡 Medium |
| 5 | **Use `_parse_timeframe_minutes()` in `append-candle`** | Consistency | Low | Low (10 min) | 🟡 Medium |
| 6 | **Simplify `_history_signature`** to `(count, latest_ts)` | Performance | Low | Low (15 min) | 🟡 Medium |
| 7 | **Remove duplicate `data`/`file` keys** from history response | Payload size | Low | Low (15 min) | 🟡 Medium |
| 8 | **Standardize `timeframe` parameter types** across all endpoints | Consistency | Low | Medium (1h) | 🟡 Medium |
| 9 | **Pass `currentCandle` in `onNewCandle` indicator reload** to eliminate disk race | Correctness | Medium | Low (30 min) | 🟡 Medium |
| 10 | **Deprecate `limit` param** in favor of `num_candles` | API clarity | Low | Low (15 min) | 🟢 Low |
| 11 | **Extract shared `_poll_and_collect()` in `history_collector.py`** | Code quality | Low | Medium (2h) | 🟢 Low |
| 12 | **Add file mtime fast-path** in `_poll_for_fresh_candles` | Performance | Medium | Low (30 min) | 🟢 Low |
| 13 | **Add integration test** for history→indicator flow | Test coverage | Medium | Medium (2-3h) | 🟢 Low |
| 14 | **Evaluate SQLite migration** for `data_store.py` (spike) | Architecture | High | High (1-2 days) | 🔵 Strategic |
| 15 | **Define `CandleDTO` Pydantic model** as shared contract | Architecture | Medium | Medium (2h) | 🔵 Strategic |

> [!IMPORTANT]
> Items 1-3 are quick wins with high impact — they eliminate dead code, prevent silent failures, and reduce memory overhead. I recommend tackling these first in a single focused session.

> [!NOTE]
> Item 14 (SQLite migration) is a strategic investment that would transform the data layer's scalability. It doesn't need to happen now, but should be planned before the platform sees sustained multi-day operation with accumulating candle data.

---

*End of Audit — awaiting your feedback before any implementation.*
