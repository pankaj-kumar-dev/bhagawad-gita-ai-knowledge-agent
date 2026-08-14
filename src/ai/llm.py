import time
from typing import Any

from openai import AsyncOpenAI
from pydantic import BaseModel

from ..config import settings
from ..logging import logger

# (input_per_1M, output_per_1M) in USD.
# The output rate covers thinking tokens too, so billable output is
# (total_tokens - prompt_tokens), not usage.completion_tokens.
# Promo pricing valid through 2026-12-31; both rates double on 2027-01-01.
MODEL_COSTS: dict[str, tuple[float, float]] = {
    "gemini-3.7-flash": (0.75, 3.75),
}


class LlmResponse(BaseModel):
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    cost_usd: float


class LlmService:
    def __init__(self, client: AsyncOpenAI) -> None:
        self.client = client

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1000,
    ) -> LlmResponse:
        model = model or settings.llm_model
        start = time.perf_counter()

        response = await self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=settings.llm_timeout_seconds,
        )

        latency_ms = int((time.perf_counter() - start) * 1000)

        usage = response.usage
        prompt_tokens = usage.prompt_tokens if usage else 0
        completion_tokens = usage.completion_tokens if usage else 0
        total_tokens = usage.total_tokens if usage else 0

        cost_usd = self._cost(
            model=model,
            prompt_tokens=prompt_tokens,
            total_tokens=total_tokens,
        )

        logger.info(
            "llm_call",
            model=model,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
        )

        return LlmResponse(
            text=response.choices[0].message.content or "",
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
        )

    def _cost(
        self,
        *,
        model: str,
        prompt_tokens: int,
        total_tokens: int,
    ) -> float:
        pricing = MODEL_COSTS.get(model)
        if not pricing:
            return 0.0

        input_rate, output_rate = pricing
        billable_output_tokens = max(total_tokens - prompt_tokens, 0)

        input_cost = (prompt_tokens / 1_000_000) * input_rate
        output_cost = (billable_output_tokens / 1_000_000) * output_rate

        return input_cost + output_cost



