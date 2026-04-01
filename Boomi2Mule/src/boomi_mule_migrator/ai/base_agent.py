"""
Base agent interface for Analysis, DWL, Expression, Documentation, Validation.
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.context import SharedContext
from boomi_mule_migrator.ai.llm_client import LLMClient
from boomi_mule_migrator.ir.model import IRProcess


class BaseAgent(ABC):
    """Base class for all LLM-backed agents."""

    def __init__(
        self,
        name: str,
        context: SharedContext,
        llm: LLMClient | None = None,
        prompt_path: str | Path | None = None,
    ) -> None:
        self.name = name
        self.context = context
        self.llm = llm or LLMClient()
        self._prompt_template = ""
        if prompt_path and Path(prompt_path).exists():
            self._prompt_template = Path(prompt_path).read_text(encoding="utf-8")

    def get_system_prompt(self) -> str:
        return self._prompt_template or f"You are the {self.name} agent."

    def call_llm(self, user_message: str, system_override: str | None = None) -> str:
        system = system_override or self.get_system_prompt()
        ctx = self.context.to_context_string()
        if ctx:
            user_message = f"Shared context:\n{ctx}\n\n---\n\n{user_message}"
        return self.llm.complete([{"role": "user", "content": user_message}], system=system)

    @abstractmethod
    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute agent logic; return structured result for orchestrator."""
        pass
