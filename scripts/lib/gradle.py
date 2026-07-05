"""Detect the Material 3 / adaptive / Compose Multiplatform versions a project
actually pins, from Gradle version catalogs and build scripts.

Best-effort and crash-proof: unfamiliar layouts yield partial results with a
note, never an exception. Everything downstream is gated on what we find here so
answers are anchored to the developer's real version, not the latest on the web.

Two dependency flavors exist and mean different things:
- androidx.compose.material3:*            — Android-only artifacts (androidx line)
- org.jetbrains.compose.material3:*       — JetBrains CMP publication (own version
  line, e.g. 1.9.0 "based on" androidx 1.4.0) — the one KMP commonMain uses.
We track WHICH flavor was pinned (`flavor`) because version numbers are not
comparable across flavors.
"""

import os
import re

# Maven coordinates we care about (coordinate -> (slot, flavor)).
_COORDS = {}
for _g, _flavor in (
    ("androidx.compose.material3", "androidx"),
    ("org.jetbrains.compose.material3", "jetbrains"),
):
    _COORDS[f"{_g}:material3"] = ("material3", _flavor)
    _COORDS[f"{_g}:material3-window-size-class"] = ("window-size-class", _flavor)
    _COORDS[f"{_g}:material3-adaptive-navigation-suite"] = (
        "adaptive-navigation-suite", _flavor)
for _g, _flavor in (
    ("androidx.compose.material3.adaptive", "androidx"),
    ("org.jetbrains.compose.material3.adaptive", "jetbrains"),
):
    _COORDS[f"{_g}:adaptive"] = ("adaptive", _flavor)
    _COORDS[f"{_g}:adaptive-layout"] = ("adaptive-layout", _flavor)
    _COORDS[f"{_g}:adaptive-navigation"] = ("adaptive-navigation", _flavor)


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _toml_versions(toml_text):
    """Parse the [versions] table -> {ref_name: version_string}."""
    versions = {}
    in_section = False
    for line in toml_text.splitlines():
        s = line.strip()
        if s.startswith("["):
            in_section = s.lower().startswith("[versions")
            continue
        if in_section:
            m = re.match(r'([\w.\-]+)\s*=\s*"([^"]+)"', s)
            if m:
                versions[m.group(1)] = m.group(2)
    return versions


def _entry_version(line, versions):
    """Version from a [libraries]/[plugins] entry line, resolving refs."""
    # version.ref = "x"   |   version = { ref = "x" }   |   version = "1.2.3"
    ref = re.search(r'version\.ref\s*=\s*"([^"]+)"', line) or \
        re.search(r'version\s*=\s*\{\s*ref\s*=\s*"([^"]+)"', line)
    if ref:
        return versions.get(ref.group(1))
    lit = re.search(r'version\s*=\s*"([^"]+)"', line)
    return lit.group(1) if lit else None


def _resolve_toml(toml_text):
    """Map our coordinates -> (version, flavor) from [libraries] + [versions]."""
    versions = _toml_versions(toml_text)
    found, flavors = {}, {}
    for line in toml_text.splitlines():
        s = line.strip()
        mod = re.search(r'module\s*=\s*"([^"]+)"', s)
        grp = re.search(r'group\s*=\s*"([^"]+)"', s)
        art = re.search(r'name\s*=\s*"([^"]+)"', s)
        coord = None
        if mod:
            coord = mod.group(1)
        elif grp and art:
            coord = f"{grp.group(1)}:{art.group(1)}"
        if not coord or coord not in _COORDS:
            continue
        slot, flavor = _COORDS[coord]
        ver = _entry_version(s, versions)
        if ver:
            found[slot] = ver
            flavors[slot] = flavor
    return found, flavors, versions


def _toml_cmp_plugin(toml_text, versions):
    """CMP version from the [plugins] table (alias(libs.plugins...) style)."""
    in_plugins = False
    for line in toml_text.splitlines():
        s = line.strip()
        if s.startswith("["):
            in_plugins = s.lower().startswith("[plugins")
            continue
        if in_plugins and '"org.jetbrains.compose"' in s:
            v = _entry_version(s, versions)
            if v:
                return v
    return None


def _scan_build_scripts(text):
    """Direct coordinate refs in .gradle/.gradle.kts, e.g. '...:material3:1.4.0'."""
    found, flavors = {}, {}
    for coord, (slot, flavor) in _COORDS.items():
        m = re.search(re.escape(coord) + r':([0-9][\w.\-]*)', text)
        if m:
            found[slot] = m.group(1)
            flavors[slot] = flavor
    return found, flavors


def _detect_cmp(texts):
    """Compose Multiplatform plugin version from inline declarations."""
    for t in texts:
        m = re.search(
            r'org\.jetbrains\.compose["\')\s].{0,40}?version[^"\']*"([\d.]+)"', t)
        if m:
            return m.group(1)
        m = re.search(r'id\("org\.jetbrains\.compose"\)\s*version\s*"([\d.]+)"', t)
        if m:
            return m.group(1)
    return None


def _detect_compose_bom(texts):
    for t in texts:
        m = re.search(r'androidx\.compose:compose-bom:([0-9][\w.\-]*)', t)
        if m:
            return m.group(1)
        m = re.search(r'compose-bom[^\n]*?"([0-9][\w.\-]*)"', t)
        if m:
            return m.group(1)
    return None


def resolve_project(project_dir):
    """Walk a project directory and report every version we can find.

    Returns {found: {slot: version}, flavors: {slot: "androidx"|"jetbrains"},
    cmp_version, compose_bom, is_cmp_project, sources, notes}.
    """
    result = {"found": {}, "flavors": {}, "cmp_version": None,
              "compose_bom": None, "is_cmp_project": False,
              "sources": [], "notes": []}
    texts = []

    catalog = os.path.join(project_dir, "gradle", "libs.versions.toml")
    if os.path.exists(catalog):
        toml = _read(catalog)
        texts.append(toml)
        f, fl, versions = _resolve_toml(toml)
        if f:
            result["found"].update(f)
            result["flavors"].update(fl)
            result["sources"].append("gradle/libs.versions.toml")
        plug = _toml_cmp_plugin(toml, versions)
        if plug:
            result["cmp_version"] = plug

    # Scan common build script locations (root + one level of modules).
    script_names = ("build.gradle.kts", "build.gradle")
    candidates = [os.path.join(project_dir, n) for n in script_names]
    try:
        for entry in sorted(os.listdir(project_dir)):
            sub = os.path.join(project_dir, entry)
            if os.path.isdir(sub) and not entry.startswith("."):
                for name in script_names:
                    candidates.append(os.path.join(sub, name))
    except OSError:
        pass

    for path in candidates:
        if os.path.exists(path):
            t = _read(path)
            texts.append(t)
            f, fl = _scan_build_scripts(t)
            for slot, ver in f.items():
                if slot not in result["found"]:
                    result["found"][slot] = ver
                    result["flavors"][slot] = fl[slot]
            if f:
                rel = os.path.relpath(path, project_dir)
                if rel not in result["sources"]:
                    result["sources"].append(rel)

    if not result["cmp_version"]:
        result["cmp_version"] = _detect_cmp(texts)
    result["compose_bom"] = _detect_compose_bom(texts)

    result["is_cmp_project"] = bool(
        result["cmp_version"]
        or "jetbrains" in result["flavors"].values()
        or any('org.jetbrains.compose' in t for t in texts)
    )

    if not result["found"] and not result["cmp_version"]:
        result["notes"].append(
            "No Material 3 dependency found; using latest known versions. "
            "Pass --project to point at your app module if this is wrong."
        )
    return result
