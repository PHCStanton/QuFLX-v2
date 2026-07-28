# Active Context

## Current Focus (as of 24-07-2026)
- **Platform performance + signals UX pack (2026-07-24):** ✅ Implemented in worktree.
  1. **Grok/AI lag + voice reliability** — image default off, cheaper capture, skip FE-present indicator inject, leaner insights context, fewer retries, Insights SSE streaming, natural-voice waits for `session.updated`, provider probe cache, key aliases (`GROK`/`XAI`/`AI`).
  2. **Multi-asset ticker streaming** — socket rooms = selected ∪ monitoring ∪ capped `payoutAssets`; stop wiping `marketData` on asset switch; live streaming dots on TickerTape.
  3. **Local signal notifier** — TopBar `NotificationBell` + toast; Redis publish for developing + immediate; not gated on Discord.
  4. **Warnings suppressed** — market warning Discord/local dispatch removed; only Developing + Immediate Action.
  5. **Trading lockdown** — gateway/SSID default `127.0.0.1`, optional `QFLX_TRADING_TOKEN`, `QFLX_MAX_TRADE_AMOUNT`, `QFLX_ALLOW_REAL_TRADING=0`.
  6. **Invalid market_data dropped** (no longer broadcast).
  7. **`.env.example` harmonized** with GROK/ops/SSID/trading guards.
- **Note:** `gemma-local` / `local_process.py` are deferred/not in tree. Test/data dirs may be gitignored locally — not required for this pack.
- **Restart needed:** Gateway + Alert Dispatcher to pick up backend changes; hard-refresh Dashboard for FE.

## Prior Focus (as of 24-05-2026)
- **History Data Payload Flow and Fixes (2026-05-24):** ✅ Fully implemented and verified.
- **Frontend changes:** Zustand store (`marketStore.js`) updated to support `num_candles` configuration in history queries and POST body payloads. Initial load in `ChartWorkspace.jsx` and force refresh logic explicitly query 100 candles.
- **Backend changes:** Pytest unit test suite in `backend/tests/test_data_store.py` updated to use valid Unix timestamps (> 1,000,000,000).
- **Validation:** Backend tests green on main tree when present; frontend production build previously verified clean.

## Prior Focus (17-05-2026)
- **Grok 4.3 Migration (2026-05-17):** ✅ Complete — migrated retired xAI model slugs to `grok-4.3`, added `reasoning_effort` param, updated tests, committed & pushed to master.
- **Commit:** `feat(ai): Grok 4.3 migration + reasoning_effort support (post-May 15 2026 xAI update)` (`570dad9`)
- **Files changed:** `backend/services/ai/providers.py`, `backend/services/ai/service.py`, `backend/tests/test_ai_routing.py`
- **Tests:** 43/43 passing ✅

## Prior Focus (19-04-2026)
- **Ask AI Performance Optimization (2026-04-18 → 19-04):** Phase A quick wins and Phase B targeted rewrites implemented and incrementally reviewed; Phase C benchmark harness/report path added.
- **Plan Location:** `v2_Dev_Docs/AI_Model_Routing/Ask_AI_Performance_Optimization_Plan_26-04-18.md`
- **Status:** Phase A ✅ Complete · Phase B ✅ Complete · Phase C harness/report ✅ Implemented · live benchmark execution pending reachable Gateway/providers.

### Ask AI Performance Optimization — Implemented Summary (18-04 → 19-04-2026)
- **Backend:** pooled provider probe reuse, local probe fallback, indicator TTL cache, cache-friendly 3-message prompt layout, shared request prep, new `/api/v1/ai/ask/stream`
- **Frontend:** modal-only context shrinking, structured AI errors, request abort flow, shared `aiProvidersStore`, dead `useAiProviders.js` removed, modal SSE chunk rendering
- **Validation:** backend AI suites green, frontend builds green after each batch, benchmark harness added at `backend/tests/perf_ask_ai_bench.py`
- **Benchmark Report:** `v2_Dev_Docs/AI_Model_Routing/Reports/Ask_AI_Bench_26-04-18.md` (smoke run recorded connection failure; full live benchmark still pending)

### AI Multi-Model Routing — Phase 1 Summary (17-04-2026)
**Root Cause:** Single AIService singleton used for all AI requests — no per-provider config, no model selection, no context size awareness per provider.

