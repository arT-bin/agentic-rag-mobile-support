import httpx

from app.core.config import Settings
from app.infra_ai.llm.circuit_breaker import CircuitOpenError, get_model_breaker
from app.monitoring.metrics import MetricsCollector
from app.models.schemas import SearchResult


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.breaker = self._breaker_for(settings.llm_model)

    async def answer(self, question: str, contexts: list[SearchResult]) -> str:
        result = await self.answer_with_usage(question, contexts)
        return result["text"]

    async def answer_with_usage(
        self,
        question: str,
        contexts: list[SearchResult],
        model: str | None = None,
    ) -> dict:
        selected_model = model or self.settings.llm_model
        if selected_model == "local_fallback":
            return self._fallback_result(question, contexts, selected_model)
        if self.settings.dashscope_api_key:
            try:
                return await self._answer_with_dashscope(question, contexts, selected_model)
            except CircuitOpenError:
                text = "当前模型服务繁忙，已触发熔断保护。请稍后重试，或查看已缓存的检索结果。"
                return {
                    "text": text,
                    "usage": {"input_tokens": 0, "output_tokens": len(text) // 2, "model": selected_model},
                    "fallback": True,
                    "error_type": "CircuitOpenError",
                }
            except Exception:
                return self._fallback_result(question, contexts, selected_model)
        return self._fallback_result(question, contexts, selected_model)

    def circuit_state(self, model: str | None = None) -> str:
        return "closed" if self._breaker_for(model or self.settings.llm_model).allow() else "open"

    async def _answer_with_dashscope(
        self,
        question: str,
        contexts: list[SearchResult],
        model: str,
    ) -> dict:
        url = f"{self.settings.dashscope_base_url.rstrip('/')}/chat/completions"
        context_text = "\n\n".join(
            f"[{index + 1}] {item.title}\n{item.text}"
            for index, item in enumerate(contexts)
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "你是手机售后智能工单助手。请只基于给定知识库片段回答，"
                    "优先给出排查步骤、处理建议和需要用户补充的信息。"
                    "如果证据不足，请明确说明并提出追问。"
                ),
            },
            {
                "role": "user",
                "content": f"用户问题：{question}\n\n知识库片段：\n{context_text}",
            },
        ]
        payload = {
            "model": model,
            "messages": messages,
            "temperature": self.settings.llm_temperature,
        }
        breaker = self._breaker_for(model)
        breaker.before_call()
        async with httpx.AsyncClient(timeout=60.0) as client:
            try:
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
                usage = payload_json.get("usage", {})
                input_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
                output_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
                text = payload_json["choices"][0]["message"]["content"].strip()
                if not input_tokens:
                    input_tokens = sum(len(message["content"]) for message in messages) // 2
                if not output_tokens:
                    output_tokens = len(text) // 2
                MetricsCollector.record_token_usage(model, input_tokens, output_tokens)
                MetricsCollector.record_cost(
                    model,
                    self._calculate_cost(model, input_tokens, output_tokens),
                )
                breaker.record_success()
                return {
                    "text": text,
                    "usage": {
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "model": model,
                    },
                    "fallback": False,
                }
            except Exception:
                breaker.record_failure()
                raise

    def _calculate_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        pricing = {
            "qwen-plus": {"input": 0.004 / 1000, "output": 0.012 / 1000},
            "qwen-turbo": {"input": 0.002 / 1000, "output": 0.006 / 1000},
            "qwen-max": {"input": 0.02 / 1000, "output": 0.06 / 1000},
        }
        model_pricing = pricing.get(model, pricing["qwen-plus"])
        return input_tokens * model_pricing["input"] + output_tokens * model_pricing["output"]

    def _fallback_result(self, question: str, contexts: list[SearchResult], model: str) -> dict:
        text = self._fallback_answer(question, contexts)
        return {
            "text": text,
            "usage": {
                "input_tokens": sum(len(item.text) for item in contexts) // 2 + len(question) // 2,
                "output_tokens": len(text) // 2,
                "model": model,
            },
            "fallback": True,
        }

    def _breaker_for(self, model: str):
        return get_model_breaker(
            f"llm:{model}",
            self.settings.circuit_failure_rate_threshold,
            self.settings.circuit_window_seconds,
            self.settings.circuit_open_seconds,
        )

    def _fallback_answer(self, question: str, contexts: list[SearchResult]) -> str:
        if not contexts:
            return (
                "我暂时没有在知识库中找到足够相关的售后资料。"
                "请补充手机型号、系统版本、故障出现时间和已尝试的操作。"
            )

        bullets = []
        for item in contexts[:3]:
            snippet = item.text.replace("\n", " ")[:120]
            bullets.append(f"- 参考《{item.title}》：{snippet}")

        return (
            f"针对“{question}”，知识库中最相关的处理建议如下：\n"
            + "\n".join(bullets)
            + "\n\n建议先按上述资料完成基础排查；如果问题仍存在，请补充机型、系统版本、"
            "故障发生场景和持续时间，便于生成更准确的诊断结论或工单。"
        )
