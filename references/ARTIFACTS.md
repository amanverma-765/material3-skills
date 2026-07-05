# The Material 3 artifact family

Material 3 is not one artifact, and — critically — **not one version line**. This trips up version
gating if you assume a single "material3 version."

| Skill key | Maven coordinate | Version line | Purpose |
|---|---|---|---|
| `material3` | `androidx.compose.material3:material3` | 1.3 / 1.4 / 1.5… | Core components (buttons, cards, dialogs, nav, scaffold, …) |
| `window-size-class` | `androidx.compose.material3:material3-window-size-class` | tracks material3 | `WindowSizeClass` breakpoints |
| `adaptive-navigation-suite` | `androidx.compose.material3:material3-adaptive-navigation-suite` | tracks material3 | `NavigationSuiteScaffold` |
| `adaptive` | `androidx.compose.material3.adaptive:adaptive` | **separate: 1.0 / 1.1 / 1.3…** | Adaptive info / window posture |
| `adaptive-layout` | `androidx.compose.material3.adaptive:adaptive-layout` | separate | List-detail / supporting-pane scaffolds |
| `adaptive-navigation` | `androidx.compose.material3.adaptive:adaptive-navigation` | separate | Adaptive navigation helpers |

## Three independent version lines (this is the #1 trap)

- `androidx.compose.material3:*` — **1.4 (stable) / 1.5 (alpha)**. Android targets only: the
  published artifact carries android + non-functional jvm/linux **stubs** (verified in the Gradle
  `.module` metadata), so it cannot serve iOS/desktop.
- `androidx.compose.material3.adaptive:*` — different maven group, own numbering (1.2/1.3).
- `org.jetbrains.compose.material3:*` — **the JetBrains CMP publication on Maven Central**, with
  its OWN version line (e.g. `1.9.0`, which is "based on" androidx material3 `1.4.0`; alphas like
  `1.12.0-alpha03` track newer androidx alphas). **This is the coordinate KMP `commonMain` uses**;
  on the Android target Gradle metadata resolves it back to the androidx artifact automatically.
  JetBrains adaptive artifacts live at `org.jetbrains.compose.material3.adaptive:*`.

`resolve` reports each pin with its flavor (`[androidx]` / `[jetbrains]`) — the version numbers are
NOT comparable across flavors. `refresh` reads androidx metadata (Google Maven) AND JetBrains
metadata (Maven Central) per artifact, stored as `cmp_published_stable` / `cmp_published_preview`
in the manifest.

## Adding an artifact

Append one entry to `ARTIFACTS` in `scripts/lib/registry.py` (key, group, artifact, repo_path,
src_pkg; optional samples config). Everything else — fetching, parsing, the matrix — is data-driven
from that table and needs no other change.