**Solution (Phase 1):** Full rewrite per Core Principle #7:
1. `providers.py` — `ProviderSpec` frozen dataclass + grok-4 / grok-4-fast / gemma-local configs
2. `service.py` — `AIService` now accepts `ProviderSpec`; `base_url` treated as root; `probe()` method added
3. `registry.py` — `AIProviderRegistry` with `get()`, `resolve_default(ui_context)`, `probe_all()`, `close_all()`
4. `local_process.py` — `LocalAIProcessManager` with `asyncio.to_thread()` stop() + stdout/stderr log capture to `system_LOGS/llama-server-{ts}.log`
5. Gateway lifespan wires local_ai manager + registry
6. Route `/ask` accepts `model` field (whitelist: grok-4, grok-4-fast, gemma-local); provider-aware context size check after indicator injection → 413 if exceeded
7. Route `/providers` returns all 3 providers with availability status

**Key Design Decisions:**
- `ProviderSpec` is frozen/immutable — safe to share across async contexts
- `AIService._enabled = bool(api_key) or spec.is_local` — local providers don't need API keys
- `x-grok-conv-id` header NOT attached for `is_local=True` providers
- Context size guard fires AFTER `_inject_backend_indicators()` so the limit reflects the full post-injection payload
- `local_process.py` stdout/stderr → `system_LOGS/llama-server-{timestamp}.log` (never swallowed)

### AI Multi-Model Routing — Phase 2A Review (17-04 → 18-04-2026)
**Result:** 🔴 BLOCKING → ✅ RESOLVED by @Coder → 🔴 Follow-up regression R-1 → ✅ FIXED (18-04)

**@Reviewer findings (17-04-17):** 2 Critical, 3 High, 3 Medium, 4 Low. C-1 (model field silently dropped) + C-2 (stale handleAsk closure) were BLOCKING.

**@Coder remediated (17-04-17):** 9 code changes across 5 files — model now propagates end-to-end through `useAskAi → aiClient → fetch POST body`.

**Follow-up double-check (18-04-18):** Found regression R-1 — `model` added to `useCallback` deps array in `useAskAi.js` but `model` is an inner function argument, not in hook scope. Would cause `ReferenceError` on mount. Fixed by removing `model` from deps array.

**Phase 2A items completed:**
- `useAiProviders.js` — NEW hook with `refresh()`, `error` state, `AbortController`
- `AiModelSelector.jsx` — NEW chip UI; disabled "No models" chip on empty/error
- `settingsStore.js` — `defaultModel` + `alertDispatchModel` + `normalizeAiModel`
- `AskAiModal.jsx` — chip in header, `model` passed in `onAsk`, deps fixed, error wired
- `useAskAi.js` — `model` destructure + forward to `askAI()` (deps array corrected 18-04)
- `aiClient.js` — `model` in POST body (conditional, backward compat)

**Remaining Phase 2A items (deferred):** AiInsightsPanel toolbar chip, SettingsPanel AI tab selects, Alert Dispatcher `QFLX_ALERT_AI_MODEL` env injection.

**Report:** `v2_Dev_Docs/AI_Model_Routing/Reviewer_Phase2A_26-04-17.md`

---

## Prior Focus Areas (Completed)

### Data Collection & Persistence Refactor (2026-03-29) ✅
- Plan: `v2_Dev_Docs/History_Handeling/Data_Collection_Persistence_Refactor_Plan_26-03-29.md`
- Report: `@reports_2026-03/Data_Collection_Persistence_Refactor_Report_26-03-29.md`
- 7 phases complete — `data_store.py` Single Source of Truth, in-process bootstrap, all consumers updated

### Asset Normalization Single Source of Truth (2026-03-21) ✅
- `backend/utils/asset_utils.py` + `gui/Dashboard/src/utils/assetUtils.js`
- `EURUSD_otc` → `EURUSDOTC` normalization across all UI and backend components

### Indicator Stack Optimization (14-03-2026) ✅
- `POST /api/v1/indicators` migrated to in-process pipeline with per-asset DataFrame cache
- All 11 items in `Indicator_Fixes_Optimizations_Plan_2026-03-05.md` complete

---

## Current State


### AI Multi-Model Routing — Phase 1 Summary (17-04-2026)
**Root Cause:** Single AIService singleton used for all AI requests — no per-provider config, no model selection, no context size awareness per provider.

