"""
Generate Mule 4 pom.xml from connector types (industry standard: Section 1 & 9).
"""

import re
from pathlib import Path
from typing import Any

import yaml

from boomi_mule_migrator.ir.model import IRProcess, ConnectorType


def _resolve_connector_key(connector_type: str, registry: dict) -> str | None:
    """Map Boomi connectorType to registry key (handles aliases)."""
    c = (connector_type or "").strip().lower()
    if c in registry.get("connectors", {}):
        return c
    for alias in registry.get("aliases", []):
        pattern = alias.get("pattern", "")
        if pattern and re.search(pattern, connector_type, re.IGNORECASE):
            return alias.get("connector_key")
    return None


def collect_connector_types(processes: list[IRProcess]) -> set[str]:
    """Flow-level connector collection (Section 2). Returns unique Boomi connectorType values."""
    seen: set[str] = set()
    for proc in processes:
        for flow in proc.flows:
            for step in flow.steps + flow.error_handler_steps:
                if step.connector and step.connector.config:
                    ctype = step.connector.config.get("connectorType") or step.connector.type.value
                    if ctype:
                        seen.add(ctype)
                if step.step_type == "cache_op":
                    seen.add("objectstore")
            for sf in getattr(flow, "subflows", []) or []:
                for step in sf.steps:
                    if step.connector and step.connector.config:
                        ctype = step.connector.config.get("connectorType") or step.connector.type.value
                        if ctype:
                            seen.add(ctype)
                    if step.step_type == "cache_op":
                        seen.add("objectstore")
        for co in proc.connection_overrides:
            if co.connector_type:
                seen.add(co.connector_type)
    return seen


def generate_pom(
    connector_types: set[str],
    registry_path: str | Path | None = None,
    project_name: str = "mule4-migrated",
    project_version: str = "1.0.0-SNAPSHOT",
    mule_version: str = "4.6.0",
    out_path: str | Path | None = None,
) -> str:
    """
    Generate pom.xml content. Uses connector_registry.yaml to map Boomi connectorType
    to groupId/artifactId. Only includes connectors that appear in connector_types.
    """
    if not registry_path:
        # __file__ is .../src/boomi_mule_migrator/mule/pom_generator.py -> project root is parent**3
        registry_path = Path(__file__).resolve().parent.parent.parent.parent / "configs" / "connector_registry.yaml"
    with open(registry_path, encoding="utf-8") as f:
        registry = yaml.safe_load(f) or {}
    connectors_cfg = registry.get("connectors", {})
    default_ver = registry.get("default_version", mule_version)
    deps: list[dict[str, Any]] = []
    added: set[str] = set()
    for ctype in sorted(connector_types):
        key = _resolve_connector_key(ctype, registry)
        if not key:
            key = ctype if ctype in connectors_cfg else None
        if not key or key in added:
            continue
        added.add(key)
        entry = connectors_cfg.get(key)
        if not entry:
            continue
        g = entry.get("group_id", "com.mulesoft.mule.runtime.modules")
        a = entry.get("artifact_id", "mule-http-connector")
        v = entry.get("version", default_ver)
        deps.append({"groupId": g, "artifactId": a, "version": v, "classifier": "mule-plugin"})
    deps_xml = "\n".join(
        f'        <dependency>\n            <groupId>{d["groupId"]}</groupId>\n            <artifactId>{d["artifactId"]}</artifactId>\n            <version>{d["version"]}</version>\n            <classifier>{d["classifier"]}</classifier>\n        </dependency>'
        for d in deps
    )
    if not deps_xml:
        deps_xml = '        <dependency>\n            <groupId>org.mule.connectors</groupId>\n            <artifactId>mule-http-connector</artifactId>\n            <version>2.6.2</version>\n            <classifier>mule-plugin</classifier>\n        </dependency>'
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <groupId>com.migration</groupId>
    <artifactId>{project_name}</artifactId>
    <version>{project_version}</version>
    <packaging>mule-application</packaging>
    <name>{project_name}</name>
    <properties>
        <mule.maven.plugin.version>4.1.1</mule.maven.plugin.version>
        <mule.version>{mule_version}</mule.version>
    </properties>
    <dependencies>
{deps_xml}
    </dependencies>
    <build>
        <plugins>
            <plugin>
                <groupId>org.mule.tools.maven</groupId>
                <artifactId>mule-maven-plugin</artifactId>
                <version>${{mule.maven.plugin.version}}</version>
                <extensions>true</extensions>
            </plugin>
        </plugins>
    </build>
</project>
'''


def write_pom(
    processes: list[IRProcess],
    out_dir: str | Path,
    registry_path: str | Path | None = None,
    project_name: str = "mule4-migrated",
) -> Path:
    """Collect connector types from processes, generate pom.xml, write to out_dir."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    types = collect_connector_types(processes)
    content = generate_pom(types, registry_path=registry_path, project_name=project_name)
    path = out_dir / "pom.xml"
    path.write_text(content, encoding="utf-8")
    return path
