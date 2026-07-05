"""Build the merged component model and the availability matrix.

The four cells that answer the user's core question ("landed in Android but not
CMP yet; stable vs alpha"):

    android_stable  android_preview
    cmp_stable      cmp_preview

For each cell we hold the parsed API of one (platform, channel) file, then for
every component name we record which cells contain it. That single structure
drives census, per-component availability, and the "components land late" delta.
"""

CELLS = ["android_stable", "android_preview", "cmp_stable", "cmp_preview"]


def merge_artifact(art_key, parsed_by_cell):
    """Merge one artifact's four parsed API sets into per-component records.

    parsed_by_cell: {cell_name: parsed_dict_or_None}
    Returns {component_name: record}.
    """
    # Prefer the richest source for the canonical signature/source-file.
    priority = ["android_preview", "android_stable", "cmp_preview", "cmp_stable"]
    names = set()
    for parsed in parsed_by_cell.values():
        if parsed:
            names.update(parsed["composables"].keys())

    out = {}
    for name in names:
        record = {
            "name": name,
            "artifact": art_key,
            "kind": "component",
            "signatures": [],
            "source_file": None,
            "kt_class": None,
            "deprecated": False,
            "availability": {c: False for c in CELLS},
            "experimental_by_channel": {c: [] for c in CELLS},
        }
        for cell, parsed in parsed_by_cell.items():
            if parsed and name in parsed["composables"]:
                record["availability"][cell] = True
                e = parsed["composables"][name]
                record["experimental_by_channel"][cell] = e["experimental"]
        # Signatures are stored PER CHANNEL: a project pinned to stable must
        # see the stable API shape — the preview alpha may have overloads that
        # don't compile there (e.g. Button's `shapes: ButtonShapes`).
        by_channel = {}
        for channel, cells in (("stable", ("android_stable", "cmp_stable")),
                               ("preview", ("android_preview", "cmp_preview"))):
            for cell in cells:
                parsed = parsed_by_cell.get(cell)
                if parsed and name in parsed["composables"]:
                    by_channel[channel] = parsed["composables"][name]["signatures"]
                    break
        record["signatures_by_channel"] = by_channel
        # Canonical fields (incl. deprecation) reflect the newest cell that has
        # the component — deprecation status evolves, so "current" wins.
        for cell in priority:
            parsed = parsed_by_cell.get(cell)
            if parsed and name in parsed["composables"]:
                e = parsed["composables"][name]
                record["kind"] = e["kind"]
                record["signatures"] = e["signatures"]
                record["source_file"] = e["source_file"]
                record["kt_class"] = e["kt_class"]
                record["deprecated"] = e["deprecated"]
                break
        out[name] = record
    return out


def is_experimental(record):
    """True if experimental in any cell where it exists."""
    return any(record["experimental_by_channel"][c] for c in CELLS)


def cmp_gap(record):
    """True if a component is in Android but missing from CMP (stable+preview)."""
    a = record["availability"]
    in_android = a["android_stable"] or a["android_preview"]
    in_cmp = a["cmp_stable"] or a["cmp_preview"]
    return in_android and not in_cmp


def stability_note(record):
    """Human phrase describing where the component stands."""
    a = record["availability"]
    bits = []
    if a["android_stable"]:
        bits.append("Android stable")
    elif a["android_preview"]:
        bits.append("Android preview-only")
    if a["cmp_stable"]:
        bits.append("CMP stable")
    elif a["cmp_preview"]:
        bits.append("CMP preview-only")
    elif a["android_stable"] or a["android_preview"]:
        bits.append("not in CMP yet")
    return "; ".join(bits) if bits else "unknown"


def summary_counts(components):
    comps = [r for r in components.values() if r["kind"] == "component"]
    return {
        "total_components": len(comps),
        "android_stable": sum(r["availability"]["android_stable"] for r in comps),
        "android_preview": sum(r["availability"]["android_preview"] for r in comps),
        "cmp_stable": sum(r["availability"]["cmp_stable"] for r in comps),
        "cmp_preview": sum(r["availability"]["cmp_preview"] for r in comps),
        "cmp_gap": sum(cmp_gap(r) for r in comps),
        "experimental": sum(is_experimental(r) for r in comps),
    }


def _mark(v):
    return "✅" if v else "—"


def render_matrix_md(components, manifest):
    """Render the human-readable census table grouped by artifact."""
    lines = ["# Material 3 component availability matrix", ""]
    if manifest:
        lines.append(f"_Generated {manifest.get('generated_at', '?')} · "
                     "see manifest.json for exact versions._")
        lines.append("")
    counts = summary_counts(components)
    lines += [
        "| metric | count |",
        "|---|---|",
        f"| total components | {counts['total_components']} |",
        f"| in Android (stable) | {counts['android_stable']} |",
        f"| in Android (preview) | {counts['android_preview']} |",
        f"| in CMP (stable) | {counts['cmp_stable']} |",
        f"| in CMP (preview) | {counts['cmp_preview']} |",
        f"| **Android-only (not in CMP yet)** | **{counts['cmp_gap']}** |",
        f"| experimental | {counts['experimental']} |",
        "",
        "Legend: A-stable / A-preview / C-stable / C-dev · ✅ present, — absent · ⚗ experimental",
        "",
        "**C-dev** = present in the JetBrains fork's `jb-main` HEAD — unreleased development",
        "code, weaker than a published alpha. Check `manifest.json`'s `cmp_published_*` for",
        "artifact versions you can actually consume.",
        "",
    ]
    by_art = {}
    for r in components.values():
        if r["kind"] == "component":
            by_art.setdefault(r["artifact"], []).append(r)
    for art in sorted(by_art):
        lines.append(f"## {art}")
        lines.append("")
        lines.append("| component | A-stable | A-preview | C-stable | C-dev | notes |")
        lines.append("|---|:--:|:--:|:--:|:--:|---|")
        for r in sorted(by_art[art], key=lambda x: x["name"]):
            a = r["availability"]
            notes = []
            if is_experimental(r):
                notes.append("⚗ experimental")
            if r["deprecated"]:
                notes.append("deprecated")
            if cmp_gap(r):
                notes.append("Android-only")
            lines.append(
                f"| {r['name']} | {_mark(a['android_stable'])} | "
                f"{_mark(a['android_preview'])} | {_mark(a['cmp_stable'])} | "
                f"{_mark(a['cmp_preview'])} | {', '.join(notes)} |"
            )
        lines.append("")
    return "\n".join(lines)