**Solution (Phase 1):** Full rewrite per Core Principle #7:
1. `providers.py` — `ProviderSpec` frozen dataclass + grok-4 / grok-4-fast / gemma-local configs
2. `service.py` — `AIService` now accepts `ProviderSpec`; `base_url` treated as root; `probe()` method added
3. `registry.py` — `AIProviderRegistry` with `get()`, `resolve_default(ui_context)`, `probe_all()`, `close_all()`
4. `local_process.py` — `LocalAIProcessManager` with `asyncio.to_thread()` stop() + stdout/stderr log capture to `system_LOGS/llama-server-{ts}.log`
5. Gateway lifespan wires local_ai manager + registry
6. Route `/ask` accepts `model` field (whitelist: grok-4, grok-4-fast, gemma-local); provider-aware context size check after indicator injection → 413 if exceeded
7. Route `/providers` returns all 3 providers with availability status

**Key Design Decisions:**
- `ProviderSpec` is frozen/immutable — safe to share across async contexts
- `AIService._enabled = bool(api_key) or spec.is_local` — local providers don't need API keys
- `x-grok-conv-id` header NOT attached for `is_local=True` providers
- Context size guard fires AFTER `_inject_backend_indicators()` so the limit reflects the full post-injection payload
- `local_process.py` stdout/stderr → `system_LOGS/llama-server-{timestamp}.log` (never swallowed)

### AI Multi-Model Routing — Phase 2A Review (17-04 → 18-04-2026)
**Result:** 🔴 BLOCKING → ✅ RESOLVED by @Coder → 🔴 Follow-up regression R-1 → ✅ FIXED (18-04)

**@Reviewer findings (17-04-17):** 2 Critical, 3 High, 3 Medium, 4 Low. C-1 (model field silently dropped) + C-2 (stale handleAsk closure) were BLOCKING.

**@Coder remediated (17-04-17):** 9 code changes across 5 files — model now propagates end-to-end through `useAskAi → aiClient → fetch POST body`.

**Follow-up double-check (18-04-18):** Found regression R-1 — `model` added to `useCallback` deps array in `useAskAi.js` but `model` is an inner function argument, not in hook scope. Would cause `ReferenceError` on mount. Fixed by removing `model` from deps array.

**Phase 2A items completed:**
- `useAiProviders.js` — NEW hook with `refresh()`, `error` state, `AbortController`
- `AiModelSelector.jsx` — NEW chip UI; disabled "No models" chip on empty/error
- `settingsStore.js` — `defaultModel` + `alertDispatchModel` + `normalizeAiModel`
- `AskAiModal.jsx` — chip in header, `model` passed in `onAsk`, deps fixed, error wired
- `useAskAi.js` — `model` destructure + forward to `askAI()` (deps array corrected 18-04)
- `aiClient.js` — `model` in POST body (conditional, backward compat)

**Remaining Phase 2A items (deferred):** AiInsightsPanel toolbar chip, SettingsPanel AI tab selects, Alert Dispatcher `QFLX_ALERT_AI_MODEL` env injection.

**Report:** `v2_Dev_Docs/AI_Model_Routing/Reviewer_Phase2A_26-04-17.md`

---

## Prior Focus Areas (Completed)

### Data Collection & Persistence Refactor (2026-03-29) ✅
- Plan: `v2_Dev_Docs/History_Handeling/Data_Collection_Persistence_Refactor_Plan_26-03-29.md`
- Report: `@reports_2026-03/Data_Collection_Persistence_Refactor_Report_26-03-29.md`
- 7 phases complete — `data_store.py` Single Source of Truth, in-process bootstrap, all consumers updated

### Asset Normalization Single Source of Truth (2026-03-21) ✅
- `backend/utils/asset_utils.py` + `gui/Dashboard/src/utils/assetUtils.js`
- `EURUSD_otc` → `EURUSDOTC` normalization across all UI and backend components

### Indicator Stack Optimization (14-03-2026) ✅
- `POST /api/v1/indicators` migrated to in-process pipeline with per-asset DataFrame cache
- All 11 items in `Indicator_Fixes_Optimizations_Plan_2026-03-05.md` complete

---

## Current State

