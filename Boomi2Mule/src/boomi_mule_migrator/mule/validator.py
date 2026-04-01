"""
Deterministic validation of generated Mule 4 project. Pure Python; no LLM.
"""

from pathlib import Path
from typing import Any


def validate_mule_xml(content: str) -> dict[str, Any]:
    """Check Mule XML for basic well-formedness and expected elements."""
    issues: list[dict[str, str]] = []
    if '<?xml' not in content[:100]:
        issues.append({"check": "xml_declaration", "passed": False, "message": "Missing XML declaration"})
    if "<flow " not in content and "<flow\n" not in content:
        issues.append({"check": "flow_element", "passed": False, "message": "No flow element found"})
    if "http://www.mulesoft.org/schema/mule" not in content:
        issues.append({"check": "mule_namespace", "passed": False, "message": "Mule namespace not found"})
    try:
        import xml.etree.ElementTree as ET
        ET.fromstring(content)
    except Exception as e:
        issues.append({"check": "well_formed", "passed": False, "message": str(e)})
    if not issues:
        issues.append({"check": "overall", "passed": True, "message": "XML validation passed"})
    return {"issues": issues, "passed": all(i.get("passed", True) for i in issues)}


def validate_dwl(content: str) -> dict[str, Any]:
    """Check DWL snippet for expected header."""
    issues: list[dict[str, str]] = []
    if "%dw 2.0" not in content and "dw 2.0" not in content:
        issues.append({"check": "dw_version", "passed": False, "message": "Missing %dw 2.0 header"})
    if "output " not in content:
        issues.append({"check": "output_directive", "passed": False, "message": "Missing output directive"})
    if not issues:
        issues.append({"check": "overall", "passed": True, "message": "DWL validation passed"})
    return {"issues": issues, "passed": all(i.get("passed", True) for i in issues)}


def _is_mule_flow_xml(path: Path, content: str) -> bool:
    """Maven pom.xml and other non-Mule XML must not be validated as Mule flows."""
    name = path.name.lower()
    if name == "pom.xml":
        return False
    if name == "global-config.xml":
        return False
    head = content[:800].lstrip()
    if head.startswith("<project ") and "maven.apache.org/POM" in content[:2000]:
        return False
    if "http://www.mulesoft.org/schema/mule" not in content:
        return False
    if "<flow " not in content and "<flow\n" not in content:
        return False
    return True


def validate_project_dir(out_dir: Path) -> dict[str, Any]:
    """Run all deterministic validations on generated project."""
    out_dir = Path(out_dir)
    results: dict[str, Any] = {"files": [], "errors": []}
    for xml_path in out_dir.rglob("*.xml"):
        try:
            content = xml_path.read_text(encoding="utf-8")
            if not _is_mule_flow_xml(xml_path, content):
                continue
            r = validate_mule_xml(content)
            results["files"].append({"path": str(xml_path), "validation": r})
            if not r.get("passed"):
                results["errors"].extend(r.get("issues", []))
        except Exception as e:
            results["errors"].append({"path": str(xml_path), "message": str(e)})
    for dwl_path in out_dir.rglob("*.dwl"):
        try:
            content = dwl_path.read_text(encoding="utf-8")
            r = validate_dwl(content)
            results["files"].append({"path": str(dwl_path), "validation": r})
            if not r.get("passed"):
                results["errors"].extend(r.get("issues", []))
        except Exception as e:
            results["errors"].append({"path": str(dwl_path), "message": str(e)})
    results["passed"] = len(results["errors"]) == 0
    return results
