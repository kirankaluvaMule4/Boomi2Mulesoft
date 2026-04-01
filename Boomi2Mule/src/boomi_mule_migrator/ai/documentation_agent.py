"""
Documentation Agent: creates migration reports and inline docs.
"""

from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.base_agent import BaseAgent
from boomi_mule_migrator.ir.model import IRProcess


class DocumentationAgent(BaseAgent):
    """Generates migration notes and documentation."""

    def __init__(self, context, llm=None, prompt_path=None):
        super().__init__("DocumentationAgent", context, llm, prompt_path)
        self._prompt_template = (
            "You are a technical writer for integration migration. "
            "Produce concise migration notes and inline comments for MuleSoft 4. "
            "Output in Markdown."
        )

    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        summary = self._ir_summary(process)
        user_msg = f"Generate migration notes for this Boomi-to-Mule process.\n\n{summary}"
        notes = self.call_llm(user_msg)
        return {"migration_notes": notes, "process_id": process.id}

    def _ir_summary(self, process: IRProcess) -> str:
        parts = [f"# {process.name} (id={process.id})", ""]
        for flow in process.flows:
            parts.append(f"## Flow: {flow.name}")
            for step in flow.steps:
                parts.append(f"- {step.step_type}: {step.name}")
        return "\n".join(parts)
