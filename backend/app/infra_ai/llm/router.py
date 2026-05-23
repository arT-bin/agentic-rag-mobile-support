from app.core.config import Settings
from app.infra_ai.llm.circuit_breaker import CircuitBreaker


class ModelRouter:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.models = [settings.llm_model, "qwen-turbo", "qwen-max"]
        self.breakers = {
            model: CircuitBreaker(
                failure_rate_threshold=settings.circuit_failure_rate_threshold,
                window_seconds=settings.circuit_window_seconds,
                open_seconds=settings.circuit_open_seconds,
            )
            for model in self.models
        }

    def choose(self) -> str:
        for model in self.models:
            if self.breakers[model].allow():
                return model
        return self.models[0]

    def get_candidates(self, preferred: str | None = None) -> list[str]:
        models = [preferred] + self.models if preferred else list(self.models)
        deduped = []
        for model in models:
            if model and model not in deduped:
                deduped.append(model)
        return [model for model in deduped if self.breakers.get(model, self.breakers[self.models[0]]).allow()]

    def get_next_candidate(self, current: str) -> str | None:
        candidates = self.get_candidates()
        if current not in candidates:
            return candidates[0] if candidates else None
        index = candidates.index(current)
        return candidates[index + 1] if index + 1 < len(candidates) else None


class ModelRoutingPolicy:
    RULES = {
        "disabled": {"model": "qwen-plus", "reason": "model routing disabled"},
        "circuit_open": {"model": "local_fallback", "reason": "circuit open"},
        "clarify": {"model": "qwen-turbo", "reason": "clarify question"},
        "tool": {"model": "qwen-turbo", "reason": "tool path"},
        "rag": [
            {"sub_intent_contains": "故障诊断", "model": "qwen-plus", "reason": "fault diagnosis needs stronger model"},
            {"sub_intent_contains": "", "model": "qwen-turbo", "reason": "general rag"},
        ],
    }

    def __init__(self, settings: Settings):
        self.settings = settings
        self.last_reason = ""

    def select(self, intent: str, sub_intent: str, circuit_state: str) -> str:
        rule = self.select_rule(intent, sub_intent, circuit_state)
        self.last_reason = rule["reason"]
        return rule["model"]

    def select_rule(self, intent: str, sub_intent: str, circuit_state: str) -> dict[str, str]:
        if not self.settings.model_routing_enabled:
            return self.RULES["disabled"]
        if circuit_state == "open":
            return self.RULES["circuit_open"]
        rules = self.RULES.get(intent)
        if isinstance(rules, dict):
            return rules
        if isinstance(rules, list):
            for rule in rules:
                keyword = rule.get("sub_intent_contains", "")
                if not keyword or keyword in sub_intent:
                    return rule
        return self.RULES["rag"][-1]
