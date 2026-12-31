import pytest
import pandas as pd
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch, MagicMock
from backend.services.gateway.main import app
from backend.services.ai.service import AIServiceError, AIService
from backend.services.gateway.routes import ai as ai_route
from backend.services.gateway.routes.ai import _resolve_ai_service
from backend.services.ai.registry import AIProviderRegistry
from backend.services.ai.providers import ProviderSpec


# ── Fixtures ────────────────────────────────────────────────────────────────────

class MockAIService:
    """Proper mock of AIService that responds to .spec and .ask correctly."""
    def __init__(self, key, spec, *, ask_result=None, ask_side_effect=None):
        from backend.services.ai.providers import ProviderSpec
        self.spec = ProviderSpec(
            key=spec.get("key", key),
            label=spec.get("label", key),
            base_url=spec.get("base_url", "https://api.x.ai/v1"),
            api_key_env=spec.get("api_key_env"),
            model=spec.get("model", "grok-4-latest"),
            supports_voice_server=spec.get("supports_voice_server", False),
            supports_vision=spec.get("supports_vision", True),
            max_ctx_kb=spec.get("max_ctx_kb", 150),
            reasoning_effort=spec.get("reasoning_effort"),
        )
        self._enabled = True
        self._ask_result = ask_result
        self._ask_side_effect = ask_side_effect

    async def ask(self, **kwargs):
        if self._ask_side_effect:
            if isinstance(self._ask_side_effect, Exception):
                raise self._ask_side_effect
            raise self._ask_side_effect
        return self._ask_result or {"answer": "mock answer", "meta": {"ok": True}}

    async def ask_stream(self, **kwargs):
        if self._ask_side_effect:
            if isinstance(self._ask_side_effect, Exception):
                raise self._ask_side_effect
            raise self._ask_side_effect
        yield {"type": "delta", "delta": "Hello "}
        yield {"type": "done", "answer": "Hello world", "meta": {"ok": True, "model": self.spec.model}}

    async def close(self):
        pass

    async def probe(self):
        return True


@pytest.fixture
def mock_registry():
    """Provides a fresh AIProviderRegistry with all providers mocked."""
    from backend.services.ai.providers import build_provider_specs
    specs = build_provider_specs()

    mock_services = {}
    for key, spec in specs.items():
        mock_services[key] = MockAIService(key, {"key": key, "max_ctx_kb": spec.max_ctx_kb, "label": spec.label})

    registry = MagicMock()
    registry._services = mock_services
    registry.specs = specs
    registry.resolve_default.return_value = "grok-4-fast"

    def get_side_effect(key):
        if key not in mock_services:
            raise KeyError(f"Unknown AI provider: {key!r}")
        svc = mock_services[key]
        if not svc._enabled:
            raise RuntimeError(f"Provider {key!r} is not enabled")
        return svc

    registry.get.side_effect = get_side_effect
    return registry


@pytest.fixture
def client_with_registry(mock_registry):
    """Creates a TestClient with app.state.ai_registry pre-set to mock_registry."""
    # Patch the module-level request context so _resolve_ai_service finds our mock
    with patch("backend.services.gateway.routes.ai.AIProviderRegistry", return_value=mock_registry):
        app.state.ai_registry = mock_registry
        client = TestClient(app)
        yield client
        if hasattr(app.state, 'ai_registry'):
            del app.state.ai_registry


# ── Route tests ────────────────────────────────────────────────────────────────

def test_ask_ai_route_success(client_with_registry, mock_registry):
    """Smoke: /ask returns answer when registry+service work."""
    mock_svc = mock_registry._services["grok-4-fast"]
    mock_svc._ask_result = {"answer": "Hello from mock AI", "meta": {"ok": True}}

    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"prompt": "How is the market?", "asset": "EURUSD"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "Hello from mock AI"
    assert "request_id" in data


def test_ask_ai_route_validation_error(client_with_registry):
    """Missing prompt → 400 invalid_request."""
    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"asset": "EURUSD"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"


def test_ask_ai_route_image_too_large(client_with_registry):
    """Image > 2 MB → 400 invalid_image."""
    large_image = "data:image/png;base64," + "A" * (3 * 1024 * 1024)
    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"prompt": "Analyze this", "image_base64": large_image}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_image"
    assert "too large" in response.json()["detail"]


def test_ask_ai_route_service_error(client_with_registry, mock_registry):
    """AIServiceError → propagates status code from exception."""
    mock_svc = mock_registry._services["grok-4-fast"]
    # Use MockAIService._ask_side_effect (not .ask.side_effect since ask() is not a Mock)
    mock_svc._ask_side_effect = AIServiceError(
        code="provider_error",
        user_message="AI provider failed",
        status_code=502,
        retryable=True,
    )

    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"prompt": "Error test"}
    )

    assert response.status_code == 502
    assert response.json()["code"] == "provider_error"
    assert response.json()["detail"] == "AI provider failed"


