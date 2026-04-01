"""
Generate Mule global config XML from IR connection overrides (Section 3).
Emits HTTP, Database, JMS, Mail configs with placeholders for env/properties.
"""

import re
from pathlib import Path
from typing import Any

import yaml

from boomi_mule_migrator.ir.model import IRProcess, IRConnectionOverride


def any_process_uses_doc_cache(processes: list[IRProcess]) -> bool:
    for p in processes:
        for flow in p.flows:
            for step in flow.steps + flow.error_handler_steps:
                if step.step_type == "cache_op":
                    return True
            for sf in getattr(flow, "subflows", []) or []:
                for step in sf.steps:
                    if step.step_type == "cache_op":
                        return True
    return False


def _config_type_from_connector(connector_type: str, registry: dict) -> str:
    """Resolve Boomi connectorType to config_type: http, db, jms, smtp, wss."""
    c = (connector_type or "").strip().lower()
    connectors = registry.get("connectors", {})
    if c in connectors:
        return connectors[c].get("config_type", "http")
    for alias in registry.get("aliases", []):
        if re.search(alias.get("pattern", ""), connector_type or "", re.IGNORECASE):
            key = alias.get("connector_key")
            if key and key in connectors:
                return connectors[key].get("config_type", "http")
            break
    if "http" in c:
        return "http"
    if "database" in c or "db" in c:
        return "db"
    if "mail" in c or "smtp" in c:
        return "smtp"
    if "jms" in c:
        return "jms"
    if "wss" in c:
        return "wss"
    if "sftp" in c:
        return "sftp"
    if "objectstore" in c:
        return "objectstore"
    return "http"


def _field_by_xpath(fields: list[dict], xpath_suffix: str) -> str:
    """Get field value placeholder from xpath hint (e.g. MailSettings/@host -> HOST)."""
    for f in fields:
        xpath = (f.get("xpath") or "").lower()
        if xpath_suffix.lower() in xpath or xpath.endswith("/" + xpath_suffix.lower().split("/")[-1]):
            label = (f.get("label") or f.get("id") or "").upper().replace(" ", "_")
            if label:
                return "${env." + label + "}"
    return ""


def generate_global_config(
    overrides: list[IRConnectionOverride],
    registry_path: str | Path | None = None,
) -> str:
    """
    Emit one global config XML fragment per connection. Uses placeholders for
    host, port, user, password (e.g. ${env.HOST}) so values are supplied at deploy time.
    """
    if not registry_path:
        registry_path = Path(__file__).resolve().parent.parent.parent.parent / "configs" / "connector_registry.yaml"
    with open(registry_path, encoding="utf-8") as f:
        registry = yaml.safe_load(f) or {}
    fragments: list[str] = []
    seen: set[str] = set()
    for co in overrides:
        cid = (co.connection_id or "config").replace(" ", "-")
        if cid in seen:
            continue
        seen.add(cid)
        config_type = _config_type_from_connector(co.connector_type, registry)
        fields = co.fields or []
        field_map = {f.get("id", ""): f for f in fields}
        host = _field_by_xpath(fields, "host") or _field_by_xpath(fields, "@host") or "${env.HOST}"
        port = _field_by_xpath(fields, "port") or _field_by_xpath(fields, "@port") or "${env.PORT}"
        user = _field_by_xpath(fields, "user") or _field_by_xpath(fields, "@user") or "${env.USER}"
        password = _field_by_xpath(fields, "password") or _field_by_xpath(fields, "@password") or "${env.PASSWORD}"
        if config_type == "http":
            fragments.append(f'''  <http:request-config name="{cid}">
    <http:request-connection host="{host}" port="{port}" protocol="HTTP"/>
  </http:request-config>''')
        elif config_type == "db":
            db_name = "${env.DATABASE}"
            for f in fields:
                if "database" in (f.get("xpath") or "").lower() or (f.get("id") or "").lower() == "database":
                    db_name = "${env.DATABASE}"
                    break
            fragments.append(f'''  <db:config name="{cid}">
    <db:generic-connection host="{host}" port="{port}" user="{user}" password="{password}">
      <db:connection-url>jdbc:generic://${{env.JDBC_URL}}</db:connection-url>
    </db:generic-connection>
  </db:config>''')
        elif config_type == "smtp":
            fragments.append(f'''  <smtp:config name="{cid}">
    <smtp:connection host="{host}" port="{port}" user="{user}" password="{password}"/>
  </smtp:config>''')
        elif config_type == "jms":
            fragments.append(f'''  <jms:config name="{cid}">
    <jms:generic-connection connectionUrl="${env.JMS_URL}" username="{user}" password="{password}"/>
  </jms:config>''')
        elif config_type == "sftp":
            fragments.append(f'''  <sftp:config name="{cid}">
    <sftp:connection host="{host}" port="{port}" username="{user}" password="{password}"/>
  </sftp:config>''')
        elif config_type == "objectstore":
            fragments.append(f'''  <objectstore:config name="{cid}" persistent="false"/>''')
        else:
            fragments.append(f'''  <http:request-config name="{cid}">
    <http:request-connection host="{host}" port="{port}" protocol="HTTP"/>
  </http:request-config>''')
    if not fragments:
        fragments.append('''  <http:request-config name="http-request-config">
    <http:request-connection host="${env.HOST}" port="${env.PORT}" protocol="HTTP"/>
  </http:request-config>''')
    return "\n".join(fragments)


