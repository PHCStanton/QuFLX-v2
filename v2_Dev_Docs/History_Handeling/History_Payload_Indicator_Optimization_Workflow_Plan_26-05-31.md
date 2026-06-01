# History Payload + Indicator Optimization Workflow — Unified Plan
**Date:** 2026-05-31  
**Plan Type:** @Investigator → @Architect → @Engineer → @Optimizer → @Reviewer Handoff Plan  
**Status:** `[x] Assessment complete` · `[x] Unified plan saved` · `[ ] Implementation pending explicit phase command`  
**Scope:** History payload capture, CSV persistence, Socket.IO subscription contract, live tick aggregation, chart history rendering, and indicator pipeline efficiency  
**Related Source Artifacts:**
- `Antigravity_Artifacts/history_indicator_audit.md`
- `Antigravity_Artifacts/History_Payloa_implementation_plan.md`
- `Antigravity_Artifacts/History_Payload_implementation_plan2.md`
- `.agent-memory/Previous_Task_Message.md`
- `v2_Dev_Docs/History_Handeling/History_Data_Payload_Chart_Rendering_Fix_Plan_26-05-20.md`

---

## Executive Summary

The current QuFLX-v2 History Payload + Indicator foundation is much stronger than the older audit context implied. Several critical improvements have already landed:

1. History cache keying now uses canonical `asset|timeframe` helpers.
2. Bootstrap history now follows the collector-owned polling model rather than creating a competing Chrome performance-log reader.
3. Backend history freshness detection was intentionally hardened in Phase 3 by hashing normalized candle content and metadata.
4. Socket.IO subscription emissions currently use `subscribe_asset` / `unsubscribe_asset`, matching backend handlers.
5. `backend/services/gateway/routes/history.py` already contains uncommitted local fixes for `append_candle()` fail-fast persistence and `collect_history()` log-handle cleanup.

The next optimization pass should therefore **not** start by rewriting the whole history system. It should proceed in a controlled, phase-gated workflow focused on the remaining high-value risks:

1. Protect existing local work and validate the already-applied safety fixes.
2. Add write locking around CSV upserts in `backend/utils/data_store.py`.
3. Make frontend live tick aggregation deterministic and explicitly handle async errors.
4. Consolidate duplicate indicator cache layers and pass the closed candle into indicator recalculation.
5. Unify backend candle parsing/aggregation logic shared by the background collector and fallback capability.
6. Defer breaking response-shape cleanup (`data`, `file`, `limit`) until explicitly approved.

**Important architectural guardrail:** Do **not** simplify `_history_signature()` to only `(count, latest_timestamp)` in this pass. The stronger hash behavior is intentional and is covered by tests in `backend/tests/test_history_delete_routes.py`.

---

## Delegated Specialist Assessment Summary

### @Investigator — Forensic Findings

**Summary:** The remaining stability risks are concentrated around CSV write concurrency, duplicate parsing/cache ownership, deterministic tick processing, and explicit async error handling.

**Key evidence:**

| Severity | Finding | Evidence |
|---|---|---|
| HIGH | CSV upsert write race remains unresolved | `backend/utils/data_store.py:146-180` reads, merges, writes temp, and replaces without a lock |
| HIGH | Indicator cache duplicated | `backend/services/gateway/routes/indicators.py:30-69` and `backend/utils/indicator_utils.py:12-14` both cache full DataFrames |
| HIGH | Live tick aggregation lacks duplicate tick identity and same-bucket stale tick rejection | `gui/Dashboard/src/hooks/useTickAggregation.js:125-160` processes only latest tick and mutates the active candle |
| MEDIUM | Closed candle is not passed into indicator reload | `gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js:142-147` calls `loadIndicators()` without `currentCandle` |
| MEDIUM | Backend candle parsing duplicated | `backend/services/collector/main.py:187-256` and `capabilities_v2/history_collector.py:462-574` parse/aggregate separately |
| LOW/MEDIUM | Socket contract appears fixed but needs regression validation | Frontend emits `subscribe_asset` / `unsubscribe_asset`; backend implements same handlers |

