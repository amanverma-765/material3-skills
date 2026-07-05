---
name: material3-components
description: >-
  Live source of truth for Material 3 (Material You) components in Jetpack
  Compose and Compose Multiplatform (KMP/CMP). Use WHENEVER a task touches
  androidx.compose.material3 or an M3 composable — writing/reviewing Compose
  UI, picking components, or checking availability, signatures, or versions.
  ALWAYS use before answering: is a component in CMP or Android-only? does it
  exist in the project's pinned material3 version? stable or experimental, and
  what @OptIn? what's the current signature/params? how do I use it? It
  resolves the project's Gradle-pinned version and answers from live upstream
  API files — exact signature, KDoc, real usage example, Gradle coordinates —
  not stale training data. Trigger even without "Material 3" being said when
  the user works with Compose buttons, cards, dialogs, chips, sliders,
  scaffolds, navigation bars, or adaptive/list-detail layouts. Also use for
  Material 2 → Material 3 migration.
license: Apache-2.0 (component data derives from AOSP, Apache-2.0)
metadata:
  author: Material3-Skills
  last-updated: '2026-07-06'
  keywords:
  - material3
  - material you
  - jetpack compose
  - compose multiplatform
  - kmp
  - cmp
  - androidx
  - compose components
  - api compatibility
  - experimental api
---

# material3-components

The Material 3 Compose library moves fast, and that breaks naive answers:

- **Components land in Jetpack Compose (Android) months before Compose Multiplatform (CMP).** Telling a KMP user to use a component that isn't in CMP yet wastes their time.
- **APIs churn on a ~2-week alpha cadence** — experimental → stable, signatures change, params get added.
- **Training data is stale**, so guessing produces hallucinated components, wrong params, and wrong version gating.

This skill answers from **live upstream truth** instead: the same machine-readable API
signature files that androidx and the JetBrains CMP fork publish, diffed to reveal exactly
what exists where. It is a single stdlib-only Python CLI plus a committed cache — no
`pip install`, no network required for lookups, works in any agent that can run a shell.

## The lifecycle — follow this order

Do NOT answer Material 3 API questions from memory. Run the tool. The intended flow:

1. **`status`** — is the cache fresh? (It ships pre-populated.) If it's stale AND you have network, run `refresh` first.
2. **`resolve`** — what material3 / CMP version does THIS project actually pin? Everything is judged relative to that, not the newest release.
3. **`component <Name>`** or **`census`** — get the answer, anchored to the project's version.

All commands are `python3 scripts/m3.py <command>` from the skill directory. Add `--format json`
for structured output you can parse; default is human-readable `table`.

## Commands

### `status` — cache freshness + coverage
```
python3 scripts/m3.py status
```
Shows when the cache was generated, how many components it covers, how many are Android-only,
and the exact versions per artifact. Exit code is non-zero when the cache is stale (≥14 days).

### `refresh` — regenerate from upstream (needs network)
```
python3 scripts/m3.py refresh                 # both stable + preview, all artifacts, with docs
python3 scripts/m3.py refresh --no-docs        # faster: skip KDoc/sample prefetch
python3 scripts/m3.py refresh --artifact material3
```
This is what keeps the skill current — API churn becomes "re-run refresh," never "rewrite the
skill." It downloads maven metadata + the androidx AND CMP-fork signature files for the latest
**stable** and latest **alpha/preview**, diffs them, and extracts KDoc + real `@sample` examples.
Only run it when `status` says the cache is stale (or the user wants the very latest alphas).

### `resolve` — the project's pinned versions
```
python3 scripts/m3.py resolve [--project <dir>]   # default: current directory
```
Reads `gradle/libs.versions.toml` and `build.gradle(.kts)` to find the pinned `material3`,
`adaptive`, and Compose Multiplatform versions. If nothing is found it says so and falls back to
latest — never guesses silently.

### `census` — the availability matrix
```
python3 scripts/m3.py census                    # every component × {Android,CMP} × {stable,preview}
python3 scripts/m3.py census --describe          # each component + a one-line description
python3 scripts/m3.py census --describe --format md    # the full component catalog as a table
python3 scripts/m3.py census --only-cmp-missing  # in Android but NOT in CMP yet  ← the classic gap
python3 scripts/m3.py census --experimental      # only experimental components
python3 scripts/m3.py census --stable-only
python3 scripts/m3.py census --format md         # the pretty availability matrix table
```
Columns are `A-stable A-preview C-stable C-preview`. Use `--only-cmp-missing` to answer "what can
I use on Android that isn't in Compose Multiplatform yet." Use **`--describe`** to get the full list
of components each with a short description (the classic "what components are there?" catalog) — it
combines with the filters above and with `--format json`. A minority of secondary/scope-member
components have no description available; they still list with their availability.

