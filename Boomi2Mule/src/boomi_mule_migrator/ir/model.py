"""
Intermediate Representation (IR) model for Boomi processes.

Language-agnostic structure consumed by deterministic rules and AI agents.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ConnectorType(str, Enum):
    HTTP = "http"
    DATABASE = "database"
    SALESFORCE = "salesforce"
    MAIL = "mail"
    WSS = "wss"
    JMS = "jms"
    SFTP = "sftp"
    CUSTOM = "custom"


class IRConnector(BaseModel):
    """Boomi connector (inbound/outbound)."""

    id: str
    type: ConnectorType
    direction: str = "outbound"  # inbound | outbound
    config: dict[str, Any] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict)


class IRMap(BaseModel):
    """Mapping between source and target (simple or complex)."""

    id: str
    source_schema: dict[str, Any] | None = None
    target_schema: dict[str, Any] | None = None
    mappings: list[dict[str, Any]] = Field(default_factory=list)  # [{source, target, expression?}]
    is_simple: bool = True  # True => deterministic; False => needs DWL Agent
    raw: dict[str, Any] = Field(default_factory=dict)


class IRScript(BaseModel):
    """Formula, Groovy, or script that needs Expression Agent."""

    id: str
    language: str = "groovy"  # groovy | formula | javascript
    content: str = ""
    context: str = ""  # where it runs: map, decision, etc.
    raw: dict[str, Any] = Field(default_factory=dict)


class IRStep(BaseModel):
    """Single step in a flow (connector, map, script, decision, set_property, processroute)."""

    id: str
    step_type: str  # connector | map | script | decision | set_property | processroute
    name: str = ""
    connector: IRConnector | None = None
    map_ref: IRMap | None = None
    script_ref: IRScript | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict)
    # Subprocess call (processroute): target flow name for flow-ref
    subprocess_target: str | None = None


class IRTrigger(BaseModel):
    """How the process is started (ref: Section 7)."""

    trigger_type: str  # schedule | listener | manual
    connector_type: str = ""  # e.g. http, wss when listener
    action_type: str = ""  # e.g. Listen
    raw: dict[str, Any] = Field(default_factory=dict)


class IRConnectionOverride(BaseModel):
    """Connection override (ref: Section 3) for global config."""

    connection_id: str
    connector_type: str
    fields: list[dict[str, Any]] = Field(default_factory=list)  # id, label, xpath
    raw: dict[str, Any] = Field(default_factory=dict)


class IRSubFlow(BaseModel):
    """Boomi Branch lane (or nested parallel lane) → Mule sub-flow."""

    name: str
    steps: list[IRStep] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class IRFlow(BaseModel):
    """One flow (typically one Boomi process = one flow)."""

    id: str
    name: str
    steps: list[IRStep] = Field(default_factory=list)
    # Boomi catcherrors / error path — emitted as Mule error-handler when mapped
    error_handler_steps: list[IRStep] = Field(default_factory=list)
    # Boomi multi-outgoing Branch shapes → one sub-flow per lane (DFS from each target)
    subflows: list[IRSubFlow] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class IRGlobalProperty(BaseModel):
    """Global property -> config.yaml."""

    key: str
    value: str = ""
    raw: dict[str, Any] = Field(default_factory=dict)


class IRSchedule(BaseModel):
    """Schedule -> scheduler-master."""

    id: str
    cron_expression: str = ""
    description: str = ""
    raw: dict[str, Any] = Field(default_factory=dict)


class IRProcess(BaseModel):
    """Top-level IR: one Boomi process."""

    id: str
    name: str
    flows: list[IRFlow] = Field(default_factory=list)
    global_properties: list[IRGlobalProperty] = Field(default_factory=list)
    schedules: list[IRSchedule] = Field(default_factory=list)
    trigger: IRTrigger | None = None
    connection_overrides: list[IRConnectionOverride] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)

    def get_all_maps(self) -> list[IRMap]:
        maps: list[IRMap] = []
        for flow in self.flows:
            for step in flow.steps + flow.error_handler_steps:
                if step.map_ref:
                    maps.append(step.map_ref)
            for sf in flow.subflows:
                for step in sf.steps:
                    if step.map_ref:
                        maps.append(step.map_ref)
        return maps

    def get_all_scripts(self) -> list[IRScript]:
        scripts: list[IRScript] = []
        for flow in self.flows:
            for step in flow.steps + flow.error_handler_steps:
                if step.script_ref:
                    scripts.append(step.script_ref)
            for sf in flow.subflows:
                for step in sf.steps:
                    if step.script_ref:
                        scripts.append(step.script_ref)
        return scripts
