"""Static registry of the Material 3 artifact family.

This is the ONLY place that hard-codes upstream layout. Everything downstream
(fetching, parsing, diffing) is data-driven from this table, so adding a new
artifact is a one-entry change. Verified live 2026-07-06: every path below
returns 200 on both androidx-main and the JetBrains CMP fork (jb-main).
"""

# Repo roots (raw file access).
ANDROIDX_RAW = "https://raw.githubusercontent.com/androidx/androidx/androidx-main"
CMP_RAW = "https://raw.githubusercontent.com/JetBrains/compose-multiplatform-core/jb-main"
# Google Maven (androidx version metadata).
GMAVEN = "https://dl.google.com/dl/android/maven2"
# Maven Central (JetBrains-published CMP artifacts — their OWN version line;
# e.g. org.jetbrains.compose.material3:material3:1.9.0 is "based on" androidx
# material3 1.4.0. The androidx coordinate ships android+stubs only, so KMP
# commonMain must use the org.jetbrains coordinate).
MAVEN_CENTRAL = "https://repo1.maven.org/maven2"
# CMP <-> androidx version mapping doc.
CMP_VERSIONING = (
    "https://raw.githubusercontent.com/JetBrains/compose-multiplatform"
    "/master/VERSIONING.md"
)

# Each artifact:
#   key            short id used on the CLI / in data files
#   group          maven group (two independent version lines live here)
#   artifact       maven artifact id
#   repo_path      path inside both androidx-main AND the CMP fork (identical layout)
#   src_pkg        package dir under src/commonMain/kotlin for KDoc/source lookup
#   jb_group       maven group of the JetBrains-published CMP artifact (Maven Central)
#
# repo_path/api/<version>.txt and repo_path/api/current.txt hold the signatures.
# repo_path/src/commonMain/kotlin/<src_pkg>/<File>.kt holds KDoc + @sample refs.
ARTIFACTS = [
    {
        "key": "material3",
        "jb_group": "org.jetbrains.compose.material3",
        "group": "androidx.compose.material3",
        "artifact": "material3",
        "repo_path": "compose/material3/material3",
        "src_pkg": "androidx/compose/material3",
        # Real, compilable @sample sources (old-style src/main/java layout).
        "samples_path": "compose/material3/material3/samples/src/main/java",
        "samples_pkg": "androidx/compose/material3/samples",
    },
    {
        "key": "window-size-class",
        "jb_group": "org.jetbrains.compose.material3",
        "group": "androidx.compose.material3",
        "artifact": "material3-window-size-class",
        "repo_path": "compose/material3/material3-window-size-class",
        "src_pkg": "androidx/compose/material3/windowsizeclass",
    },
    {
        "key": "adaptive-navigation-suite",
        "jb_group": "org.jetbrains.compose.material3",
        "group": "androidx.compose.material3",
        "artifact": "material3-adaptive-navigation-suite",
        "repo_path": "compose/material3/material3-adaptive-navigation-suite",
        "src_pkg": "androidx/compose/material3/adaptive/navigationsuite",
    },
    {
        "key": "adaptive",
        "jb_group": "org.jetbrains.compose.material3.adaptive",
        "group": "androidx.compose.material3.adaptive",
        "artifact": "adaptive",
        "repo_path": "compose/material3/adaptive/adaptive",
        "src_pkg": "androidx/compose/material3/adaptive",
    },
    {
        "key": "adaptive-layout",
        "jb_group": "org.jetbrains.compose.material3.adaptive",
        "group": "androidx.compose.material3.adaptive",
        "artifact": "adaptive-layout",
        "repo_path": "compose/material3/adaptive/adaptive-layout",
        "src_pkg": "androidx/compose/material3/adaptive/layout",
    },
    {
        "key": "adaptive-navigation",
        "jb_group": "org.jetbrains.compose.material3.adaptive",
        "group": "androidx.compose.material3.adaptive",
        "artifact": "adaptive-navigation",
        "repo_path": "compose/material3/adaptive/adaptive-navigation",
        "src_pkg": "androidx/compose/material3/adaptive/navigation",
    },
]

BY_KEY = {a["key"]: a for a in ARTIFACTS}


def maven_metadata_url(art):
    """Google Maven metadata XML listing every published version of an artifact."""
    group_path = art["group"].replace(".", "/")
    return f"{GMAVEN}/{group_path}/{art['artifact']}/maven-metadata.xml"


def api_url(root, art, filename):
    """URL of an api signature file (`current.txt` or `<version>.txt`)."""
    return f"{root}/{art['repo_path']}/api/{filename}"


# Composables live across source sets; `_android.kt` files sit in androidMain.
_SOURCE_SETS = ["commonMain", "androidMain", "jbMain", "skikoMain"]


def source_url(root, art, file_kt, source_set="commonMain"):
    """URL of a source .kt file (for KDoc / @sample extraction)."""
    return (
        f"{root}/{art['repo_path']}/src/{source_set}/kotlin/"
        f"{art['src_pkg']}/{file_kt}"
    )


def source_url_candidates(root, art, file_kt):
    """Candidate source URLs across source sets (commonMain first)."""
    return [source_url(root, art, file_kt, ss) for ss in _SOURCE_SETS]


def samples_url(root, art, samples_file):
    """URL of a samples .kt file, or None if the artifact has no samples config."""
    if not art.get("samples_path"):
        return None
    return f"{root}/{art['samples_path']}/{art['samples_pkg']}/{samples_file}"


def jb_maven_metadata_url(art):
    """Maven Central metadata for the JetBrains-published CMP artifact."""
    group_path = art["jb_group"].replace(".", "/")
    return f"{MAVEN_CENTRAL}/{group_path}/{art['artifact']}/maven-metadata.xml"


def gradle_coordinate(art):
    """The Android (androidx) Gradle coordinate (without version)."""
    return f"{art['group']}:{art['artifact']}"


def gradle_coordinates(art):
    """Both audience-specific coordinates.

    `android` targets consume androidx; KMP commonMain must use the JetBrains
    coordinate (the androidx artifact ships android + non-functional stubs).
    """
    return {
        "android": f"{art['group']}:{art['artifact']}",
        "cmp": f"{art['jb_group']}:{art['artifact']}",
    }
