"""
Shared context for multi-agent knowledge sharing (like Copilot/Cursor).
Stores project inventory, mapping rules, DWL snippets, validation feedback.
"""

from pathlib import Path
from typing import Any

import yaml


class SharedContext:
    """
    In-memory shared workspace for agents.
    Can be extended with vector store (e.g. ChromaDB) for semantic search.
    """

    def __init__(self, workspace_path: str | Path | None = None) -> None:
        self.workspace_path = Path(workspace_path) if workspace_path else None
        self.project_inventory: list[dict[str, Any]] = []
        self.mapping_rules: dict[str, Any] = {}
        self.dwl_snippets: list[dict[str, Any]] = []
        self.validation_feedback: list[dict[str, Any]] = []
        self.migration_decisions: list[dict[str, Any]] = []
        self._artifacts: dict[str, Any] = {}

    def add_process(self, process_id: str, name: str, metadata: dict | None = None) -> None:
        self.project_inventory.append({
            "process_id": process_id,
            "name": name,
            "metadata": metadata or {},
        })

    def add_dwl_snippet(self, step_id: str, map_id: str, dwl: str, source: str = "") -> None:
        self.dwl_snippets.append({
            "step_id": step_id,
            "map_id": map_id,
            "dwl": dwl,
            "source": source,
        })

    def add_validation(self, check: str, passed: bool, message: str = "") -> None:
        self.validation_feedback.append({"check": check, "passed": passed, "message": message})

    def add_decision(self, component: str, decision: str, agent: str = "") -> None:
        self.migration_decisions.append({"component": component, "decision": decision, "agent": agent})

    def load_mapping_rules(self, path: str | Path) -> None:
        with open(path, encoding="utf-8") as f:
            self.mapping_rules = yaml.safe_load(f) or {}

    def get_artifact(self, key: str) -> Any:
        return self._artifacts.get(key)

    def set_artifact(self, key: str, value: Any) -> None:
        self._artifacts[key] = value

    def get_recent_dwl(self, limit: int = 10) -> list[dict]:
        return self.dwl_snippets[-limit:]

    def to_context_string(self, max_snippets: int = 5) -> str:
        """Summarize context for LLM prompt injection."""
        parts = []
        if self.project_inventory:
            parts.append("Processes: " + ", ".join(p.get("name", p.get("process_id", "")) for p in self.project_inventory[-5:]))
        if self.dwl_snippets:
            recent = self.get_recent_dwl(max_snippets)
            parts.append("Recent DWL patterns: " + str([s.get("map_id") for s in recent]))
        if self.migration_decisions:
            parts.append("Decisions: " + str(self.migration_decisions[-3:]))
        return "\n".join(parts) if parts else ""
