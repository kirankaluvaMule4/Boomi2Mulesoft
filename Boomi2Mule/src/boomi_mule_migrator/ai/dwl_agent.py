"""
DWL Agent: generates DataWeave 2.x from Boomi mapping specs (complex maps).
"""

from pathlib import Path
from typing import Any

from boomi_mule_migrator.ai.base_agent import BaseAgent
from boomi_mule_migrator.ir.model import IRProcess, IRMap


class DWLAgent(BaseAgent):
    """Generates DataWeave 2.x for complex mappings."""

    def __init__(self, context, llm=None, prompt_path=None):
        if prompt_path is None:
            prompt_path = Path(__file__).resolve().parent.parent.parent.parent / "configs" / "prompts" / "dwl_generation.md"
        super().__init__("DWLAgent", context, llm, prompt_path)

    def run(self, process: IRProcess, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        inputs = inputs or {}
        map_ref: IRMap | None = inputs.get("map")
        step_id: str = inputs.get("step_id", "")
        if not map_ref:
            maps_needing_dwl = [m for m in process.get_all_maps() if not m.is_simple]
            results = {}
            for m in maps_needing_dwl:
                out = self.run(process, {"map": m, "step_id": m.id})
                results[m.id] = out.get("dwl", "")
                self.context.add_dwl_snippet(step_id or m.id, m.id, out.get("dwl", ""), "DWLAgent")
            return {"dwl_by_map": results}
        user_msg = (
            "Generate DataWeave 2.0 only (no markdown fence).\n"
            "Mapping rules:\n" + str(map_ref.mappings) + "\n"
            "Source/target schema if any: " + str(map_ref.source_schema or "") + " -> " + str(map_ref.target_schema or "")
        )
        dwl = self.call_llm(user_msg)
        dwl = dwl.replace("```dw", "").replace("```dwl", "").replace("```", "").strip()
        self.context.add_dwl_snippet(step_id, map_ref.id, dwl, "DWLAgent")
        return {"dwl": dwl, "map_id": map_ref.id, "step_id": step_id}
