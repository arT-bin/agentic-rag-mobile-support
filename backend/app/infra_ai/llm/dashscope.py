import asyncio
import json
import logging
from collections.abc import AsyncGenerator

import httpx

from app.core.config import Settings, get_settings
from app.infra_ai.llm.probe import FirstPacketProbe
from app.infra_ai.llm.router import ModelRouter

logger = logging.getLogger(__name__)


class DashScopeLLM:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.router = ModelRouter(self.settings)

    async def stream_chat(
        self,
        messages: list[dict],
        model: str | None = None,
        temperature: float = 0.7,
    ) -> AsyncGenerator[str, None]:
        candidates = self.router.get_candidates(model)
        last_error: Exception | None = None
        for candidate_model in candidates:
            try:
                probe = FirstPacketProbe(buffer_size=self.settings.first_packet_buffer_size)
                stream = self._create_stream(messages, candidate_model, temperature)

                async def on_success() -> None:
                    logger.info("first packet probe success, model=%s", candidate_model)

                async def on_failure(error: Exception):
                    logger.warning("first packet probe failed, model=%s, error=%s", candidate_model, error)
                    next_model = self.router.get_next_candidate(candidate_model)
                    if next_model:
                        return self._create_stream(messages, next_model, temperature)
                    return None

                async for token in probe.probe_stream(stream, on_success, on_failure):
                    yield token
                return
            except Exception as exc:
                last_error = exc
                logger.error("model %s stream failed: %s", candidate_model, exc)
                continue
        raise RuntimeError("all candidate models are unavailable") from last_error

    async def chat(
        self,
        messages: list[dict],
        model: str | None = None,
        temperature: float = 0.7,
    ) -> dict:
        selected_model = model or self.settings.llm_model
        if not self.settings.dashscope_api_key:
            text = "当前未配置百炼 API Key，已使用本地降级回答。"
            return {
                "text": text,
                "usage": {
                    "input_tokens": sum(len(message.get("content", "")) for message in messages) // 2,
                    "output_tokens": len(text) // 2,
                    "model": selected_model,
                },
                "fallback": True,
            }

        url = f"{self.settings.dashscope_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": selected_model,
            "messages": messages,
            "temperature": temperature,
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.settings.dashscope_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            payload_json = response.json()
        text = payload_json["choices"][0]["message"]["content"].strip()
        usage = payload_json.get("usage", {})
        input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
        return {
            "text": text,
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "model": selected_model,
            },
            "fallback": False,
        }

    async def _create_stream(
        self,
        messages: list[dict],
        model: str,
        temperature: float,
    ) -> AsyncGenerator[str, None]:
        if not self.settings.dashscope_api_key:
            fallback = "当前未配置百炼 API Key，这是首包探测的本地流式降级输出。"
            for char in fallback:
                await asyncio.sleep(0)
                yield char
            return

        url = f"{self.settings.dashscope_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        client = httpx.AsyncClient(timeout=60.0)
        response: httpx.Response | None = None
        try:
            request = client.build_request(
                "POST",
                url,
                headers={
                    "Authorization": f"Bearer {self.settings.dashscope_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response = await client.send(request, stream=True)
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                delta = chunk.get("choices", [{}])[0].get("delta", {})
                token = delta.get("content")
                if token:
                    yield token
        finally:
            if response is not None:
                await response.aclose()
            await client.aclose()
