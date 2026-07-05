"""Parser for androidx `signature-format 4.0` API files.

These files are the authoritative, machine-readable public API surface — the
same format is emitted by androidx AND the JetBrains CMP fork, which is what
makes an Android-vs-CMP diff possible.

What we extract:
- Composables: public `@Composable` functions. In this format they are `public
  static` methods living inside `<File>Kt` classes (e.g. `Button` in `ButtonKt`).
  Each composable has TWO rows: a clean `@KotlinOnly` signature (named/`optional`
  params — the one humans write) and a desugared `@BytecodeOnly` twin (Composer/
  int noise). We keep KotlinOnly and drop BytecodeOnly.
- Experimental / deprecated status, from method annotations.
- The containing `*Kt` class, which maps 1:1 to the source file (`ButtonKt` ->
  `Button.kt`) for later KDoc/@sample lookup.
- Public class/object/enum names, so `component` can surface related `*Defaults`
  and param types.
"""

import re

_CLASS_RE = re.compile(
    r"^\s*(?:@[\w.]+(?:\([^)]*\))?\s+)*"      # leading annotations
    r"(?:public|protected)\s+"
    r"(?:final\s+|abstract\s+|sealed\s+|open\s+|static\s+|fun\s+|data\s+|value\s+)*"
    r"(?:class|interface|enum)\s+"
    r"([A-Za-z_][\w]*)"                        # capture the type name
)
_METHOD_RE = re.compile(r"^\s*method\b(.*)$")


_PRIMITIVES = {
    "boolean": "Boolean", "int": "Int", "long": "Long", "float": "Float",
    "double": "Double", "char": "Char", "byte": "Byte", "short": "Short",
    "void": "Unit", "Integer": "Int",
}


def _split_generics(inner):
    """Split the inside of `<...>` on top-level commas."""
    parts, depth, buf = [], 0, ""
    for ch in inner:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(buf.strip())
            buf = ""
        else:
            buf += ch
    if buf.strip():
        parts.append(buf.strip())
    return parts


def _simplify_type(t):
    """Prettify a signature type into readable Kotlin.

    - drop package prefixes: androidx.compose.ui.Modifier -> Modifier
    - java primitives -> kotlin (boolean -> Boolean)
    - kotlin.jvm.functions.FunctionN<A,..,R> -> (A,..) -> R lambda syntax
    """
    t = t.strip()
    # Older api files (pre KotlinOnly-split) carry java wildcards + platform
    # types: `? super RowScope`, `kotlin.Unit!` — normalize them away.
    t = t.replace("? super ", "").replace("? extends ", "").rstrip("!")
    nullable = t.endswith("?")
    if nullable:
        t = t[:-1]

    # Function type -> lambda.
    m = re.match(r"^(?:[\w.]*\.)?Function\d+<(.+)>$", t)
    if m:
        args = _split_generics(m.group(1))
        if args:
            ret = _simplify_type(args[-1])
            params = ", ".join(_simplify_type(a) for a in args[:-1])
            rendered = f"({params}) -> {ret}"
            return f"({rendered})?" if nullable else rendered

    # Generic container: simplify base + each type arg.
    m = re.match(r"^([\w.]+)<(.+)>$", t)
    if m:
        base = m.group(1).split(".")[-1]
        base = _PRIMITIVES.get(base, base)
        args = ", ".join(_simplify_type(a) for a in _split_generics(m.group(2)))
        rendered = f"{base}<{args}>"
        return rendered + "?" if nullable else rendered

    simple = re.sub(r"(?:[A-Za-z_]\w*\.)+([A-Za-z_]\w*)", r"\1", t)
    simple = _PRIMITIVES.get(simple, simple)
    return simple + "?" if nullable else simple


def _split_params(param_str):
    """Split a parameter list on top-level commas (respecting <> and () nesting)."""
    parts, depth, buf = [], 0, ""
    for ch in param_str:
        if ch in "<(":
            depth += 1
        elif ch in ">)":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(buf.strip())
            buf = ""
        else:
            buf += ch
    if buf.strip():
        parts.append(buf.strip())
    return parts


def _pretty_param(p):
    """`optional androidx...Modifier modifier` -> `modifier: Modifier = …`."""
    optional = False
    toks = p.split()
    out = []
    for tok in toks:
        if tok == "optional":
            optional = True
            continue
        if tok == "vararg":
            out.append("vararg")
            continue
        out.append(tok)
    if len(out) < 2:
        return _simplify_type(p)  # unnamed / unusual — show as-is
    name = out[-1]
    typ = _simplify_type(" ".join(out[:-1]))
    rendered = f"{name}: {typ}"
    if optional:
        rendered += " = …"
    return rendered


def _pretty_signature(name, head_before_paren, param_str):
    """Reconstruct a readable Kotlin-ish signature for display."""
    params = _split_params(param_str)
    pretty = ", ".join(_pretty_param(p) for p in params if p)
    # Return type: the token just before the method name in the head, unless void.
    ret = ""
    toks = head_before_paren.split()
    if len(toks) >= 2:
        rt = toks[-2]
        if rt not in ("void", name) and not rt.startswith("@") and rt not in (
            "static", "public", "final", "abstract", "inline", "suspend",
        ):
            simple = _simplify_type(rt)
            if simple and simple[0].isupper():
                ret = f": {simple}"
    return f"{name}({pretty}){ret}"


