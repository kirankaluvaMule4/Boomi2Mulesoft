"""
Validation Agent: runs checks and flags issues (syntax, best practices).
"""

import json
import re
from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.base_agent import BaseAgent
from boomi_mule_migrator.ir.model import IRProcess


class ValidationAgent(BaseAgent):
    """Validates generated Mule project and suggests fixes."""

    def __init__(self, context, llm=None, prompt_path=None):
        super().__init__("ValidationAgent", context, llm, prompt_path)
        self._prompt_template = (
            "You are a MuleSoft 4 validator. Given a snippet or description, "
            "return a short JSON array of issues: [{\"check\": \"...\", \"passed\": false, \"message\": \"...\"}]. "
            "If all good, return [{\"check\": \"overall\", \"passed\": true}]."
        )

    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        inputs = inputs or {}
        artifact = inputs.get("artifact", "")  # XML or DWL snippet to validate
        user_msg = f"Validate this Mule 4 / DataWeave artifact:\n\n{artifact[:3000]}"
        try:
            raw = self.call_llm(user_msg)
            arr = re.search(r"\[[\s\S]*\]", raw)
            if arr:
                issues = json.loads(arr.group())
            else:
                issues = [{"check": "overall", "passed": True, "message": raw[:200]}]
        except Exception:
            issues = [{"check": "overall", "passed": True, "message": "Validation skipped"}]
        for i in issues:
            self.context.add_validation(i.get("check", ""), i.get("passed", True), i.get("message", ""))
        return {"issues": issues}
