"""
Deterministic DataWeave 2.x generator for all Boomi maps (simple and complex).
Pure Python rules; no LLM.
"""

from boomi_mule_migrator.ir.model import IRMap
from boomi_mule_migrator.rules.expression_converter import boomi_expression_to_dwl


def map_to_dwl(m: IRMap, default_input: str = "payload") -> str:
    """
    Generate DataWeave 2.0 script from IR map (simple or complex).
    Handles field mappings and deterministic expression conversion.
    """
    if not m.mappings:
        return _header() + f"\n---\n{default_input}"

    lines = [_header(), "---"]
    entries: list[str] = []
    for x in m.mappings:
        target = x.get("target", "value")
        source = x.get("source", "")
        expression = x.get("expression", "").strip()
        if expression:
            dwl_expr = boomi_expression_to_dwl(expression, default_input)
            entries.append(f"  {_key(target)}: {dwl_expr}")
        elif source:
            # Support nested paths: payload.order.items -> payload.order.items
            if source.startswith("payload.") or source.startswith("$."):
                ref = source if source.startswith("payload") else "payload" + source[1:]
                entries.append(f"  {_key(target)}: {ref}")
            else:
                entries.append(f"  {_key(target)}: {default_input}.{source}")
        else:
            entries.append(f"  {_key(target)}: null")

    if not entries:
        return _header() + f"\n---\n{default_input}"

    body = "{\n" + ",\n".join(entries) + "\n}"
    return _header() + "\n---\n" + body


def _header() -> str:
    return "%dw 2.0\noutput application/json"


def _key(name: str) -> str:
    """Quote key if needed (e.g. reserved or special chars)."""
    if not name or name.replace("_", "").replace(".", "").isalnum():
        return name
    return f'"{name}"'


def map_to_dwl_array(m: IRMap, item_var: str = "item") -> str:
    """Generate DWL for mapping over an array (payload map ...)."""
    if not m.mappings:
        return _header() + f"\n---\npayload"
    single = map_to_dwl(m, default_input=item_var)
    # Replace "---\n" and the body with array map
    parts = single.split("---", 1)
    if len(parts) != 2:
        return single
    header_part = parts[0].strip()
    body_part = parts[1].strip()
    return f"{header_part}\n---\npayload map ({item_var}) -> {body_part}"
