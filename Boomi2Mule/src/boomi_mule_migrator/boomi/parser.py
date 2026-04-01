"""
Boomi export parser: ZIP/XML/JSON -> Intermediate Representation (IR).
Supports real Boomi Component XML (shapes, connectoraction, documentproperties, etc.).
"""

import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from boomi_mule_migrator.ir.model import (
    IRProcess,
    IRFlow,
    IRSubFlow,
    IRStep,
    IRConnector,
    IRMap,
    IRScript,
    IRGlobalProperty,
    IRSchedule,
    IRTrigger,
    IRConnectionOverride,
    ConnectorType,
)

# Boomi Platform API namespace (Component, bns:object, processOverrides)
BOOMI_NS = "http://api.platform.boomi.com/"


def _safe_text(el: ET.Element | None, default: str = "") -> str:
    if el is None:
        return default
    return (el.text or "").strip() or default


def _local_tag(el: ET.Element) -> str:
    """Return local name without namespace."""
    if el.tag and "}" in el.tag:
        return el.tag.split("}", 1)[1]
    return el.tag or ""


def _find(el: ET.Element, path: str) -> ET.Element | None:
    """Find first child/descendant; path uses local names only (e.g. 'object/process')."""
    parts = path.split("/")
    current: ET.Element | None = el
    for part in parts:
        if current is None:
            return None
        for c in current:
            if _local_tag(c) == part:
                current = c
                break
        else:
            current = None
    return current


def _findall(el: ET.Element, tag_local: str) -> list[ET.Element]:
    """Find all descendants with given local tag."""
    return [c for c in el.iter() if _local_tag(c) == tag_local]


def _parse_connector_type(conn_type: str) -> ConnectorType:
    c = (conn_type or "").lower()
    if "http" in c:
        return ConnectorType.HTTP
    if "database" in c or "db" in c:
        return ConnectorType.DATABASE
    if "salesforce" in c:
        return ConnectorType.SALESFORCE
    if "mail" in c or "email" in c or "smtp" in c:
        return ConnectorType.MAIL
    if "wss" in c or "websocket" in c:
        return ConnectorType.WSS
    if "jms" in c:
        return ConnectorType.JMS
    if "sftp" in c:
        return ConnectorType.SFTP
    return ConnectorType.CUSTOM


def _looks_like_boomi_process_xml(content: str) -> bool:
    """Detect Boomi Component process XML regardless of file name (.xml or .txt)."""
    if not content or len(content) < 50:
        return False
    head = content[:8000]
    if "<Component" in head and 'type="process"' in head.replace("'", '"'):
        return True
    if "shapetype=" in head and ("<process" in head or "<bns:object" in head or "api.platform.boomi.com" in head):
        return True
    return False


def _sorted_dragpoints(shape_el: ET.Element) -> list[ET.Element]:
    """Deterministic edge order: Try/default, true, false, numbered branches, then Catch/error."""
    dps_el = _find(shape_el, "dragpoints")
    dps: list[ET.Element] = []
    if dps_el is not None:
        for c in dps_el:
            if _local_tag(c) == "dragpoint":
                dps.append(c)
    else:
        for c in shape_el:
            if _local_tag(c) == "dragpoint":
                dps.append(c)

    def sort_key(dp: ET.Element) -> tuple:
        ident = (dp.get("identifier") or "").lower()
        text = (dp.get("text") or "").lower()
        if ident == "default" or text == "try":
            return (0, 0, ident)
        if ident == "true":
            return (1, 0, ident)
        if ident == "false":
            return (2, 0, ident)
        if ident.isdigit():
            return (3, int(ident), ident)
        if ident == "error" or text == "catch":
            return (9, 0, ident)
        return (4, 0, ident)

    return sorted(dps, key=sort_key)


def _try_dragpoint_target(shape_el: ET.Element) -> str | None:
    for dp in _sorted_dragpoints(shape_el):
        ident = (dp.get("identifier") or "").lower()
        text = (dp.get("text") or "").lower()
        to = (dp.get("toShape") or "").strip()
        if not to or to == "unset":
            continue
        if ident == "error" or text == "catch":
            continue
        if ident == "default" or text == "try":
            return to
    for dp in _sorted_dragpoints(shape_el):
        ident = (dp.get("identifier") or "").lower()
        text = (dp.get("text") or "").lower()
        to = (dp.get("toShape") or "").strip()
        if not to or to == "unset":
            continue
        if ident == "error" or text == "catch":
            continue
        return to
    return None


