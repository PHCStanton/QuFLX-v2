import asyncio
import json
import logging
import os
import re
from typing import Any, AsyncIterator, Dict, Optional

import httpx
from tenacity import AsyncRetrying, stop_after_attempt, wait_exponential, retry_if_exception_type

from .providers import ProviderSpec

logger = logging.getLogger("AIService")


class AIServiceError(Exception):
    def __init__(
        self,
        *,
        code: str,
        user_message: str,
        status_code: int,
        retryable: bool,
        provider_status: Optional[int] = None,
    ) -> None:
        super().__init__(user_message)
        self.code = str(code)
        self.user_message = str(user_message)
        self.status_code = int(status_code)
        self.retryable = bool(retryable)
        self.provider_status = provider_status


class AIService:
    """AI Service client that works with any OpenAI-compatible provider."""

    def __init__(self, spec: ProviderSpec) -> None:
        self.spec = spec
        # Accept common aliases so voice/chat share the same key setup.
        self.api_key = None
        if spec.api_key_env:
            for env_name in (spec.api_key_env, "GROK_API_KEY", "XAI_API_KEY", "AI_API_KEY"):
                value = os.getenv(env_name)
                if value and str(value).strip():
                    self.api_key = str(value).strip()
                    break
        
        # Load timeout configuration
        try:
            default_timeout_seconds = float(os.getenv("AI_TIMEOUT_SECONDS", "75"))
        except Exception:
            default_timeout_seconds = 75.0

        try:
            self.timeout_seconds_fast = float(os.getenv("AI_TIMEOUT_SECONDS_FAST", "30"))
        except Exception:
            self.timeout_seconds_fast = 30.0

        try:
            self.timeout_seconds_slow = float(os.getenv("AI_TIMEOUT_SECONDS_SLOW", str(default_timeout_seconds)))
        except Exception:
            self.timeout_seconds_slow = default_timeout_seconds
        
        self._enabled = bool(self.api_key)
        self._client: Optional[httpx.AsyncClient] = None
        
        if self._enabled:
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            
            # Initialize persistent, pooled client
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds_slow, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=50),
                headers=headers,
            )
        else:
            logger.warning("Provider %s not enabled (missing credentials or disabled).", spec.key)

    @property
    def chat_url(self) -> str:
        return f"{self.spec.base_url.rstrip('/')}/chat/completions"

    async def probe(self) -> bool:
        """Probe if this provider is reachable and healthy."""
        if not self._enabled or not self._client:
            return False
        base_url = self.spec.base_url.rstrip("/")
        url = f"{base_url}/models"
        try:
            response = await self._client.get(url, timeout=2.0)
            if response.status_code == 200:
                return True
        except (httpx.TimeoutException, httpx.RequestError):
            pass
        return False

    async def close(self) -> None:
        """Close the persistent HTTP client. Call during app shutdown."""
        if self._client:
            await self._client.aclose()
            logger.info("AIService HTTP client closed for provider: %s", self.spec.key)

    async def _post_with_retry(self, url: str, **kwargs):
        """Internal helper to execute POST with tenacity retry on timeouts and request errors."""
        if not self._client:
            raise AIServiceError(
                code='client_not_initialized',
                user_message='AI client is not initialized.',
                status_code=500,
                retryable=False
            )

        # Cap retries tightly: a full 30–75s timeout × 3 felt multi-minute laggy.
        # Retry only brief network blips / 429 with short backoff — never stack timeouts.
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(2),
            wait=wait_exponential(multiplier=0.5, min=0.5, max=2),
            retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
            reraise=True,
        ):
            with attempt:
                response = await self._client.post(url, **kwargs)
                if response.status_code == 429 or response.status_code >= 500:
                    logger.warning(
                        "Transient provider error status=%s — retrying (attempt %s)",
                        response.status_code,
                        attempt.retry_state.attempt_number,
                    )
                    response.raise_for_status()
                return response

    def _prepare_chat_request(
        self,
        *,
        prompt: str,
        context: Optional[Dict[str, Any]],
        image: Optional[str],
        conversation_id: Optional[str],
    ) -> tuple[Dict[str, Any], Dict[str, str], float, bool, str, str]:
        verbosity = ''
        ui_mode = ''
        if context:
            verbosity = str(context.get('responseVerbosity') or '').strip().lower()
            ui_mode = str(context.get('uiMode') or '').strip().lower()

        prompt_text = str(prompt or '')
        prompt_len = len(prompt_text)
        has_format_constraints = bool(re.search(r'\b(output\s*format|indicators\s*used|rating\s*:\s*\w|expiry\s*:)\b', prompt_text, flags=re.IGNORECASE))
        has_custom_instructions = context and bool(str(context.get('customInstructions') or '').strip())

        # Image alone no longer forces the slow path — vision still needs headroom
        # but modal/quick asks should stay on the fast timeout budget when possible.
        is_complex_request = (
            has_custom_instructions
            or has_format_constraints
            or prompt_len >= 500
            or (bool(image) and (ui_mode == 'insights' or prompt_len >= 200))
        )
        timeout_seconds = self.timeout_seconds_slow if is_complex_request else self.timeout_seconds_fast
        if bool(image) and not is_complex_request:
            # Modest bump for multimodal without full 75s budget.
            timeout_seconds = max(timeout_seconds, min(self.timeout_seconds_slow, 45.0))

        system_content = (
            "You are QuFLX AI, a precision binary options OTC trading assistant.\n\n"
            "CORE RULES:\n"
            "- Use ONLY the provided TradingContext.\n"
            "- PRIMARY: aiEdge + aiEdgeStack (server-side multi-TF edge pack). "
            "Secondary: backendLatestReadings and short indicatorSnapshots (entry TF only).\n"
            "- Multi-TF rules: HTF sets bias / no-trade; mid TF sets structure; entry TF sets trigger. "
            "If aiEdgeStack.alignment is mixed and HTF fights entry, prefer WAIT.\n"
            "- Prefer aiEdge.suggested_side / aiEdgeStack.alignment / aiEdge.confluence_score, "
            "then verify with ADX, SuperTrend, EMA stack, RSI, MACD slope, BB, S/R.\n"
            "- chartActiveIndicators is optional UI state only — not a substitute for backend readings.\n"
            "- DO NOT use external sources, search, or recall cached prices.\n"
            "- If backend indicators are missing or insufficient, state so clearly — never invent values.\n"
            "- Expiry: use aiEdge.suggested_expiry / aiEdge.expiry_options when present. "
            "Allowed range scales with chart TF: short charts 15s–5m; mid 5m–30m; HTF up to 1h. "
            "Do not default everything to 1m when the chart is 15m/30m/1h.\n\n"
            "INDICATOR PRIORITY (AI Edge Pack):\n"
            "1. HTF bias (aiEdgeStack.layers.htf / mid) must not fight the trade\n"
            "2. ADX > 25 = trending (weight direction with +DI/-DI)\n"
            "3. SuperTrend direction confirms trend bias\n"
            "4. EMA stack (16/21/50) for structure / pullback context\n"
            "5. RSI extremes (<35 oversold, >75 overbought) for reversals (OTC-tuned)\n"
            "6. MACD histogram slope for momentum\n"
            "7. BB width / %B for squeeze vs expansion\n"
            "8. Support/Resistance proximity + freshness for entry timing\n"
            "- Require 3+ confluent signals before recommending entry.\n"
            "- Always state confidence, invalidation level, and expiry."
        )

        session_directives = []
        if ui_mode == 'modal':
            session_directives.append("MODE: Quick Response. Be short, actionable, and skimmable.")
        elif ui_mode == 'insights':
            session_directives.append("MODE: Deep Analysis. Provide detailed reasoning and structured follow-ups.")

        if verbosity == 'concise':
            session_directives.append("STYLE: Concise. Max 6 bullets. One recommendation (Enter/Wait/Skip), one risk.")
        elif verbosity == 'detailed':
            session_directives.append("STYLE: Detailed. Use sections, assumptions, invalidation criteria, and next steps.")
        else:
            session_directives.append("STYLE: Balanced. Specific and practical.")

        if has_custom_instructions:
            instr = str(context.get('customInstructions')).strip()
            session_directives.append(f"CUSTOM INSTRUCTIONS:\n{instr}")

        session_directives_text = "\n\n".join(session_directives)

        dynamic_parts = []
        if context:
            dump_ctx = dict(context)
            dump_ctx.pop('customInstructions', None)
            dump_ctx.pop('skipBackendIndicators', None)
            dump_ctx.pop('backendDataInjected', None)

            # Hard caps — preserve backend latest readings; trim long series tails.
            def _trim_snap_map(snaps: Any, max_keys: int, tail: int) -> Any:
                if not isinstance(snaps, dict):
                    return snaps
                trimmed = {}
                for k, series in list(snaps.items())[:max_keys]:
                    if isinstance(series, list):
                        trimmed[k] = series[-tail:]
                    else:
                        trimmed[k] = series
                return trimmed

            has_edge = isinstance(dump_ctx.get('aiEdge'), dict) and bool(dump_ctx.get('aiEdge'))

            if ui_mode == 'modal':
                ticks = dump_ctx.get('recentTicks')
                if isinstance(ticks, list):
                    dump_ctx['recentTicks'] = ticks[-5:]
                candles = dump_ctx.get('recentCandles')
                if isinstance(candles, list):
                    dump_ctx['recentCandles'] = candles[-8:]
                if has_edge:
                    dump_ctx['indicatorSnapshots'] = _trim_snap_map(dump_ctx.get('indicatorSnapshots'), 12, 3)
                else:
                    dump_ctx['indicatorSnapshots'] = _trim_snap_map(dump_ctx.get('indicatorSnapshots'), 20, 5)
                # Modal often has entry-only stack — keep compact.
            else:
                ticks = dump_ctx.get('recentTicks')
                if isinstance(ticks, list) and len(ticks) > 12:
                    dump_ctx['recentTicks'] = ticks[-12:]
                candles = dump_ctx.get('recentCandles')
                if isinstance(candles, list) and len(candles) > 40:
                    dump_ctx['recentCandles'] = candles[-40:]
                if has_edge:
                    dump_ctx['indicatorSnapshots'] = _trim_snap_map(dump_ctx.get('indicatorSnapshots'), 16, 6)
                else:
                    dump_ctx['indicatorSnapshots'] = _trim_snap_map(dump_ctx.get('indicatorSnapshots'), 30, 12)

            dump_ctx.pop('backendIndicatorSnapshots', None)
            # Keep aiEdge + aiEdgeStack + backendLatestReadings fully (compact, high signal).

            context_json = json.dumps(dump_ctx, separators=(',', ':'), sort_keys=True)
            dynamic_parts.append(f"TRADING_CONTEXT:\n{context_json}")

        dynamic_parts.append(f"USER PROMPT: {prompt_text}")
        user_text = "\n\n---\n\n".join(dynamic_parts)

        user_content = [{"type": "text", "text": user_text}]
        if image:
            user_content.append({
                "type": "image_url",
                "image_url": {"url": image}
            })

        messages = [
            {"role": "system", "content": system_content},
            {"role": "system", "content": session_directives_text},
            {"role": "user", "content": user_content}
        ]

        max_tokens: int = 450
        if verbosity == 'concise':
            max_tokens = 220
        elif verbosity == 'detailed':
            max_tokens = 700
        if ui_mode == 'modal':
            max_tokens = min(max_tokens, 220)

        reasoning_effort = getattr(self.spec, "reasoning_effort", None)
        payload: Dict[str, Any] = {
            "messages": messages,
            "model": self.spec.model,
            "stream": False,
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort  # official xAI param post-May 2026

        headers: Dict[str, str] = {}
        if conversation_id:
            headers['x-grok-conv-id'] = conversation_id

        return payload, headers, timeout_seconds, is_complex_request, ui_mode, verbosity

    def _build_success_meta(
        self,
        *,
        data: Dict[str, Any],
        conversation_id: Optional[str],
        request_id: str,
    ) -> Dict[str, Any]:
        usage = data.get('usage', {})
        cached_tokens = usage.get('cached_tokens', 0)
        if not cached_tokens and 'prompt_tokens_details' in usage:
            cached_tokens = usage['prompt_tokens_details'].get('cached_tokens', 0)

        total_prompt_tokens = usage.get('prompt_tokens', 0)
        hit_rate = (cached_tokens / total_prompt_tokens * 100) if total_prompt_tokens > 0 else 0

        logger.info(
            'AIService metrics request_id=%s cached=%d total_input=%d hit_rate=%.1f%% output=%d',
            request_id,
            cached_tokens,
            total_prompt_tokens,
            hit_rate,
            usage.get('completion_tokens', 0),
        )

        return {
            'ok': True,
            'provider': self.spec.key,
            'model': data.get('model', self.spec.model),
            'usage': usage,
            'cache': {
                'hit_rate': hit_rate,
                'cached_tokens': cached_tokens,
            },
            'conversation_id': conversation_id,
        }

    def _extract_answer_content(self, data: Dict[str, Any]) -> str:
        choices = data.get('choices')
        if not isinstance(choices, list) or not choices:
            raise AIServiceError(
                code='invalid_provider_response',
                user_message='AI provider response was invalid.',
                status_code=502,
                retryable=True,
            )

        message = choices[0].get('message', {})
        content = message.get('content', '')

        if not isinstance(content, str) or not content.strip():
            raise AIServiceError(
                code='invalid_provider_response',
                user_message='AI provider response was missing content.',
                status_code=502,
                retryable=True,
            )

        return content

    async def ask(
        self,
        *,
        prompt: str,
        context: Optional[Dict[str, Any]] = None,
        image: Optional[str] = None,
        request_id: str = '-',
        asset: Optional[str] = None,
        timeframe: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ask the AI service a question with optional structured context and image.
        
        Uses the xAI/Grok API compatible with OpenAI chat completions format.
        Leverages prompt caching by keeping the system message stable.
        """
        if not self._enabled:
            raise AIServiceError(
                code='missing_api_key',
                user_message='AI service is disabled (missing API key).',
                status_code=503,
                retryable=False,
            )

        logger.info(
            'AIService.ask request_id=%s provider=%s model=%s asset=%s timeframe=%s conversation_id=%s image_present=%s prompt_len=%s',
            request_id,
            self.spec.key,
            self.spec.model,
            asset or '-',
            timeframe or '-',
            conversation_id or '-',
            bool(image),
            len(prompt or ''),
        )

        payload, headers, timeout_seconds, is_complex_request, ui_mode, verbosity = self._prepare_chat_request(
            prompt=prompt,
            context=context,
            image=image,
            conversation_id=conversation_id,
        )

        try:
            logger.info(
                'AIService.ask request_id=%s call complex=%s ui=%s verbosity=%s context_keys=%s',
                request_id,
                is_complex_request,
                ui_mode or '-',
                verbosity or '-',
                list((context or {}).keys()),
            )

            # 6. API CALL WITH POOLED CLIENT AND RETRIES
            # Use per-request timeout override
            response = await self._post_with_retry(
                self.chat_url,
                headers=headers,
                json=payload,
                timeout=timeout_seconds,
            )

            if response.status_code != 200:
                retryable = response.status_code >= 500 or response.status_code == 429
                logger.error(
                    'AI provider error request_id=%s status=%s retryable=%s body=%s',
                    request_id,
                    response.status_code,
                    retryable,
                    response.text[:500],
                )
                raise AIServiceError(
                    code='provider_error',
                    user_message='AI provider returned an error.',
                    status_code=502,
                    retryable=retryable,
                    provider_status=response.status_code,
                )

            data = response.json()
            usage = data.get('usage', {})
            
            meta = self._build_success_meta(
                data=data,
                conversation_id=conversation_id,
                request_id=request_id,
            )
            content = self._extract_answer_content(data)

            return {
                'answer': content,
                'meta': meta,
            }

        except AIServiceError:
            raise

        except httpx.HTTPStatusError as exc:
            logger.error('AI provider failed after retries request_id=%s status=%s body=%s', request_id, exc.response.status_code, exc.response.text[:500])
            raise AIServiceError(
                code='provider_error',
                user_message='AI provider returned an error.',
                status_code=502,
                retryable=False,
                provider_status=exc.response.status_code,
            )

        except httpx.TimeoutException:
            logger.error('AI provider timeout request_id=%s', request_id)
            raise AIServiceError(
                code='timeout',
                user_message='AI provider timed out.',
                status_code=504,
                retryable=True,
            )

        except httpx.RequestError as exc:
            logger.error('AI provider unreachable request_id=%s error=%s', request_id, exc, exc_info=True)
            raise AIServiceError(
                code='provider_unreachable',
                user_message='AI provider is unreachable.',
                status_code=502,
                retryable=True,
            )

        except Exception:
            logger.error('AI request failed request_id=%s', request_id, exc_info=True)
            raise AIServiceError(
                code='internal_error',
                user_message='An internal error occurred while contacting the AI service.',
                status_code=500,
                retryable=False,
            )

    async def ask_stream(
        self,
        *,
        prompt: str,
        context: Optional[Dict[str, Any]] = None,
        image: Optional[str] = None,
        request_id: str = '-',
        asset: Optional[str] = None,
        timeframe: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        if not self._enabled or not self._client:
            raise AIServiceError(
                code='missing_api_key',
                user_message='AI service is disabled (missing API key).',
                status_code=503,
                retryable=False,
            )

        logger.info(
            'AIService.ask_stream request_id=%s provider=%s model=%s asset=%s timeframe=%s conversation_id=%s image_present=%s prompt_len=%s',
            request_id,
            self.spec.key,
            self.spec.model,
            asset or '-',
            timeframe or '-',
            conversation_id or '-',
            bool(image),
            len(prompt or ''),
        )

        payload, headers, timeout_seconds, is_complex_request, ui_mode, verbosity = self._prepare_chat_request(
            prompt=prompt,
            context=context,
            image=image,
            conversation_id=conversation_id,
        )
        payload['stream'] = True

        logger.info(
            'AIService.ask_stream request_id=%s call complex=%s ui=%s verbosity=%s context_keys=%s',
            request_id,
            is_complex_request,
            ui_mode or '-',
            verbosity or '-',
            list((context or {}).keys()),
        )

        try:
            async with self._client.stream(
                "POST",
                self.chat_url,
                headers=headers,
                json=payload,
                timeout=timeout_seconds,
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode('utf-8', errors='ignore')
                    retryable = response.status_code >= 500 or response.status_code == 429
                    logger.error(
                        'AI provider stream error request_id=%s status=%s retryable=%s body=%s',
                        request_id,
                        response.status_code,
                        retryable,
                        body[:500],
                    )
                    raise AIServiceError(
                        code='provider_error',
                        user_message='AI provider returned an error.',
                        status_code=502,
                        retryable=retryable,
                        provider_status=response.status_code,
                    )

                answer_parts: list[str] = []
                final_usage: Dict[str, Any] = {}
                final_model = self.spec.model

                async for raw_line in response.aiter_lines():
                    line = (raw_line or '').strip()
                    if not line or not line.startswith('data:'):
                        continue

                    data_str = line[5:].strip()
                    if data_str == '[DONE]':
                        break

                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        logger.warning('AI stream parse warning request_id=%s line=%s', request_id, data_str[:200])
                        continue

                    if isinstance(chunk.get('error'), dict):
                        error_message = str(chunk['error'].get('message') or 'AI provider returned an error.')
                        raise AIServiceError(
                            code='provider_error',
                            user_message=error_message,
                            status_code=502,
                            retryable=True,
                        )

                    final_model = chunk.get('model', final_model)
                    if isinstance(chunk.get('usage'), dict):
                        final_usage = chunk['usage']

                    choices = chunk.get('choices')
                    if not isinstance(choices, list) or not choices:
                        continue

                    delta = choices[0].get('delta') or {}
                    content = delta.get('content')
                    if isinstance(content, str) and content:
                        answer_parts.append(content)
                        yield {
                            'type': 'delta',
                            'delta': content,
                        }

                answer = ''.join(answer_parts)
                if not answer.strip():
                    raise AIServiceError(
                        code='invalid_provider_response',
                        user_message='AI provider response was missing content.',
                        status_code=502,
                        retryable=True,
                    )

                meta = self._build_success_meta(
                    data={
                        'model': final_model,
                        'usage': final_usage,
                    },
                    conversation_id=conversation_id,
                    request_id=request_id,
                )
                yield {
                    'type': 'done',
                    'answer': answer,
                    'meta': meta,
                }
        except AIServiceError:
            raise
        except httpx.TimeoutException:
            logger.error('AI provider stream timeout request_id=%s', request_id)
            raise AIServiceError(
                code='timeout',
                user_message='AI provider timed out.',
                status_code=504,
                retryable=True,
            )
        except httpx.RequestError:
            logger.error('AI provider stream unreachable request_id=%s', request_id, exc_info=True)
            raise AIServiceError(
                code='provider_unreachable',
                user_message='AI provider is unreachable.',
                status_code=502,
                retryable=True,
            )
        except Exception:
            logger.error('AI stream request failed request_id=%s', request_id, exc_info=True)
            raise AIServiceError(
                code='internal_error',
                user_message='An internal error occurred while contacting the AI service.',
                status_code=500,
                retryable=False,
            )
