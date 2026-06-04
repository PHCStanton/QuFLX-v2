from dataclasses import dataclass
from typing import Dict, Optional
import os


@dataclass(frozen=True)
class ProviderSpec:
    key: str
    label: str
    base_url: str  # e.g. "https://api.x.ai/v1"
    api_key_env: Optional[str]  # None = no auth (local)
    model: str
    supports_voice_server: bool  # xAI Realtime compatible
    supports_vision: bool
    max_ctx_kb: int  # safety cap on serialized context
    reasoning_effort: Optional[str] = None  # xAI param post-May 2026 ("low", "none", etc.)


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def build_provider_specs() -> Dict[str, ProviderSpec]:
    return {
        "grok-4": ProviderSpec(
            key="grok-4",
            label="Grok 4.3 (Reasoning)",
            base_url=_env("XAI_BASE_URL", "https://api.x.ai/v1"),
            api_key_env="GROK_API_KEY",
            model="grok-4.3",
            supports_voice_server=True,
            supports_vision=True,
            max_ctx_kb=150,
            reasoning_effort="low",
        ),
        "grok-4-fast": ProviderSpec(
            key="grok-4-fast",
            label="Grok 4.3 Fast (No Reasoning)",
            base_url=_env("XAI_BASE_URL", "https://api.x.ai/v1"),
            api_key_env="GROK_API_KEY",
            model="grok-4.3",
            supports_voice_server=True,
            supports_vision=True,
            max_ctx_kb=150,
            reasoning_effort="none",
        ),
    }