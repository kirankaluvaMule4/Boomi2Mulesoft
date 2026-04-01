"""
Deterministic mapping engine: IR + mapping_rules.yaml -> Mule artifacts.
100% Python rules: process, connectors, global properties, schedules, all maps, all scripts.
No LLM. Complex maps and expressions use deterministic DWL/expression converters.
"""

from pathlib import Path
from typing import Any

import yaml

from boomi_mule_migrator.ir.model import (
    IRProcess,
    IRFlow,
    IRStep,
    IRConnector,
    IRMap,
    IRGlobalProperty,
    IRSchedule,
    ConnectorType,
)
from boomi_mule_migrator.rules.dwl_generator import map_to_dwl
from boomi_mule_migrator.rules.expression_converter import script_to_dwl


class RuleResult:
    """Output of deterministic rules for one process."""

    def __init__(self) -> None:
        self.flows: list[dict[str, Any]] = []
        self.config_entries: dict[str, Any] = {}
        self.global_properties: dict[str, str] = {}
        self.schedules: list[dict[str, Any]] = []
        self.dwl_stubs: list[dict[str, Any]] = []  # {step_id, is_simple, dwl_snippet}
        self.gaps: list[dict[str, Any]] = []  # optional: components suggested for manual review (empty when full deterministic)


