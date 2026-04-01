"""
Expression Agent: converts Boomi formulas/Groovy/scripts to DWL or MEL.
"""

from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.base_agent import BaseAgent
from boomi_mule_migrator.ir.model import IRProcess, IRScript


class ExpressionAgent(BaseAgent):
    """Converts Boomi expressions to MuleSoft DWL/MEL."""

    def __init__(self, context, llm=None, prompt_path=None):
        if prompt_path is None:
            prompt_path = Path(__file__).resolve().parent.parent.parent.parent / "configs" / "prompts" / "expression_agent.md"
        super().__init__("ExpressionAgent", context, llm, prompt_path)

    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        inputs = inputs or {}
        script_ref: IRScript | None = inputs.get("script")
        if not script_ref:
            scripts = process.get_all_scripts()
            results = {}
            for s in scripts:
                out = self.run(process, {"script": s})
                results[s.id] = out.get("code", "")
            return {"code_by_script": results}
        user_msg = (
            f"Convert this Boomi {script_ref.language} to MuleSoft (DWL or MEL). "
            f"Context: {script_ref.context}\n\nCode:\n{script_ref.content}"
        )
        code = self.call_llm(user_msg)
        code = code.replace("```dw", "").replace("```dwl", "").replace("```mel", "").replace("```", "").strip()
        return {"code": code, "script_id": script_ref.id, "language": script_ref.language}