def _catch_dragpoint_target(shape_el: ET.Element) -> str | None:
    for dp in _sorted_dragpoints(shape_el):
        ident = (dp.get("identifier") or "").lower()
        text = (dp.get("text") or "").lower()
        to = (dp.get("toShape") or "").strip()
        if ident == "error" or text == "catch":
            return to if to and to != "unset" else None
    return None


def _outgoing_targets(shape_el: ET.Element) -> list[str]:
    out: list[str] = []
    for dp in _sorted_dragpoints(shape_el):
        to = (dp.get("toShape") or "").strip()
        if to and to != "unset":
            out.append(to)
    return out


class BoomiParser:
    """Parse Boomi export (ZIP or directory) into IR."""

    def __init__(self) -> None:
        self._processes: list[IRProcess] = []

    def parse_path(self, path: str | Path) -> list[IRProcess]:
        path = Path(path)
        if path.suffix.lower() == ".zip":
            return self._parse_zip(path)
        if path.is_dir():
            return self._parse_directory(path)
        if path.suffix.lower() in (".xml", ".json"):
            return [self._parse_single_file(path)]
        raise ValueError(f"Unsupported input: {path}")

    def _parse_zip(self, zip_path: Path) -> list[IRProcess]:
        processes: list[IRProcess] = []
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if not name.lower().endswith((".xml", ".txt")):
                    continue
                try:
                    with zf.open(name) as f:
                        content = f.read().decode("utf-8", errors="replace")
                except OSError:
                    continue
                if not _looks_like_boomi_process_xml(content):
                    continue
                try:
                    root = ET.fromstring(content)
                except ET.ParseError:
                    continue
                ir = self._xml_to_ir(root, source_file=name)
                if ir:
                    processes.append(ir)
            for name in zf.namelist():
                if not name.lower().endswith(".json"):
                    continue
                if "process" not in name.lower():
                    continue
                try:
                    with zf.open(name) as f:
                        data = json.load(f)
                    ir = self._json_to_ir(data, source_file=name)
                    if ir:
                        processes.append(ir)
                except (OSError, json.JSONDecodeError):
                    continue
        return processes if processes else [self._default_ir(str(zip_path.stem))]

    def _parse_directory(self, dir_path: Path) -> list[IRProcess]:
        processes: list[IRProcess] = []
        seen_paths: set[str] = set()
        for f in sorted(dir_path.rglob("*")):
            if not f.is_file():
                continue
            if f.suffix.lower() not in (".xml", ".txt"):
                continue
            try:
                content = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if not _looks_like_boomi_process_xml(content):
                continue
            key = str(f.resolve())
            if key in seen_paths:
                continue
            seen_paths.add(key)
            try:
                root = ET.fromstring(content)
            except ET.ParseError:
                continue
            ir = self._xml_to_ir(root, source_file=str(f))
            if ir:
                processes.append(ir)
        for f in dir_path.rglob("*.json"):
            if "process" not in f.name.lower():
                continue
            try:
                data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
                ir = self._json_to_ir(data, source_file=str(f))
                if ir:
                    processes.append(ir)
            except (OSError, json.JSONDecodeError):
                continue
        return processes if processes else [self._default_ir(dir_path.name)]

    def _parse_single_file(self, file_path: Path) -> IRProcess:
        if file_path.suffix.lower() == ".xml":
            root = ET.parse(file_path).getroot()
            ir = self._xml_to_ir(root, source_file=str(file_path))
        else:
            data = json.loads(file_path.read_text(encoding="utf-8", errors="replace"))
            ir = self._json_to_ir(data, source_file=str(file_path))
        return ir or self._default_ir(file_path.stem)

    def _xml_to_ir(self, root: ET.Element, source_file: str = "") -> IRProcess | None:
        # Real Boomi export: <Component type="process"> with <bns:object><process><shapes>
        if _local_tag(root) == "Component" and (root.get("type") or "").lower() == "process":
            return self._parse_boomi_component(root, source_file)

        # Legacy/simple format: <Process> or root with Step elements
        process_el = root.find(".//Process") or root
        pid = process_el.get("id") or process_el.get("processId") or "process-1"
        pname = _safe_text(process_el.find("name")) or _safe_text(process_el.find("processName")) or pid

        steps: list[IRStep] = []
        for step_el in process_el.findall(".//Step") or process_el.findall(".//step") or []:
            step = self._xml_step_to_ir(step_el)
            if step:
                steps.append(step)

        flow = IRFlow(id="flow-1", name=pname, steps=steps, raw={})
        global_props: list[IRGlobalProperty] = []
        for gp in process_el.findall(".//GlobalProperty") or process_el.findall(".//globalProperty") or []:
            k = gp.get("key") or _safe_text(gp.find("key"))
            v = _safe_text(gp.find("value")) or gp.get("value", "")
            if k:
                global_props.append(IRGlobalProperty(key=k, value=v, raw={}))

        schedules: list[IRSchedule] = []
        for sched in process_el.findall(".//Schedule") or process_el.findall(".//schedule") or []:
            sid = sched.get("id") or "schedule-1"
            cron = _safe_text(sched.find("cronExpression")) or _safe_text(sched.find("cron")) or ""
            schedules.append(IRSchedule(id=sid, cron_expression=cron, raw={}))

        return IRProcess(
            id=pid,
            name=pname,
            flows=[flow],
            global_properties=global_props,
            schedules=schedules,
            raw={"source": source_file},
        )

    def _parse_boomi_component(self, component_el: ET.Element, source_file: str = "") -> IRProcess | None:
        """Parse real Boomi Component XML: shapes, dragpoints, connectoraction, documentproperties."""
        pid = component_el.get("componentId") or component_el.get("id") or "process-1"
        pname = component_el.get("name") or pid

        obj_el = _find(component_el, "object")
        if obj_el is None:
            for child in component_el:
                if _local_tag(child) == "object":
                    obj_el = child
                    break
        process_el = _find(obj_el, "process") if obj_el else None
        if obj_el and process_el is None:
            for child in obj_el:
                if _local_tag(child) == "process":
                    process_el = child
                    break
        if process_el is None:
            return None

        shapes_el = _find(process_el, "shapes")
        shapes: dict[str, ET.Element] = {}
        if shapes_el:
            for shape in shapes_el:
                if _local_tag(shape) == "shape":
                    name = shape.get("name") or shape.get("id") or ""
                    if name:
                        shapes[name] = shape

        # Trigger (Section 7): start shape configuration
        trigger: IRTrigger | None = None
        start_shape = next((s for s in shapes.values() if s.get("shapetype") == "start"), None)
        if start_shape:
            cfg = _find(start_shape, "configuration")
            if cfg is not None:
                conn_in_start = _find(cfg, "connectoraction")
                if conn_in_start is None:
                    for c in cfg:
                        if _local_tag(c) == "connectoraction":
                            conn_in_start = c
                            break
                if conn_in_start is not None:
                    action = (conn_in_start.get("actionType") or "").lower()
                    ctype = conn_in_start.get("connectorType") or ""
                    if action == "listen":
                        trigger = IRTrigger(trigger_type="listener", connector_type=ctype, action_type="Listen", raw={})
                    else:
                        trigger = IRTrigger(trigger_type="manual", connector_type=ctype, action_type=action or "manual", raw={})
                else:
                    if _find(cfg, "noaction") is not None:
                        trigger = IRTrigger(trigger_type="schedule", raw={})
                    else:
                        trigger = IRTrigger(trigger_type="manual", raw={})

        # Graph walk: DFS; multi-outgoing Branch → parallel lanes (sub-flows); catcherrors Try/Catch; cycles → loop_marker
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", (pname or "process").lower()).strip("-")[:80] or "process"
        start_name = next((n for n, s in shapes.items() if (s.get("shapetype") or "").lower() == "start"), None)
        steps: list[IRStep] = []
        subflows: list[IRSubFlow] = []
        if start_name:
            steps, subflows = self._walk_from_node(shapes, start_name, mode="main", process_slug=slug)

        error_handler_steps: list[IRStep] = []
        error_subflows: list[IRSubFlow] = []
        ce_shape = next(
            (s for s in shapes.values() if (s.get("shapetype") or "").lower() == "catcherrors"),
            None,
        )
        if ce_shape is not None:
            catch_to = _catch_dragpoint_target(ce_shape)
            if catch_to:
                eh_slug = f"{slug}-eh"
                error_handler_steps, error_subflows = self._walk_from_node(
                    shapes, catch_to, mode="error", process_slug=slug, lane_prefix=eh_slug
                )

        flow = IRFlow(
            id="flow-1",
            name=pname,
            steps=steps,
            error_handler_steps=error_handler_steps,
            subflows=subflows + error_subflows,
            raw={},
        )
        global_props = self._extract_boomi_global_properties(component_el, process_el, shapes)
        connection_overrides = self._extract_connection_overrides(component_el)
        return IRProcess(
            id=pid,
            name=pname,
            flows=[flow],
            global_properties=global_props,
            schedules=[],
            trigger=trigger,
            connection_overrides=connection_overrides,
            raw={"source": source_file},
        )

    def _walk_from_node(
        self,
        shapes: dict[str, ET.Element],
        start_n: str,
        mode: str,
        process_slug: str,
        lane_prefix: str | None = None,
    ) -> tuple[list[IRStep], list[IRSubFlow]]:
        """DFS from start; forbidden sibling branch entries are not traversed from other lanes."""
        return self._walk_graph(
            shapes, start_n, mode, frozenset(), process_slug, lane_prefix=lane_prefix
        )

    def _walk_graph(
        self,
        shapes: dict[str, ET.Element],
        start_n: str,
        mode: str,
        forbidden: frozenset[str],
        process_slug: str,
        lane_prefix: str | None = None,
    ) -> tuple[list[IRStep], list[IRSubFlow]]:
        """
        mode 'main' / 'error' controls catcherrors edge. forbidden blocks other Branch lane entry
        shapes so each parallel lane is a disjoint DFS from its dragpoint target.
        """
        steps: list[IRStep] = []
        subflows: list[IRSubFlow] = []
        prefix = lane_prefix if lane_prefix is not None else process_slug
        path_stack: set[str] = set()

        def visit(n: str) -> None:
            if not n or n == "unset" or n not in shapes:
                return
            if n in forbidden:
                return
            if n in path_stack:
                steps.append(
                    IRStep(
                        id=f"loop-back-{n}",
                        step_type="loop_marker",
                        name="Boomi graph loop (pagination or merge)",
                        config={"resumeShape": n},
                        raw={},
                    )
                )
                return
            path_stack.add(n)
            try:
                sh = shapes[n]
                st = (sh.get("shapetype") or "").lower()
                if st == "catcherrors":
                    if mode == "main":
                        t = _try_dragpoint_target(sh)
                        if t:
                            visit(t)
                    else:
                        t = _catch_dragpoint_target(sh)
                        if t:
                            visit(t)
                    return
                if st == "stop":
                    return
                if st == "branch":
                    targets = _outgoing_targets(sh)
                    # Boomi Branch fires all paths in parallel, but 2-way shapes are often
                    # try/side-path or post-decision routing — keep linear merge + scaffold.
                    if len(targets) > 2:
                        lane_names: list[str] = []
                        for i, tgt in enumerate(targets):
                            sib_forbid = set(forbidden) | (set(targets) - {tgt})
                            lane_name = f"{prefix}-br-{n}-lane-{i + 1}".lower()
                            lane_steps, lane_subs = self._walk_graph(
                                shapes, tgt, mode, frozenset(sib_forbid), process_slug, lane_prefix=prefix
                            )
                            subflows.extend(lane_subs)
                            subflows.append(IRSubFlow(name=lane_name, steps=lane_steps))
                            lane_names.append(lane_name)
                        steps.append(
                            IRStep(
                                id=f"parallel-{n}",
                                step_type="branch_parallel",
                                name=f"Parallel branch ({len(targets)} lanes @ {n})",
                                config={"branchShape": n, "lane_subflows": lane_names},
                                raw={},
                            )
                        )
                        return
                    if len(targets) == 1:
                        for to in targets:
                            visit(to)
                        return
                    if len(targets) == 2:
                        br_step = self._boomi_shape_to_step(sh, n, len(steps))
                        if br_step:
                            steps.append(br_step)
                        for to in targets:
                            visit(to)
                        return
                    return
                if st != "start":
                    step = self._boomi_shape_to_step(sh, n, len(steps))
                    if step:
                        steps.append(step)
                for to in _outgoing_targets(sh):
                    visit(to)
            finally:
                path_stack.discard(n)

        visit(start_n)
        return steps, subflows

    def _boomi_shape_to_step(self, shape_el: ET.Element, shape_name: str, index: int) -> IRStep | None:
        stype = (shape_el.get("shapetype") or "").lower()
        cfg_el = _find(shape_el, "configuration")
        if cfg_el is None:
            for c in shape_el:
                if _local_tag(c) == "configuration":
                    cfg_el = c
                    break
        if cfg_el is None:
            cfg_el = shape_el

        if stype == "connectoraction":
            conn_el = _find(cfg_el, "connectoraction")
            if conn_el is None:
                for c in cfg_el:
                    if _local_tag(c) == "connectoraction":
                        conn_el = c
                        break
            if conn_el is not None:
                ctype = conn_el.get("connectorType") or "custom"
                action = conn_el.get("actionType") or "Send"
                conn_id = conn_el.get("connectionId") or conn_el.get("operationId") or shape_name
                return IRStep(
                    id=shape_name,
                    step_type="connector",
                    name=(shape_el.get("userlabel") or "").strip() or f"{ctype} {action}",
                    connector=IRConnector(
                        id=conn_id,
                        type=_parse_connector_type(ctype),
                        direction="outbound",
                        config={
                            "actionType": action,
                            "connectorType": ctype,
                            "connectionId": conn_el.get("connectionId") or "",
                            "operationId": conn_el.get("operationId") or "",
                        },
                        raw={},
                    ),
                    raw={},
                )

        if stype == "documentproperties":
            # Document properties (e.g. Mail - Subject, To, From) -> set-variable or transform config
            docprops = _findall(cfg_el, "documentproperty")
            props_list: list[dict[str, str]] = []
            for dp in docprops:
                prop_id = dp.get("propertyId") or dp.get("name") or ""
                name_attr = dp.get("name") or prop_id
                if prop_id or name_attr:
                    props_list.append({"propertyId": prop_id, "name": name_attr})
            return IRStep(
                id=shape_name,
                step_type="set_property",
                name="Document properties",
                config={"documentproperties": props_list},
                raw={},
            )

        if stype == "dataprocess":
            dataproc = _find(cfg_el, "dataprocess")
            if dataproc is None:
                for c in cfg_el:
                    if _local_tag(c) == "dataprocess":
                        dataproc = c
                        break
            if dataproc is not None:
                step_el = _find(dataproc, "step")
                if step_el is not None:
                    script_el = _find(step_el, "dataprocessscript")
                    if script_el is not None:
                        script_body = _find(script_el, "script")
                        content = _safe_text(script_body) if script_body is not None else ""
                        return IRStep(
                            id=shape_name,
                            step_type="script",
                            name=step_el.get("name") or "Custom Script",
                            script_ref=IRScript(
                                id=shape_name + "-script",
                                language=script_el.get("language", "groovy"),
                                content=content[:8000] or "# groovy script",
                                context="dataprocess",
                                raw={},
                            ),
                            config={"processtype": step_el.get("processtype") or ""},
                            raw={},
                        )
                    xslt_el = _find(step_el, "dataprocessxslt")
                    xslt_name = ""
                    if xslt_el is not None:
                        stylesheet_el = _find(xslt_el, "stylesheet")
                        if stylesheet_el is not None:
                            xslt_name = _safe_text(stylesheet_el) or xslt_el.get("stylesheet") or ""
                        else:
                            xslt_name = xslt_el.get("stylesheet") or ""
                    if xslt_name or xslt_el is not None:
                        return IRStep(
                            id=shape_name,
                            step_type="transform",
                            name=xslt_name or "XSLT Transformation",
                            config={"xslt": xslt_name, "processtype": step_el.get("processtype") or ""},
                            script_ref=IRScript(
                                id=shape_name + "-xslt",
                                language="xslt",
                                content=f"XSLT: {xslt_name}",
                                context="dataprocess",
                                raw={},
                            ),
                            raw={},
                        )
                    if _find(step_el, "documentsplit") is not None:
                        return IRStep(
                            id=shape_name,
                            step_type="transform",
                            name=step_el.get("name") or "Split Documents",
                            config={"op": "split", "processtype": step_el.get("processtype") or ""},
                            raw={},
                        )
                    if _find(step_el, "dataprocesscombine") is not None:
                        return IRStep(
                            id=shape_name,
                            step_type="transform",
                            name=step_el.get("name") or "Combine Documents",
                            config={"op": "combine", "processtype": step_el.get("processtype") or ""},
                            raw={},
                        )
                    if _find(step_el, "dataprocessreplace") is not None:
                        return IRStep(
                            id=shape_name,
                            step_type="transform",
                            name=step_el.get("name") or "Search/Replace",
                            config={"op": "replace", "processtype": step_el.get("processtype") or ""},
                            raw={},
                        )

        if stype == "processroute":
            prc = _find(cfg_el, "processroutecall")
            if prc is None:
                for c in cfg_el:
                    if _local_tag(c) == "processroutecall":
                        prc = c
                        break
            target_name = ""
            if prc is not None:
                target_name = prc.get("processRouteName") or ""
                for rp in _findall(prc, "routeParameter"):
                    for sp in _findall(rp, "staticparameter"):
                        val = sp.get("staticproperty") or _safe_text(sp)
                        if val and (not target_name or target_name == "Common Process Route"):
                            target_name = val
                            break
            return IRStep(
                id=shape_name,
                step_type="processroute",
                name=target_name or "Subprocess",
                config={"processRouteName": target_name},
                subprocess_target=target_name or None,
                raw={},
            )

        if stype == "message":
            msg_el = _find(cfg_el, "message")
            if msg_el is None:
                for c in cfg_el:
                    if _local_tag(c) == "message":
                        msg_el = c
                        break
            if msg_el is not None:
                msg_txt_el = _find(msg_el, "msgTxt")
                template = _safe_text(msg_txt_el) if msg_txt_el else ""
                if not template and msg_el is not None:
                    for c in msg_el:
                        if _local_tag(c) == "msgTxt":
                            template = _safe_text(c)
                            break
                # Build a simple map: template placeholders {0},{1} -> payload fields
                placeholders = re.findall(r"\{(\d+)\}", template)
                mappings = [{"source": f"param_{i}", "target": f"placeholder_{i}"} for i in placeholders]
                return IRStep(
                    id=shape_name,
                    step_type="map",
                    name="Build message",
                    map_ref=IRMap(
                        id=shape_name,
                        mappings=mappings,
                        is_simple=False,
                        raw={"messageTemplate": template[:500]},
                    ),
                    config={"messageTemplate": template[:500]},
                    raw={},
                )

        if stype == "map":
            map_el = _find(cfg_el, "map")
            mid = map_el.get("mapId") if map_el is not None else ""
            return IRStep(
                id=shape_name,
                step_type="map",
                name="Boomi Map",
                map_ref=IRMap(
                    id=mid or shape_name,
                    mappings=[],
                    is_simple=False,
                    raw={"mapId": mid},
                ),
                config={"mapId": mid},
                raw={},
            )

        if stype == "notify":
            return IRStep(
                id=shape_name,
                step_type="notify",
                name="Notify",
                config={"level": "INFO"},
                raw={},
            )

        if stype == "decision":
            dec_el = _find(cfg_el, "decision")
            comp = dec_el.get("comparison") if dec_el is not None else ""
            return IRStep(
                id=shape_name,
                step_type="decision",
                name="Decision",
                config={"comparison": comp},
                raw={},
            )

        if stype == "branch":
            br = _find(cfg_el, "branch")
            nb = br.get("numBranches") if br is not None else ""
            return IRStep(
                id=shape_name,
                step_type="branch",
                name=f"Branch ({nb} paths)" if nb else "Branch",
                config={"numBranches": nb},
                raw={},
            )

        if stype == "flowcontrol":
            fc = _find(cfg_el, "flowcontrol")
            return IRStep(
                id=shape_name,
                step_type="foreach",
                name="Flow control (for-each)",
                config={
                    "chunks": fc.get("chunks") if fc is not None else "",
                    "chunkStyle": fc.get("chunkStyle") if fc is not None else "",
                },
                raw={},
            )

        if stype == "doccacheretrieve":
            dcr = _find(cfg_el, "doccacheretrieve")
            did = dcr.get("docCache") if dcr is not None else ""
            return IRStep(
                id=shape_name,
                step_type="cache_op",
                name="Document cache retrieve",
                config={"op": "retrieve", "docCache": did},
                raw={},
            )

        if stype == "doccacheload":
            dcl = _find(cfg_el, "doccacheload")
            did = dcl.get("docCache") if dcl is not None else ""
            return IRStep(
                id=shape_name,
                step_type="cache_op",
                name="Document cache load",
                config={"op": "load", "docCache": did},
                raw={},
            )

        if stype == "doccacheremove":
            dcr = _find(cfg_el, "doccacheremove")
            did = dcr.get("docCache") if dcr is not None else ""
            all_docs = (dcr.get("removeAllDocuments") or "").lower() == "true" if dcr is not None else False
            return IRStep(
                id=shape_name,
                step_type="cache_op",
                name="Document cache remove",
                config={"op": "remove", "docCache": did, "removeAllDocuments": all_docs},
                raw={},
            )

        return IRStep(id=shape_name, step_type=stype or "unknown", name=shape_name, raw={})

    def _extract_boomi_global_properties(
        self, component_el: ET.Element, process_el: ET.Element, shapes: dict[str, ET.Element]
    ) -> list[IRGlobalProperty]:
        props: list[IRGlobalProperty] = []
        seen: set[str] = set()
        for shape_el in shapes.values():
            cfg = _find(shape_el, "configuration")
            if cfg is None:
                continue
            for dp in _findall(cfg, "documentproperty"):
                prop_id = dp.get("propertyId") or ""
                if not prop_id or prop_id in seen:
                    continue
                seen.add(prop_id)
                # Default value from first source
                default = dp.get("defaultValue") or ""
                for pv in _findall(dp, "parametervalue"):
                    for static in _findall(pv, "staticparameter"):
                        static_prop = static.get("staticproperty") or _safe_text(static)
                        if static_prop:
                            default = static_prop
                            break
                if prop_id.startswith("process."):
                    key = prop_id.replace("process.", "")
                    props.append(IRGlobalProperty(key=key, value=default, raw={}))
        for ov in _findall(component_el, "OverrideableDefinedProcessPropertyValue"):
            name = ov.get("name")
            if name and name not in seen:
                seen.add(name)
                props.append(IRGlobalProperty(key=name, value="", raw={}))
        return props

    def _extract_connection_overrides(self, component_el: ET.Element) -> list[IRConnectionOverride]:
        """Extract ConnectionOverride entries (Section 3) for global config."""
        overrides: list[IRConnectionOverride] = []
        for co in _findall(component_el, "ConnectionOverride"):
            cid = co.get("id") or ""
            fields: list[dict[str, str]] = []
            for f in _findall(co, "field"):
                fields.append({
                    "id": f.get("id") or "",
                    "label": f.get("label") or "",
                    "xpath": f.get("xpath") or "",
                })
            connector_type = "http"
            for od in _findall(component_el, "objectDefinition"):
                if od.get("connectionId") == cid:
                    connector_type = od.get("connectorType") or "http"
                    break
            if connector_type == "http":
                for conn in _findall(component_el, "connectoraction"):
                    if conn.get("connectionId") == cid:
                        connector_type = conn.get("connectorType") or "http"
                        break
            overrides.append(IRConnectionOverride(
                connection_id=cid,
                connector_type=connector_type,
                fields=fields,
                raw={},
            ))
        return overrides

    def _xml_step_to_ir(self, step_el: ET.Element) -> IRStep | None:
        sid = step_el.get("id") or step_el.get("stepId") or "step-" + str(hash(step_el))
        name = _safe_text(step_el.find("name")) or step_el.get("name", sid)
        step_type = "connector"
        connector = None
        map_ref = None
        script_ref = None

        conn_el = step_el.find(".//Connector") or step_el.find(".//connector")
        if conn_el is not None:
            ctype = _safe_text(conn_el.find("type")) or conn_el.get("type", "http")
            connector = IRConnector(
                id=conn_el.get("id", "conn-1"),
                type=_parse_connector_type(ctype),
                direction=conn_el.get("direction", "outbound"),
                config={
                    "url": _safe_text(conn_el.find("url")),
                    "path": _safe_text(conn_el.find("path")),
                    "method": _safe_text(conn_el.find("method"), "GET"),
                },
                raw={},
            )

        map_el = step_el.find(".//Map") or step_el.find(".//map")
        if map_el is not None:
            step_type = "map"
            mappings = []
            for m in map_el.findall(".//Mapping") or map_el.findall(".//mapping") or []:
                src = _safe_text(m.find("source")) or m.get("source", "")
                tgt = _safe_text(m.find("target")) or m.get("target", "")
                expr = _safe_text(m.find("expression")) or m.get("expression", "")
                if src or tgt:
                    mappings.append({"source": src, "target": tgt, "expression": expr})
            is_simple = len(mappings) <= 20 and not any(m.get("expression") for m in mappings)
            map_ref = IRMap(
                id=map_el.get("id", "map-1"),
                mappings=mappings,
                is_simple=is_simple,
                raw={},
            )

        script_el = step_el.find(".//Script") or step_el.find(".//script") or step_el.find(".//Formula")
        if script_el is not None:
            step_type = "script"
            script_ref = IRScript(
                id=script_el.get("id", "script-1"),
                language=script_el.get("language", "groovy"),
                content=_safe_text(script_el) or _safe_text(script_el.find("content")) or "",
                context=name,
                raw={},
            )

        return IRStep(
            id=sid,
            step_type=step_type,
            name=name,
            connector=connector,
            map_ref=map_ref,
            script_ref=script_ref,
            raw={},
        )

    def _json_to_ir(self, data: dict, source_file: str = "") -> IRProcess | None:
        pid = data.get("id") or data.get("processId") or "process-1"
        pname = data.get("name") or data.get("processName") or pid
        steps: list[IRStep] = []
        for i, s in enumerate(data.get("steps", data.get("Steps", []))):
            step = self._json_step_to_ir(s, index=i)
            if step:
                steps.append(step)
        flow = IRFlow(id="flow-1", name=pname, steps=steps, raw={})
        global_props = [
            IRGlobalProperty(key=gp.get("key", ""), value=gp.get("value", ""), raw=gp)
            for gp in data.get("globalProperties", data.get("GlobalProperties", []))
            if gp.get("key")
        ]
        schedules = [
            IRSchedule(
                id=s.get("id", f"sched-{i}"),
                cron_expression=s.get("cronExpression", s.get("cron", "")),
                raw=s,
            )
            for i, s in enumerate(data.get("schedules", data.get("Schedules", [])))
        ]
        return IRProcess(
            id=pid,
            name=pname,
            flows=[flow],
            global_properties=global_props,
            schedules=schedules,
            trigger=None,
            connection_overrides=[],
            raw={"source": source_file},
        )

    def _json_step_to_ir(self, s: dict, index: int = 0) -> IRStep | None:
        sid = s.get("id") or s.get("stepId") or f"step-{index}"
        name = s.get("name", sid)
        step_type = s.get("stepType", s.get("type", "connector"))
        connector = None
        if "connector" in s or "Connector" in s:
            c = s.get("connector") or s.get("Connector") or {}
            connector = IRConnector(
                id=c.get("id", "conn-1"),
                type=_parse_connector_type(c.get("type", "http")),
                direction=c.get("direction", "outbound"),
                config=c.get("config", c),
                raw=c,
            )
        map_ref = None
        if "map" in s or "Map" in s:
            m = s.get("map") or s.get("Map") or {}
            mappings = m.get("mappings", m.get("Mappings", []))
            if isinstance(mappings, list):
                mappings = [x if isinstance(x, dict) else {"source": str(x), "target": str(x)} for x in mappings]
            else:
                mappings = []
            map_ref = IRMap(
                id=m.get("id", "map-1"),
                mappings=mappings,
                is_simple=len(mappings) <= 20 and not any(x.get("expression") for x in mappings),
                raw=m,
            )
        script_ref = None
        if "script" in s or "Script" in s or "formula" in s:
            sc = s.get("script") or s.get("Script") or s.get("formula") or {}
            content = sc.get("content", sc.get("Content", "")) if isinstance(sc, dict) else str(sc)
            script_ref = IRScript(
                id=sc.get("id", "script-1") if isinstance(sc, dict) else "script-1",
                language=sc.get("language", "groovy") if isinstance(sc, dict) else "groovy",
                content=content,
                context=name,
                raw=sc if isinstance(sc, dict) else {},
            )
        return IRStep(
            id=sid,
            step_type=step_type,
            name=name,
            connector=connector,
            map_ref=map_ref,
            script_ref=script_ref,
            config=s.get("config", {}),
            raw=s,
        )

    def _default_ir(self, name: str) -> IRProcess:
        return IRProcess(
            id="process-1",
            name=name,
            flows=[IRFlow(id="flow-1", name=name, steps=[], raw={})],
            global_properties=[],
            schedules=[],
            trigger=None,
            connection_overrides=[],
            raw={"source": "default"},
        )


def parse_boomi_export(path: str | Path) -> list[IRProcess]:
    """Convenience: parse Boomi export and return list of IR processes."""
    parser = BoomiParser()
    return parser.parse_path(path)
