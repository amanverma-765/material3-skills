# Data sources

Every fact this skill reports is derived from one of these upstream sources. None of it is
authored by hand or recalled from a model — that is the whole point. All URLs verified 2026-07-06.

| Purpose | Source | Notes |
|---|---|---|
| Version census per artifact | `https://dl.google.com/dl/android/maven2/<group-path>/<artifact>/maven-metadata.xml` | Lists every published version (stable → alpha). Used to pick the latest stable and latest preview. |
| Android API signatures | `https://raw.githubusercontent.com/androidx/androidx/androidx-main/<repo-path>/api/<version>.txt` and `current.txt` | `signature-format 4.0`. The authoritative public API surface. |
| CMP API signatures | `https://raw.githubusercontent.com/JetBrains/compose-multiplatform-core/jb-main/<repo-path>/api/<version>.txt` and `current.txt` | Identical format & repo layout to androidx — this is what makes the Android-vs-CMP diff possible. |
| KDoc / @param / @sample / m3 links | source `.kt` under `<repo-path>/src/commonMain/kotlin/<pkg>/<File>.kt` | Signature files carry no doc comments; docs come from source. |
| Real usage examples | `<samples-path>/<pkg>/samples/<File>Samples.kt` | The functions referenced by `@sample` in KDoc — real, compilable examples the library maintains. |
| CMP ↔ Jetpack Compose version map | `https://raw.githubusercontent.com/JetBrains/kotlin-multiplatform-dev-docs/master/topics/compose/compose-compatibility-and-versioning.md` | Context for `resolve`. Maps CMP version → underlying compose-ui version (NOT material3's version). |
| JetBrains published CMP versions | `https://repo1.maven.org/maven2/org/jetbrains/compose/material3[.adaptive]/<artifact>/maven-metadata.xml` | The versions a KMP `commonMain` can actually consume (`cmp_published_*` in the manifest). JetBrains' own line — 1.9.0 ≙ androidx 1.4.0. |

## Why the diff works

The JetBrains CMP fork (`compose-multiplatform-core`) mirrors androidx's repo layout and emits the
**same `signature-format 4.0` API files, keyed by the same androidx version numbers**. So the set of
components in `androidx/.../api/current.txt` minus the set in the fork's `current.txt` = exactly the
components that exist in Android Compose but not yet in Compose Multiplatform.

## The regeneration contract

`refresh` rebuilds `data/` entirely from the sources above. If upstream changes shape (new artifact,
moved path), edit `scripts/lib/registry.py` — it is the single place that encodes upstream layout.