class MappingEngine:
    """Apply YAML mapping rules to IR. 100% deterministic: all maps and scripts → DWL."""

    def __init__(self, rules_path: str | Path | None = None) -> None:
        self._rules: dict[str, Any] = {}
        if rules_path:
            self.load_rules(rules_path)

    def load_rules(self, path: str | Path) -> None:
        with open(path, encoding="utf-8") as f:
            self._rules = yaml.safe_load(f) or {}

    def apply(self, process: IRProcess) -> RuleResult:
        result = RuleResult()
        process_rules = self._rules.get("process", {})
        conn_rules = self._rules.get("connectors", {})
        gp_rules = self._rules.get("global_properties", {})
        sched_rules = self._rules.get("schedules", {})

        for flow in process.flows:
            flow_name = (flow.name or process.name or "flow").replace(" ", "-").lower()
            if process_rules.get("name_suffix"):
                sfx = process_rules["name_suffix"]
                if not flow_name.endswith("-flow"):
                    flow_name = flow_name + sfx if sfx.startswith("-") else "-" + sfx
            flow_def: dict[str, Any] = {
                "name": flow_name,
                "steps": [],
                "error_handler_steps": [],
            }
            for step in flow.steps:
                step_def = self._step_to_mule(step, conn_rules)
                if step_def:
                    step_def["step_id"] = step.id
                    flow_def["steps"].append(step_def)
                self._append_dwl_for_step(step, result)
            for step in flow.error_handler_steps:
                ed = self._step_to_mule(step, conn_rules)
                if ed:
                    ed["step_id"] = step.id
                    flow_def["error_handler_steps"].append(ed)
                self._append_dwl_for_step(step, result)
            sub_defs: list[dict[str, Any]] = []
            for sf in getattr(flow, "subflows", []) or []:
                sfd: dict[str, Any] = {"name": sf.name, "steps": []}
                for sstep in sf.steps:
                    sd = self._step_to_mule(sstep, conn_rules)
                    if sd:
                        sd["step_id"] = sstep.id
                        sfd["steps"].append(sd)
                    self._append_dwl_for_step(sstep, result)
                sub_defs.append(sfd)
            if sub_defs:
                flow_def["subflows"] = sub_defs
            result.flows.append(flow_def)

        for gp in process.global_properties:
            result.global_properties[gp.key] = gp.value
        if gp_rules.get("env_placeholder"):
            result.config_entries["properties"] = {
                k: (gp_rules["env_placeholder"] % k) for k in result.global_properties
            }
        else:
            result.config_entries["properties"] = dict(result.global_properties)

        for sched in process.schedules:
            result.schedules.append({
                "id": sched.id,
                "cron_expression": sched.cron_expression,
                "component": sched_rules.get("component", "scheduler-master"),
            })
        return result

    def _append_dwl_for_step(self, step: IRStep, result: RuleResult) -> None:
        if step.map_ref:
            dwl_snippet = map_to_dwl(step.map_ref)
            result.dwl_stubs.append({
                "step_id": step.id,
                "is_simple": step.map_ref.is_simple,
                "dwl_snippet": dwl_snippet,
            })
        if step.script_ref:
            dwl_snippet = script_to_dwl(step.script_ref.content, step.script_ref.language)
            result.dwl_stubs.append({
                "step_id": step.id,
                "is_simple": False,
                "dwl_snippet": dwl_snippet,
            })

    def _boomi_http_method(self, action: str) -> str:
        a = (action or "").strip().upper()
        if a in ("GET",):
            return "GET"
        if a in ("PUT", "DELETE", "PATCH"):
            return a
        if a in ("POST", "SEND"):
            return "POST"
        if "STORED" in a or "PROCEDURE" in a:
            return "POST"
        return "POST"

    def _step_to_mule(self, step: IRStep, conn_rules: dict) -> dict | None:
        if step.step_type == "branch_parallel":
            lanes = (step.config or {}).get("lane_subflows") or []
            return {
                "type": "scatter_gather",
                "name": step.name or "Parallel branches",
                "lanes": list(lanes),
                "branch_shape": (step.config or {}).get("branchShape", ""),
            }
        if step.step_type == "processroute" or step.subprocess_target:
            target = step.subprocess_target or step.name or "subflow"
            target = target.replace(" ", "-").lower()
            if target and not target.endswith("-flow"):
                target = target + "-flow"
            return {"type": "flow_ref", "target": target, "name": step.name}
        if step.step_type == "loop_marker":
            return {
                "type": "loop_scope_placeholder",
                "doc_name": "Boomi-loop",
                "resume_shape": (step.config or {}).get("resumeShape", ""),
                "message": (
                    "Boomi graph returns to a prior shape (pagination / merge). "
                    "Model as until-successful, recursive sub-flow, or batch:job."
                ),
            }
        if step.connector:
            return self._connector_to_mule(step, conn_rules)
        if step.step_type == "transform" and (step.config or {}).get("op") and not step.map_ref:
            return {
                "type": "dataprocess_transform",
                "name": step.name or "DataProcess",
                "step_id": step.id,
                "config": dict(step.config or {}),
            }
        palette = self._boomi_palette_to_mule(step)
        if palette:
            return palette
        if step.map_ref:
            return {"type": "transform", "name": step.name or "Map", "map_id": step.map_ref.id, "step_id": step.id}
        if step.script_ref:
            return {"type": "transform", "name": step.name or "Script", "script_id": step.script_ref.id, "step_id": step.id}
        return {
            "type": "palette_logger",
            "palette": step.step_type,
            "doc_name": (step.name or step.step_type or "step").replace(" ", "-")[:80],
            "message": f"Boomi palette: {step.step_type} — review and map to Mule 4",
        }

    def _boomi_palette_to_mule(self, step: IRStep) -> dict | None:
        st = step.step_type
        if st == "set_property":
            props = (step.config or {}).get("documentproperties") or []
            return {
                "type": "set_properties_vars",
                "name": step.name or "SetProperties",
                "step_id": step.id,
                "properties": list(props),
            }
        if st == "notify":
            return {
                "type": "notify_log",
                "doc_name": "Notify",
            }
        if st == "branch":
            nb = (step.config or {}).get("numBranches") or "?"
            return {
                "type": "branch_scaffold",
                "doc_name": f"Branch-{nb}",
                "num_branches": str(nb),
            }
        if st == "decision":
            comp = (step.config or {}).get("comparison") or ""
            return {
                "type": "choice_placeholder",
                "name": step.name or "Decision",
                "comparison": comp,
            }
        if st == "foreach":
            return {
                "type": "foreach_placeholder",
                "name": step.name or "ForEach",
            }
        if st == "cache_op":
            op = (step.config or {}).get("op") or ""
            cid = (step.config or {}).get("docCache") or ""
            if op == "retrieve":
                return {
                    "type": "objectstore_retrieve",
                    "name": step.name or "Document cache retrieve",
                    "config_ref": "boomiDocCache",
                    "cache_key": cid,
                }
            if op == "load":
                return {
                    "type": "objectstore_store",
                    "name": step.name or "Document cache load",
                    "config_ref": "boomiDocCache",
                    "cache_key": cid,
                }
            if op == "remove":
                if (step.config or {}).get("removeAllDocuments"):
                    return {
                        "type": "objectstore_clear",
                        "name": step.name or "Document cache clear",
                        "config_ref": "boomiDocCache",
                        "cache_key": cid,
                    }
                return {
                    "type": "objectstore_remove",
                    "name": step.name or "Document cache remove",
                    "config_ref": "boomiDocCache",
                    "cache_key": cid,
                }
            return {
                "type": "objectstore_store",
                "name": step.name or "DocumentCache",
                "config_ref": "boomiDocCache",
                "cache_key": cid,
            }
        return None

    def _connector_to_mule(self, step: IRStep, conn_rules: dict) -> dict | None:
        c = step.connector
        if not c:
            return None
        type_key = c.type.value if hasattr(c.type, "value") else str(c.type)
        rules = conn_rules.get(type_key, {})
        cfg_ref = (c.id or rules.get("config_ref") or "http-config").replace(" ", "-")
        direction = c.direction or "outbound"
        action = c.config.get("actionType") or ""
        op_id = (c.config.get("operationId") or "").replace(" ", "") or "operation"
        if direction == "inbound" and rules.get("inbound"):
            return {
                "type": "http_listener",
                "config_ref": cfg_ref,
                "path": c.config.get("path", "/api"),
                "method": c.config.get("method", "GET"),
            }
        if type_key == "http" and direction == "outbound" and rules.get("outbound"):
            return {
                "type": "http_request",
                "config_ref": cfg_ref,
                "path_fallback": f"/boomi/{op_id}",
                "method": self._boomi_http_method(action),
                "use_dynamic_path": True,
                "headers_from_vars": True,
            }
        if type_key == "database":
            if "select" in rules or "insert" in rules:
                return {
                    "type": "db_select",
                    "config_ref": cfg_ref,
                    "name": step.name or "Database",
                    "config": c.config,
                }
        if type_key == "mail" and rules.get("send"):
            return {"type": "mail_send", "config_ref": cfg_ref, "config": c.config}
        if type_key == "sftp":
            return {
                "type": "sftp_write",
                "config_ref": cfg_ref,
                "path": "${sftp.remotePath}",
                "use_dynamic_path": True,
                "name": step.name or "SFTP",
            }
        if type_key == "custom":
            return {
                "type": "palette_logger",
                "palette": "custom_connector",
                "doc_name": (c.config.get("connectorType") or "connector")[:40],
                "message": f"Boomi connectorType={c.config.get('connectorType')} action={action} → add Mule module / SDK",
            }
        return {
            "type": "palette_logger",
            "palette": "connector",
            "doc_name": type_key,
            "message": f"Boomi connector {type_key} action={action} → configure in global-config",
        }
