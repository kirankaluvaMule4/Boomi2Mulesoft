"""
Analysis Agent: classifies complexity, identifies gaps, suggests which agent handles each.
"""

import json
import re
from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.base_agent import BaseAgent
from boomi_mule_migrator.ir.model import IRProcess


class AnalysisAgent(BaseAgent):
    """Classifies process complexity and migration gaps."""

    def __init__(self, context, llm=None, prompt_path=None):
        if prompt_path is None:
            prompt_path = Path(__file__).resolve().parent.parent.parent.parent / "configs" / "prompts" / "analysis_agent.md"
        super().__init__("AnalysisAgent", context, llm, prompt_path)

    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        summary = self._ir_summary(process)
        user_msg = f"Analyze this Boomi process and return JSON only.\n\nProcess summary:\n{summary}"
        try:
            raw = self.call_llm(user_msg)
            json_str = re.search(r"\{[\s\S]*\}", raw)
            if json_str:
                result = json.loads(json_str.group())
            else:
                result = {"complexity": "MODERATE", "gaps": [], "summary": raw[:200]}
        except (json.JSONDecodeError, Exception):
            result = self._fallback_analysis(process)
        for g in result.get("gaps", []):
            self.context.add_decision(g.get("component", ""), g.get("suggestion", ""), self.name)
        return result

    def _ir_summary(self, process: IRProcess) -> str:
        parts = [f"Process: {process.name} (id={process.id})"]
        for flow in process.flows:
            parts.append(f"  Flow: {flow.name}, steps={len(flow.steps)}")
            for step in flow.steps:
                part = f"    - {step.step_type}: {step.name}"
                if step.connector:
                    part += f" [connector: {step.connector.type}]"
                if step.map_ref:
                    part += f" [map: simple={step.map_ref.is_simple}]"
                if step.script_ref:
                    part += " [script]"
                parts.append(part)
        parts.append(f"  Global properties: {len(process.global_properties)}")
        parts.append(f"  Schedules: {len(process.schedules)}")
        return "\n".join(parts)

    def _fallback_analysis(self, process: IRProcess) -> dict[str, Any]:
        complexity = "SIMPLE"
        gaps = []
        for flow in process.flows:
            for step in flow.steps:
                if step.script_ref:
                    complexity = "MODERATE"
                    gaps.append({"component": step.script_ref.id, "suggestion": "EXPRESSION_AGENT"})
                if step.map_ref and not step.map_ref.is_simple:
                    complexity = "MODERATE" if complexity == "SIMPLE" else "COMPLEX"
                    gaps.append({"component": step.map_ref.id, "suggestion": "DWL_AGENT"})
        return {"complexity": complexity, "gaps": gaps, "summary": f"Fallback analysis: {complexity}"}
