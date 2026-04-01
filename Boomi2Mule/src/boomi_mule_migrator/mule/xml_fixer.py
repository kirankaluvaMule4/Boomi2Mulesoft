"""
Deterministic Mule XML fixer: runs when validation reports issues (no LLM).
Best-effort repairs for common generator glitches; re-validate after apply.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def fix_mule_flow_xml(content: str) -> tuple[str, list[str]]:
    """Return (possibly updated content, list of fix descriptions)."""
    fixes: list[str] = []
    text = content or ""
    if not text.strip():
        return text, ["empty_input"]

    if not text.lstrip().startswith("<?xml"):
        text = '<?xml version="1.0" encoding="UTF-8"?>\n' + text.lstrip()
        fixes.append("prepended_xml_declaration")

    # Remove NUL / control chars that break parsers
    cleaned = "".join(c for c in text if ord(c) >= 32 or c in "\n\r\t")
    if cleaned != text:
        text = cleaned
        fixes.append("stripped_control_characters")

    # Normalize line endings
    unified = text.replace("\r\n", "\n").replace("\r", "\n")
    if unified != text:
        text = unified
        fixes.append("normalized_newlines")

    try:
        ET.fromstring(text)
        return text, fixes
    except ET.ParseError:
        pass

    # Unescape common double-escaped sequences in attributes (best effort)
    text2 = re.sub(r"&amp;amp;", "&amp;", text)
    text2 = re.sub(r"&amp;lt;", "&lt;", text2)
    text2 = re.sub(r"&amp;gt;", "&gt;", text2)
    if text2 != text:
        text = text2
        fixes.append("normalized_double_escapes")
        try:
            ET.fromstring(text)
            return text, fixes
        except ET.ParseError:
            pass

    fixes.append("parse_still_failing_manual_review")
    return text, fixes


def fix_flow_xml_files_in_project(out_dir: str | Path) -> dict[str, Any]:
    """
    Attempt to fix only flow-like Mule XML under out_dir (skip pom / global-config).
    Returns summary for CLI logging.
    """
    out_dir = Path(out_dir)
    touched: list[dict[str, Any]] = []
    for path in sorted(out_dir.rglob("*.xml")):
        name = path.name.lower()
        if name in ("pom.xml", "global-config.xml"):
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "http://www.mulesoft.org/schema/mule" not in raw:
            continue
        if "<flow " not in raw and "<flow\n" not in raw:
            continue
        new_raw, fixes = fix_mule_flow_xml(raw)
        if new_raw != raw:
            path.write_text(new_raw, encoding="utf-8")
            touched.append({"path": str(path), "fixes": fixes})
    return {"files_updated": len(touched), "details": touched}
