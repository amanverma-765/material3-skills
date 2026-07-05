"""Resolve a KDoc @sample reference to a real, compilable function body.

androidx groups samples by the component's source file: samples for anything in
`Button.kt` live in `ButtonSamples.kt`. So from a component's `source_file` we
derive the samples filename, fetch it, and slice out the referenced function.
These bodies are real usage the library authors maintain — far more trustworthy
than a signature-synthesized guess.
"""

import re

import registry
import fetch


def samples_filename(source_file):
    """Button.kt -> ButtonSamples.kt."""
    if not source_file or not source_file.endswith(".kt"):
        return None
    return source_file[:-3] + "Samples.kt"


def _extract_function(text, fq_or_name):
    """Slice the body of `fun <name>(...)` (balanced braces) from a .kt file.

    The param list is matched with a balanced-paren scan so samples that take
    lambda params — `fun X(onClick: () -> Unit) {` — still resolve.
    """
    name = fq_or_name.split(".")[-1]
    m = re.search(r"fun\s+" + re.escape(name) + r"\s*\(", text)
    if not m:
        return None
    start = m.start()
    # Walk past the balanced param list, then expect the body's `{`.
    i = text.index("(", m.start())
    depth = 0
    while i < len(text):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                break
        i += 1
    brace = text.find("{", i)
    if brace == -1:
        return None
    depth = 0
    for i in range(brace, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1].strip()
    return None


def fetch_sample(art, source_file, sample_ref):
    """Return the source of one @sample function, or None."""
    fname = samples_filename(source_file)
    if not fname:
        return None
    url = registry.samples_url(registry.ANDROIDX_RAW, art, fname)
    if not url:
        return None
    text = fetch.get_text(url)
    if not text:
        return None
    return _extract_function(text, sample_ref)
