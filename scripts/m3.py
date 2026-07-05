#!/usr/bin/env python3
"""m3 — the Material 3 (Compose / Compose Multiplatform) component oracle.

Single stdlib-only entrypoint. Answers, grounded in live upstream truth:
  - what components exist and where (Android vs CMP, stable vs preview)
  - whether a component is usable in THIS project's pinned version
  - the full detail: signature, KDoc, real example, gradle coords

Runs in any agent with a shell. `--format json` for programmatic callers.
See SKILL.md for the intended agent workflow.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import registry          # noqa: E402
import fetch             # noqa: E402
import apiparse          # noqa: E402
import matrix            # noqa: E402
import cache             # noqa: E402
import vers              # noqa: E402
import gradle            # noqa: E402
import kdoc             # noqa: E402
import samples           # noqa: E402
import snippet           # noqa: E402
import versionmap        # noqa: E402


# --------------------------------------------------------------------------- #
# refresh — regenerate the cache from upstream                                #
# --------------------------------------------------------------------------- #
def _fetch_api(root, art, filename):
    return fetch.get_text(registry.api_url(root, art, filename))


def _resolve_stable_file(root, art, stable_version):
    """Fetch the stable API file, trying the beta-freeze candidates in order."""
    if not stable_version:
        return None, None
    for cand in vers.stable_api_candidates(stable_version):
        text = _fetch_api(root, art, cand)
        if text is not None:
            return text, cand
    return None, None


def cmd_refresh(args):
    if not fetch.online():
        print("ERROR: no network — refresh needs upstream access. "
              "Existing cache (if any) is still usable.", file=sys.stderr)
        return 2
    if cache.ensure_writable() is None:
        print("ERROR: no writable data dir (skill install is read-only and "
              "~/.cache unavailable). Set M3_DATA_DIR to a writable path.",
              file=sys.stderr)
        return 2
    manifest = {"generated_at": cache.now_iso(), "artifacts": {}}
    all_components = {}
    only = args.artifact

    for art in registry.ARTIFACTS:
        if only and art["key"] != only:
            continue
        key = art["key"]
        print(f"  · {key}", file=sys.stderr)
        meta = fetch.get_text(registry.maven_metadata_url(art))
        versions = vers.parse_metadata(meta) if meta else []
        stable_v = vers.latest_stable(versions)
        preview_v = vers.latest_preview(versions)

        parsed = {}
        info = {"android_stable": None, "android_preview": None,
                "cmp_stable": None, "cmp_preview": None,
                "cmp_published_stable": None, "cmp_published_preview": None}

        # What CMP users can ACTUALLY consume: the JetBrains publication on
        # Maven Central, which has its own version line (e.g. material3 1.9.0
        # is "based on" androidx 1.4.0). The fork api files answer "does the
        # API exist"; these answer "which artifact version do I write".
        jb_meta = fetch.get_text(registry.jb_maven_metadata_url(art))
        jb_versions = vers.parse_metadata(jb_meta) if jb_meta else []
        info["cmp_published_stable"] = vers.latest_stable(jb_versions)
        info["cmp_published_preview"] = vers.latest_preview(jb_versions)

        do_stable = args.channel in ("stable", "preview", "both")
        do_preview = args.channel in ("preview", "both")

        # API txt files are parsed in memory and NOT persisted — they were
        # 3.7MB of write-only weight. Per-pin files are cached on demand by
        # the `component` command instead.
        if do_stable:
            txt, _ = _resolve_stable_file(registry.ANDROIDX_RAW, art, stable_v)
            if txt:
                parsed["android_stable"] = apiparse.parse(txt)
                info["android_stable"] = stable_v
        if do_preview:
            txt = _fetch_api(registry.ANDROIDX_RAW, art, "current.txt")
            if txt:
                parsed["android_preview"] = apiparse.parse(txt)
                info["android_preview"] = preview_v

        # CMP fork (may not carry every artifact/version — degrade quietly).
        # NOTE: fork jb-main HEAD is UNRELEASED code — cmp_preview means "in
        # the fork's dev branch", strictly weaker than a published alpha.
        if do_stable:
            txt, _ = _resolve_stable_file(registry.CMP_RAW, art, stable_v)
            if txt:
                parsed["cmp_stable"] = apiparse.parse(txt)
                info["cmp_stable"] = stable_v
        if do_preview:
            txt = _fetch_api(registry.CMP_RAW, art, "current.txt")
            if txt:
                parsed["cmp_preview"] = apiparse.parse(txt)
                info["cmp_preview"] = "fork-head"

        merged = matrix.merge_artifact(key, parsed)
        for name, rec in merged.items():
            rec["gradle"] = registry.gradle_coordinates(art)
            if name in all_components:
                print(f"    ! name collision: {name} in "
                      f"{all_components[name]['artifact']} and {key} — keeping first",
                      file=sys.stderr)
            else:
                all_components[name] = rec
        manifest["artifacts"][key] = info

    # CMP <-> Jetpack Compose mapping (context for resolve).
    vm = fetch.get_text(versionmap.DOC_URL)
    manifest["cmp_map"] = versionmap.parse_table(vm) if vm else []

    # Enrich with KDoc + real samples unless suppressed.
    if not args.no_docs:
        _enrich_docs(all_components, only)

    # Manifest is written LAST — it's the commit marker readers key off, so a
    # crash mid-refresh leaves the old manifest pointing at consistent data.
    cache.write_json(cache.COMPONENTS, all_components)
    cache.write_text(cache.MATRIX_MD, matrix.render_matrix_md(all_components, manifest))
    cache.write_json(cache.MANIFEST, manifest)

    counts = matrix.summary_counts(all_components)
    print(f"refreshed {counts['total_components']} components · "
          f"{counts['cmp_gap']} Android-only · {counts['experimental']} experimental")
    return 0


def _enrich_docs(components, only):
    """Fetch each unique source file once; attach KDoc + sample per component."""
    by_art = {a["key"]: a for a in registry.ARTIFACTS}
    # group by (artifact, source_file)
    groups = {}
    for rec in components.values():
        if rec["kind"] != "component" or not rec.get("source_file"):
            continue
        if only and rec["artifact"] != only:
            continue
        groups.setdefault((rec["artifact"], rec["source_file"]), []).append(rec)

    print(f"  · fetching docs for {len(groups)} source files", file=sys.stderr)
    for (art_key, src_file), recs in groups.items():
        art = by_art.get(art_key)
        if not art:
            continue
        text = None
        for url in registry.source_url_candidates(registry.ANDROIDX_RAW, art, src_file):
            text = fetch.get_text(url)
            if text:
                break
        if not text:
            continue
        for rec in recs:
            kd = kdoc.extract(text, rec["name"])
            if kd:
                rec["kdoc"] = {k: kd[k] for k in ("description", "params", "links", "see")}
                real = None
                if kd["samples"]:
                    real = samples.fetch_sample(art, src_file, kd["samples"][0])
                rec["sample"] = snippet.build(rec, real_sample=real)
            else:
                rec["sample"] = snippet.build(rec)


# --------------------------------------------------------------------------- #
# helpers                                                                      #
# --------------------------------------------------------------------------- #
def _load_or_die():
    comps = cache.load_components()
    if comps is None:
        print("ERROR: no cache. Run:  python3 scripts/m3.py refresh",
              file=sys.stderr)
        sys.exit(3)
    return comps, cache.load_manifest()


def _staleness_note(manifest):
    d = cache.age_days(manifest)
    if d is None:
        return "cache age unknown"
    if d >= cache.STALE_DAYS:
        return f"⚠ cache is {d} days old (stale) — run `m3.py refresh`"
    return f"cache {d} days old"


def _emit(obj, fmt):
    if fmt == "json":
        print(json.dumps(obj, indent=2))
        return True
    return False


def _summary(description):
    """First real prose paragraph — skip bare markdown links/image lines."""
    import re as _re
    for para in description.split("\n\n"):
        # strip image lines and collapse [label](url) -> label
        text = _re.sub(r"!\[[^\]]*\]\([^)]*\)", "", para)
        text = _re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text).strip()
        if text and not text.startswith("http"):
            return text
    return ""


def _one_line(record, width=88):
    """A short one-line description for list views."""
    kd = record.get("kdoc") or {}
    text = _summary(kd.get("description", ""))
    if not text:
        return ""
    # first sentence, single line
    text = " ".join(text.split())
    m = text.split(". ")
    text = m[0].rstrip(".") if m else text
    if len(text) > width:
        text = text[: width - 1].rstrip() + "…"
    return text


# --------------------------------------------------------------------------- #
# status                                                                       #
# --------------------------------------------------------------------------- #
def cmd_status(args):
    manifest = cache.load_manifest()
    comps = cache.load_components()
    if not manifest or comps is None:
        out = {"cache": "missing", "hint": "run: python3 scripts/m3.py refresh"}
        if not _emit(out, args.format):
            print("No cache. Run: python3 scripts/m3.py refresh")
        return 3
    counts = matrix.summary_counts(comps)
    stale = cache.is_stale(manifest)
    out = {
        "generated_at": manifest.get("generated_at"),
        "age_days": cache.age_days(manifest),
        "stale": stale,
        "counts": counts,
        "versions": manifest.get("artifacts", {}),
    }
    if _emit(out, args.format):
        return 0
    print(f"Material 3 cache — {_staleness_note(manifest)}")
    print(f"generated: {manifest.get('generated_at')}")
    print(f"components: {counts['total_components']} · "
          f"Android-only: {counts['cmp_gap']} · experimental: {counts['experimental']}")
    print("versions per artifact:")
    for k, v in manifest.get("artifacts", {}).items():
        print(f"  {k}: android {v.get('android_stable')} / "
              f"{v.get('android_preview')}  |  cmp {v.get('cmp_stable')} / "
              f"{v.get('cmp_preview')}")
    return 1 if stale else 0


# --------------------------------------------------------------------------- #
# resolve                                                                      #
# --------------------------------------------------------------------------- #
def cmd_resolve(args):
    project = args.project or os.getcwd()
    res = gradle.resolve_project(project)
    manifest = cache.load_manifest() or {}
    cmp_map = manifest.get("cmp_map", [])
    jetpack = None
    if res["cmp_version"] and cmp_map:
        jetpack = versionmap.jetpack_for_cmp(cmp_map, res["cmp_version"])
    out = {
        "project": project,
        "material3": res["found"].get("material3"),
        "found": res["found"],
        "flavors": res.get("flavors", {}),
        "is_cmp_project": res.get("is_cmp_project", False),
        "cmp_version": res["cmp_version"],
        "cmp_underlying_jetpack_compose": jetpack,
        "compose_bom": res["compose_bom"],
        "sources": res["sources"],
        "notes": res["notes"],
        "_meta": cache.meta(manifest),
    }
    if _emit(out, args.format):
        return 0
    print(f"Project: {project}")
    if res.get("is_cmp_project"):
        print("  Kind: Compose Multiplatform project (answers judged on CMP availability)")
    if res["found"]:
        for slot, ver in res["found"].items():
            fl = res.get("flavors", {}).get(slot)
            suffix = f"  [{fl}]" if fl else ""
            print(f"  {slot}: {ver}{suffix}")
    else:
        print("  material3: (not pinned directly)")
    if res["cmp_version"]:
        line = f"  Compose Multiplatform: {res['cmp_version']}"
        if jetpack:
            line += f"  (based on Jetpack Compose {jetpack})"
        print(line)
    if res["compose_bom"]:
        print(f"  compose-bom: {res['compose_bom']}")
    if res["sources"]:
        print(f"  from: {', '.join(res['sources'])}")
    for n in res["notes"]:
        print(f"  note: {n}")
    return 0


# --------------------------------------------------------------------------- #
# census                                                                       #
# --------------------------------------------------------------------------- #
def cmd_census(args):
    comps, manifest = _load_or_die()
    rows = [r for r in comps.values() if r["kind"] == "component"]

    if args.only_cmp_missing:
        rows = [r for r in rows if matrix.cmp_gap(r)]
    if args.experimental:
        rows = [r for r in rows if matrix.is_experimental(r)]
    if args.platform == "cmp":
        rows = [r for r in rows if r["availability"]["cmp_stable"]
                or r["availability"]["cmp_preview"]]
    elif args.platform == "android":
        rows = [r for r in rows if r["availability"]["android_stable"]
                or r["availability"]["android_preview"]]
    if args.stable_only:
        rows = [r for r in rows if r["availability"]["android_stable"]
                or r["availability"]["cmp_stable"]]

    rows.sort(key=lambda r: (r["artifact"], r["name"]))

    if args.format == "json":
        out = []
        for r in rows:
            if args.compact:
                item = {"name": r["name"], "availability": r["availability"]}
            else:
                item = {
                    "name": r["name"], "artifact": r["artifact"],
                    "availability": r["availability"],
                    "experimental": matrix.is_experimental(r),
                    "cmp_gap": matrix.cmp_gap(r),
                }
            if args.describe and not args.compact:
                item["description"] = _one_line(r, width=200)
            out.append(item)
        print(json.dumps({"_meta": cache.meta(manifest), "components": out},
                         indent=2))
        return 0
    if args.format == "md" and not args.describe:
        print(cache.read_text(cache.MATRIX_MD) or "(no matrix.md — run refresh)")
        return 0

    # --describe: readable list with a one-line description per component.
    if args.describe:
        if args.format == "md":
            print(f"# Material 3 components ({len(rows)})\n")
            print("| component | artifact | availability | description |")
            print("|---|---|---|---|")
            for r in rows:
                tags = []
                if matrix.is_experimental(r):
                    tags.append("⚗")
                if matrix.cmp_gap(r):
                    tags.append("android-only")
                print(f"| {r['name']} | {r['artifact']} | "
                      f"{matrix.stability_note(r)}{' · ' + ' '.join(tags) if tags else ''} | "
                      f"{_one_line(r, 120)} |")
            return 0
        print(f"{_staleness_note(manifest)} · {len(rows)} components")
        for r in rows:
            flag = " ⚗" if matrix.is_experimental(r) else ""
            flag += " [android-only]" if matrix.cmp_gap(r) else ""
            desc = _one_line(r)
            print(f"{r['name']:34}{flag}")
            if desc:
                print(f"    {desc}")
        return 0

    print(f"{_staleness_note(manifest)} · {len(rows)} components")
    print(f"{'component':32} {'A-stb':6}{'A-prv':6}{'C-stb':6}{'C-prv':6} notes")
    for r in rows:
        a = r["availability"]
        m = lambda v: " ✓   " if v else " —   "
        notes = []
        if matrix.is_experimental(r):
            notes.append("⚗")
        if matrix.cmp_gap(r):
            notes.append("android-only")
        if r["deprecated"]:
            notes.append("deprecated")
        print(f"{r['name']:32} {m(a['android_stable'])}{m(a['android_preview'])}"
              f"{m(a['cmp_stable'])}{m(a['cmp_preview'])} {' '.join(notes)}")
    return 0


# --------------------------------------------------------------------------- #
# search                                                                       #
# --------------------------------------------------------------------------- #
def cmd_search(args):
    comps, manifest = _load_or_die()
    q = args.query.lower()
    hits = sorted(
        [r for r in comps.values()
         if q in r["name"].lower() and r["kind"] == "component"],
        key=lambda r: (not r["name"].lower().startswith(q), r["name"]),
    )
    if args.format == "json":
        print(json.dumps({"_meta": cache.meta(manifest),
                          "matches": [r["name"] for r in hits]}, indent=2))
        return 0
    if not hits:
        near = _did_you_mean(args.query, comps)
        print(f"no components match '{args.query}'")
        if near:
            print("Did you mean: " + ", ".join(near[:5]))
        return 0
    for r in hits:
        print(f"{r['name']:32} {r['artifact']}  {matrix.stability_note(r)}")
    return 0


# --------------------------------------------------------------------------- #
# component                                                                    #
# --------------------------------------------------------------------------- #
def _pin_api(art_key, pin_version, root=None):
    """Parsed API for the pinned version's frozen file, fetched on demand.

    The bundled cache only covers the LATEST stable — a project pinned to an
    older minor (1.3.1 when latest is 1.4.0) must be judged against ITS OWN
    api file (`1.3.0-beta01.txt`), not the newest one. Fetched once, cached on
    disk under data/android|cmp for reuse. Returns parsed dict or None
    (offline / no such file).
    """
    art = registry.BY_KEY.get(art_key)
    if not art:
        return None
    root = root or registry.ANDROIDX_RAW
    cache_dir = cache.CMP_DIR if root == registry.CMP_RAW else cache.ANDROID_DIR
    mm = vers.major_minor(pin_version)
    disk = os.path.join(cache_dir, f"{art_key}__pin-{mm}.api.txt")
    txt = cache.read_text(disk)
    if txt is None:
        for cand in vers.stable_api_candidates(pin_version):
            if cand == "current.txt":
                break  # current.txt is NOT the pinned version's API
            txt = fetch.get_text(registry.api_url(root, art, cand))
            if txt is not None:
                try:
                    cache.write_text(disk, txt)
                except OSError:
                    pass  # read-only install — still usable in memory
                break
    return apiparse.parse(txt) if txt else None


def _older_minor(pin, cached_stable):
    """True when the pin's major.minor line predates the cached stable's."""
    if not pin or not cached_stable:
        return False
    return (vers.ver_key(vers.major_minor(pin) + ".0")
            < vers.ver_key(vers.major_minor(cached_stable) + ".0"))


def _project_verdict(rec, project_res, manifest):
    """Is the component usable in THIS project — audience- and pin-aware.

    CMP projects are judged on the CMP cells (an Android-only component must
    never be called 'available' for them); Android projects on the Android
    cells. Stable pins older than the cached stable are verified against
    their own frozen api file (fetched on demand), never assumed.
    """
    art_key = rec["artifact"]
    info = manifest.get("artifacts", {}).get(art_key, {})
    a = rec["availability"]
    is_cmp = project_res.get("is_cmp_project")
    pin = project_res["found"].get(art_key) or project_res["found"].get("material3")
    flavors = project_res.get("flavors", {})
    flavor = flavors.get(art_key) or flavors.get("material3")

    if is_cmp:
        gradle_cmp = (rec.get("gradle") or {}).get("cmp") if isinstance(rec.get("gradle"), dict) else None
        if not (a["cmp_stable"] or a["cmp_preview"]):
            if a["android_stable"] or a["android_preview"]:
                return "⛔ Android-only — not in Compose Multiplatform (any channel)"
            return "⛔ not found in Compose Multiplatform"
        pub_stable = info.get("cmp_published_stable")
        pub_prev = info.get("cmp_published_preview")
        if a["cmp_stable"]:
            coord = f"{gradle_cmp}:{pub_stable}" if gradle_cmp and pub_stable else None
            msg = "✅ available in Compose Multiplatform (stable)"
            if coord:
                msg += f" — commonMain: {coord}"
            if pin and flavor == "jetbrains" and pub_stable and pin != pub_stable:
                msg += f"  (you pin {pin}; latest published stable is {pub_stable})"
            return msg
        if pub_prev:
            return (f"⚠ CMP preview only — published alpha {pub_prev}; "
                    "not in any stable CMP release yet")
        return ("⚠ only in the unreleased CMP fork (jb-main HEAD) — "
                "no published artifact contains it yet")

    # ----- Android audience -----
    if not pin:
        return None
    if vers.is_stable(pin):
        cached_stable = info.get("android_stable")
        if _older_minor(pin, cached_stable):
            pinned = _pin_api(art_key, pin)
            if pinned is None:
                where = f"latest stable {cached_stable}" if a["android_stable"] \
                    else "preview only"
                return (f"⚠ cannot verify for {pin} offline — component is in "
                        f"{where}; it may not exist in your {pin}")
            if rec["name"] in pinned["composables"]:
                return f"✅ available in your stable {pin} (verified)"
            need = cached_stable if a["android_stable"] else \
                info.get("android_preview")
            return (f"⛔ NOT in your stable {pin} — verified against its api "
                    f"file. Needs {need}.")
        if a["android_stable"]:
            return f"✅ available in your stable {pin}"
        if a["android_preview"]:
            aprev = info.get("android_preview")
            return (f"⛔ NOT in your stable {pin} — only in preview "
                    f"({aprev}). Move to an alpha to use it.")
        return f"⛔ not found in Android at all near {pin}"
    # project already on an alpha
    if a["android_preview"] or a["android_stable"]:
        return f"✅ available (you're on preview {pin})"
    return f"⛔ not found near {pin}"


def _did_you_mean(name, comps):
    """Close-match suggestions — substring first, then difflib for typos."""
    import difflib
    near = sorted(n for n in comps if name.lower() in n.lower())
    if not near:
        near = difflib.get_close_matches(name, list(comps), n=5, cutoff=0.6)
    return near


def _select_signatures(rec, pin, manifest):
    """Signature set matched to the project's channel — never show an alpha
    overload to a stable-pinned project (it won't compile there)."""
    info = manifest.get("artifacts", {}).get(rec["artifact"], {})
    by_ch = rec.get("signatures_by_channel") or {}
    stable_v = info.get("android_stable") or info.get("cmp_stable")
    preview_v = info.get("android_preview") or "preview"

    if pin and vers.is_stable(pin):
        if _older_minor(pin, stable_v):
            pinned = _pin_api(rec["artifact"], pin)
            if pinned and rec["name"] in pinned["composables"]:
                return (pinned["composables"][rec["name"]]["signatures"],
                        f"exact for your {pin}")
        if by_ch.get("stable"):
            return by_ch["stable"], f"stable API ({stable_v})"
    if pin and not vers.is_stable(pin) and by_ch.get("preview"):
        return by_ch["preview"], f"preview API ({preview_v})"
    if by_ch.get("stable"):
        label = f"stable API ({stable_v})"
        if by_ch.get("preview") and by_ch["preview"] != by_ch["stable"]:
            label += " — preview differs, pass an alpha pin to see it"
        return by_ch["stable"], label
    if by_ch.get("preview"):
        return by_ch["preview"], f"preview-only API ({preview_v})"
    return rec.get("signatures") or [], "latest known"


def cmd_component(args):
    comps, manifest = _load_or_die()
    name = args.name
    rec = comps.get(name)
    if not rec:
        lower = {n.lower(): n for n in comps}
        if name.lower() in lower:
            rec = comps[lower[name.lower()]]
        else:
            near = _did_you_mean(name, comps)
            print(f"No exact match for '{name}'.", file=sys.stderr)
            if near:
                print("Did you mean: " + ", ".join(near[:10]), file=sys.stderr)
            return 4

    project = args.project or os.getcwd()
    proj_res = gradle.resolve_project(project)
    verdict = _project_verdict(rec, proj_res, manifest)
    proj_ver = proj_res["found"].get(rec["artifact"]) or proj_res["found"].get("material3")
    sigs, sig_label = _select_signatures(rec, proj_ver, manifest)
    info = manifest.get("artifacts", {}).get(rec["artifact"], {})
    gradle_coords = rec.get("gradle")
    if not isinstance(gradle_coords, dict):  # pre-fix cache compat
        gradle_coords = {"android": gradle_coords, "cmp": None}

    if args.format == "json":
        out = {k: v for k, v in rec.items() if k != "experimental_by_channel"}
        kd = out.get("kdoc") or {}
        if kd.get("description"):
            kd = dict(kd)
            kd["description"] = _summary(kd["description"])
            out["kdoc"] = kd
        out["gradle"] = gradle_coords
        out["cmp_published"] = {
            "stable": info.get("cmp_published_stable"),
            "preview": info.get("cmp_published_preview"),
        }
        out["signatures_for_project"] = {"label": sig_label, "signatures": sigs}
        out["project_version"] = proj_ver
        out["is_cmp_project"] = proj_res.get("is_cmp_project")
        out["project_verdict"] = verdict
        out["experimental"] = matrix.is_experimental(rec)
        out["_meta"] = cache.meta(manifest)
        print(json.dumps(out, indent=2))
        return 0

    a = rec["availability"]
    m = lambda v: "✅" if v else "—"
    print(f"# {rec['name']}   ({rec['artifact']})")
    print()
    print("Gradle:")
    print(f"  Android:            {gradle_coords.get('android')}")
    if gradle_coords.get("cmp"):
        pub = info.get("cmp_published_stable")
        cmp_line = f"  KMP/CMP commonMain: {gradle_coords['cmp']}"
        if pub:
            cmp_line += f":{pub}"
        cmp_line += "  (JetBrains' own version line)"
        print(cmp_line)
    print(f"Availability:  Android stable {m(a['android_stable'])}  "
          f"preview {m(a['android_preview'])}   |   "
          f"CMP stable {m(a['cmp_stable'])}  dev-fork {m(a['cmp_preview'])}")
    if info.get("cmp_published_preview") and not a["cmp_stable"] and a["cmp_preview"]:
        print(f"  CMP published alpha: {info['cmp_published_preview']} "
              "(check it — fork HEAD is unreleased)")
    if matrix.is_experimental(rec):
        opt = rec.get("sample", {}).get("optin") or []
        print(f"Experimental: yes  {('@OptIn(' + ', '.join(o + '::class' for o in opt) + ')') if opt else ''}")
    if rec["deprecated"]:
        print("Deprecated: yes")
    if verdict:
        print(f"Your project ({proj_ver}): {verdict}")
    print()
    kd = rec.get("kdoc") or {}
    summary = _summary(kd.get("description", ""))
    if summary:
        print(summary)
        print()
    print(f"Signature(s) — {sig_label}:")
    for s in sigs:
        print(f"  {s}")
    print()
    if kd.get("params"):
        print("Key params:")
        for pn, pd in list(kd["params"].items())[:12]:
            print(f"  {pn}: {pd}")
        print()
    smp = rec.get("sample")
    if smp and smp.get("code"):
        tag = "real @sample" if smp["source"] == "@sample" else "synthesized (adapt as needed)"
        print(f"Example ({tag}):")
        if smp.get("optin"):
            print("  @OptIn(" + ", ".join(o + "::class" for o in smp["optin"]) + ")")
        for ln in smp["code"].splitlines():
            print(f"  {ln}")
        print()
    if kd.get("links"):
        print("Docs: " + kd["links"][0])
    print(f"\n({_staleness_note(manifest)})")
    return 0


# --------------------------------------------------------------------------- #
def main():
    p = argparse.ArgumentParser(prog="m3", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_fmt(sp):
        sp.add_argument("--format", choices=["table", "json", "md"], default="table")

    sp = sub.add_parser("refresh", help="regenerate the cache from upstream")
    sp.add_argument("--channel", choices=["stable", "preview", "both"], default="both")
    sp.add_argument("--artifact", help="limit to one artifact key")
    sp.add_argument("--no-docs", action="store_true", help="skip KDoc/sample prefetch")
    sp.set_defaults(func=cmd_refresh)

    sp = sub.add_parser("status", help="cache freshness + coverage")
    add_fmt(sp)
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("resolve", help="detect the project's pinned versions")
    sp.add_argument("--project", help="project dir (default: cwd)")
    add_fmt(sp)
    sp.set_defaults(func=cmd_resolve)

    sp = sub.add_parser("census", help="component availability matrix")
    sp.add_argument("--platform", choices=["android", "cmp", "both"], default="both")
    sp.add_argument("--only-cmp-missing", action="store_true")
    sp.add_argument("--experimental", action="store_true")
    sp.add_argument("--stable-only", action="store_true")
    sp.add_argument("--describe", action="store_true",
                    help="include a one-line description per component")
    sp.add_argument("--compact", action="store_true",
                    help="JSON: name + availability only (small payload)")
    add_fmt(sp)
    sp.set_defaults(func=cmd_census)

    sp = sub.add_parser("component", help="full detail bundle for one component")
    sp.add_argument("name")
    sp.add_argument("--project", help="project dir (default: cwd)")
    add_fmt(sp)
    sp.set_defaults(func=cmd_component)

    sp = sub.add_parser("search", help="fuzzy component lookup")
    sp.add_argument("query")
    add_fmt(sp)
    sp.set_defaults(func=cmd_search)

    args = p.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
