# QuFLX v2 — Master Remediation & Rewrite Implementation Plan

**Date:** 2026-12-31  
**Source Diagnostic Report:** [Multi_Agent_Repository_Review_Assessment_Diagnostic_2026-12-31.md](file:///c:/QuFLX/v2/reports/reports_2026-12/Multi_Agent_Repository_Review_Assessment_Diagnostic_2026-12-31.md)  
**Baseline Branch & Commit:** `higher-timeframes/indicators` @ `c23ebf9` (clean working tree)  
**Governing Rules:** [CORE_PRINCIPLES.md](file:///c:/QuFLX/v2/.agents/CORE_PRINCIPLES.md) & [terminal-rules.md](file:///c:/QuFLX/v2/.agents/rules/terminal-rules.md)  
**Environment:** Windows PowerShell 5.1 (use `;`, never `&&`) · Conda env `QuFLX-v2` (Python `3.12.12`)

> **Status: Awaiting Approval.** No source code has been modified. Per [terminal-rules.md](file:///c:/QuFLX/v2/.agents/rules/terminal-rules.md) Section 3, execution begins only after explicit approval of Phase 1 (or the full plan).

---

## Strategy Overview & Branching Plan

This plan enforces **Core Principle #1 (Functional Simplicity First)**, **#2 (Sequential Logic)**, **#3 (Incremental Testing After Every Change)**, and **#7 (Stop Patching, Start Rewriting)** by sequencing a fast surgical safety/test-baseline pass first, followed by four isolated clean rewrites.

| Phase | Branch | Approach | Scope | Exit Gate |
|---|---|---|---|---|
| **Phase 1** | `higher-timeframes/indicators` | Surgical Fix | Restore gitignored tests, green baseline suite, P0 CORS/port-`8001`/Chrome/screenshot security, `ssid_service` lock & state, `routes/settings.py` schema sync, `ErrorBoundary`, `requirements.txt` | `pytest backend/tests` 100% pass (0 hangs) + FE build green |
| **Phase 2** | `higher-timeframes/indicators` → merge to `master` | **Rewrite #1** | `TA-Lib`-backed [indicators.py](file:///c:/QuFLX/v2/backend/services/strategy/indicators.py), hardened [indicator_utils.py](file:///c:/QuFLX/v2/backend/utils/indicator_utils.py) & [routes/indicators.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py), unified Strategy Lab indicators, rewritten [useOverlayIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useOverlayIndicators.js) / [OscillatorContainer.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/OscillatorContainer.jsx), LWC v5 markers | `test_indicators_math.py` + indicator routes + FE lint/build + visual check |
| **Phase 3** | `refactor/selenium-automation` | **Rewrite #2** | New `backend/services/automation/` package (tab-aware `glic`-proof + `pocket2.click` session, global lock + timeouts, verified asset/favorite/timeframe actions); retire `qf.py` prod import, `favorite_star_select.py`, `asset_control.py`, `selenium_ui_controls.py` | Mocked unit tests + live Chrome `9222` smoke test (5 assets + 92% favorites) |
| **Phase 4** | `refactor/frontend-stores-perf` | **Rewrite #3** | Fix `useStreamHealth`, `useNaturalVoice` duplicate TTS, `ai_voice.py` leak, SSE EOF flush; split [marketStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js) into 5 stores; decompose [ChartWorkspace.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/ChartWorkspace.jsx) & [SettingsPanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/SettingsPanel.jsx); 0 ESLint errors + Vitest | `npm run lint` (0/0), `npm run test`, `npm run build` |
| **Phase 5** | `refactor/alerts-strategy-cleanup` | **Rewrite #4** | Split [otc_alert_dispatch.py](file:///c:/QuFLX/v2/backend/scripts/otc_alert_dispatch.py) → `backend/services/alerts/`; rewrite [routes/strategy.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/strategy.py); fix backtesting & `RegimePanel` schema; async I/O + EOF CSV tail-reader; Pydantic v2 migration; repo & `.agent-memory` cleanup | Full `pytest` (0F, 0W) + FE lint/test/build + clean `git status` |

### Rewrite vs. Surgical Fix Boundary

| Action | Modules | Rationale |
|---|---|---|
| **Clean Rewrite (Rule #7)** | `indicators.py`, `useOverlayIndicators.js`, `OscillatorContainer.jsx`, Selenium automation stack (`favorite_star_select.py`, `asset_control.py`, `selenium_ui_controls.py`, Gateway↔`runner.py` bridges), `marketStore.js`, `ChartWorkspace.jsx`, `SettingsPanel.jsx`, `otc_alert_dispatch.py`, `routes/strategy.py` | High commit churn, >500–1,400 LOC God files, duplicated engines, dead branches, resurfacing bugs, or broken architecture where incremental patching multiplies risk. |
| **Surgical Fix Only** | `.gitignore`, `gateway/main.py` CORS, `routes/ops.py` Chrome flags, `routes/screenshots.py`, `ssid_service/routes.py`, `tradingStore.js`, `routes/settings.py`, `ErrorBoundary.jsx`, `requirements.txt`, `useStreamHealth.js`, `useNaturalVoice.js`, `routes/ai_voice.py`, `aiClient.js`, `regime_detector.py`, `routes/history.py`, `socket_events.py`, `routes/assets.py`, `data_store.py` | Structurally sound modules with localized, well-defined defects. |

---

## Phase 1 — Green Test Safety Net, P0 Security Lockdown & Data-Loss Fixes

**Branch:** `higher-timeframes/indicators`  
**Goal:** Establish a version-controlled, 100% green backend test baseline, close critical local security holes, and stop silent settings data loss **before** starting any rewrite.

### Step 1.1 — Restore Version-Controlled Tests & Green the Baseline Suite
- **[.gitignore](file:///c:/QuFLX/v2/.gitignore#L346-L349):** Remove lines `tests/`, `backend/tests/`, and `gui/Dashboard/tests` while keeping `tests/__pycache__/` and `tests/*.pyc`.
- **Quarantine non-test scripts:** Move or mark `backend/tests/test_backend_all.py` (executes CSV reads + `assert` at import time), `backend/tests/test_path.py` (0 tests), and `backend/tests/test_api.py` (hits live `localhost:8000` with bare `except:` and 0 assertions) into `backend/scripts/diagnostics/` (or add `@pytest.mark.integration` with real assertions and proper `if __name__ == "__main__":` guards).
- **Resolve the 4 stale AI unit test failures:**
  1. [test_ai_routes.py](file:///c:/QuFLX/v2/backend/tests/test_ai_routes.py#L196) (`test_ask_ai_route_grok_context_too_large` — returned `400`, expected `413`): Inspect [routes/ai.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ai.py) validation order so oversized context cleanly returns HTTP `413 Payload Too Large` (or update test only if contract intentionally changed to `400` and document why).
  2. [test_ai_routing.py](file:///c:/QuFLX/v2/backend/tests/test_ai_routing.py#L67) (`TestRegistry::test_resolve_default_insights` — returned `'grok-4-fast'`, expected `'grok-4'`): Confirm intended default model in [registry.py](file:///c:/QuFLX/v2/backend/services/ai/registry.py) and align either registry or test assertion.
  3. [test_ai_service.py](file:///c:/QuFLX/v2/backend/tests/test_ai_service.py#L93) (`test_ask_timeout_retries` — `2` calls vs `3`): Align with the reduced retry count intended by the 2026-07-24 AI lag fix (verify in [ai/service.py](file:///c:/QuFLX/v2/backend/services/ai/service.py)).
  4. [test_ai_service.py](file:///c:/QuFLX/v2/backend/tests/test_ai_service.py#L171) (`test_prompt_construction_insights_detailed` — `700` vs `900` `max_tokens`): Align with current intended token cap.
- **Fix test #14 hang in [test_history_delete_routes.py](file:///c:/QuFLX/v2/backend/tests/test_history_delete_routes.py):** Inspect why test #14 (`test_history_signature_detects_same_timestamp_ohlc_refresh` or `test_poll_for_fresh_candles_detects_same_window_ohlc_refresh` at [L249-L290](file:///c:/QuFLX/v2/backend/tests/test_history_delete_routes.py#L249-L290)) hangs and ensure all async sleeps/subprocesses/locks terminate deterministically under unit tests.
- **Verification:**
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests -q --tb=short
  ```
  *Pass criteria:* `0 failed`, `0 hangs`, completes in `<10s`.

### Step 1.2 — Lock Down Gateway CORS, Chrome Security & Screenshots Path Traversal
- **[gateway/main.py](file:///c:/QuFLX/v2/backend/services/gateway/main.py#L240-L250):**
  - Replace `allow_origins=["*"]` and `socketio.AsyncServer(cors_allowed_origins='*')` with an explicit origin list parsed from `QFLX_ALLOWED_ORIGINS` (defaulting to `["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://127.0.0.1:5174"]`).
- **[routes/ops.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ops.py#L172-L173) & [routes/alerts.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/alerts.py#L48-L49):**
  - Remove `--disable-web-security` and `--allow-running-insecure-content` from Chrome launch flags to restore Same-Origin Policy on the authenticated `Chrome_profile/`.
  - Gate `"testclient"` localhost bypass strictly behind `os.getenv("PYTEST_CURRENT_TEST")` or `os.getenv("QFLX_ENV") == "test"`.
- **[routes/screenshots.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/screenshots.py#L16-L88):**
  - Replace `payload: Dict[str, Any] = Body(...)` with a Pydantic `CaptureScreenshotRequest` model.
  - Sanitize `suffix` via `re.sub(r"[^\w\-]+", "_", str(suffix))` and assert `Path(filepath).resolve().is_relative_to(Path(output_dir).resolve())` — fail fast with HTTP `400` on any traversal attempt (Principle #9).
  - Fix `runner_path` from `../../../capabilities_v2/runner.py` to `../../../../capabilities_v2/runner.py`, and return HTTP `501 Not Implemented` cleanly until Phase 3 wires `chart_screenshot` (instead of invoking a nonexistent capability).
- **Verification:**
  - Create `backend/tests/test_security_boundaries.py` testing: disallowed CORS origin rejected, `suffix="../evil"` returns HTTP `400`, Chrome launch args exclude `--disable-web-security`, `"testclient"` rejected outside test mode.
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests/test_security_boundaries.py backend/tests/test_ops_routes.py -q --tb=short
  ```

### Step 1.3 — Defense-in-Depth Trading Guards & `ssid_service` Concurrency/State Fixes
- **[ssid_service/routes.py](file:///c:/QuFLX/v2/backend/services/ssid_service/routes.py#L69-L94) & [L148-L340](file:///c:/QuFLX/v2/backend/services/ssid_service/routes.py#L148-L340):**
  1. Mirror Gateway trading safety checks directly inside `ssid_service` so direct calls to `127.0.0.1:8001` cannot bypass them:
     - `QFLX_ALLOW_REAL_TRADING` (default `0`): reject `demo=False` `/connect` and `/switch-mode` and any real-mode `/trade` with HTTP `403`.
     - `QFLX_MAX_TRADE_AMOUNT` (default `100`): reject `/trade` amounts exceeding cap with HTTP `400`.
     - `QFLX_TRADING_TOKEN`: when configured, require matching `X-Trading-Token` header on mutating endpoints using `hmac.compare_digest` (HTTP `403`).
  2. Release `session_lock` before long blocking RPCs: acquire `lock` only to read/swap `app.state.*_session`; run `await asyncio.to_thread(executor.execute_trade, ...)` and `session.get_balance()` **outside** the lock (matching its module docstring at [L12-L13](file:///c:/QuFLX/v2/backend/services/ssid_service/routes.py#L12-L13)).
  3. Update `app.state.ssid_demo` / `app.state.ssid_real` immediately after a successful `connect()` so `GET /ssid-status` reflects the saved SSID without restarting the service.
  4. Make `_persist_ssid()` atomic (temp file + `os.replace` under a dedicated lock, called via `await asyncio.to_thread(_persist_ssid, req.demo, ssid)`).
- **[tradingStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/tradingStore.js#L81-L295):**
  - Add a shared `getTradingHeaders()` helper attaching `X-Trading-Token` when `import.meta.env.VITE_TRADING_TOKEN` or session token is set.
  - Surface errors from `disconnect`, `pollStatus`, `checkResult`, `fetchSsidStatus`, and `fetchAssets` into store error state (Principle #8 — no console-only catches).
- **Verification:**
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests/test_ssid_service.py backend/tests/test_ssid_service_validation.py backend/tests/test_trading_proxy.py -q --tb=short
  ```
  Include new assertions verifying port-`8001` guard enforcement, live `ssid-status` update after connect, and atomic `.env` persistence.

### Step 1.4 — Fix Silent Settings Stripping, `gemma-local` Mismatch, Error Boundaries & `requirements.txt`
- **[routes/settings.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/settings.py#L17-L120):** Align all Pydantic models 1:1 with [settingsStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/settingsStore.js#L95-L185) so `PUT /api/v1/settings` stops silently discarding fields:
  - `GlobalSettings`: add `sidebarSkinDataUrl: Optional[str] = None`, `dashboardBgDataUrl: Optional[str] = None`, `fontSize: int = Field(13, ge=10, le=24)`.
  - `AutomationSettings`: widen `historyWaitTime: float = Field(1.5, ge=0.5, le=8.0)`, add `autoRefreshInterval: int = Field(5, ge=1, le=60)`.
  - `AnalysisSettings`: add `indicatorPresetId: str = "custom"`, `showIndicatorPriceLabels: bool = True`, `showChartTooltip: bool = True`, `showChartWatermark: bool = True`; align `visibleOscillators` defaults to all 10 keys (`rsi, macd, williams_r, roc, demarker, adx, atr, stc: True`, `stoch, cci: False`).
  - `AISettings`: change `imageSource` default to `"none"`, add `defaultModel: str = "grok-4-fast"`, `alertDispatchModel: str = "grok-4-fast"`.
  - `AlertsSettings`: add `notificationChannel: str = "both"`, `scanIntervalSeconds: int = Field(5, ge=1, le=300)`.
  - Add `LiveTradingSettings` (`defaultAmount: float = 10`, `defaultExpiration: int = 300`, `minAmount: float = 1`, `maxAmount: float = 100`, `confirmRealTrades: bool = True`, `tradeCooldownSeconds: int = 3`) and mount `liveTrading` on `PlatformSettings`.
  - On JSON corruption in `load_settings()`, log at `ERROR` with stack trace and include explicit error notice / backup corrupted file (`.corrupt.<ts>`) instead of silently overwriting with defaults (Principles #8 & #9).
- **[SettingsPanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/SettingsPanel.jsx#L844-L855) & [settingsStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/settingsStore.js#L88):**
  - Remove dead `'gemma-local'` option (currently triggers HTTP `400`) and update model labels to `Grok 4.3`.
- **[ErrorBoundary.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/ErrorBoundary.jsx), [App.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/App.jsx#L47-L56), [Dashboard.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/Dashboard.jsx#L154-L166), [LiveTradingPanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/LiveTradingPanel.jsx#L123-L148):**
  - Add a "Retry / Reset" action button to `ErrorBoundary`.
  - Wrap top-level `<Routes>` in `App.jsx` and `<ContextPanelRouter>` in `Dashboard.jsx`.
  - Remove duplicate `LiveTradingErrorBoundary` and reuse the shared `ErrorBoundary`.
- **[requirements.txt](file:///c:/QuFLX/v2/requirements.txt):**
  - Update `numpy>=2.0,<3` (installed: `2.4.4`) and `requests>=2.32.5` (installed: `2.34.2`).
  - Add `ta==0.11.0`, `python-dateutil>=2.9.0`, `pytest-asyncio>=1.3.0`, `python-multipart>=0.0.20` (all already installed in `QuFLX-v2`; `ta` will be dropped in Phase 5 once removed from alerts).
- **Verification:**
  - Add `backend/tests/test_settings_routes.py` verifying a full round-trip `PUT`→`GET` preserves every frontend settings field with zero stripping.
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests/test_settings_routes.py -q --tb=short; npm --prefix c:\QuFLX\v2\gui\Dashboard run build
  ```

---

## Phase 2 — Clean Rewrite #1: Indicator Engine & Chart Rendering Stack

**Branch:** `higher-timeframes/indicators` → merge to `master` when green  
**Goal:** Single, mathematically verified `TA-Lib`-backed indicator pipeline with no gap explosion, working LWC v5 markers, working Strategy Lab oscillators, and clean overlay/oscillator lifecycles.

### Step 2.1 — Clean Rewrite of [indicators.py](file:///c:/QuFLX/v2/backend/services/strategy/indicators.py) (~350 LOC)
- Delete dead `pandas_ta` branches (`pandas-ta` is not installed in `QuFLX-v2`), delete duplicated `ai_edge` indicator math, and remove gap-exploding `resample_to_grid()` (`.resample().asfreq().ffill()`, which inflated `AAPLOTC_1m.csv` from **692 → 8,878 bars** and dropped `:30` candles).
- Operate strictly on **sorted, deduplicated OHLC bars** (preserving non-boundary `:30` / `:15` timestamps; zero synthetic flat bars). Validate required columns, finite numeric values, and explicit minimum bar counts (replacing dead `if len(df) < 50: pass`).
- Standardize on installed **`TA-Lib` (`0.6.4`)** as primary computation engine with mathematically identical pure-NumPy fallbacks:
  - **EMA:** uniform `adjust=False` across chart, regime, and `ai_edge` profiles (eliminating `ema_16` divergence).
  - **RSI:** `avg_loss == 0` → `100.0` (and `50.0` when both gain and loss are `0`); Wilder RMA warmup.
  - **ATR & ADX:** Wilder RMA (`alpha = 1 / period`); ADX always uses `adx_period`-matched Wilder ATR (never hardcoded `atr_14`).
  - **Bollinger Bands:** `ddof=0` (population std) with `bb_width = (upper - lower) / middle`.
  - **MACD, Stochastic, CCI, Williams %R, ROC:** `talib` canonical formulas; Slow Stochastic consistent across branches.
  - **SuperTrend:** NumPy-array loop (~30× faster), Wilder ATR, NaN-safe initialization (no permanent `NaN` poisoning), dynamic initial direction based on close vs midpoint.
  - **Schaff Trend Cycle & DeMarker:** consistent `alpha=0.5` factor, safe zero-range guards, `np.nan` fills (never `None` object dtype).
  - **Support & Resistance Pivot Fractals:** keep causal `.shift(n)` (no lookahead), suppress flat-range duplicate pivots, fix `sr_flip` to single-bar edge trigger `(close > prev_res) & (prev_close <= prev_res)`, fix `touch_count` to count distinct re-entries rather than consecutive hovering bars.
- Eliminate all silent `except Exception: return df` blocks (Principle #8).
- **Verification:**
  - Create `backend/tests/test_indicators_math.py` testing: exact parity vs `TA-Lib` reference arrays, monotonic uptrend RSI == `100.0`, flat series RSI == `50.0`, `AAPLOTC_1m.csv` gap preservation (exact row count & `:30` candle retained), ADX with `adx_period=7`, SuperTrend leading-`NaN` resilience, and single-bar `sr_flip`.
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests/test_indicators_math.py backend/tests/test_bb_columns.py -q --tb=short
  ```

### Step 2.2 — Harden [indicator_utils.py](file:///c:/QuFLX/v2/backend/utils/indicator_utils.py), [routes/indicators.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py) & Unify Strategy Lab
- **[indicator_utils.py](file:///c:/QuFLX/v2/backend/utils/indicator_utils.py):**
  - Convert unbounded `_INDICATOR_CACHE` dict to bounded `OrderedDict` LRU + TTL (`max_entries=64`), returning `.copy()` on cache hit to prevent cross-request mutation.
  - Sort `requested_indicators` in `_build_cache_key` to prevent duplicate entries.
  - Cache aggregated HTF packs (`mid`, `htf`) keyed by `(asset, tf_min, base_csv_mtime)` and share a single loaded 1m base DataFrame across layers.
  - Validate `current_candle` strictly: `math.isfinite()` on OHLC floats, explicit seconds-vs-milliseconds unit check/rejection (preventing OOM grids), and handle timestamp `0` safely (never `val or fallback`).
  - Replace `df.iterrows()` with `zip(ts.to_numpy(), vals.to_numpy())`.
  - Log failures explicitly in `warm_ai_edge_cache` instead of silent `except Exception: pass`.
- **[routes/indicators.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/indicators.py):**
  - Replace raw `Dict[str, Any]` with a strict Pydantic `IndicatorRequest` model (validate non-empty asset, finite positive params, `fast < slow`, reject invalid `timeframe` with HTTP `400` instead of silent `1m` fallback).
  - Add missing `_map_params` entries for `williams_r`, `roc`, and `stoch`.
  - Replace `df.iterrows()` in `_extract_string`.
- **[routes/strategy.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/strategy.py#L397-L505):**
  - Replace subprocess `runner.py indicator_calculator` call with the shared in-process `calculate_indicators_from_df` via `asyncio.to_thread()` (~10× faster, zero duplication). Retire [capabilities_v2/indicator_calculator.py](file:///c:/QuFLX/v2/capabilities_v2/indicator_calculator.py).
- **Verification:**
  ```powershell
  conda activate QuFLX-v2; python -m pytest backend/tests/test_indicator_routes.py backend/tests/test_ai_edge_pack.py backend/tests/test_indicators_math.py -q --tb=short
  ```
  Include new tests verifying HTTP `400`/`422` on malformed `timeframe`/`params`, non-finite `current_candle` rejection, and Strategy Lab indicator parity.

### Step 2.3 — Clean Rewrite of Frontend Overlays, Oscillators & LWC v5 Markers
- **[useOverlayIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useOverlayIndicators.js):** Clean rewrite (~250 LOC):
  - Remove S/R first-render early `return;` so `setData()` executes immediately on mount.
  - Add explicit cleanup effect removing/resetting `overlaySeriesRef.current` on `mainChart` change or unmount.
  - Subscribe reactively to `settings.analysis.showIndicatorPriceLabels` instead of imperative `getState()`.
  - Replace `.slice(-1)` hash with `length + firstTime + lastTime + lastValue`.
- **[OscillatorPanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/OscillatorPanel.jsx#L99-L108) & [OscillatorContainer.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/OscillatorContainer.jsx):**
  - Forward `seriesKey` from `OscillatorPanel` into `OscillatorContainer` (fixes Strategy Lab oscillators reading live asset instead of `lab|{fileId}`).
  - Remove `height` from Effect 1 (`createChart`) dependency array; add dedicated `useEffect(() => { chartRef.current?.applyOptions({ height }); }, [height]);`.
  - Wire `showPriceLabel`, `showSeriesLabel`, global `showIndicatorPriceLabels`, and `onError` (removing empty `catch` blocks).
- **[useChartMarkers.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useChartMarkers.js#L115-L116) & [useLabMarkers.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useLabMarkers.js#L38-L96):**
  - Migrate from removed `candleSeries.setMarkers()` to `createSeriesMarkers(candleSeries, markers)` from `lightweight-charts` (`^5.1.0`) with cleanup and explicit error handling.
- **Strategy Lab & Settings Parity:**
  - [StrategyLabChartWorkspace.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/StrategyLab/StrategyLabChartWorkspace.jsx#L144-L148): update `displayValue` instead of overwriting `ind.value`.
  - [useLabIndicators.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useLabIndicators.js#L24-L30): key `params` by `resolveIndicatorType(ind)` and filter out `ind.suspended`.
  - [IndicatorSettingsModal.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/IndicatorSettingsModal.jsx#L34-L75): validate numeric bounds (`min`/`max`, non-empty, `fast < slow`) before `onSave`; separate UI-only flags from backend compute params.
  - [chartOptions.js](file:///c:/QuFLX/v2/gui/Dashboard/src/config/chartOptions.js): add `stoch` and `cci`.
  - Normalize all `indicatorSeries` keys with `getHistoryKey()` (matching `historyCandles`).
- **Verification:**
  ```powershell
  npm --prefix c:\QuFLX\v2\gui\Dashboard run build; npm --prefix c:\QuFLX\v2\gui\Dashboard run lint
  ```
  Verify 0 ESLint errors in all Phase 2 touched files, visually inspect live chart & Strategy Lab overlays, oscillators, resize drag, and SuperTrend markers, then **merge `higher-timeframes/indicators` into `master`**.

---

## Phase 3 — Clean Rewrite #2: Selenium Automation Layer

**Branch:** `refactor/selenium-automation`  
**Goal:** Eliminate `glic` wrong-tab hijacking, `pocket2.click` domain rejections, 77-second asset-selection hangs, unverified star flips, Windows `cp1252` crashes, and CDP collisions.

### Step 3.1 — Build `backend/services/automation/` Package (~450 LOC)
- **`session.py`:** Tab-aware Chrome `127.0.0.1:9222` attacher:
  - Iterate `driver.window_handles`, explicitly skipping `gemini.google.com/glic`, `chrome://`, and `devtools://`.
  - Match configurable `QFLX_PO_URL_PATTERNS` (default: `pocketoption,po.market,pocket2.click,po.trade`) **plus** trading-UI DOM probe (`.assets-favorites-item` / `.current-symbol`).
  - Prefer a single long-lived serialized browser worker to eliminate 2–5s `chromedriver.exe` startup overhead per click and avoid CDP contention with `CollectorService`.
- **`selectors.py`:** Single source of truth for Pocket Option DOM selectors and raw-string (`r"""..."""`) JS helpers (zero regex escaping bugs).
- **`assets.py`:**
  - `select_asset(target)`:
    1. *Fast path:* Scan visible favorites strip using `normalize_asset(label.text) == normalize_asset(target)` (strict exact match after normalization; re-locate before any second click; zero OTC/FX substring fuzzing).
    2. *Dropdown path:* Verify open state strictly via dropdown container (remove `[class*='asset'][class*='item']` false positive); open via scoped pair-selector toggle; format internal key (`EURUSDOTC` → `"EUR/USD OTC"` / `"EUR/USD"`) into dropdown-scoped search input; match only `.alist__label` normalized strictly; click and **assert active chart symbol updated**.
  - `sync_favorites(min_payout, categories, dry_run)`: Scroll incrementally per un-found target (virtualized list safe); forbid OTC/FX fuzzy fallback and row-click fallback; **assert star element class flipped** (`.add` ↔ `.del`); honor `dry_run`.
- **`timeframe.py`:** Unified `select_timeframe(tf)` with scoped popover check, `span → a` traversal, and post-click active timeframe verification.
- **`backend/services/gateway/automation_bridge.py`:**
  - Single global `asyncio.Lock` serializing all UI actions across `refresh-assets`, `bootstrap-history`, and `sync-timeframe-ui`.
  - Strict `asyncio.wait_for(..., timeout=30)` with `proc.kill()` on timeout → HTTP `504`.
  - Always set `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`; route all logs to `stderr`; emit a single clean JSON line on `stdout` and raise explicitly on parse failure (no greedy regex).

### Step 3.2 — Wire Gateway Routes & Retire Legacy Automation Code
- Update [routes/assets.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/assets.py), [routes/history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py), and [routes/timeframe.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/timeframe.py) to use `automation_bridge.py` with Pydantic request models and `except HTTPException: raise`.
- Remove unused/duplicate routes (`/api/v1/assets/select-asset`, `/api/v1/assets/sync-asset-ui`, `/api/v1/asset-control`, `/api/v1/history/collect-history` once confirmed unused), dead `socket.emit('star_asset')` ([marketStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L338)), and `isRefreshing` leak ([marketStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js#L999)).
- Remove `qf.py` from all production imports; remove `topdown_select_test_2` and `session_foundations` from `CAPABILITY_MAP`; retire `favorite_star_select.py`, `asset_control.py`, and `local_selenium_utils/selenium_ui_controls.py`.

### Step 3.3 — Automation Unit & Smoke Tests
- Replace stale [test_favorite_selection.py](file:///c:/QuFLX/v2/tests/test_favorite_selection.py) and [test_history_bootstrap_status_codes.py](file:///c:/QuFLX/v2/tests/test_history_bootstrap_status_codes.py) with fast mocked unit tests covering: `glic` skip + `pocket2.click` selection, `EURUSD` vs `EURUSDOTC` strict matching, star-flip verification, global lock serialization, timeout → `504` + `proc.kill()`, and strict JSON IPC parsing.
- **Verification:**
  ```powershell
  conda activate QuFLX-v2; python -m pytest tests backend/tests -q --tb=short
  ```
  Plus live smoke test against Chrome `9222`: select 5 OTC/FX assets, sync timeframe, and run 92% favorite sync.

---

## Phase 4 — Clean Rewrite #3: Frontend Stores, Decomposition & Performance

**Branch:** `refactor/frontend-stores-perf`  
**Goal:** Eliminate 15–45Hz full-tree React re-renders, stop duplicate TTS billing and WS leaks, decompose God files, reach **0 ESLint errors**, and introduce frontend unit tests.

### Step 4.1 — Immediate High-ROI Performance & Voice/SSE Fixes
- **[useStreamHealth.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useStreamHealth.js#L5-L28):** Read `useMarketStore.getState().lastTickTimestamp` inside a single `useEffect(..., [])` interval (eliminates 45Hz interval teardowns).
- **[useNaturalVoice.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useNaturalVoice.js#L353-L441):** Ensure cold-connect `speak()` sends `sendSpeakRequest` exactly once (stops double TTS billing).
- **[routes/ai_voice.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ai_voice.py#L105-L144):** Change `return_when=asyncio.FIRST_EXCEPTION` to `asyncio.FIRST_COMPLETED` (cancelling the sibling task cleanly) and forward raw audio frames without unnecessary JSON decode/re-encode.
- **[aiClient.js](file:///c:/QuFLX/v2/gui/Dashboard/src/api/aiClient.js#L101-L142), [ai/service.py](file:///c:/QuFLX/v2/backend/services/ai/service.py#L465-L530), [routes/ai.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ai.py#L364-L370), [aiContext.js](file:///c:/QuFLX/v2/gui/Dashboard/src/utils/aiContext.js#L204-L246):**
  - Flush final buffered SSE event on EOF, wrap reader in `try { ... } finally { reader.releaseLock(); }`, guard `JSON.parse`.
  - Add `stream_options: {"include_usage": True}` in `ask_stream()` and `'X-Accel-Buffering': 'no'` header on SSE response.
  - Drop dead `buildIndicatorSnapshots(...)` call in `aiContext.js` and deduplicate redundant `backendLatestReadings` / `layers.entry` fields (~30–40% token reduction).
- **Bundle & DOM micro-fixes:** Remove unused `recharts` & `remark-gfm` from [gui/Dashboard/package.json](file:///c:/QuFLX/v2/gui/Dashboard/package.json); dynamically `import('html2canvas')` in [useScreenshotCapture.js](file:///c:/QuFLX/v2/gui/Dashboard/src/hooks/useScreenshotCapture.js#L2); hoist `NeoButton` `<style>` block from [GlobalControls.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/GlobalControls.jsx#L41-L84) into `index.css`; persist `rightPanelWidthPx` in [Dashboard.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/Dashboard.jsx#L47-L96) only on `mouseup`; reuse singleton `Audio` instance in `marketStore.js`.

### Step 4.2 — Split [marketStore.js](file:///c:/QuFLX/v2/gui/Dashboard/src/store/marketStore.js) (1,399 LOC) into 5 Domain Stores
1. `uiStore.js` — `activeTab`, modals, toast/errors, UI flags
2. `socketStore.js` — Socket.IO lifecycle, rooms, connection status, **150–250ms batched tick buffer** + lightweight direct subscription callback for the active chart candle (zero React re-renders per tick)
3. `tickerStore.js` — monitoring whitelist, `quotesByAssetKey`, `payoutAssets`, `baselineByAssetKey`, singleton alert chime
4. `historyStore.js` — bounded LRU `historyCandles` & `indicatorSeries` (last 10–15 keys, normalized via `getHistoryKey()`), abortable fetches
5. `strategyLabStore.js` — uploaded files, `selectedStrategyFileId`, Lab candles/indicators
- Update all 14+ unscoped `useMarketStore()` / `useSettingsStore()` consumers (`ChartWorkspace`, `AskAiModal`, `AiInsightsPanel`, `TopBar`, `ChartHeader`, `ErrorToast`, `ProfileMenu`, `RegimePanel`, `StatusIndicator`, `SettingsPanel`, `AnalysisPanel`, `AutomationsPanel`, `StrategyLabPanel`, `StrategyLabChart*`, `AssetListView`) to use atomic selectors or `useShallow`.
- Compute `AiInsightsPanel` `contextInstructions` lazily on voice connect / message send rather than inside a per-tick `useMemo`.

### Step 4.3 — Decompose [ChartWorkspace.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/ChartWorkspace.jsx) (<250 LOC) & [SettingsPanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/SettingsPanel.jsx) (1,243 LOC)
- Extract `<ChartTooltip>` child using memoized `Map<time, value>` lookups (zero `ChartWorkspace` re-renders on hover).
- Extract context-menu, zone-primitive, and clipboard handlers into focused hooks with user-visible error toasts (zero empty `catch` blocks).
- Split `SettingsPanel.jsx` into per-section components under `gui/Dashboard/src/components/Settings/`: `GlobalSettingsSection`, `AutomationSettingsSection`, `AnalysisSettingsSection`, `AiSettingsSection`, `AlertsSettingsSection`, `LiveTradingSettingsSection`, `RiskManagerSettingsSection`.

### Step 4.4 — Zero ESLint Errors & Vitest Unit Test Setup
- Resolve all remaining ESLint errors (44 errors, 6 warnings) — unused vars/imports, shared `playUiSound()` helper replacing all 10 silent `.catch(() => {})` calls, explicit error surfacing.
- Add `vitest` to `gui/Dashboard/package.json` with unit tests for `validators.js` (fail-fast invalid timestamps), `assetUtils.js`, `historyKey.js`, `aiClient.js` SSE EOF flushing, and the 5 split domain stores.
- **Verification:**
  ```powershell
  npm --prefix c:\QuFLX\v2\gui\Dashboard run lint; npm --prefix c:\QuFLX\v2\gui\Dashboard run test; npm --prefix c:\QuFLX\v2\gui\Dashboard run build
  ```

---

## Phase 5 — Clean Rewrite #4: Alerts Service, Strategy Lab, Backend I/O & Hygiene

**Branch:** `refactor/alerts-strategy-cleanup`  
**Goal:** Eliminate remaining backend monoliths, fix Strategy Lab backtesting and `RegimePanel`, remove event-loop blocking & full-CSV rereads, complete Pydantic v2 migration, and clean up repo debt & `.agent-memory`.

### Step 5.1 — Modularize [otc_alert_dispatch.py](file:///c:/QuFLX/v2/backend/scripts/otc_alert_dispatch.py) → `backend/services/alerts/`
- Split into `scanner.py`, `ai_verifier.py`, `discord.py`, `tick_logger.py`, `subscribers.py`, `dispatcher.py` (keep thin CLI shim at `backend/scripts/otc_alert_dispatch.py`).
- Fix defects:
  - Gate `log_ticks` on `enable_tick_logging` (stop unconditionally dumping 200 historical candles per scan cycle).
  - Wrap `scanner.analyze()` and `scan_available_assets()` in `asyncio.to_thread()`.
  - Remove unused `ta` hard import (and remove `ta` from `requirements.txt`).
  - Delete 120 lines of dead `REGIME_PROMPTS` and unused `send_market_warning`.
  - Fix fallback HTTP URL to `GET /api/v1/history/{asset}?timeframe=1&num_candles=...` using a persistent `aiohttp.ClientSession`.
  - Bound `MarketScanner._cache`, `cooldowns`, and `pending_breakouts`.
  - Write `SET ticker:active <json>` alongside Pub/Sub in Gateway so dispatchers start instantly instead of waiting 30s.

### Step 5.2 — Rewrite [routes/strategy.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/strategy.py), Fix Backtesting & Align `RegimePanel`
- Rewrite `routes/strategy.py`: remove cross-layer import from `otc_alert_dispatch.py`, route AI analysis through `AIProviderRegistry` (no raw `aiohttp` / hardcoded `gpt-4o`), offload pandas/regime work to `asyncio.to_thread()`, add `except HTTPException: raise`, enforce 10 MB upload cap + LRU eviction with temp-file `unlink()`.
- Fix [regime_detector.py](file:///c:/QuFLX/v2/backend/services/strategy/regime_detector.py):
  - Add `np.isfinite()` guard in `assess_volatility()` so `NaN` ATR classifies as non-tradeable (`is_tradeable = False`).
  - Fix falsy-zero bug (`0.0 or np.nan`) on `dist_to_resistance` / `dist_to_support`.
  - Guard divisions by zero and rewrite `detect_regime_series()` from O(N²) to O(N).
- Fix [regimes/breakout.py](file:///c:/QuFLX/v2/backend/services/strategy/regimes/breakout.py), [mean_reversion.py](file:///c:/QuFLX/v2/backend/services/strategy/regimes/mean_reversion.py), [momentum.py](file:///c:/QuFLX/v2/backend/services/strategy/regimes/momentum.py), and [base.py](file:///c:/QuFLX/v2/backend/services/strategy/regimes/base.py): scan full historical bars and stamp actual candle timestamps so `calculate_stats` produces real `win_rate` and `pnl` (remove silent `except Exception: continue`).
- Align `strategy:regime` payload emitted by [strategy/main.py](file:///c:/QuFLX/v2/backend/services/strategy/main.py) with [RegimePanel.jsx](file:///c:/QuFLX/v2/gui/Dashboard/src/components/RegimePanel.jsx) (eliminating `NaN%`).

### Step 5.3 — Backend Event-Loop & I/O Optimizations + Pydantic v2 Hardening
- **[routes/history.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/history.py):** Wrap `read_candles`, `pd.read_csv`, `upsert_candles`, and `delete_candles` in `asyncio.to_thread()`; add `(st_mtime_ns, st_size)` short-circuit in `_poll_for_fresh_candles`.
- **[data_store.py](file:///c:/QuFLX/v2/backend/utils/data_store.py):** Add reverse-seek EOF tail-reader for `read_candles(..., limit=N)` and append-only fast-path in `upsert_candles()` when new candle timestamp exceeds last row.
- **[socket_events.py](file:///c:/QuFLX/v2/backend/services/gateway/socket_events.py) & [routes/ops.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ops.py):** Replace blocking TCP probes with concurrent `asyncio.wait_for(asyncio.open_connection(...), timeout=0.4)`.
- **[routes/assets.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/assets.py):** Use pooled `request.app.state.redis` instead of creating a sync Redis client.
- **[gateway/main.py](file:///c:/QuFLX/v2/backend/services/gateway/main.py#L168):** Store and cleanly cancel `redis_listener()` task during lifespan shutdown; replace `status_event.dict()` (`L313`) with `.model_dump()`.
- **[collector/main.py](file:///c:/QuFLX/v2/backend/services/collector/main.py#L94-L109) & [interceptor.py](file:///c:/QuFLX/v2/backend/services/collector/interceptor.py):** Drain `driver.get_log('performance')` once per 100ms cycle instead of twice (halves CDP HTTP calls).
- **[routes/ai.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/ai.py#L37-L61):** Migrate 4 `@validator(..., pre=True)` hooks to Pydantic v2 `@field_validator(..., mode="before")`; introduce strict `TradingContext` Pydantic schema.
- **[registry.py](file:///c:/QuFLX/v2/backend/services/ai/registry.py#L40-L63):** Add `asyncio.Lock` to `probe_all()` and probe distinct URLs concurrently via `asyncio.gather`.
- **Enforce Risk Manager limits server-side** inside `routes/trading.py` / `ssid_service` (reading validated settings).

### Step 5.4 — Repo Hygiene, Dead Code Removal & `.agent-memory` Reconciliation
- Remove tracked junk: `_backups/`, `tmp/`, `tmp_test/`, root `test_out*.txt` & `tmp_*.txt`, `.agent-memory/*_old*`, stray root [package.json](file:///c:/QuFLX/v2/package.json) + `package-lock.json`, dead [routes/voice.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/voice.py), unused [settingsClient.js](file:///c:/QuFLX/v2/gui/Dashboard/src/api/settingsClient.js), and deprecated [history_utils.py](file:///c:/QuFLX/v2/backend/utils/history_utils.py) (after migrating remaining imports).
- Replace deprecated `datetime.utcnow()` with `datetime.now(timezone.utc)` in [profiles.py](file:///c:/QuFLX/v2/backend/services/gateway/routes/profiles.py#L36) and `test_discord_alert.py`.
- Reconcile `.agent-memory/{activeContext,systemPatterns,techContext,progress,productContext}.md` (delete duplicated 60-line block in `activeContext.md`, update provider list, `ChartWorkspace` LOC, `platform_settings.json`, `/api/v1/dev/logs`, `httpx`, and current test counts).
- **Final Verification Gate:**
  ```powershell
  conda activate QuFLX-v2; python -m pytest tests backend/tests -q --tb=short; npm --prefix c:\QuFLX\v2\gui\Dashboard run lint; npm --prefix c:\QuFLX\v2\gui\Dashboard run test; npm --prefix c:\QuFLX\v2\gui\Dashboard run build
  ```

---

## Risk Matrix & Rollback Controls

| Risk | Mitigation | Rollback |
|---|---|---|
| Indicator values shift visually after switching to `TA-Lib` & removing `.asfreq()` | Expected improvement (removes fake flat bars & SMA/RMA bias); verify side-by-side against `AAPLOTC_1m.csv` and reference values in `test_indicators_math.py` | Revert Phase 2 commit on `higher-timeframes/indicators` |
| Enabling `QFLX_TRADING_TOKEN` or strict CORS breaks local UI | Default `QFLX_ALLOWED_ORIGINS` covers Vite ports `5173`/`5174`; wire optional `X-Trading-Token` header in `tradingStore.js` in the same step | Revert Phase 1 security commit or override env var |
| Pocket Option DOM selectors change during Phase 3 rewrite | Centralize all selectors in `selectors.py`, honor `dry_run`, add live verification check after every click | Switch branch back before merging `refactor/selenium-automation` |
| Zustand store split introduces missing selector/prop wiring | Migrate one consumer group at a time with Vitest + Playwright smoke + `npm run build` after each store extraction | Git branch rollback on `refactor/frontend-stores-perf` |
| Deleting `_backups/` / legacy scripts loses historical reference | All tracked files remain recoverable in git history (`c23ebf9`) | `git checkout c23ebf9 -- <path>` |

---

## Approval Gate

> **Ready to execute?** Please confirm whether you approve starting **Phase 1** (Steps 1.1–1.4 on branch `higher-timeframes/indicators`), or if you want any adjustments to scope, defaults (e.g. `QFLX_ALLOWED_ORIGINS`, `QFLX_MAX_TRADE_AMOUNT`, or keeping any unused routes).