def test_ask_ai_stream_route_success(client_with_registry):
    """Streaming route emits delta events and done sentinel."""
    with client_with_registry.stream(
        "POST",
        "/api/v1/ai/ask/stream",
        json={"prompt": "How is the market?", "asset": "EURUSD"},
    ) as response:
        body = "".join(response.iter_text())

    assert response.status_code == 200
    assert 'data: {"type":"delta","delta":"Hello "}' in body
    assert 'data: {"type":"done","answer":"Hello world","meta":{"ok":true,"model":"grok-4-latest"}}' in body
    assert 'data: [DONE]' in body


def test_ask_ai_route_unknown_model(client_with_registry):
    """Unknown model key → 422 (Pydantic validation error raises ValueError → caught as 400)."""
    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"prompt": "test", "model": "unknown-model-xyz"}
    )
    # Pydantic raises ValidationError → our handler returns 400
    # (ValueError from @validator is ValidationError in Pydantic V2)
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"


def test_ask_ai_route_grok_context_too_large(client_with_registry, mock_registry):
    """Context exceeding Grok's 150 KB limit → 413 context_too_large."""
    mock_svc = mock_registry._services["grok-4"]
    # Ensure this is never called — context too large check fires first
    mock_svc._ask_side_effect = RuntimeError("should not be called")

    # Build a context that definitely exceeds 150 KB
    huge_context = {"data": "x" * 160_000}  # ~160 KB when serialized

    response = client_with_registry.post(
        "/api/v1/ai/ask",
        json={"prompt": "test", "model": "grok-4", "context": huge_context}
    )
    assert response.status_code == 413
    assert response.json()["code"] == "context_too_large"


def _mock_edge_stack(result_df: pd.DataFrame, entry_tf: str = "1m", alignment: str = "bullish") -> dict:
    """Build a stack payload like build_ai_edge_stack for injection tests."""
    from backend.utils.indicator_utils import build_ai_edge_pack

    pack = build_ai_edge_pack(result_df)
    pack["tf"] = entry_tf
    pack["rows"] = len(result_df)
    pack["source"] = "native"
    return {
        "entry_tf": entry_tf,
        "roles": {"entry": entry_tf, "mid": "5m", "htf": "15m"},
        "layers": {
            "entry": pack,
            "mid": {**pack, "tf": "5m", "bias": alignment},
            "htf": {**pack, "tf": "15m", "bias": alignment},
        },
        "alignment": alignment,
        "suggested_side": pack.get("suggested_side") or "WAIT",
        "expiry": {
            "options_labels": ["1m", "3m", "5m"],
            "suggested_label": "3m",
            "options_seconds": [60, 180, 300],
            "suggested_seconds": 180,
        },
        "entry_source": "native",
        "entry_df": result_df,
        "errors": None,
    }


@pytest.mark.asyncio
async def test_inject_backend_indicators_supplements_empty_context():
    context = {"uiMode": "insights"}
    result_df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "close": [1.0, 1.1, 1.2],
            "rsi_14": [40.0, 41.0, 42.0],
            "ema_16": [10.0, 11.0, 12.0],
            "bb_middle": [20.0, 21.0, 22.0],
            "adx": [20.0, 22.0, 28.0],
            "plus_di": [15.0, 18.0, 25.0],
            "minus_di": [20.0, 16.0, 12.0],
            "supertrend_direction": ["down", "up", "up"],
            "macd_histogram": [-0.1, 0.0, 0.2],
        }
    )
    stack = _mock_edge_stack(result_df)

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock(return_value=stack)):
        await ai_route._inject_backend_indicators(context, "EURUSD_otc", "1m")

    assert context["backendDataInjected"] is True
    assert context["indicatorSource"] == "backend_ai_edge_stack"
    assert "aiEdge" in context
    assert "aiEdgeStack" in context
    assert context["aiEdge"]["regime"] == "trending"
    assert context["aiEdge"]["bias"] == "bullish"
    assert context["aiEdgeStack"]["alignment"] == "bullish"
    assert "RSI" in context["indicatorSnapshots"]
    assert "EMA" in context["indicatorSnapshots"]
    assert "Bollinger Bands" in context["indicatorSnapshots"]
    assert "CCI" not in context["indicatorSnapshots"]
    assert "Williams %R" not in context["indicatorSnapshots"]
    assert "backendIndicatorSnapshots" not in context