### @Architect — Architectural Direction

The system should converge on one candle contract and one persistence boundary:

1. **Canonical candle parsing/validation helper** for backend payloads.
2. **Locked data-store write boundary** in `data_store.py`.
3. **Single indicator cache owner** in `indicator_utils.py`.
4. **Frontend tick aggregation as deterministic live overlay**, not a competing historical source of truth.
5. **Backward-compatible API response envelope** until breaking changes are explicitly approved.

### @Engineer — Execution Strategy

The safest implementation sequence is:

1. Plan consolidation and local-work protection.
2. Validate existing `history.py` safety fixes.
3. Add data-store write locking.
4. Harden frontend tick aggregation.
5. Consolidate indicator cache + connect `currentCandle`.
6. Extract shared backend candle payload helpers.
7. Defer compatibility-breaking payload slimming.

### @Optimizer — Performance Priority

Correctness before speed:

1. Prevent lost writes before optimizing CSV read speed.
2. Remove duplicate DataFrame cache after write safety is addressed.
3. Avoid weakening freshness hashing; optimize polling only with an mtime fast-path that preserves same-window refresh detection.
4. Treat SQLite/WAL as a future strategic migration, not part of this cleanup pass.

### @Reviewer — Quality Gate Concerns

Blocking review constraints:

1. Do not remove `data`, `file`, or `limit` aliases without explicit approval.
2. Do not weaken `_history_signature()` because Phase 3 tests prove same-window OHLC/volume refresh detection is required.
3. Ensure data-store locking is tested.
4. Explicitly handle `onNewCandle()` promise rejection.
5. After each phase, use the required phase-gate message:  
   `"Phase X completed. Perform full incremental review."`

---

## Architecture Context

### Current Data Flow

```mermaid
flowchart TD
  PO[Pocket Option WebSocket / performance payloads] --> Collector[Background Collector Service]
  PO --> Fallback[HistoryCollector fallback capability]

  Collector --> CollectorParse[collector/main.py parser]
  Fallback --> CapabilityParse[capabilities_v2/history_collector.py parser]

  CollectorParse --> Store[data_store.py CSV store]
  CapabilityParse --> Store

  Store --> HistoryAPI[GET /history + POST /bootstrap-history]
  Store --> IndicatorUtils[indicator_utils.py TTL cache]

  Redis[Redis market_data ticks] --> Socket[Gateway Socket.IO]
  Socket --> MarketStore[marketStore marketData]
  MarketStore --> TickAgg[useTickAggregation live OHLC builder]
  TickAgg --> Append[POST /history/append-candle]
  Append --> Store

  HistoryAPI --> HistoryState[marketStore historyCandles asset|timeframe]
  IndicatorUtils --> IndicatorAPI[indicators.py route]
  IndicatorAPI --> IndicatorState[marketStore indicatorSeries]
  HistoryState --> Chart[Lightweight Charts]
  TickAgg --> Chart
  IndicatorState --> Chart
```

### Target Data Flow After This Plan

```mermaid
flowchart TD
  PO[Pocket Option payloads] --> Collector[Single performance-log owner]
  Collector --> CandleHelper[shared candle_payload helper]
  Fallback[Fallback capability if collector unavailable] --> CandleHelper
  CandleHelper --> LockedStore[data_store.py locked upsert]

  RedisTicks[Redis market_data ticks] --> SocketIO[Socket.IO subscribe_asset rooms]
  SocketIO --> MarketStore[marketStore]
  MarketStore --> DeterministicAgg[deterministic useTickAggregation]
  DeterministicAgg --> AppendAPI[append-candle fail-fast route]
  AppendAPI --> LockedStore

  LockedStore --> HistoryAPI[history routes]
  LockedStore --> IndicatorUtils[ONLY indicator cache owner]
  IndicatorUtils --> ThinIndicatorRoute[indicators.py thin route]
  DeterministicAgg --> CurrentCandle[currentCandle overlay]
  CurrentCandle --> ThinIndicatorRoute
```

