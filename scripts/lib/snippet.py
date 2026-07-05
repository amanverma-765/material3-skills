"""Produce a usage snippet for a component.

Preference order:
1. A real, maintained @sample function body (accurate, compiles) — best.
2. A synthesized call from the signature's REQUIRED params — approximate, a
   starting point the agent adapts. Clearly labelled as such.

Experimental components are wrapped with the @OptIn they require.
"""

import re

from matrix import CELLS


def _split_params(param_str):
    parts, depth, buf, prev = [], 0, "", ""
    for ch in param_str:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            # A '>' that is part of a lambda arrow '->' is NOT a closing bracket.
            if not (ch == ">" and prev == "-"):
                depth -= 1
        if ch == "," and depth == 0:
            parts.append(buf.strip())
            buf = ""
        else:
            buf += ch
        prev = ch
    if buf.strip():
        parts.append(buf.strip())
    return parts


def _placeholder(name, typ):
    t = typ.rstrip("?")
    if "->" in t:
        # lambda param
        if name.lower() in ("content", "label", "text", "title", "icon"):
            return None  # handled as trailing lambda
        return f"{name} = {{}}"
    if t == "String":
        return f'{name} = "{name.capitalize()}"'
    if t in ("Boolean",):
        return f"{name} = true"
    if t in ("Int", "Long", "Float", "Double"):
        return f"{name} = 0"
    if t == "Modifier":
        return f"{name} = Modifier"
    return f"{name} = /* {t} */"


def synthesize(component_name, signature):
    """Best-effort call from a pretty signature; returns (code, approximate=True)."""
    m = re.match(r"^\w+\((.*)\)(?::.*)?$", signature)
    inner = m.group(1) if m else ""
    params = _split_params(inner)
    required = []
    trailing_lambda = None
    for p in params:
        if "=" in p:  # has default -> optional, skip
            continue
        pm = re.match(r"(\w+):\s*(.+)$", p)
        if not pm:
            continue
        name, typ = pm.group(1), pm.group(2).strip()
        if "->" in typ and name.lower() in ("content", "label", "text", "title"):
            trailing_lambda = name
            continue
        ph = _placeholder(name, typ)
        if ph:
            required.append(ph)
    args = ", ".join(required)
    body = '{ Text("Label") }' if trailing_lambda else ""
    call = f"{component_name}({args})"
    if body:
        call += " " + body
    return call, True


def _optin(record):
    annos = set()
    for cell in CELLS:
        for a in record["experimental_by_channel"][cell]:
            annos.add(a)
    return sorted(annos)


def build(record, real_sample=None):
    """Return {code, source, optin}. source in {'@sample','synthesized'}."""
    optin = _optin(record)
    if real_sample:
        return {"code": real_sample, "source": "@sample", "optin": optin}
    sig = record["signatures"][0] if record["signatures"] else record["name"] + "()"
    code, _ = synthesize(record["name"], sig)
    return {"code": code, "source": "synthesized", "optin": optin}
