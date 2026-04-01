"""
LLM client abstraction: OpenAI and Anthropic with a unified interface.
"""

import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()


class LLMClient:
    """Unified LLM client for agents."""

    def __init__(
        self,
        provider: str = "openai",
        model: str | None = None,
        api_key: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
    ) -> None:
        self.provider = provider.lower()
        self.model = model or ("gpt-4o" if self.provider == "openai" else "claude-3-5-sonnet-20241022")
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._api_key = api_key or os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")

    def complete(self, messages: list[dict[str, str]], system: str | None = None) -> str:
        if self.provider == "openai":
            return self._openai_complete(messages, system)
        if self.provider == "anthropic":
            return self._anthropic_complete(messages, system)
        raise ValueError(f"Unknown provider: {self.provider}")

    def _openai_complete(self, messages: list[dict[str, str]], system: str | None) -> str:
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("Install openai: pip install openai")
        client = OpenAI(api_key=self._api_key)
        msgs = [{"role": "system", "content": system or "You are a helpful assistant."}] + messages
        resp = client.chat.completions.create(
            model=self.model,
            messages=msgs,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )
        return (resp.choices[0].message.content or "").strip()

    def _anthropic_complete(self, messages: list[dict[str, str]], system: str | None) -> str:
        try:
            from anthropic import Anthropic
        except ImportError:
            raise ImportError("Install anthropic: pip install anthropic")
        client = Anthropic(api_key=self._api_key)
        last = messages[-1] if messages else {"role": "user", "content": ""}
        resp = client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system or "You are a helpful assistant.",
            messages=[{"role": last["role"], "content": last["content"]}],
        )
        return (resp.content[0].text if resp.content else "").strip()