### Non-Negotiable Design Constraints

1. **Single Chrome performance-log owner:** no reintroduction of competing interceptors during bootstrap.
2. **Backward compatibility:** keep `candles` primary but do not remove `data`, `file`, or `limit` yet.
3. **Freshness signature integrity:** keep strong same-window refresh detection.
4. **Fail fast:** invalid timeframes and malformed candles must not silently default to valid values.
5. **Explicit error handling:** no silent fallback from failed persistence into deprecated wrappers.

---

## Current State Map

| Area | File | Current State | Attention Level |
|---|---|---|---|
| Git workspace | repo root | Dirty: `history.py` modified; Antigravity artifacts untracked; plan prompt untracked | HIGH — protect before edits |
| History append route | `backend/services/gateway/routes/history.py` | Already locally changed to use `_parse_timeframe_minutes()` and raise 500 on data-store failure | HIGH — validate and preserve |
| Collect history route | `backend/services/gateway/routes/history.py` | Already locally changed to use `with open(...)` around subprocess log handle | MEDIUM — validate handle semantics |
| History GET route | `backend/services/gateway/routes/history.py` | Still imports and uses `get_recent_history_file()` fallback, returns aliases `data` and `file` | MEDIUM — cleanup later, avoid breaking now |
| Freshness signature | `backend/services/gateway/routes/history.py` | Strong SHA-256 signature includes OHLC/volume/metadata | KEEP — intentional Phase 3 behavior |
| Data store | `backend/utils/data_store.py` | Atomic replace exists, validation exists, but no write lock | HIGH |
| Socket contract | `backend/services/gateway/socket_events.py` + `marketStore.js` | Frontend and backend now agree on `subscribe_asset` / `unsubscribe_asset` | VERIFY ONLY |
| Tick aggregation | `gui/Dashboard/src/hooks/useTickAggregation.js` | Back-candle rejection exists; duplicate/stale same-bucket guard missing; async `onNewCandle` not handled | HIGH |
| Indicator route cache | `backend/services/gateway/routes/indicators.py` | Route-level `_df_cache` duplicates utility TTL cache | HIGH |
| Indicator utility cache | `backend/utils/indicator_utils.py` | Central TTL cache with lock and `current_candle` bypass | KEEP as single owner |
| Indicator reload hook | `gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js` | Does not pass `currentCandle` to `loadIndicators()` on candle close | MEDIUM |
| Collector parsing | `backend/services/collector/main.py` | Local candle/history parsing and timeframe detection | MEDIUM |
| Capability parsing | `capabilities_v2/history_collector.py` | Duplicated parse/aggregate code in `_collect_only()` and `_collect_and_save()` | MEDIUM / later refactor candidate |
| Alert dispatcher history dependency | `backend/scripts/otc_alert_dispatch.py` | Still imports/uses `get_recent_history_file()` in one code path | LOW/MEDIUM — migrate before removing wrappers |

---

## Implementation Phases

> **Mandatory protocol:** After every phase, @Team_Leader must delegate @Reviewer with exactly:  
> `"Phase X completed. Perform full incremental review."`  
> No next phase starts until the user explicitly approves continuation.

---

## Phase 0 — Safety Checkpoint + Local Work Protection

**Status:** `[ ]` Pending  
**Owner:** @Coder  
**Reviewer Gate:** @Reviewer  
**Risk:** Low — documentation/checkpoint only

### Goal

Protect the current dirty workspace and record the exact baseline before source edits.

### Required Actions

1. Capture `git status --short`.
2. Save a WIP diff artifact for current uncommitted changes, especially `backend/services/gateway/routes/history.py`.
3. Confirm untracked Antigravity artifacts remain preserved.
4. Do not overwrite `.agent-memory/Previous_Task_Message.md` unless explicitly asked.

### Suggested Commands

```powershell
git status --short
git diff -- backend/services/gateway/routes/history.py > v2_Dev_Docs/History_Handeling/History_Payload_Optimization_WIP_Diff_26-05-31.patch
```

### Success Criteria