_PLATFORM_SUFFIX = re.compile(
    r"^(.*)_(android|jvm|skiko|desktop|ios|native|uikit|common)$"
)


def _source_file_for(kt_class):
    """Map a `<File>Kt` facade class back to its source filename.

    Kotlin turns dots in a filename into underscores in the facade class, so a
    platform file `AndroidMenu.android.kt` compiles to `AndroidMenu_androidKt`.
    Reverse that so androidMain lookups resolve.
    """
    if not kt_class or not kt_class.endswith("Kt"):
        return None
    base = kt_class[:-2]
    m = _PLATFORM_SUFFIX.match(base)
    if m:
        return f"{m.group(1)}.{m.group(2)}.kt"
    return base + ".kt"


def _strip_annotation_args(text):
    """Remove the argument lists of annotations, keeping the bare @name.

    `@Deprecated(message="use X, or Y") @Composable ... Foo(...)` would
    otherwise make `find("(")` treat the annotation's paren as the parameter
    list and silently drop the composable. Balanced-paren scan.
    # ponytail: parens inside annotation string args count toward balance —
    # a string like message="see :)" would misparse; not observed upstream.
    """
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "@":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "._"):
                j += 1
            out.append(text[i:j])
            if j < n and text[j] == "(":
                depth = 0
                while j < n:
                    if text[j] == "(":
                        depth += 1
                    elif text[j] == ")":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                    j += 1
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _annotations(line_head):
    """All @Annotation tokens appearing before the method name."""
    return re.findall(r"@([\w.]+)", line_head)


def _is_experimental(annos):
    return [a for a in annos if a.split(".")[-1].startswith("Experimental")]


def parse(text):
    """Parse a signature file body into a structured dict."""
    composables = {}
    classes = []
    current_class = None
    depth = 0            # brace depth; used to clear current_class at its close
    class_depth = None   # depth at which current_class was opened

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line:
            continue

        cm = _CLASS_RE.match(line)
        is_class_open = bool(cm and line.rstrip().endswith("{"))
        if is_class_open:
            current_class = cm.group(1)
            class_depth = depth
            classes.append(current_class)

        # Track brace depth so a method after a nested class's close isn't
        # attributed to that inner class.
        depth += line.count("{") - line.count("}")
        if current_class is not None and class_depth is not None \
                and depth <= class_depth:
            current_class = None
            class_depth = None
        if is_class_open:
            continue

        mm = _METHOD_RE.match(line)
        if not mm:
            continue
        # Remove annotation argument lists BEFORE locating the param paren —
        # otherwise @Deprecated("x, y")/@RequiresApi(23) hijack find("(").
        body = _strip_annotation_args(mm.group(1))

        # Only composables are components.
        if "androidx.compose.runtime.Composable" not in body:
            continue
        # Split head (annotations+modifiers+return+name) from the param list.
        paren = body.find("(")
        if paren == -1:
            continue
        head = body[:paren]
        # Match the balanced closing paren of the param list.
        depth = 0
        end = -1
        for i in range(paren, len(body)):
            if body[i] == "(":
                depth += 1
            elif body[i] == ")":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            continue
        param_str = body[paren + 1:end]

        annos = _annotations(head)
        if "BytecodeOnly" in [a.split(".")[-1] for a in annos]:
            continue  # keep only the clean KotlinOnly row

        name = head.split()[-1] if head.split() else None
        if not name or not re.match(r"^[A-Za-z_]\w*$", name):
            continue

        source_file = _source_file_for(current_class)
        kt_class = current_class or ""
        entry = composables.setdefault(
            name,
            {
                "name": name,
                "kind": "component" if name[0].isupper() else "helper",
                "signatures": [],
                "experimental": [],
                "deprecated": False,
                "kt_class": kt_class,
                "source_file": source_file,
                "_overloads": 0,
                "_deprecated_overloads": 0,
            },
        )
        entry["_overloads"] += 1
        sig = _pretty_signature(name, head, param_str)
        if sig not in entry["signatures"]:
            entry["signatures"].append(sig)
        for a in _is_experimental(annos):
            simple = a.split(".")[-1]
            if simple not in entry["experimental"]:
                entry["experimental"].append(simple)
        if any(a.split(".")[-1] == "Deprecated" for a in annos):
            entry["_deprecated_overloads"] += 1

    # A component is "deprecated" only if EVERY overload is deprecated — a single
    # deprecated legacy overload alongside a current one must not scare users off.
    for entry in composables.values():
        n = entry.pop("_overloads")
        dep = entry.pop("_deprecated_overloads")
        entry["deprecated"] = n > 0 and dep == n

    return {"composables": composables, "classes": sorted(set(classes))}


def component_names(parsed):
    """Set of PascalCase component names (excludes camelCase helpers)."""
    return {
        n for n, e in parsed["composables"].items() if e["kind"] == "component"
    }
