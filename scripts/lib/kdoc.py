"""Extract KDoc for a specific composable from its source .kt file.

Signature files carry no doc comments, so rich docs (summary, @param, @sample,
m3.material.io links) come from source. Source isn't published per-version, so
this reflects HEAD — the description is stable even when a signature evolves;
the version-accurate signature always comes from the api file, not here.
"""

import re


def _find_funs(text, name):
    """All indices of a `fun <name>(` declaration, incl. generics + receiver.

    Matches `fun Name(`, `fun <T> Name(`, and extension forms
    `fun Receiver.Name(` / `fun <T> Scope<T>.Name(`.
    """
    pat = (r"\bfun\s+(?:<[^>]*>\s*)?"          # optional type params
           r"(?:[\w.]+(?:<[^>]*>)?\.)?"        # optional receiver
           + re.escape(name) + r"\s*(?:<[^>]*>\s*)?\(")
    return [m.start() for m in re.finditer(pat, text)]


def _preceding_kdoc(text, fun_index):
    """The `/** ... */` block that precedes a fun (skipping annotations)."""
    head = text[:fun_index]
    close = head.rfind("*/")
    if close == -1:
        return None
    open_ = head.rfind("/**", 0, close)
    if open_ == -1:
        return None
    # Between */ and the fun there should only be annotations / modifiers / space.
    # Annotations may carry nested parens (@Deprecated(ReplaceWith("New(x)"))),
    # so strip them with a balanced scan, not a regex.
    between = _strip_annotations(head[close + 2:])
    stripped = re.sub(r"\b(public|internal|expect|actual|inline|fun)\b", "", between)
    if stripped.strip():
        return None
    return text[open_:close + 2]


def _strip_annotations(text):
    """Remove @Anno and @Anno(...balanced...) spans entirely."""
    out = []
    i, n = 0, len(text)
    while i < n:
        if text[i] == "@":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "._:"):
                j += 1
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
            out.append(text[i])
            i += 1
    return "".join(out)


def _clean_lines(block):
    lines = block.splitlines()
    out = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("/**"):
            s = s[3:]
        if s.endswith("*/"):
            s = s[:-2]
        s = re.sub(r"^\s*\*\s?", "", s)
        out.append(s)
    return out


def extract(source_text, name):
    """Return {description, params, samples, links} for a composable, or None.

    A component may have several overloads; some (often deprecated) lack a doc
    comment. Try each declaration and keep the first that yields real KDoc.
    """
    block = None
    for idx in _find_funs(source_text, name):
        candidate = _preceding_kdoc(source_text, idx)
        if candidate:
            block = candidate
            break
    if not block:
        return None
    lines = _clean_lines(block)

    description, params, samples, links, sees = [], {}, [], [], []
    cur_param = None
    for ln in lines:
        pm = re.match(r"@param(?:\s+\[.*?\])?\s+(\w+)\s+(.*)", ln)
        sm = re.match(r"@sample\s+([\w.]+)", ln)
        seem = re.match(r"@see\s+(.*)", ln)
        if pm:
            cur_param = pm.group(1)
            params[cur_param] = pm.group(2).strip()
        elif sm:
            samples.append(sm.group(1))
            cur_param = None
        elif seem:
            sees.append(seem.group(1).strip())
            cur_param = None
        elif ln.startswith("@"):
            cur_param = None  # ignore other tags
        elif cur_param is not None:
            if ln.strip():
                params[cur_param] += " " + ln.strip()
        else:
            description.append(ln)

    for url in re.findall(r"\((https?://[^)]+)\)", block):
        if url not in links:
            links.append(url)

    desc = "\n".join(description).strip()
    desc = re.sub(r"\n{3,}", "\n\n", desc)
    return {
        "description": desc,
        "params": params,
        "samples": samples,
        "links": links,
        "see": sees,
    }
