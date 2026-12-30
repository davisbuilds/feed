"""Anthropic implementation of the LLM client interface."""

from anthropic import Anthropic
from pydantic import BaseModel

from .base import LLMError, LLMResponse

# WHY: current Claude models think before answering, and that counts against this limit.
MAX_TOKENS = 16000


class AnthropicClient:
    """Anthropic LLM provider."""

    def __init__(self, api_key: str, model: str):
        self.client = Anthropic(api_key=api_key)
        self.model = model

    def generate(
        self,
        prompt: str,
        system: str,
        response_schema: type[BaseModel],
    ) -> LLMResponse:
        """Generate structured output with Anthropic and normalize the response."""
        try:
            response = self.client.messages.parse(
                model=self.model,
                system=system,
                max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
                output_format=response_schema,
            )
        except Exception as exc:  # pragma: no cover - provider SDK behavior
            raise LLMError(f"Anthropic API call failed: {exc}") from exc

        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise LLMError(f"Anthropic returned no usable answer ({response.stop_reason})")

        return LLMResponse(
            parsed=response.parsed_output.model_dump(),
            raw_text="\n".join(block.text for block in response.content if block.type == "text"),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
