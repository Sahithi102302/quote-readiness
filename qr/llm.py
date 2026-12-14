"""OpenAI-compatible client for self-hosted models."""

from typing import Any

from openai import OpenAI

from qr.config import Settings


class LocalLLM:
    """Interface to a configurable self-hosted LLM."""

    def __init__(self, settings: Settings):

        self.settings = settings

        self.client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=0,
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ):
        """Send messages and optional tools to the model."""

        request = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": self.settings.llm_temperature,
            "max_tokens": self.settings.llm_max_output_tokens,
        }

        if tools:
            request["tools"] = tools
            request["tool_choice"] = "auto"

        return self.client.chat.completions.create(
            **request
        )