def generate_global_config_xml(
    overrides: list[IRConnectionOverride],
    registry_path: str | Path | None = None,
    include_objectstore: bool = False,
) -> str:
    """Full Mule XML file with namespaces and config blocks."""
    config_blocks = generate_global_config(overrides, registry_path)
    if include_objectstore and "boomiDocCache" not in config_blocks:
        config_blocks = config_blocks + "\n" + '  <objectstore:config name="boomiDocCache" persistent="false"/>'
    os_ns = ""
    os_loc = ""
    if include_objectstore or "objectstore:config" in config_blocks:
        os_ns = '\n      xmlns:objectstore="http://www.mulesoft.org/schema/mule/objectstore"'
        os_loc = (
            "\n        http://www.mulesoft.org/schema/mule/objectstore "
            "http://www.mulesoft.org/schema/mule/objectstore/current/mule-objectstore.xsd"
        )
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<mule xmlns="http://www.mulesoft.org/schema/mule/core"
      xmlns:http="http://www.mulesoft.org/schema/mule/http"
      xmlns:db="http://www.mulesoft.org/schema/mule/db"
      xmlns:smtp="http://www.mulesoft.org/schema/mule/smtp"
      xmlns:jms="http://www.mulesoft.org/schema/mule/jms"
      xmlns:sftp="http://www.mulesoft.org/schema/mule/sftp"{os_ns}
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
      xsi:schemaLocation="
        http://www.mulesoft.org/schema/mule/core http://www.mulesoft.org/schema/mule/core/current/mule.xsd
        http://www.mulesoft.org/schema/mule/http http://www.mulesoft.org/schema/mule/http/current/mule-http.xsd
        http://www.mulesoft.org/schema/mule/db http://www.mulesoft.org/schema/mule/db/current/mule-db.xsd
        http://www.mulesoft.org/schema/mule/smtp http://www.mulesoft.org/schema/mule/smtp/current/mule-smtp.xsd
        http://www.mulesoft.org/schema/mule/jms http://www.mulesoft.org/schema/mule/jms/current/mule-jms.xsd
        http://www.mulesoft.org/schema/mule/sftp http://www.mulesoft.org/schema/mule/sftp/current/mule-sftp.xsd{os_loc}">
{config_blocks}
</mule>
'''


def write_global_config(
    processes: list[IRProcess],
    out_dir: str | Path,
    registry_path: str | Path | None = None,
    filename: str = "global-config.xml",
) -> Path | None:
    """Aggregate connection overrides from all processes, write global-config.xml. Returns path or None if empty."""
    all_overrides: list[IRConnectionOverride] = []
    seen_ids: set[str] = set()
    for p in processes:
        for co in getattr(p, "connection_overrides", []) or []:
            if co.connection_id and co.connection_id not in seen_ids:
                seen_ids.add(co.connection_id)
                all_overrides.append(co)
    need_os = any_process_uses_doc_cache(processes)
    if not all_overrides and not need_os:
        return None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    content = generate_global_config_xml(all_overrides, registry_path, include_objectstore=need_os)
    path = out_dir / filename
    path.write_text(content, encoding="utf-8")
    return path
