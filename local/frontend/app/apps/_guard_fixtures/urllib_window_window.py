# Guard test fixture — expect AR-H02 when scanned. Not imported by runtime.
import urllib.request


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.read()