- `[ ]` WIP diff saved.
- `[ ]` Current local `history.py` safety fixes are preserved.
- `[ ]` No source behavior changed in this phase.
- `[ ]` @Reviewer confirms checkpoint is adequate.

---

## Phase 1 — Validate Existing History Route Safety Fixes

**Status:** `[ ]` Pending  
**Owner:** @Coder + @Tester  
**Reviewer Gate:** @Reviewer  
**Risk:** Low — mostly test coverage around already-applied local changes

### Goal

Lock in the already-applied `history.py` safety fixes before broader refactoring.

### Relevant Current Changes

`backend/services/gateway/routes/history.py` already shows these local changes:

```python
timeframe_min = _parse_timeframe_minutes(timeframe, route_name="append_candle")
```

and:

```python
except Exception as e:
    logger.error(f"Error appending candle via data store: {e}", exc_info=True)
    raise HTTPException(
        status_code=500,
        detail=f"Failed to persist candle: {e}"
    )
```

and:

```python
with open(log_path, "w", encoding="utf-8") as log_f:
    proc = subprocess.Popen(...)
```

### Required Actions

1. Add/update tests for `append-candle` failing when `upsert_candles()` raises.
2. Add/update tests for invalid `append-candle` timeframe rejecting seconds/ticks.
3. Verify `collect-history` still starts background process and returns PID.
4. Keep `append_candle_to_history` unused in the route after this phase.

### Verification

```powershell
conda run -n QuFLX-v2 python -m pytest backend/tests/test_history_delete_routes.py -v
conda run -n QuFLX-v2 python -m pytest backend/tests/test_data_store.py -v
git diff --check -- backend/services/gateway/routes/history.py backend/tests/test_history_delete_routes.py
```

### Success Criteria

- `[ ]` `append-candle` data-store failure returns explicit HTTP 500.
- `[ ]` Invalid append timeframe returns HTTP 400.
- `[ ]` No silent fallback to deprecated `append_candle_to_history()` remains in route behavior.
- `[ ]` Focused tests pass.
- `[ ]` @Reviewer signs off.

---

## Phase 2 — Data Store Write Locking

**Status:** `[ ]` Pending  
**Owner:** @Coder  
**Reviewer Gate:** @Reviewer  
**Risk:** Medium — persistence hot path

### Goal

Prevent lost candle writes when gateway append, background collector, and fallback capability write the same CSV concurrently.

### Problem Evidence

Current `backend/utils/data_store.py` performs:

```python
existing_df = pd.read_csv(path)
combined_df = pd.concat([existing_df, new_df], ignore_index=True)
...
combined_df.to_csv(temp_path, index=False, columns=CANDLE_COLUMNS)
os.replace(temp_path, path)
```

This is atomic for a single final replace, but it does **not** protect the read → merge → replace critical section from concurrent writers.

### Recommended Design

Because this application can have multiple Python processes writing candles, prefer a **sidecar file lock** over a process-local lock only.

Minimal dependency-free direction:

```python
from contextlib import contextmanager
from pathlib import Path
import os
import time

@contextmanager
def _candle_file_lock(path: Path, timeout_s: float = 10.0, poll_s: float = 0.05):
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
```

Then wrap the entire file existence check + read + merge + write:

```python
with _candle_file_lock(path):
    if not path.exists():
        ...
    existing_df = pd.read_csv(path)
    ...
    os.replace(temp_path, path)
```

### Required Tests

1. Verify lock file is removed after successful write.
2. Verify lock file is removed after write exception.
3. Verify timeout raises a meaningful error when lock cannot be acquired.
4. If practical, simulate two sequential upserts with overlapping timestamps and confirm no rows are lost.

### Verification

```powershell
conda run -n QuFLX-v2 python -m pytest backend/tests/test_data_store.py -v
git diff --check -- backend/utils/data_store.py backend/tests/test_data_store.py
```

### Success Criteria

- `[ ]` `upsert_candles()` protects read/merge/write with a per-file lock.
- `[ ]` Lock cleanup is reliable on success and failure.
- `[ ]` Error messages are explicit.
- `[ ]` Data-store tests pass.
- `[ ]` @Reviewer signs off.

