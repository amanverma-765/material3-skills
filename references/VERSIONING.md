# Versioning rules

## API is frozen at `-beta01`

androidx finalizes a minor version's public API at its **first beta**. Consequences the resolver
relies on:

- A stable release like `1.4.2` has **no** `1.4.2.txt` API file. Its public API == `1.4.0-beta01.txt`.
- Later betas / rcs / the stable within a minor do **not** change public API.
- Bleeding-edge alphas (`1.5.0-alphaNN`) exist **only** in `current.txt`.

So `vers.stable_api_candidates("1.4.2")` tries `1.4.0-beta01.txt` first (and falls back to
`<version>.txt` then `current.txt` for the rare exception). "Preview" always means `current.txt`.

## Stable vs preview

- **Stable** = a version with no `-alpha`/`-beta`/`-rc`/`-dev` suffix.
- **Preview** = the newest version overall (usually the latest alpha).

`refresh` stores both, so every component carries availability under **both channels × both
platforms** (Android-stable, Android-preview, CMP-stable, CMP-preview). This is what lets the tool
say "shipped in Android 1.4 stable, still alpha-only in CMP."

## CMP ↔ androidx

Two things people conflate:

1. **Compose Multiplatform version** (e.g. 1.7.3) — the JetBrains release train.
2. **Jetpack Compose (ui/foundation) version** (e.g. 1.7.6) — what a given CMP release is built on.
   The JetBrains doc maps (1) → (2). `resolve` reports this as context.

**Material 3 has its own version line** (1.3/1.4/1.5), distinct from compose-ui (1.7/1.8/…). And
since CMP 1.9, **JetBrains' material3 publication is ALSO decoupled from the CMP plugin version**:
`org.jetbrains.compose.material3:material3:1.9.0` is "based on" androidx material3 `1.4.0` (per the
JetBrains "What's new in Compose Multiplatform 1.9" doc), and its alphas track newer androidx alphas.

The skill therefore uses two distinct CMP signals and never conflates them:

1. **API availability** — read from the JetBrains fork's api files (ground truth of what M3 surface
   the CMP source ships). The fork's `jb-main` HEAD is recorded as `cmp_preview = "fork-head"` and
   labelled **CMP-dev** in output: unreleased code, weaker than a published alpha.
2. **Consumable artifact versions** — read from Maven Central metadata for the `org.jetbrains`
   coordinate (`cmp_published_stable` / `cmp_published_preview` in the manifest). These are the
   versions a developer can actually write in `commonMain`.

## Pins older than the cached stable

The bundled cache covers the latest stable + preview. When a project pins an OLDER minor (e.g.
`1.3.1` when latest is `1.4.0`), `component` fetches that minor's frozen api file
(`1.3.0-beta01.txt`) on demand, verifies membership, and shows that version's signatures — cached
on disk after the first fetch. Offline, it says it cannot verify instead of guessing.
