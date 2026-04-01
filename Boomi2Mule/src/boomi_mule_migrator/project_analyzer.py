"""
Project-level analyzer: list of IRProcess -> global connector set, variables, connection overrides.
Feeds POM generator, global config generator, and consolidated config.yaml (Section 1, 2, 4).
"""

from pathlib import Path
from typing import Any

from boomi_mule_migrator.ir.model import IRProcess, IRConnectionOverride, IRGlobalProperty


class ProjectAnalysis:
    """Aggregated analysis across all processes in a Boomi export."""

    def __init__(self) -> None:
        self.connector_types: set[str] = set()
        self.global_properties: dict[str, str] = {}
        self.connection_overrides: list[IRConnectionOverride] = []
        self.process_names: list[str] = []
        self.flow_names: list[str] = []


def analyze_project(processes: list[IRProcess]) -> ProjectAnalysis:
    """
    Walk all processes; collect unique connector types, all variables (Section 4),
    and all connection overrides (Section 3). Deduplicate by key/id.
    """
    out = ProjectAnalysis()
    seen_override_ids: set[str] = set()
    for proc in processes:
        out.process_names.append(proc.name or "")
        for flow in proc.flows:
            if flow.name:
                out.flow_names.append(flow.name)
            for step in flow.steps + flow.error_handler_steps:
                if step.connector and step.connector.config:
                    ctype = step.connector.config.get("connectorType") or getattr(
                        step.connector.type, "value", ""
                    )
                    if ctype:
                        out.connector_types.add(ctype)
                if step.step_type == "cache_op":
                    out.connector_types.add("objectstore")
            for sf in getattr(flow, "subflows", []) or []:
                for step in sf.steps:
                    if step.connector and step.connector.config:
                        ctype = step.connector.config.get("connectorType") or getattr(
                            step.connector.type, "value", ""
                        )
                        if ctype:
                            out.connector_types.add(ctype)
                    if step.step_type == "cache_op":
                        out.connector_types.add("objectstore")
        for gp in proc.global_properties:
            if gp.key and gp.key not in out.global_properties:
                out.global_properties[gp.key] = gp.value or ""
        for co in getattr(proc, "connection_overrides", []) or []:
            if co.connection_id and co.connection_id not in seen_override_ids:
                seen_override_ids.add(co.connection_id)
                out.connection_overrides.append(co)
            elif not co.connection_id and co not in out.connection_overrides:
                out.connection_overrides.append(co)
    return out


def config_yaml_from_analysis(analysis: ProjectAnalysis) -> str:
    """Generate config.yaml content with one entry per variable (Section 4). Placeholders for deploy time."""
    lines = ["# Generated from Boomi Defined Process Properties / document properties", ""]
    for k, v in sorted(analysis.global_properties.items()):
        if v:
            lines.append(f"{k}: {v!r}")
        else:
            lines.append(f'{k}: "${{{k}}}"  # set at deploy time')
    return "\n".join(lines) if lines else "# No variables"