---

## Phase 3 — Deterministic Frontend Tick Aggregation

**Status:** `[ ]` Pending  
**Owner:** @Frontend-Specialist + @Coder  
**Reviewer Gate:** @Reviewer  
**Risk:** Medium — live chart behavior

### Goal

Make live tick → OHLC aggregation deterministic and prevent unhandled promise rejections.

### Current Risk

`gui/Dashboard/src/hooks/useTickAggregation.js` currently calls:

```javascript
if (candle && onNewCandle) onNewCandle(candle);
```

This does not await or catch `onNewCandle()` even though the callback is async and persists the candle before reloading indicators.

### Required Actions

1. Add a `lastProcessedTickRef` keyed by `asset|time|price`.
2. Add a `lastTickTimeByBucketRef` to reject older same-bucket ticks.
3. Handle `onNewCandle(candle)` as a promise:

```javascript
if (candle && onNewCandle) {
  Promise.resolve(onNewCandle(candle)).catch((err) => {
    console.error('Failed to persist/recalculate closed candle:', err);
    if (onError) onError(`Failed to save closed candle: ${err.message || err}`);
  });
}
```

4. Reset deterministic refs on asset/timeframe changes.

### Verification

```powershell
npm --prefix gui/Dashboard run build
```

Manual checks:

1. Stream ticks for selected asset.
2. Confirm no console unhandled promise rejection when backend append fails.
3. Confirm same-bucket stale ticks do not overwrite candle close backward.
4. Confirm candle transition still appends prior candle.

### Success Criteria

- `[ ]` Duplicate tick identity is skipped.
- `[ ]` Older same-bucket ticks are rejected.
- `[ ]` `onNewCandle` async failures are user-visible through `onError`.
- `[ ]` Frontend build passes.
- `[ ]` @Reviewer signs off.

---

## Phase 4 — Indicator Cache Consolidation + `currentCandle` Hookup

**Status:** `[ ]` Pending  
**Owner:** @Backend-Specialist + @Frontend-Specialist + @Coder  
**Reviewer Gate:** @Reviewer  
**Risk:** Medium — indicator route behavior

### Goal

Use `backend/utils/indicator_utils.py` as the single indicator cache owner and remove the route-level DataFrame cache from `backend/services/gateway/routes/indicators.py`.

### Current Duplicate Cache

Route cache:

```python
_df_cache: Dict[str, Tuple[str, str, pd.DataFrame]] = {}
```

Utility cache:

```python
_INDICATOR_CACHE: Dict[Tuple[str, int, str], Tuple[float, float, pd.DataFrame, int]] = {}
_INDICATOR_CACHE_LOCK = Lock()
```

### Required Backend Actions

1. Remove `_df_cache`, `_params_hash()`, `_get_cache_key()`, `_get_cached_df()`, `_set_cached_df()`, and `_invalidate_cache()` from `indicators.py`.
2. Keep `indicators.py` as a thin route:
   - validate payload,
   - resolve timeframe,
   - check CSV exists,
   - map params,
   - call `calculate_indicators_for_asset()` via `asyncio.to_thread()`,
   - build and return series.
3. Keep live `current_candle` bypass in `indicator_utils.py`.

### Required Frontend Action

Update `gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js` so candle-close reload passes the closed candle:

```javascript
loadIndicators({
  asset: selectedAsset,
  timeframe: selectedTimeframe,
  indicators: indicatorRequest.indicators,
  params: indicatorRequest.params,
  currentCandle: candle,
});
```

### Verification

```powershell
conda run -n QuFLX-v2 python -m pytest backend/tests/test_indicator_routes.py -v
npm --prefix gui/Dashboard run build
git diff --check -- backend/services/gateway/routes/indicators.py gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js
```

### Success Criteria

- `[ ]` Only `indicator_utils.py` owns indicator DataFrame caching.
- `[ ]` Indicator route tests pass.
- `[ ]` Closed candle can be passed as `current_candle` for live overlay calculation.
- `[ ]` Frontend build passes.
- `[ ]` @Reviewer signs off.

