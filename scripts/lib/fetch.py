"""Tiny stdlib HTTP GET with timeout, one retry, and in-process memo.

No third-party deps on purpose: this skill must run anywhere `python3` exists,
with zero `pip install`. Network failures return None so callers can degrade to
the committed cache instead of crashing.

Only DEFINITIVE outcomes are memoized (200 body, 404 miss). Transient errors
(timeout, DNS, 5xx) return None without caching, so a later call for the same
URL in the same refresh can still succeed — otherwise one hiccup silently
blanks an artifact for the whole run and the incomplete cache looks "fresh".
"""

import urllib.request
import urllib.error

_TIMEOUT = 12
_UA = "material3-components-skill/1.0 (+https://github.com/androidx/androidx)"
_memo = {}


def get_text(url, retries=1):
    """GET a URL, return its body as text, or None on any failure/non-200."""
    if url in _memo:
        return _memo[url]
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                if resp.status != 200:
                    continue  # transient-ish; retry, don't memoize
                text = resp.read().decode("utf-8", errors="replace")
                _memo[url] = text
                return text
        except urllib.error.HTTPError as e:
            if e.code == 404:
                # Definitive "not present" — safe to memoize.
                _memo[url] = None
                return None
            # 5xx etc.: retry, don't memoize.
        except (urllib.error.URLError, TimeoutError, OSError):
            pass  # transient: retry, don't memoize
    return None


def exists(url):
    """True if the URL is fetchable (200)."""
    return get_text(url) is not None


def online():
    """Cheap connectivity probe against a stable endpoint."""
    try:
        req = urllib.request.Request(
            "https://dl.google.com/generate_204", headers={"User-Agent": _UA}
        )
        with urllib.request.urlopen(req, timeout=6):
            return True
    except Exception:
        return False