### Backend
- Collector / Strategy / Gateway operational
- SSID Service running as standalone FastAPI microservice
- History endpoints explicit and reliable
- Indicator endpoint in-process with DataFrame cache (no subprocess)
- Profile system — full CRUD + active profile sync
- **AI Multi-Provider Registry** — 3 providers (grok-4, grok-4-fast, gemma-local) with `AIProviderRegistry`
- **Grok 4.3** — both Grok providers now use `model="grok-4.3"` with `reasoning_effort` (`"low"` / `"none"`)
- **`/api/v1/ai/providers`** — health endpoint returning key/label/available/capabilities for all 3
- **`/api/v1/ai/ask`** — `model` field, provider-aware 413 enforcement, `model_validate` + serializable errors
- **`/api/v1/ai/ask/stream`** — SSE endpoint for incremental modal responses using shared request validation/prep
- `AIService.ask_stream()` — streaming path sharing the same prompt construction and provider headers as sync ask
- `backend/utils/indicator_utils.py` — 5s mtime-aware indicator TTL cache keyed by asset/timeframe/pipeline params
- Local Ops endpoints (opt-in via `QFLX_ENABLE_OPS=1`)

### Frontend
- Core Dashboard stable for streaming and visualization
- `ChartWorkspace.jsx` modular (<250 LOC)
- Overlay indicators: SuperTrend, Bollinger Bands, EMA Cross-Over, Support/Resistance
- Oscillator panes: RSI, MACD, Stochastic, CCI — time-scale synchronized
- Ask AI: Modal + AI Insights Panel with shared provider store and modal SSE response streaming
- Voice: dictation + TTS read-back (browser + xAI server modes)
- Settings Panel: Save & Close, Export Config, SSID badges
- Profile system UI: ProfileMenu, ProfilePicEditorModal
- Statement Analysis page at `/statement-analysis`
- Strategy Lab: CSV upload, chart integration
- Alert Dispatcher page with log viewer

## Active Files (Key)

### AI Multi-Provider (Phase 1)
- `backend/services/ai/providers.py` — ProviderSpec + 3 configs
- `backend/services/ai/service.py` — AIService with ProviderSpec injection
- `backend/services/ai/registry.py` — AIProviderRegistry
- `backend/services/ai/local_process.py` — LocalAIProcessManager
- `backend/services/gateway/routes/ai.py` — /providers, /ask with model param
- `backend/services/gateway/main.py` — lifespan wires registry + local_ai
- `backend/tests/test_ai_routing.py` — 22 tests (Phase 1 validation suite)

### General Backend
- `backend/services/gateway/main.py` — Gateway startup, lifespan, routes
- `backend/services/gateway/routes/indicators.py` — in-process indicator API
- `backend/services/gateway/routes/trading.py` — SSID proxy
- `backend/services/gateway/routes/profiles.py` — profile CRUD
- `backend/services/ssid_service/routes.py` — SSID Service
- `backend/utils/data_store.py` — Single Source of Truth for candle data
- `backend/utils/asset_utils.py` — Asset normalization
- `backend/scripts/otc_alert_dispatch.py` — Alert Dispatcher

### Frontend
- `gui/Dashboard/src/store/marketStore.js` — market state, socket, tickers
- `gui/Dashboard/src/store/settingsStore.js` — platform settings
- `gui/Dashboard/src/store/tradingStore.js` — live trading + SSID status
- `gui/Dashboard/src/store/profileStore.js` — profile CRUD + settings sync
- `gui/Dashboard/src/components/SettingsPanel.jsx` — settings UI
- `gui/Dashboard/src/components/LiveTradingPanel.jsx` — trading UI
- `gui/Dashboard/src/components/Dashboard.jsx` — layout orchestrator
- `gui/Dashboard/src/components/ChartWorkspace.jsx` — chart core
- `gui/Dashboard/src/components/AskAiModal.jsx` — Ask AI modal

## Next Steps

### Ask AI Performance Optimization (In Progress)
- [x] **Phase A**: low-risk optimizations — ✅ Complete
- [x] **Phase B**: targeted rewrites including SSE streaming — ✅ Complete
- [x] **Phase C.1**: benchmark harness + smoke report — ✅ Implemented
- [ ] **Phase C.2**: full live benchmark run against reachable Gateway/providers
- [ ] **Phase C.3**: final multi-agent review and closeout

### Backlog (Post-Multi-Model)
1. Oscillator pane visibility toggle persistence in settings
2. Profile import from exported JSON (round-trip with Export Config)
3. AI TradingContext contract enforcement (schema + size limits)
4. Risk Manager Panel (`RiskManagerPanel.jsx` — placeholder)
5. Calendar & Journal Panel (`CalendarJournalPanel.jsx` — placeholder)
6. Comprehensive integration tests for SSID service, profile sync, trading flow
7. Alert Dispatcher Q2 improvements — CHUNK_SIZE 1000→200, stale-data log throttling