---

## Phase 5 — Shared Backend Candle Parsing / Aggregation Helper

**Status:** `[ ]` Pending  
**Owner:** @Architect + @Backend-Specialist + @Coder  
**Reviewer Gate:** @Reviewer  
**Risk:** Medium/High — touches collector and capability behavior

### Goal

Unify candle parsing and history-point aggregation logic used by:

- `backend/services/collector/main.py`
- `capabilities_v2/history_collector.py`

### Proposed New Module

`backend/utils/candle_payload.py`

Responsibilities:

1. Parse dict candles.
2. Parse list/tuple candles shaped like `[timestamp, open, close, high, low, volume?]`.
3. Reject invalid timestamps `< 1_000_000_000`.
4. Validate numeric OHLC fields.
5. Aggregate `[timestamp, price]` history points into OHLC buckets.
6. Detect timeframe minutes from sorted candles.

### Candidate API

```python
def parse_payload_candles(raw_candles: Any) -> list[dict]:
    """Return normalized candle dicts with timestamp/open/high/low/close/volume."""

def aggregate_history_points(points: list, timeframe_min: int) -> list[dict]:
    """Aggregate [timestamp, price] points into OHLCV candles."""

def detect_timeframe_minutes(candles: list[dict]) -> int:
    """Detect dominant timeframe from candle timestamp deltas."""
```

### Required Actions

1. Add unit tests for the new helper before replacing call sites.
2. Update `backend/services/collector/main.py` to use helper parsing.
3. Update `capabilities_v2/history_collector.py` to use helper parsing where practical.
4. Avoid a broad rewrite of `_collect_only()` and `_collect_and_save()` in this phase unless duplication becomes unsafe.

### Rewrite Rule Guard

If replacing duplicated logic in `capabilities_v2/history_collector.py` becomes tangled or exceeds a safe patch size, stop and use the mandated Core Principle #7 phrasing:

> “Further patching will increase complexity and risk. I strongly recommend a clean rewrite of [file/module] instead of another incremental fix. This will be faster, safer, and more maintainable long-term. Shall I prepare the rewritten version?”

### Verification

```powershell
conda run -n QuFLX-v2 python -m pytest backend/tests/test_data_store.py backend/tests/test_history_delete_routes.py -v
conda run -n QuFLX-v2 python -m py_compile backend/services/collector/main.py capabilities_v2/history_collector.py
git diff --check -- backend/utils/candle_payload.py backend/services/collector/main.py capabilities_v2/history_collector.py
```

### Success Criteria

- `[ ]` Shared helper has targeted tests.
- `[ ]` Collector and capability parse the same payload shapes consistently.
- `[ ]` Timestamp validation remains fail-fast.
- `[ ]` Focused tests and compile checks pass.
- `[ ]` @Reviewer signs off.

---

## Phase 6 — Compatibility Cleanup / Payload Slimming (Deferred, Explicit Approval Required)

**Status:** `[ ]` Deferred  
**Owner:** @Architect + @Reviewer  
**Reviewer Gate:** @Reviewer  
**Risk:** Medium — potential external-consumer breakage

### Goal

Remove deprecated history response aliases and legacy fallback paths only after explicit approval.

### Candidate Cleanup Items

1. Remove `get_recent_history_file()` fallback from `get_history()`.
2. Remove unused `append_candle_to_history` import from `history.py`.
3. Remove duplicate `data` and `file` keys from history response.
4. Deprecate or remove `limit` query parameter in favor of `num_candles`.
5. Migrate `backend/scripts/otc_alert_dispatch.py` off `get_recent_history_file()`.
6. Eventually simplify legacy history cache key cleanup in `marketStore.js`.

### Compatibility Warning

`Antigravity_Artifacts/History_Payload_implementation_plan2.md` explicitly flags that removing `data`, `file`, and `limit` could break external consumers such as scripts, Postman collections, or tooling.

### Success Criteria

