"""CMP <-> Jetpack Compose version mapping (context for `resolve`).

Source: JetBrains "Compose compatibility and versioning" doc. The table maps a
Compose Multiplatform version to the underlying Jetpack Compose (ui/foundation)
version. NOTE: Material 3 has its OWN version line (1.3/1.4/1.5) distinct from
compose-ui (1.7/1.8/1.11), so this table is contextual, not a material3 map.
The authoritative CMP Material 3 surface is the JetBrains fork's api files,
which `refresh` diffs directly — this module only enriches `resolve` output.
"""

import re

DOC_URL = (
    "https://raw.githubusercontent.com/JetBrains/kotlin-multiplatform-dev-docs"
    "/master/topics/compose/compose-compatibility-and-versioning.md"
)

_ROW = re.compile(
    r"^\|\s*(?:\[)?(\d+\.\d+\.\d+[^\]\s|]*)(?:\])?[^|]*\|\s*"
    r"([\d.][\w.\-]*)\s*\|"
)


def parse_table(md_text):
    """Return list of {cmp, jetpack} rows, newest first (as in the doc)."""
    rows = []
    for line in md_text.splitlines():
        m = _ROW.match(line.strip())
        if m:
            rows.append({"cmp": m.group(1), "jetpack": m.group(2)})
    return rows


def _ver_tuple(v):
    nums = re.findall(r"\d+", v)
    return tuple(int(n) for n in nums[:3])


def jetpack_for_cmp(rows, cmp_version):
    """Best-match Jetpack Compose version for a given CMP version.

    Exact match if present, else the newest table entry <= the requested CMP
    version (versions are backward-compatible within a line).
    """
    if not rows:
        return None
    for r in rows:
        if r["cmp"] == cmp_version:
            return r["jetpack"]
    want = _ver_tuple(cmp_version)
    candidates = [r for r in rows if _ver_tuple(r["cmp"]) <= want]
    if not candidates:
        return None
    best = max(candidates, key=lambda r: _ver_tuple(r["cmp"]))
    return best["jetpack"]
