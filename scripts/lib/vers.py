"""Version-string helpers: parse maven metadata, classify stable vs preview,
and map a version to the right api signature filename.

Key upstream convention: androidx FREEZES public API at `-beta01`. A stable
release `1.4.2` therefore has no `1.4.2.txt`; its API is `1.4.0-beta01.txt`.
Bleeding-edge alphas only exist in `current.txt`.
"""

import re
import xml.etree.ElementTree as ET

_PRERELEASE = re.compile(r"-(alpha|beta|rc|dev|snapshot)", re.IGNORECASE)


def parse_metadata(xml_text):
    """All <version> strings from a Google Maven maven-metadata.xml."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    return [v.text for v in root.iter("version") if v.text]


def is_stable(v):
    return not _PRERELEASE.search(v)


def ver_key(v):
    """Sortable key: (numeric tuple, prerelease-rank, stage-number).

    Stable sorts above rc > beta > alpha > dev/snapshot of the same numbers;
    4-segment versions (1.4.0.1) sort above their 3-segment base.
    """
    base = v.split("-", 1)[0]  # numeric part only — don't count digits in "-alpha23"
    nums = tuple(int(n) for n in re.findall(r"\d+", base)[:4])
    nums = nums + (0,) * (4 - len(nums))
    rank = {"dev": -2, "snapshot": -2, "alpha": 0, "beta": 1, "rc": 2}
    m = _PRERELEASE.search(v)
    if m:
        stage = m.group(1).lower()
        nm = re.search(r"-(?:alpha|beta|rc|dev|snapshot)0*(\d+)", v, re.IGNORECASE)
        stage_num = int(nm.group(1)) if nm else 0
        return (nums, rank.get(stage, -1), stage_num)
    return (nums, 99, 0)  # stable ranks above any prerelease of same numbers


def latest_stable(versions):
    stables = [v for v in versions if is_stable(v)]
    return max(stables, key=ver_key) if stables else None


def latest_preview(versions):
    """Newest version overall (usually an alpha); None if list empty."""
    return max(versions, key=ver_key) if versions else None


def major_minor(v):
    nums = re.findall(r"\d+", v)
    if len(nums) >= 2:
        return f"{nums[0]}.{nums[1]}"
    return v


def stable_api_candidates(stable_version):
    """Filenames to try (in order) for a stable version's frozen API."""
    mm = major_minor(stable_version)
    return [f"{mm}.0-beta01.txt", f"{stable_version}.txt", "current.txt"]
