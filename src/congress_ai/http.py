"""GET with retries and an on-disk cache, for api.congress.gov and GovInfo.

Both take an api.data.gov key: CONGRESS_API_KEY (GOVINFO_API_KEY if set, else the same key, for GovInfo).
Keys are sent as a query parameter and never logged; error messages strip them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests

UA = {"User-Agent": "congress-ai-weekly (github.com/abigailhaddad/congress-ai-weekly)"}
CACHE: Path | None = None   # set by run.py; responses for immutable URLs are cached here
_last = {"api.congress.gov": 0.0}


class NotFound(RuntimeError):
    pass


def congress_key() -> str:
    k = os.environ.get("CONGRESS_API_KEY", "").strip()
    if not k:
        raise SystemExit("CONGRESS_API_KEY is not set (an api.data.gov key; see README)")
    return k


def govinfo_key() -> str:
    return os.environ.get("GOVINFO_API_KEY", "").strip() or congress_key()


def _scrub(s: str) -> str:
    return re.sub(r"api_key=[^&\s]+", "api_key=***", s)


def get(url: str, params: dict | None = None, key: str | None = None, cache: bool = False,
        binary: bool = False, timeout: int = 120):
    """GET url; JSON unless binary (bytes) or the response isn't JSON (text). 404 raises NotFound."""
    params = dict(params or {})
    ck = None
    if cache and CACHE is not None:
        ck = CACHE / hashlib.sha1((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
        if ck.exists():
            raw = ck.read_bytes()
            return raw if binary else _decode(raw)
    if key == "congress":
        params["api_key"] = congress_key()
        # api.congress.gov allows 5,000 requests an hour: keep under ~1.3 a second
        wait = 0.75 - (time.time() - _last["api.congress.gov"])
        if wait > 0:
            time.sleep(wait)
        _last["api.congress.gov"] = time.time()
    elif key == "govinfo":
        params["api_key"] = govinfo_key()
    last = None
    for i in range(5):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
        except requests.RequestException as exc:
            last = type(exc).__name__
        else:
            if r.status_code == 200:
                if ck is not None:
                    ck.parent.mkdir(parents=True, exist_ok=True)
                    ck.write_bytes(r.content)
                return r.content if binary else _decode(r.content)
            if r.status_code == 404:
                raise NotFound(_scrub(f"404 {url}"))
            last = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        time.sleep(4 * (i + 1))
    raise RuntimeError(_scrub(f"GET {url} failed: {last}"))


def _decode(raw: bytes):
    t = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(t)
    except ValueError:
        return t
