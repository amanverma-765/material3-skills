"""Offline, deterministic unit tests for the material3-components engine.

No network: everything runs against committed fixtures / synthetic inputs.
Run:  python3 -m unittest discover -s tests   (from the skill root)
   or: python3 tests/test_m3.py
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

import apiparse
import matrix
import vers
import gradle
import versionmap
import kdoc
import snippet
import cache
import samples
import m3


def _mini():
    with open(os.path.join(FIX, "mini.api.txt")) as f:
        return apiparse.parse(f.read())


class TestApiParse(unittest.TestCase):
    def test_extracts_components(self):
        p = _mini()
        self.assertIn("Button", p["composables"])
        self.assertIn("LoadingIndicator", p["composables"])

    def test_drops_bytecode_only_variant(self):
        # Button has KotlinOnly + BytecodeOnly rows -> exactly one clean signature.
        p = _mini()
        self.assertEqual(len(p["composables"]["Button"]["signatures"]), 1)

    def test_renders_lambda_and_optional(self):
        sig = _mini()["composables"]["Button"]["signatures"][0]
        self.assertIn("onClick: () -> Unit", sig)
        self.assertIn("modifier: Modifier = …", sig)      # optional -> default
        self.assertIn("content: (RowScope) -> Unit", sig)  # FunctionN -> lambda
        self.assertIn("enabled: Boolean", sig)             # primitive normalized

    def test_experimental_detection(self):
        li = _mini()["composables"]["LoadingIndicator"]
        self.assertEqual(li["experimental"], ["ExperimentalMaterial3ExpressiveApi"])

    def test_deprecated_detection(self):
        self.assertTrue(_mini()["composables"]["OldWidget"]["deprecated"])

    def test_source_file_mapping(self):
        self.assertEqual(_mini()["composables"]["Button"]["source_file"], "Button.kt")

    def test_component_vs_helper_kind(self):
        names = apiparse.component_names(_mini())
        self.assertIn("Button", names)  # PascalCase == component

    def test_source_file_plain(self):
        self.assertEqual(apiparse._source_file_for("ButtonKt"), "Button.kt")

    def test_source_file_platform_suffix(self):
        # facade AndroidMenu_androidKt <- file AndroidMenu.android.kt
        self.assertEqual(
            apiparse._source_file_for("AndroidMenu_androidKt"),
            "AndroidMenu.android.kt")

    def test_source_file_none_for_non_facade(self):
        self.assertIsNone(apiparse._source_file_for("ButtonDefaults"))


class TestMatrix(unittest.TestCase):
    def _parsed(self, names, experimental=()):
        return {"composables": {
            n: {"name": n, "kind": "component", "signatures": [f"{n}()"],
                "experimental": list(experimental) if n in experimental else [],
                "deprecated": False, "kt_class": n + "Kt",
                "source_file": n + ".kt"}
            for n in names}, "classes": []}

    def test_four_cell_availability(self):
        parsed = {
            "android_stable": self._parsed(["Button"]),
            "android_preview": self._parsed(["Button", "LoadingIndicator"]),
            "cmp_stable": self._parsed(["Button"]),
            "cmp_preview": self._parsed(["Button"]),
        }
        merged = matrix.merge_artifact("material3", parsed)
        b = merged["Button"]["availability"]
        self.assertTrue(all(b.values()))
        li = merged["LoadingIndicator"]["availability"]
        self.assertTrue(li["android_preview"])
        self.assertFalse(li["android_stable"])
        self.assertFalse(li["cmp_stable"])

    def test_cmp_gap(self):
        parsed = {
            "android_preview": self._parsed(["NewThing"]),
            "cmp_preview": self._parsed([]),
        }
        merged = matrix.merge_artifact("material3", parsed)
        self.assertTrue(matrix.cmp_gap(merged["NewThing"]))

    def test_counts(self):
        parsed = {
            "android_stable": self._parsed(["A", "B"]),
            "android_preview": self._parsed(["A", "B", "C"]),
            "cmp_stable": self._parsed(["A"]),
            "cmp_preview": self._parsed(["A"]),
        }
        merged = matrix.merge_artifact("material3", parsed)
        c = matrix.summary_counts(merged)
        self.assertEqual(c["total_components"], 3)
        self.assertEqual(c["cmp_gap"], 2)  # B and C only in android


class TestVers(unittest.TestCase):
    def test_stable_classification(self):
        self.assertTrue(vers.is_stable("1.4.0"))
        self.assertFalse(vers.is_stable("1.5.0-alpha23"))
        self.assertFalse(vers.is_stable("1.4.0-rc01"))

    def test_latest_stable_ignores_alpha(self):
        versions = ["1.3.0", "1.4.0", "1.5.0-alpha23", "1.4.0-beta01"]
        self.assertEqual(vers.latest_stable(versions), "1.4.0")

    def test_latest_preview(self):
        versions = ["1.4.0", "1.5.0-alpha23", "1.5.0-alpha09"]
        self.assertEqual(vers.latest_preview(versions), "1.5.0-alpha23")

    def test_stable_api_candidate_is_beta01(self):
        self.assertEqual(vers.stable_api_candidates("1.4.2")[0], "1.4.0-beta01.txt")


class TestGradle(unittest.TestCase):
    def test_version_catalog_ref(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "gradle"))
            with open(os.path.join(d, "gradle", "libs.versions.toml"), "w") as f:
                f.write(
                    "[versions]\n"
                    'material3 = "1.3.1"\n'
                    "[libraries]\n"
                    'compose-material3 = { module = "androidx.compose.material3:material3", '
                    'version.ref = "material3" }\n'
                )
            res = gradle.resolve_project(d)
            self.assertEqual(res["found"].get("material3"), "1.3.1")

    def test_direct_coordinate_in_build_gradle(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "build.gradle.kts"), "w") as f:
                f.write('implementation("androidx.compose.material3:material3:1.2.1")\n')
            res = gradle.resolve_project(d)
            self.assertEqual(res["found"].get("material3"), "1.2.1")

    def test_missing_dep_is_noted_not_crash(self):
        with tempfile.TemporaryDirectory() as d:
            res = gradle.resolve_project(d)
            self.assertEqual(res["found"], {})
            self.assertTrue(res["notes"])


class TestVersionMap(unittest.TestCase):
    MD = (
        "| Compose Multiplatform version | Jetpack Compose version |\n"
        "|---|---|\n"
        "| [1.7.3](url) | 1.7.6 |\n"
        "| [1.7.0](url) | 1.7.1 |\n"
        "| [1.6.11](url) | 1.6.7 |\n"
    )

    def test_parse_and_lookup_exact(self):
        rows = versionmap.parse_table(self.MD)
        self.assertEqual(versionmap.jetpack_for_cmp(rows, "1.7.3"), "1.7.6")

    def test_lookup_nearest_below(self):
        rows = versionmap.parse_table(self.MD)
        self.assertEqual(versionmap.jetpack_for_cmp(rows, "1.7.2"), "1.7.1")


class TestKDoc(unittest.TestCase):
    def _src(self):
        with open(os.path.join(FIX, "Button.kt")) as f:
            return f.read()

    def test_extract_description_and_params(self):
        kd = kdoc.extract(self._src(), "Button")
        self.assertIn("Buttons help people", kd["description"])
        self.assertIn("onClick", kd["params"])
        self.assertTrue(kd["params"]["onClick"])

    def test_extract_sample_and_link(self):
        kd = kdoc.extract(self._src(), "Button")
        self.assertEqual(kd["samples"], ["androidx.compose.material3.samples.ButtonSample"])
        self.assertTrue(any("m3.material.io" in l for l in kd["links"]))

    def test_extension_receiver_fun(self):
        src = (
            "/**\n * A pane that animates.\n */\n"
            "@Composable\nfun ThreePaneScaffoldScope.AnimatedPane("
            "modifier: Modifier = Modifier) {}\n"
        )
        kd = kdoc.extract(src, "AnimatedPane")
        self.assertIsNotNone(kd)
        self.assertIn("animates", kd["description"])

    def test_skips_overload_without_kdoc(self):
        # First (deprecated) overload has no doc; the second does.
        src = (
            "@Deprecated @Composable\nfun Thing() {}\n\n"
            "/**\n * The real thing.\n */\n@Composable\nfun Thing(x: Int) {}\n"
        )
        kd = kdoc.extract(src, "Thing")
        self.assertIsNotNone(kd)
        self.assertIn("real thing", kd["description"])


class TestSnippet(unittest.TestCase):
    def test_synthesize_required_only_with_trailing_lambda(self):
        code, approx = snippet.synthesize(
            "Button", "Button(onClick: () -> Unit, modifier: Modifier = …, "
                      "content: (RowScope) -> Unit)")
        self.assertIn("onClick = {}", code)
        self.assertNotIn("modifier", code)   # optional dropped
        self.assertIn("Text(", code)         # trailing content lambda
        self.assertTrue(approx)

    def test_real_sample_preferred(self):
        rec = {"name": "Button", "signatures": ["Button()"],
               "experimental_by_channel": {c: [] for c in matrix.CELLS}}
        out = snippet.build(rec, real_sample="fun ButtonSample() { Button(onClick = {}) {} }")
        self.assertEqual(out["source"], "@sample")


def _rec(name="Thing", artifact="material3", availability=None,
         sigs_by_ch=None, gradle_coords=None):
    a = {c: False for c in matrix.CELLS}
    a.update(availability or {})
    return {
        "name": name, "artifact": artifact, "kind": "component",
        "availability": a,
        "experimental_by_channel": {c: [] for c in matrix.CELLS},
        "signatures": [f"{name}()"], "deprecated": False,
        "signatures_by_channel": sigs_by_ch or {},
        "gradle": gradle_coords or {"android": "androidx.compose.material3:material3",
                                    "cmp": "org.jetbrains.compose.material3:material3"},
    }


def _proj(found=None, flavors=None, is_cmp=False):
    return {"found": found or {}, "flavors": flavors or {},
            "is_cmp_project": is_cmp, "cmp_version": None,
            "compose_bom": None, "sources": [], "notes": []}


_MANIFEST = {"generated_at": "2026-07-06T00:00:00Z", "artifacts": {"material3": {
    "android_stable": "1.4.0", "android_preview": "1.5.0-alpha23",
    "cmp_stable": "1.4.0", "cmp_preview": "fork-head",
    "cmp_published_stable": "1.9.0", "cmp_published_preview": "1.12.0-alpha03",
}}}


class TestProjectVerdict(unittest.TestCase):
    def test_stable_pin_current_minor_available(self):
        rec = _rec(availability={"android_stable": True, "android_preview": True})
        v = m3._project_verdict(rec, _proj({"material3": "1.4.0"}), _MANIFEST)
        self.assertIn("✅", v)

    def test_stable_pin_preview_only_component_blocked(self):
        rec = _rec(availability={"android_preview": True})
        v = m3._project_verdict(rec, _proj({"material3": "1.4.0"}), _MANIFEST)
        self.assertIn("⛔", v)
        self.assertIn("1.5.0-alpha23", v)

    def test_older_pin_verified_absent_via_pin_api(self):
        # Component in latest stable but NOT in the pinned 1.3.x api file.
        rec = _rec(availability={"android_stable": True, "android_preview": True})
        pinned = {"composables": {}, "classes": []}  # not present in 1.3
        with mock.patch.object(m3, "_pin_api", return_value=pinned):
            v = m3._project_verdict(rec, _proj({"material3": "1.3.1"}), _MANIFEST)
        self.assertIn("⛔ NOT in your stable 1.3.1", v)

    def test_older_pin_verified_present(self):
        rec = _rec(availability={"android_stable": True, "android_preview": True})
        pinned = {"composables": {"Thing": {"signatures": ["Thing()"]}}, "classes": []}
        with mock.patch.object(m3, "_pin_api", return_value=pinned):
            v = m3._project_verdict(rec, _proj({"material3": "1.3.1"}), _MANIFEST)
        self.assertIn("✅", v)
        self.assertIn("verified", v)

    def test_older_pin_offline_is_honest(self):
        rec = _rec(availability={"android_stable": True, "android_preview": True})
        with mock.patch.object(m3, "_pin_api", return_value=None):
            v = m3._project_verdict(rec, _proj({"material3": "1.3.1"}), _MANIFEST)
        self.assertIn("cannot verify", v)
        self.assertNotIn("✅", v)

    def test_cmp_project_android_only_blocked(self):
        rec = _rec(availability={"android_preview": True})
        v = m3._project_verdict(rec, _proj(is_cmp=True), _MANIFEST)
        self.assertIn("Android-only", v)
        self.assertIn("⛔", v)

    def test_cmp_project_stable_gets_jetbrains_coordinate(self):
        rec = _rec(availability={"android_stable": True, "cmp_stable": True,
                                 "cmp_preview": True})
        v = m3._project_verdict(rec, _proj(is_cmp=True), _MANIFEST)
        self.assertIn("org.jetbrains.compose.material3:material3:1.9.0", v)

    def test_cmp_project_fork_only_is_honest(self):
        rec = _rec(availability={"android_preview": True, "cmp_preview": True})
        v = m3._project_verdict(rec, _proj(is_cmp=True), _MANIFEST)
        self.assertIn("1.12.0-alpha03", v)  # published alpha, not fork HEAD claim

    def test_alpha_pin_sees_preview(self):
        rec = _rec(availability={"android_preview": True})
        v = m3._project_verdict(rec, _proj({"material3": "1.5.0-alpha23"}), _MANIFEST)
        self.assertIn("✅", v)


class TestSelectSignatures(unittest.TestCase):
    BY_CH = {"stable": ["Thing(a: Int)"], "preview": ["Thing(a: Int, b: Shapes)"]}

    def test_stable_pin_gets_stable_signatures(self):
        rec = _rec(sigs_by_ch=self.BY_CH)
        sigs, label = m3._select_signatures(rec, "1.4.0", _MANIFEST)
        self.assertEqual(sigs, ["Thing(a: Int)"])
        self.assertIn("stable", label)

    def test_alpha_pin_gets_preview_signatures(self):
        rec = _rec(sigs_by_ch=self.BY_CH)
        sigs, _ = m3._select_signatures(rec, "1.5.0-alpha23", _MANIFEST)
        self.assertIn("b: Shapes", sigs[0])

    def test_older_pin_uses_exact_pin_file(self):
        rec = _rec(sigs_by_ch=self.BY_CH)
        pinned = {"composables": {"Thing": {"signatures": ["Thing()"]}}}
        with mock.patch.object(m3, "_pin_api", return_value=pinned):
            sigs, label = m3._select_signatures(rec, "1.3.1", _MANIFEST)
        self.assertEqual(sigs, ["Thing()"])
        self.assertIn("exact for your 1.3.1", label)

    def test_no_pin_defaults_to_stable(self):
        rec = _rec(sigs_by_ch=self.BY_CH)
        sigs, label = m3._select_signatures(rec, None, _MANIFEST)
        self.assertEqual(sigs, ["Thing(a: Int)"])


class TestCacheRobustness(unittest.TestCase):
    def test_read_json_corrupt_returns_none(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write('{"truncated": ')
            p = f.name
        try:
            self.assertIsNone(cache.read_json(p))
        finally:
            os.remove(p)

    def test_read_json_missing_returns_none(self):
        self.assertIsNone(cache.read_json("/nonexistent/x.json"))

    def test_atomic_write_valid_json(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(cache, "DATA", d), \
                 mock.patch.object(cache, "ANDROID_DIR", os.path.join(d, "a")), \
                 mock.patch.object(cache, "CMP_DIR", os.path.join(d, "c")):
                p = os.path.join(d, "out.json")
                cache.write_json(p, {"k": [1, 2]})
                self.assertEqual(cache.read_json(p), {"k": [1, 2]})
                # no stray temp files left behind
                self.assertEqual([f for f in os.listdir(d)
                                  if f.startswith(".tmp-")], [])

    def test_meta_shape(self):
        m = cache.meta(_MANIFEST)
        self.assertIn("stale", m)
        self.assertIn("generated_at", m)


class TestApiparseAnnotations(unittest.TestCase):
    def test_paren_annotation_composable_survives(self):
        txt = (
            "// Signature format: 4.0\n"
            "package androidx.compose.material3 {\n"
            "  public final class BarKt {\n"
            '    method @KotlinOnly @Deprecated(message="use X, or Y") '
            "@RequiresApi(23) @androidx.compose.runtime.Composable public "
            "static void Bar(optional androidx.compose.ui.Modifier modifier);\n"
            "  }\n"
            "}\n"
        )
        p = apiparse.parse(txt)
        self.assertIn("Bar", p["composables"])

    def test_strip_annotation_args_keeps_names(self):
        s = apiparse._strip_annotation_args('@Deprecated(message="a, b") @Composable void X')
        self.assertIn("@Deprecated", s)
        self.assertIn("@Composable", s)
        self.assertNotIn("message", s)


class TestGradleCmp(unittest.TestCase):
    TOML = '''
[versions]
compose-plugin = "1.7.3"
jb-material3 = "1.9.0"
[libraries]
material3 = { module = "org.jetbrains.compose.material3:material3", version = { ref = "jb-material3" } }
[plugins]
jetbrainsCompose = { id = "org.jetbrains.compose", version.ref = "compose-plugin" }
'''

    def _project(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "gradle"))
        with open(os.path.join(d, "gradle", "libs.versions.toml"), "w") as f:
            f.write(self.TOML)
        return d

    def test_jetbrains_flavor_and_inline_ref(self):
        r = gradle.resolve_project(self._project())
        self.assertEqual(r["found"]["material3"], "1.9.0")
        self.assertEqual(r["flavors"]["material3"], "jetbrains")

    def test_plugins_table_cmp_version(self):
        r = gradle.resolve_project(self._project())
        self.assertEqual(r["cmp_version"], "1.7.3")

    def test_is_cmp_project_flag(self):
        self.assertTrue(gradle.resolve_project(self._project())["is_cmp_project"])
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "build.gradle.kts"), "w") as f:
                f.write('implementation("androidx.compose.material3:material3:1.2.1")\n')
            self.assertFalse(gradle.resolve_project(d)["is_cmp_project"])


class TestVerKeyEdge(unittest.TestCase):
    def test_stable_above_rc(self):
        self.assertGreater(vers.ver_key("1.4.0"), vers.ver_key("1.4.0-rc01"))

    def test_alpha10_above_alpha9(self):
        self.assertGreater(vers.ver_key("1.5.0-alpha10"), vers.ver_key("1.5.0-alpha09"))

    def test_four_segment(self):
        self.assertGreater(vers.ver_key("1.4.0.1"), vers.ver_key("1.4.0"))

    def test_dev_below_alpha(self):
        self.assertLess(vers.ver_key("1.4.0-dev05"), vers.ver_key("1.4.0-alpha01"))


class TestMatrixChannels(unittest.TestCase):
    def test_signatures_by_channel_split(self):
        stable = {"composables": {"X": {"name": "X", "kind": "component",
                  "signatures": ["X(a: Int)"], "experimental": [],
                  "deprecated": False, "kt_class": "XKt", "source_file": "X.kt"}},
                  "classes": []}
        preview = {"composables": {"X": {"name": "X", "kind": "component",
                   "signatures": ["X(a: Int, b: Shapes)"], "experimental": [],
                   "deprecated": False, "kt_class": "XKt", "source_file": "X.kt"}},
                   "classes": []}
        merged = matrix.merge_artifact("material3", {
            "android_stable": stable, "android_preview": preview})
        ch = merged["X"]["signatures_by_channel"]
        self.assertEqual(ch["stable"], ["X(a: Int)"])
        self.assertEqual(ch["preview"], ["X(a: Int, b: Shapes)"])


class TestDidYouMean(unittest.TestCase):
    def test_typo_suggestion(self):
        comps = {"Button": {}, "TextButton": {}, "Card": {}}
        self.assertIn("Button", m3._did_you_mean("Buton", comps))


class TestSamplesBalanced(unittest.TestCase):
    def test_lambda_param_fun(self):
        s = "fun X(onClick: () -> Unit) {\n    Button(onClick = onClick) {}\n}\n"
        body = samples._extract_function(s, "a.b.X")
        self.assertIsNotNone(body)
        self.assertIn("Button(", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
