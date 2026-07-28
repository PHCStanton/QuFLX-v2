from typing import Dict, Optional
import logging
import os
import time
from .providers import build_provider_specs, ProviderSpec
from .service import AIService

logger = logging.getLogger("AIRegistry")

_PROBE_CACHE_TTL_SECONDS = 45.0


class AIProviderRegistry:
    def __init__(self) -> None:
        self._specs = build_provider_specs()
        self._services: Dict[str, AIService] = {k: AIService(s) for k, s in self._specs.items()}
        self._probe_cache: Dict[str, bool] = {}
        self._probe_cache_at: float = 0.0

    @property
    def specs(self) -> Dict[str, ProviderSpec]:
        return self._specs

    def get(self, key: str) -> AIService:
        if key not in self._services:
            raise KeyError(f"Unknown AI provider: {key!r}")
        svc = self._services[key]
        if not svc._enabled:
            raise RuntimeError(f"Provider {key!r} is not enabled (missing credentials or disabled)")
        return svc

    def resolve_default(self, ui_context: str) -> str:
        """Return default provider for a UI context: 'modal' | 'insights' | 'alerts'."""
        return {
            "modal":    "grok-4-fast",
            "insights": "grok-4-fast",
            "alerts":   os.getenv("QFLX_ALERT_AI_MODEL", "grok-4-fast"),
        }.get(ui_context, "grok-4-fast")

    async def probe_all(self) -> Dict[str, bool]:
        now = time.monotonic()
        if self._probe_cache and (now - self._probe_cache_at) < _PROBE_CACHE_TTL_SECONDS:
            return dict(self._probe_cache)

        keys = list(self._services.keys())
        # Deduplicate probes by base_url so shared xAI endpoints are hit once.
        by_url: Dict[str, list] = {}
        for k in keys:
            url = self._specs[k].base_url
            by_url.setdefault(url, []).append(k)

        url_results: Dict[str, bool] = {}
        for url, group_keys in by_url.items():
            rep = group_keys[0]
            try:
                url_results[url] = bool(await self._services[rep].probe())
            except Exception:
                url_results[url] = False

        results = {k: url_results.get(self._specs[k].base_url, False) for k in keys}
        self._probe_cache = results
        self._probe_cache_at = now
        return dict(results)

    async def close_all(self) -> None:
        for svc in self._services.values():
            await svc.close()