@pytest.mark.asyncio
async def test_inject_backend_indicators_overwrites_frontend_values():
    """Backend edge pack is authoritative — FE series are ignored for analysis."""
    context = {
        "uiMode": "modal",
        "indicatorSnapshots": {
            "RSI": [{"time": 99, "value": 77.7}],
        },
    }
    result_df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "rsi_14": [40.0, 41.0, 42.0],
            "macd_histogram": [0.1, 0.2, 0.3],
        }
    )
    stack = _mock_edge_stack(result_df)

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock(return_value=stack)):
        await ai_route._inject_backend_indicators(context, "EURUSD", "1m")

    assert context["indicatorSnapshots"]["RSI"][-1]["value"] == 42.0
    assert "MACD Histogram" in context["indicatorSnapshots"]
    assert context["backendIndicatorMeta"]["frontend_snapshots_ignored"] == 1


@pytest.mark.asyncio
async def test_inject_backend_indicators_honors_skip_flag():
    context = {"skipBackendIndicators": True}

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock()) as mocked_to_thread:
        await ai_route._inject_backend_indicators(context, "EURUSD", "1m")

    mocked_to_thread.assert_not_called()
    assert "indicatorSnapshots" not in context


@pytest.mark.asyncio
async def test_inject_backend_indicators_normalizes_asset_and_supports_daily_timeframe():
    context = {"uiMode": "insights"}
    result_df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "rsi_14": [40.0, 41.0, 42.0],
        }
    )
    stack = _mock_edge_stack(result_df, entry_tf="1d")

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock(return_value=stack)) as mocked_to_thread:
        await ai_route._inject_backend_indicators(context, "EURUSD_otc", "1d")

    mocked_to_thread.assert_awaited_once()
    call_args = mocked_to_thread.await_args
    # to_thread(build_ai_edge_stack, asset, tf_min, include_higher)
    assert call_args.args[0] is ai_route.build_ai_edge_stack
    assert call_args.args[1] == "EURUSDOTC"
    assert call_args.args[2] == 1440
    assert call_args.args[3] is True  # insights includes higher TFs
    assert context["backendDataInjected"] is True


@pytest.mark.asyncio
async def test_inject_backend_indicators_supports_1h_timeframe():
    """1h must parse to 60 minutes so path resolution hits *_60m.csv."""
    context = {"uiMode": "modal"}
    result_df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "rsi_14": [50.0, 51.0, 52.0],
            "adx": [30.0, 31.0, 32.0],
        }
    )
    stack = _mock_edge_stack(result_df, entry_tf="1h")

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock(return_value=stack)) as mocked_to_thread:
        await ai_route._inject_backend_indicators(context, "AUDCAD_otc", "1h")

    assert mocked_to_thread.await_args.args[2] == 60
    assert mocked_to_thread.await_args.args[3] is False  # modal = entry only
    assert context["backendDataInjected"] is True
    assert context["backendIndicatorMeta"]["timeframe_min"] == 60
    assert context["backendIndicatorMeta"]["profile"] == "ai_edge"


@pytest.mark.asyncio
async def test_inject_backend_indicators_htf_entry_preset_forces_higher_stack_in_modal():
    """HTF Entry modal preset must request multi-TF stack even when uiMode is modal."""
    context = {"uiMode": "modal", "askPresetId": "htf_entry", "includeHigherTimeframes": True}
    result_df = pd.DataFrame(
        {
            "timestamp": [1, 2, 3],
            "rsi_14": [50.0, 51.0, 52.0],
            "adx": [30.0, 31.0, 32.0],
        }
    )
    stack = _mock_edge_stack(result_df, entry_tf="15m")

    with patch("backend.services.gateway.routes.ai.asyncio.to_thread", new=AsyncMock(return_value=stack)) as mocked_to_thread:
        await ai_route._inject_backend_indicators(context, "EURUSD_otc", "15m")

    assert mocked_to_thread.await_args.args[2] == 15
    assert mocked_to_thread.await_args.args[3] is True  # forced higher stack
    assert context["backendDataInjected"] is True
    assert context["backendIndicatorMeta"]["include_higher"] is True


@pytest.mark.asyncio
async def test_inject_backend_indicators_skips_missing_history():
    context = {}

    with patch(
        "backend.services.gateway.routes.ai.asyncio.to_thread",
        new=AsyncMock(side_effect=FileNotFoundError()),
    ):
        await ai_route._inject_backend_indicators(context, "EURUSD", "1m")

    assert context.get("backendDataInjected") is False
    assert context.get("indicatorSource") == "frontend_fallback_or_none"
