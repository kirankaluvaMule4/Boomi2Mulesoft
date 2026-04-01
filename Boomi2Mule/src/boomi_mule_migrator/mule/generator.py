"""
Mule 4 project generator: RuleResult + IR -> XML files, config.yaml, directory layout.
"""

import re
from pathlib import Path
from typing import Any

from boomi_mule_migrator.ir.model import IRProcess
from boomi_mule_migrator.rules.mapping_engine import RuleResult
from boomi_mule_migrator.mule.documentation import migration_notes_from_ir


def _xml_attr(value: str) -> str:
    return (
        (value or "")
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _mule_var_name(key: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", (key or "prop").strip()) or "prop"
    if s[0].isdigit():
        s = "v_" + s
    return s[:120]


def _dwl_dataprocess_body(op: str, step_name: str) -> str:
    op = (op or "").lower()
    if op == "split":
        hint = "Split documents (Boomi) — use batch:job, <foreach>, or parse with read()/readUrl() by format."
    elif op == "combine":
        hint = "Combine documents (Boomi) — use flatten, join, or write() to aggregate before next step."
    elif op == "replace":
        hint = "Search/replace (Boomi) — use replace() / regex in DataWeave on payload as String or Binary."
    else:
        hint = "Data process step (Boomi) — refine mapping from processtype in IR."
    return (
        "%dw 2.0\noutput application/java\n---\n"
        f"/* {hint} */\n"
        "payload"
    )


def _dwl_cache_body(cfg: dict) -> str:
    op = (cfg or {}).get("op", "")
    cid = (cfg or {}).get("docCache", "")
    return (
        "%dw 2.0\noutput application/java\n---\n"
        f'/* Boomi document cache: op={op!r} docCache={cid!r} — use Object Store v2 (os:*) or cache scope */\n'
        "payload"
    )


def _flow_steps_recursive(flow_def: dict) -> list[dict]:
    """All Mule step dicts in main steps, error handler, and sub-flows."""
    out: list[dict] = []
    for s in flow_def.get("steps", []) or []:
        out.append(s)
    for s in flow_def.get("error_handler_steps", []) or []:
        out.append(s)
    for sf in flow_def.get("subflows", []) or []:
        for s in sf.get("steps", []) or []:
            out.append(s)
    return out


def _flow_needs_objectstore(flow_def: dict) -> bool:
    for s in _flow_steps_recursive(flow_def):
        t = (s.get("type") or "").lower()
        if t.startswith("objectstore_"):
            return True
    return False


def _os_key_expr(cache_id: str) -> str:
    """DataWeave fragment for Boomi doc cache id (safe inside #[...] in XML attribute)."""
    safe = re.sub(r'[^a-zA-Z0-9-]', "-", (cache_id or "cache").strip())[:120] or "cache"
    return f'#["boomi-doc-" ++ "{safe}"]'


class MuleGenerator:
    """Generate Mule 4 project from IR and deterministic rule result."""

    def __init__(
        self,
        base_path: str = "src/main/mule",
        resources_path: str = "src/main/resources",
    ) -> None:
        self.base_path = base_path
        self.resources_path = resources_path

    def generate(
        self,
        process: IRProcess,
        rule_result: RuleResult,
        out_dir: str | Path,
        include_docs: bool = True,
        write_config: bool = True,
    ) -> list[Path]:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        mule_dir = out_dir / self.base_path
        mule_dir.mkdir(parents=True, exist_ok=True)
        res_dir = out_dir / self.resources_path
        res_dir.mkdir(parents=True, exist_ok=True)
        generated: list[Path] = []

        for i, flow_def in enumerate(rule_result.flows):
            flow_name = flow_def.get("name", f"flow-{i}")
            xml_content = self._flow_to_xml(flow_def, rule_result, process)
            xml_path = mule_dir / f"{flow_name}.xml"
            xml_path.write_text(xml_content, encoding="utf-8")
            generated.append(xml_path)

        if write_config and (rule_result.config_entries or rule_result.global_properties):
            config_content = self._config_to_yaml(rule_result)
            config_path = res_dir / "config.yaml"
            config_path.write_text(config_content, encoding="utf-8")
            generated.append(config_path)

        for j, stub in enumerate(rule_result.dwl_stubs):
            snip = stub.get("dwl_snippet", "")
            if snip:
                dwl_path = res_dir / "dwl" / f"map-{stub.get('step_id', j)}.dwl"
                dwl_path.parent.mkdir(parents=True, exist_ok=True)
                dwl_path.write_text(snip, encoding="utf-8")
                generated.append(dwl_path)

        if include_docs:
            docs_dir = out_dir / "docs"
            docs_dir.mkdir(parents=True, exist_ok=True)
            notes = migration_notes_from_ir(process)
            notes_path = docs_dir / "migration-notes.md"
            notes_path.write_text(notes, encoding="utf-8")
            generated.append(notes_path)

        return generated

    def _flow_to_xml(self, flow_def: dict, rule_result: RuleResult, process: IRProcess | None = None) -> str:
        name = flow_def.get("name", "main-flow")
        step_id_to_dwl: dict[str, str] = {}
        for stub in rule_result.dwl_stubs:
            sid = stub.get("step_id", "")
            if sid and stub.get("dwl_snippet"):
                step_id_to_dwl[sid] = stub["dwl_snippet"]
        steps_xml: list[str] = []
        # Trigger (Section 7): prepend scheduler when process is schedule-triggered
        if process and getattr(process, "trigger", None) and process.trigger.trigger_type == "schedule":
            steps_xml.append('<scheduler:scheduler doc:name="Schedule"><scheduler:scheduling-strategy><scheduler:cron expression="${env.CRON_EXPRESSION:-0 0 0 * * ?}"/></scheduler:scheduling-strategy></scheduler:scheduler>')
        for s in flow_def.get("steps", []):
            steps_xml.append(self._step_to_xml(s, step_id_to_dwl))
        steps_str = "\n  ".join(steps_xml)
        err_steps = flow_def.get("error_handler_steps") or []
        if err_steps:
            err_xml = "\n    ".join(self._step_to_xml(s, step_id_to_dwl) for s in err_steps)
            flow_body = f"""  <try doc:name="Try">
  {steps_str}
    <error-handler>
      <on-error-continue enableNotifications="true" logException="true">
    {err_xml}
      </on-error-continue>
    </error-handler>
  </try>"""
        else:
            flow_body = steps_str

        sub_blocks: list[str] = []
        for sf in flow_def.get("subflows", []) or []:
            sname = _xml_attr(sf.get("name", "sub-flow"))
            s_steps = "\n  ".join(self._step_to_xml(s, step_id_to_dwl) for s in sf.get("steps", []) or [])
            sub_blocks.append(f'  <sub-flow name="{sname}">\n  {s_steps}\n  </sub-flow>')

        uses_os = _flow_needs_objectstore(flow_def)
        os_ns = ""
        os_xsd = ""
        if uses_os:
            os_ns = '\n      xmlns:objectstore="http://www.mulesoft.org/schema/mule/objectstore"'
            os_xsd = (
                "\n        http://www.mulesoft.org/schema/mule/objectstore "
                "http://www.mulesoft.org/schema/mule/objectstore/current/mule-objectstore.xsd"
            )

        sub_xml = ("\n\n" + "\n\n".join(sub_blocks)) if sub_blocks else ""

        return f'''<?xml version="1.0" encoding="UTF-8"?>
<mule xmlns="http://www.mulesoft.org/schema/mule/core"
      xmlns:http="http://www.mulesoft.org/schema/mule/http"
      xmlns:ee="http://www.mulesoft.org/schema/mule/ee/core"
      xmlns:db="http://www.mulesoft.org/schema/mule/db"
      xmlns:smtp="http://www.mulesoft.org/schema/mule/smtp"
      xmlns:sftp="http://www.mulesoft.org/schema/mule/sftp"
      xmlns:scheduler="http://www.mulesoft.org/schema/mule/scheduler"
      xmlns:doc="http://www.mulesoft.org/schema/mule/documentation"
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"{os_ns}
      xsi:schemaLocation="
        http://www.mulesoft.org/schema/mule/core http://www.mulesoft.org/schema/mule/core/current/mule.xsd
        http://www.mulesoft.org/schema/mule/http http://www.mulesoft.org/schema/mule/http/current/mule-http.xsd
        http://www.mulesoft.org/schema/mule/ee/core http://www.mulesoft.org/schema/mule/ee/core/current/mule-ee.xsd
        http://www.mulesoft.org/schema/mule/db http://www.mulesoft.org/schema/mule/db/current/mule-db.xsd
        http://www.mulesoft.org/schema/mule/smtp http://www.mulesoft.org/schema/mule/smtp/current/mule-smtp.xsd
        http://www.mulesoft.org/schema/mule/sftp http://www.mulesoft.org/schema/mule/sftp/current/mule-sftp.xsd
        http://www.mulesoft.org/schema/mule/scheduler http://www.mulesoft.org/schema/mule/scheduler/current/mule-scheduler.xsd
        http://www.mulesoft.org/schema/mule/documentation http://www.mulesoft.org/schema/mule/documentation/current/mule-documentation.xsd{os_xsd}">
  <flow name="{name}">
  {flow_body}
  </flow>{sub_xml}
</mule>
'''

    def _step_to_xml(self, step: dict, step_id_to_dwl: dict[str, str] | None = None) -> str:
        step_id_to_dwl = step_id_to_dwl or {}
        stype = step.get("type", "")
        if stype == "http_listener":
            path = step.get("path", "/api")
            return f'<http:listener config-ref="{step.get("config_ref", "http-config")}" path="{path}"/>'
        if stype == "http_request":
            cfg = step.get("config_ref", "http-config")
            method = step.get("method", "GET")
            if step.get("use_dynamic_path"):
                fb = (step.get("path_fallback") or "/invoke").replace("\\", "\\\\").replace("'", "\\'")
                path_attr = f"#[vars.dynamicdocument_DDP_ResourcePath default '{fb}']"
                hdr = ""
                if step.get("headers_from_vars"):
                    hdr = (
                        "  <http:headers><![CDATA[#[{\n"
                        '  "Authorization": vars.process_DPP_JwtToken default vars.dynamicdocument_Authorization default "",\n'
                        '  "Content-Type": "application/json",\n'
                        '  "Accept": "application/json"\n'
                        "}]]]></http:headers>"
                    )
                return (
                    f'<http:request config-ref="{cfg}" path="{path_attr}" method="{method}">\n{hdr}\n</http:request>'
                )
            path = step.get("path", "")
            if path:
                return f'<http:request config-ref="{cfg}" path="{_xml_attr(path)}" method="{method}"/>'
            url = step.get("url", "/")
            return f'<http:request config-ref="{cfg}" url="{_xml_attr(url)}" method="{method}"/>'
        if stype == "db_select":
            return f'<db:select config-ref="{step.get("config_ref", "db-config")}"/>'
        if stype == "db_insert":
            return f'<db:insert config-ref="{step.get("config_ref", "db-config")}"/>'
        if stype == "mail_send":
            return f'<smtp:send config-ref="{step.get("config_ref", "smtp-config")}"/>'
        if stype == "sftp_write":
            cfg = step.get("config_ref", "sftp-config")
            dn = _xml_attr(step.get("name", "SFTP"))
            if step.get("use_dynamic_path"):
                path_expr = (
                    "#[((vars.connector_sftp_remoteDirectory default \"\") as String) ++ \"/\" ++ "
                    "((vars.connector_sftp_filename default \"export.dat\") as String)]"
                )
                return f'<sftp:write config-ref="{cfg}" path="{path_expr}" doc:name="{dn}"/>'
            p = _xml_attr(step.get("path", "/out/file"))
            return f'<sftp:write config-ref="{cfg}" path="{p}" doc:name="{dn}"/>'
        if stype == "loop_scope_placeholder":
            dn = _xml_attr(step.get("doc_name", "Boomi-loop"))
            rs = (step.get("resume_shape") or "").replace("'", "")[:120]
            return (
                f'<!-- Boomi loop: execution returns to shape "{_xml_attr(rs)}" — use until-successful, while, or sub-flow -->\n'
                f'  <logger level="WARN" doc:name="{dn}" message="#[\'Boomi loop back to shape: {rs}\']"/>'
            )
        if stype == "set_properties_vars":
            docn = _xml_attr((step.get("name") or "SetProperties").replace(" ", "-"))
            props = step.get("properties") or []
            if not props:
                return (
                    f'<!-- Boomi Set Properties: no fields parsed -->\n'
                    f'  <logger level="DEBUG" doc:name="{docn}" message="#[\'No document properties in IR\']"/>'
                )
            parts: list[str] = [
                f'<ee:transform doc:name="{docn}">',
                "    <ee:variables>",
            ]
            for p in props:
                pid = (p.get("propertyId") or p.get("name") or "prop").strip()
                label = (p.get("name") or pid)[:200]
                vn = _mule_var_name(pid)
                dwl = (
                    "%dw 2.0\noutput application/java\n---\n"
                    f'/* Boomi propertyId={pid!r} label={label!r} — bind from payload, attributes, or p("...") */\n'
                    "null"
                )
                parts.append(f'      <ee:set-variable variableName="{vn}"><![CDATA[{dwl}]]></ee:set-variable>')
            parts.append("    </ee:variables>")
            parts.append("  </ee:transform>")
            return "\n  ".join(parts)
        if stype == "dataprocess_transform":
            docn = _xml_attr((step.get("name") or "DataProcess").replace(" ", "-"))
            op = (step.get("config") or {}).get("op", "")
            dwl = _dwl_dataprocess_body(str(op), step.get("name", ""))
            return (
                f'<ee:transform doc:name="{docn}">\n'
                f"    <ee:message>\n"
                f"      <ee:set-payload><![CDATA[{dwl}]]></ee:set-payload>\n"
                f"    </ee:message>\n"
                f"  </ee:transform>"
            )
        if stype == "cache_dataprocess":
            docn = _xml_attr((step.get("name") or "DocCache").replace(" ", "-"))
            dwl = _dwl_cache_body(step.get("config") or {})
            return (
                f'<ee:transform doc:name="{docn}">\n'
                f"    <ee:message>\n"
                f"      <ee:set-payload><![CDATA[{dwl}]]></ee:set-payload>\n"
                f"    </ee:message>\n"
                f"  </ee:transform>"
            )
        if stype == "scatter_gather":
            dn = _xml_attr((step.get("name") or "ScatterGather").replace(" ", "-"))
            lanes = step.get("lanes") or []
            try:
                mc = str(max(1, len(lanes)))
            except TypeError:
                mc = "1"
            routes = []
            for ln in lanes:
                lname = _xml_attr(str(ln))
                routes.append(f"    <route>\n      <flow-ref name=\"{lname}\"/>\n    </route>")
            routes_s = "\n".join(routes)
            return (
                f'<scatter-gather doc:name="{dn}" maxConcurrency="{mc}">\n'
                f"{routes_s}\n"
                f"  </scatter-gather>"
            )
        if stype == "objectstore_retrieve":
            cref = _xml_attr(step.get("config_ref", "boomiDocCache"))
            kex = _os_key_expr(str(step.get("cache_key", "cache")))
            dn = _xml_attr((step.get("name") or "OS-retrieve").replace(" ", "-"))
            return (
                f"<!-- Boomi doc cache retrieve — refine key/correlation to match Boomi cache semantics -->\n"
                f'  <objectstore:retrieve config-ref="{cref}" key="{kex}" doc:name="{dn}"/>'
            )
        if stype == "objectstore_store":
            cref = _xml_attr(step.get("config_ref", "boomiDocCache"))
            kex = _os_key_expr(str(step.get("cache_key", "cache")))
            dn = _xml_attr((step.get("name") or "OS-store").replace(" ", "-"))
            return (
                f'  <objectstore:store config-ref="{cref}" key="{kex}" '
                f'value="#[payload]" doc:name="{dn}"/>'
            )
        if stype == "objectstore_remove":
            cref = _xml_attr(step.get("config_ref", "boomiDocCache"))
            kex = _os_key_expr(str(step.get("cache_key", "cache")))
            dn = _xml_attr((step.get("name") or "OS-remove").replace(" ", "-"))
            return f'  <objectstore:remove config-ref="{cref}" key="{kex}" doc:name="{dn}"/>'
        if stype == "objectstore_clear":
            cref = _xml_attr(step.get("config_ref", "boomiDocCache"))
            dn = _xml_attr((step.get("name") or "OS-clear").replace(" ", "-"))
            return f'  <objectstore:clear config-ref="{cref}" doc:name="{dn}"/>'
        if stype == "branch_scaffold":
            dn = _xml_attr(step.get("doc_name", "Branch"))
            nb_raw = str(step.get("num_branches", "?"))
            if nb_raw.isdigit():
                val_expr = f"#[{nb_raw}]"
                return (
                    f'<!-- Boomi Branch numBranches={nb_raw} — following steps serialize outgoing paths; refactor to sub-flows / scatter-gather -->\n'
                    f'  <set-variable variableName="boomiBranchCount" value="{val_expr}" doc:name="{dn}-count"/>'
                )
            return (
                f'<!-- Boomi Branch numBranches={_xml_attr(nb_raw)} — following steps serialize outgoing paths -->\n'
                f'  <logger level="INFO" doc:name="{dn}-count" message="#[\'Boomi branch count (see comment)\']"/>'
            )
        if stype == "notify_log":
            dn = _xml_attr(step.get("doc_name", "Notify"))
            return f'<logger level="INFO" doc:name="{dn}" message="#[\'boomi.notify\']"/>'
        if stype == "palette_logger":
            dn = _xml_attr(step.get("doc_name", "Boomi-palette"))
            msg = _xml_attr(step.get("message", ""))
            return f'<logger level="INFO" doc:name="{dn}" message="{msg}"/>'
        if stype == "choice_placeholder":
            dn = _xml_attr(step.get("name", "Decision"))
            comp = _xml_attr(step.get("comparison", ""))
            return f'''<choice doc:name="{dn}">
    <when expression="#[true]">
      <logger level="INFO" message="Boomi decision ({comp}) TRUE branch — replace with real condition"/>
    </when>
    <otherwise>
      <logger level="INFO" message="Boomi decision ({comp}) FALSE branch — replace with real condition"/>
    </otherwise>
  </choice>'''
        if stype == "foreach_placeholder":
            dn = _xml_attr(step.get("name", "ForEach"))
            return f'''<foreach doc:name="{dn}" collection="#[payload]">
    <logger level="DEBUG" message="For-each iteration (set collection expression from Boomi Flow Control)"/>
  </foreach>'''
        if stype == "flow_ref":
            target = step.get("target", "subflow")
            return f'<flow-ref name="{target}" doc:name="Call {target}"/>'
        if stype == "transform" or step.get("map_id") or step.get("script_id"):
            doc_name = step.get("name", "Transform").replace(" ", "-")
            sid = step.get("step_id", "")
            dwl = step_id_to_dwl.get(sid) or "%dw 2.0\noutput application/json\n---\npayload"
            return f'<ee:transform doc:name="{doc_name}">\n    <ee:message>\n      <ee:set-payload><![CDATA[{dwl}]]></ee:set-payload>\n    </ee:message>\n  </ee:transform>'
        return f'<!-- Step: {step.get("name", stype)} -->'

    def _config_to_yaml(self, rule_result: RuleResult) -> str:
        lines = ["# Generated from Boomi global properties", ""]
        for k, v in rule_result.config_entries.get("properties", rule_result.global_properties).items():
            lines.append(f"{k}: {v!r}")
        return "\n".join(lines)


def generate_mule_project(
    process: IRProcess,
    rule_result: RuleResult,
    out_dir: str | Path,
    base_path: str = "src/main/mule",
    resources_path: str = "src/main/resources",
) -> list[Path]:
    """Convenience: generate Mule project files."""
    gen = MuleGenerator(base_path=base_path, resources_path=resources_path)
    return gen.generate(process, rule_result, out_dir)