### `component <Name>` — the full detail bundle
```
python3 scripts/m3.py component Button [--project <dir>]
python3 scripts/m3.py component LoadingIndicator --format json
```
Returns: availability across all four cells; **a verdict for the project's version** (e.g. "⛔ NOT
in your stable 1.3.1 — only in preview (1.5.0-alpha23)"); the current Kotlin signature(s); the
experimental annotation + the exact `@OptIn(...)` needed; KDoc summary + per-parameter docs; a
real, compilable usage example (from the library's own `@sample`); and the Gradle coordinate.

### `search <query>` — find a component
```
python3 scripts/m3.py search loading
```

## How to interpret the output

- **Availability cells** — `✅`/`—` for Android-stable, Android-preview, CMP-stable, CMP-dev.
  "Android-only" means it exists in Android Compose but is missing from the CMP fork entirely.
  **CMP-dev** means "present in the JetBrains fork's unreleased `jb-main` HEAD" — strictly weaker
  than a published release; the output also shows the published CMP alpha when one exists.
- **The project verdict is the headline.** It is audience-aware: for a Compose Multiplatform
  project it judges CMP availability (an Android-only component gets ⛔ even though Android has
  it); for an Android project it judges the Android cells. If a component is only in preview and
  the project pins stable, tell the user to move to an alpha or pick another component — do not
  hand them code that won't compile.
- **Two dependency coordinates exist and they are NOT interchangeable.** Android targets use
  `androidx.compose.material3:*` (androidx version line, e.g. 1.4.0). KMP `commonMain` must use
  `org.jetbrains.compose.material3:*` — JetBrains' publication with its OWN version line (e.g.
  1.9.0, which is "based on" androidx 1.4.0). The androidx artifact ships android + non-functional
  stubs, so it cannot serve iOS/desktop. The output prints both; use the one matching the project.
- **Experimental** components require the printed `@OptIn(...ExperimentalMaterial3Api::class)` (or
  `ExperimentalMaterial3ExpressiveApi`, etc.). Always include it in generated code.
- **Signatures are channel-matched.** A stable-pinned project is shown the stable API shape; an
  alpha pin sees the preview shape (alphas add overloads that don't compile on stable). If the pin
  is OLDER than the latest stable, the tool fetches that version's own frozen api file on demand
  (needs network once; cached after) and verifies against it — offline it says explicitly that it
  cannot verify rather than guessing. The label above the signatures says which version they're for.
- KDoc text comes from source HEAD (descriptions rarely change) — trust the signature for
  parameter truth. Prefer the real `@sample` example; a synthesized one is labelled "adapt as needed."

## Exit codes (for scripting/branching)

| code | meaning |
|---|---|
| 0 | success |
| 1 | `status`: cache is stale (≥14 days) |
| 2 | `refresh`: no network, or no writable data dir |
| 3 | no cache present/readable — run `refresh` |
| 4 | `component`: no such component (did-you-mean printed on stderr) |

## JSON envelope

Every `--format json` payload embeds `_meta: {generated_at, age_days, stale}` — check `stale`
before trusting the data, and say so in your answer if it's true. `census --format json` wraps rows
as `{_meta, components: [...]}`; add `--compact` for a name+availability-only payload. `component`
JSON includes `signatures_by_channel`, `signatures_for_project` (pre-selected for the project's
pin), `gradle: {android, cmp}` and `cmp_published` versions.

Set `M3_DATA_DIR` to relocate the cache (useful when the skill dir is read-only; `refresh` also
falls back to `~/.cache/material3-components` automatically).

## When you're offline or the cache is missing

`status`, `resolve`, `census`, `component`, and `search` all read the committed cache and work with
no network. Only `refresh` needs upstream access. If the cache is stale and you can't refresh, say
so (the output already prints a staleness note) and proceed with the cached data.

## Notes for non-Claude agents / other IDEs

Everything is a plain CLI. Any agent with a shell tool can call
`python3 scripts/m3.py component <Name> --format json` and parse the JSON — no skill runtime
needed. Requires only Python 3.8+ (stdlib). See `references/` for the data model and sources.

## References

- `references/DATA-SOURCES.md` — every upstream URL and why it's authoritative
- `references/ARTIFACTS.md` — the Material 3 artifact family and its two version lines
- `references/API-FORMAT.md` — how the signature files are read (KotlinOnly vs BytecodeOnly, annotations)
- `references/VERSIONING.md` — the api-freeze-at-beta rule and CMP↔androidx mapping
