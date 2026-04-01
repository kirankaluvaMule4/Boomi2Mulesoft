"""
Deterministic Boomi/Groovy formula and script → DataWeave 2.x / MEL.
Pure Python; no LLM. Uses pattern mapping and template rules.
"""

import re
from typing import Any

# Boomi/Groovy common function/style → DataWeave 2.x equivalent
BOOMI_TO_DWL_FUNCTIONS: dict[str, str] = {
    "toUpperCase": "upper",
    "toLowerCase": "lower",
    "trim": "trim",
    "substring": "substring",
    "split": "splitBy",
    "join": "++",  # DWL uses ++ for concat; join is joinBy
    "length": "size",
    "isEmpty": "isEmpty",
    "isEmpty()": "isEmpty()",
    "contains": "contains",
    "replace": "replace",
    "replaceAll": "replace",
    "matches": "matches",
    "indexOf": "indexOf",
    "startsWith": "startsWith",
    "endsWith": "endsWith",
    "toString": "write",
    "parseInt": "read",
    "parseDouble": "read",
    "abs": "abs",
    "round": "round",
    "ceil": "ceil",
    "floor": "floor",
    "default": "default",
    "null": "null",
    "upper": "upper",
    "lower": "lower",
}

def boomi_expression_to_dwl(expression: str, context_var: str = "payload") -> str:
    """
    Convert a Boomi-style expression string to DataWeave 2.x.
    Deterministic: string replacement and known function mapping.
    """
    if not expression or not isinstance(expression, str):
        return "null"
    expr = expression.strip()
    if not expr:
        return "null"

    # Use $ or payload as context
    expr = _normalize_context(expr, context_var)

    # Map common Boomi/Groovy method calls to DWL
    for boomi_fn, dwl_fn in BOOMI_TO_DWL_FUNCTIONS.items():
        # e.g. .toUpperCase() -> upper(...)
        pattern = r"\.\s*" + re.escape(boomi_fn) + r"\s*\(\s*\)"
        if re.search(pattern, expr):
            expr = re.sub(pattern, f" | {dwl_fn}()", expr)
        # With args: .substring(0, 5) -> substring(..., 0, 5)
        pattern_args = r"\.\s*" + re.escape(boomi_fn) + r"\s*\(([^)]*)\)"
        if boomi_fn != dwl_fn and re.search(pattern_args, expr):
            expr = re.sub(pattern_args, r" | " + dwl_fn + r"(\1)", expr)

    # String concatenation: + " " +  ->  ++ " " ++
    expr = re.sub(r'\s+\+\s+"([^"]*)"\s+\+', r' ++ "\1" ++ ', expr)
    expr = re.sub(r"\s+\+\s+", " ++ ", expr)

    # .size() / .length() -> size()
    expr = re.sub(r"\.(?:size|length)\s*\(\s*\)", " | size()", expr)

    # Ternary: a ? b : c  ->  if (a) b else c
    ternary = re.match(r"^(.+?)\s*\?\s*(.+?)\s*:\s*(.+)$", expr, re.DOTALL)
    if ternary:
        cond, then_val, else_val = ternary.groups()
        return f"if ({cond}) {then_val} else {else_val}"

    # Null coalesce: a ?: b  or  a != null ? a : b
    expr = re.sub(r"(\w+)\s*\?\:\s*(\w+)", r"(\1 default \2)", expr)

    return expr.strip() or "null"


def _normalize_context(expr: str, context_var: str) -> str:
    """Replace $ or $.'field' with context_var."""
    # $.field -> payload.field
    expr = re.sub(r"\$\s*\.\s*", context_var + ".", expr)
    # $ -> payload
    expr = re.sub(r"(?<!\w)\$(?!\w)", context_var, expr)
    return expr


def script_to_dwl(script_content: str, language: str = "groovy") -> str:
    """
    Convert Boomi script (Groovy/formula) to a DWL snippet deterministically.
    For unknown patterns, wrap original in a comment and return pass-through.
    """
    if not script_content or not script_content.strip():
        return "%dw 2.0\noutput application/json\n---\npayload"

    content = script_content.strip()
    lines = ["%dw 2.0", "output application/json", "---"]

    # Simple return statement: return x.y  -> payload.x.y
    m = re.match(r"^\s*return\s+(.+?)\s*;?\s*$", content, re.DOTALL)
    if m:
        rhs = boomi_expression_to_dwl(m.group(1).strip(), "payload")
        lines.append(rhs)
        return "\n".join(lines)

    # Single expression (no return)
    if not re.search(r"[\{\};]", content) and len(content) < 200:
        dwl_expr = boomi_expression_to_dwl(content, "payload")
        lines.append(dwl_expr)
        return "\n".join(lines)

    # Multi-line or complex: preserve script as DWL block comment + pass-through payload
    excerpt = content[:1200].replace("*/", "* /")
    lines.append("/* Migrated from Boomi " + language + " — replace with DataWeave or Java module:")
    lines.append(excerpt)
    lines.append("*/")
    lines.append("payload")
    return "\n".join(lines)


