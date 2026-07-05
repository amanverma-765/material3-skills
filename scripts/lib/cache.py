"""On-disk cache layout + freshness.

The `data/` dir ships with the skill so every command works offline on first
use; `refresh` regenerates it. Resolution order for the data directory:

1. `M3_DATA_DIR` env override (always wins, read and write)
2. `<skill>/data` (the committed cache)
3. `~/.cache/material3-components` (fallback when the skill dir is read-only)

Readers pick the first candidate that has a manifest; `refresh` picks the
first it can actually write to (skills are often installed read-only).

Writes are atomic (temp file + os.replace) and reads never raise on corrupt
JSON — a half-written cache degrades to "no cache", not a traceback.
# ponytail: no lockfile; concurrent refresh is last-writer-wins, atomic per file
"""

import json
import os
import tempfile
from datetime import datetime, timezone

# scripts/lib/cache.py -> skill root is two levels up.
SKILL_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
_FALLBACK_DIR = os.path.expanduser("~/.cache/material3-components")

STALE_DAYS = 14


def _candidates():
    dirs = []
    env = os.environ.get("M3_DATA_DIR")
    if env:
        dirs.append(env)
    dirs.append(os.path.join(SKILL_ROOT, "data"))
    dirs.append(_FALLBACK_DIR)
    return dirs


def _pick_read_dir():
    """First candidate holding a manifest; else the skill default."""
    for d in _candidates():
        if os.path.exists(os.path.join(d, "manifest.json")):
            return d
    return _candidates()[0]


def _derive_paths(base):
    global DATA, ANDROID_DIR, CMP_DIR, MANIFEST, COMPONENTS, MATRIX_MD
    DATA = base
    ANDROID_DIR = os.path.join(base, "android")
    CMP_DIR = os.path.join(base, "cmp")
    MANIFEST = os.path.join(base, "manifest.json")
    COMPONENTS = os.path.join(base, "components.json")
    MATRIX_MD = os.path.join(base, "matrix.md")


_derive_paths(_pick_read_dir())


def ensure_writable():
    """Switch DATA to the first writable candidate; None if there is none.

    Called by `refresh` before writing. May repoint the module-level paths at
    the ~/.cache fallback when the skill install is read-only.
    """
    for d in _candidates():
        try:
            os.makedirs(os.path.join(d, "android"), exist_ok=True)
            os.makedirs(os.path.join(d, "cmp"), exist_ok=True)
            probe = os.path.join(d, ".write-probe")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            _derive_paths(d)
            return d
        except OSError:
            continue
    return None


def ensure_dirs():
    for d in (DATA, ANDROID_DIR, CMP_DIR):
        os.makedirs(d, exist_ok=True)


def _atomic_write(path, write_fn):
    ensure_dirs()
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            write_fn(f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def write_json(path, obj):
    _atomic_write(path, lambda f: (json.dump(obj, f, indent=2, sort_keys=True),
                                   f.write("\n")))


def write_text(path, text):
    _atomic_write(path, lambda f: f.write(text))


def read_json(path):
    """Load JSON or return None — corrupt/truncated cache must not raise."""
    try:
        with open(path) as f:
            return json.load(f)
    except (ValueError, OSError):
        return None


def read_text(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_manifest():
    return read_json(MANIFEST)


def load_components():
    return read_json(COMPONENTS)


def age_days(manifest):
    """Whole days since the cache was generated, or None if unknown."""
    if not manifest or "generated_at" not in manifest:
        return None
    try:
        gen = datetime.strptime(
            manifest["generated_at"], "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - gen).days


def is_stale(manifest):
    d = age_days(manifest)
    return d is None or d >= STALE_DAYS


def meta(manifest):
    """The staleness envelope embedded in every JSON payload."""
    return {
        "generated_at": (manifest or {}).get("generated_at"),
        "age_days": age_days(manifest),
        "stale": is_stale(manifest),
    }