- `[ ]` User explicitly approves breaking cleanup.
- `[ ]` Search confirms no internal consumers depend on deprecated fields.
- `[ ]` Frontend continues to use `candles` primary shape.
- `[ ]` Backend tests and frontend build pass.
- `[ ]` @Reviewer signs off.

---

## Verification Checklist

### Backend Focused Tests

```powershell
conda run -n QuFLX-v2 python -m pytest backend/tests/test_data_store.py -v
conda run -n QuFLX-v2 python -m pytest backend/tests/test_history_delete_routes.py -v
conda run -n QuFLX-v2 python -m pytest backend/tests/test_indicator_routes.py -v
```

### Frontend Build

```powershell
npm --prefix gui/Dashboard run build
```

### Diff Hygiene

```powershell
git diff --check -- backend/services/gateway/routes/history.py backend/utils/data_store.py backend/services/gateway/routes/indicators.py backend/services/collector/main.py capabilities_v2/history_collector.py gui/Dashboard/src/hooks/useTickAggregation.js gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js
```

### Manual Workflow Validation

| Test | Expected Result |
|---|---|
| 92% list click with existing CSV | Chart renders cached/local history without destructive purge |
| Ticker click with existing CSV but payload unavailable | Existing chart remains; warning shown; CSV not deleted |
| Ticker click with payload available | Collector persists fresh history; chart updates |
| Switch A → B → A | A renders from cache with stable `asset|timeframe` key |
| Missing CSV | `GET /history` returns controlled 404, not 500 |
| Malformed candle payload | Bad rows skipped loudly; no timestamp 0 row |
| Live candle closes | `append-candle` persists or shows explicit error |
| Indicator reload after candle close | `current_candle` path bypasses stale disk/cache race |
| Socket reconnect | Frontend resubscribes with `subscribe_asset`, unsubscribes stale rooms with `unsubscribe_asset` |

---

## Files Touched Summary

### Plan / Documentation

| File | Purpose |
|---|---|
| `v2_Dev_Docs/History_Handeling/History_Payload_Indicator_Optimization_Workflow_Plan_26-05-31.md` | This unified plan and workflow |
| `v2_Dev_Docs/History_Handeling/History_Payload_Optimization_WIP_Diff_26-05-31.patch` | Proposed Phase 0 safety diff artifact |

### Candidate Source Files by Phase

| File | Phase(s) | Change Type |
|---|---:|---|
| `backend/services/gateway/routes/history.py` | 1, 6 | Validate existing safety fixes; optional later compatibility cleanup |
| `backend/tests/test_history_delete_routes.py` | 1 | Add/adjust route tests |
| `backend/utils/data_store.py` | 2 | Add per-file write locking |
| `backend/tests/test_data_store.py` | 2 | Add lock behavior tests |
| `gui/Dashboard/src/hooks/useTickAggregation.js` | 3 | Deterministic tick identity, stale same-bucket guard, async error handling |
| `backend/services/gateway/routes/indicators.py` | 4 | Remove route-level `_df_cache` |
| `backend/utils/indicator_utils.py` | 4 | Keep as single cache owner; likely no change or minor tests only |
| `gui/Dashboard/src/hooks/useChartWorkspaceIndicators.js` | 4 | Pass `currentCandle` into indicator reload |
| `backend/utils/candle_payload.py` | 5 | New shared parser/aggregator helper |
| `backend/services/collector/main.py` | 5 | Use shared parser/aggregator helper |
| `capabilities_v2/history_collector.py` | 5 | Use shared parser/aggregator helper where practical |
| `backend/scripts/otc_alert_dispatch.py` | 6 | Optional migration off deprecated history utility |
| `gui/Dashboard/src/store/marketStore.js` | 6 | Optional legacy cache key cleanup / `limit` removal if approved |

---

## Risk Assessment

| Risk | Severity | Likelihood | Mitigation |
|---|---:|---:|---|
| Lost CSV writes due to concurrent upserts | HIGH | MEDIUM | Add per-file sidecar lock around read/merge/write |
| Weakening Phase 3 freshness detection | HIGH | LOW if plan followed | Keep `_history_signature()` strong; do not simplify to count/latest only |
| Breaking external consumers by removing `data`/`file`/`limit` | MEDIUM | UNKNOWN | Defer alias removal until explicit approval |
| Unhandled promise rejection during candle close | MEDIUM | MEDIUM | Wrap/handle `onNewCandle()` promise in tick aggregation |
| Indicator stale cache due to duplicate cache layers | MEDIUM | MEDIUM | Remove route-level cache; keep utility TTL cache only |
| Parser helper refactor destabilizes collector | HIGH | LOW/MEDIUM | Add helper tests first; update collector/capability incrementally |
| File lock stale after process crash | MEDIUM | LOW | Include timeout and meaningful lock error; consider stale lock metadata if needed |
| Too many concerns in one implementation pass | HIGH | MEDIUM | Phase-gate every phase; stop after @Reviewer review |
| SQLite migration scope creep | MEDIUM | MEDIUM | Keep SQLite as future strategic plan, not this implementation pass |

---

## CORE_PRINCIPLES Compliance Map

| Principle | Compliance in This Plan |
|---|---|
| 1. Functional Simplicity First | Prioritizes locking, deterministic aggregation, single cache owner, and shared parser instead of broad rewrites |
| 2. Sequential Logic | Each phase builds on prior stability: checkpoint → safety tests → locking → frontend determinism → cache → parser |
| 3. Incremental Testing | Focused tests/build after each phase before proceeding |
| 4. Zero Assumptions | Current workspace dirty state is explicitly accounted for; compatibility risks are not guessed away |
| 5. Code Integrity | Backward-compatible response aliases are preserved until explicit approval |
| 6. Strict Separation of Concerns | Storage locking stays in `data_store.py`; indicator caching stays in `indicator_utils.py`; parsing moves to helper |
| 7. Stop Patching, Start Rewriting | If `history_collector.py` duplication becomes tangled, the rewrite rule must trigger |
| 8. Defensive Error Handling | Persistence failures and async callback failures must be explicit and user-visible |
| 9. Fail Fast | Invalid timeframes/timestamps remain rejected early; no silent default to `1m` for bad input |

---

## Phase Review Protocol

Per `.clinerules/PHASE_REVIEW_PROTOCOL.md`, this workflow is mandatory:

1. @Coder completes the phase implementation.
2. @Team_Leader delegates @Reviewer with exactly:  
   `"Phase X completed. Perform full incremental review."`
3. @Reviewer performs line-by-line review of changed files.
4. @Reviewer checks readability, security, maintainability, separation of concerns, fail-fast validation, and explicit error handling.
5. @Reviewer runs relevant unit/build tests when the phase touches logic, data flow, or calculations.
6. @Reviewer ends with:  
   `"Review complete. Awaiting explicit command to proceed."`
7. No next phase starts until the user explicitly says something like `Proceed with next phase` or `Approved – continue`.

### Phase Status Tracker

| Phase | Description | Status |
|---:|---|---|
| 0 | Safety checkpoint + local work protection | `[ ]` Pending |
| 1 | Validate existing history route safety fixes | `[ ]` Pending |
| 2 | Data-store write locking | `[ ]` Pending |
| 3 | Deterministic frontend tick aggregation | `[ ]` Pending |
| 4 | Indicator cache consolidation + `currentCandle` hookup | `[ ]` Pending |
| 5 | Shared backend candle parsing / aggregation helper | `[ ]` Pending |
| 6 | Compatibility cleanup / payload slimming | `[ ]` Deferred pending explicit approval |
| Final | Multi-agent final review | `[ ]` Pending |

---

## Immediate Next Step

Start with **Phase 0 — Safety Checkpoint + Local Work Protection** only.

Do not begin Phase 1 implementation until Phase 0 is reviewed and the user gives an explicit command to proceed.

---

*Compiled from @Investigator, @Architect, @Engineer, @Optimizer, and @Reviewer assessments. Physical implementation should be performed by @Coder under the mandatory phase review protocol.*