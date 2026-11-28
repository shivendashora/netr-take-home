"""HTTP client for Zepto's API: looks like Chrome, waits between calls, retries on errors."""
import json, random, sys, time, uuid
import urllib.parse

from ..config import APP_VERSION, COOKIE_FILE, HERE, IDS_FILE


class Blocked(Exception):
    """Raised when Zepto refuses us (bot check or login problem), so we stop cleanly."""
    pass


class Client:
    """Sends requests to Zepto: looks like Chrome, waits between calls, retries on errors."""

    def __init__(self, min_gap=1.5):
        try:
            from curl_cffi import requests as cr
        except ImportError:
            sys.exit("pip install curl_cffi")
        self.cr = cr
        self.s = cr.Session(impersonate="chrome")

        # Load the cookies copied from the browser
        if COOKIE_FILE.exists():
            raw = COOKIE_FILE.read_text(encoding="utf-8").strip()
            if raw.lower().startswith("cookie:"):
                raw = raw[7:]
            for part in raw.split(";"):
                k, _, v = part.strip().partition("=")
                if k:
                    self.s.cookies.set(k, v, domain=".zepto.com")

        # Reuse the same device/session ids every run (create them the first time)
        ids = json.loads(IDS_FILE.read_text()) if IDS_FILE.exists() else {}
        if not ids:
            ids = {"device_id": str(uuid.uuid4()), "session_id": str(uuid.uuid4())}
            IDS_FILE.write_text(json.dumps(ids))
        self.ids = ids

        # Headers the Zepto web app sends with every request
        self.base = {
            "accept": "application/json, text/plain, */*", "origin": "https://www.zepto.com",
            "referer": "https://www.zepto.com/", "platform": "WEB", "app_sub_platform": "WEB",
            "app_version": APP_VERSION, "appversion": APP_VERSION, "tenant": "ZEPTO", "source": "DIRECT",
            "marketplace_type": "SUPER_SAVER", "auth_from_cookie": "true", "auth_revamp_flow": "v2",
            "device_id": ids["device_id"], "deviceid": ids["device_id"],
            "session_id": ids["session_id"], "sessionid": ids["session_id"],
        }

        # Optional: headers copied from your own browser, which override the defaults above
        bh = HERE / "browser_headers.json"
        if bh.exists():
            extra = json.loads(bh.read_text(encoding="utf-8"))
            self.base.update(extra)
            self.ids = {"device_id": extra.get("device_id", ids["device_id"]),
                        "session_id": extra.get("session_id", ids["session_id"])}

        # Send the XSRF cookie back as a header, like the site does
        xsrf = self.s.cookies.get("XSRF-TOKEN")
        if xsrf and "x-xsrf-token" not in self.base:
            self.base["x-xsrf-token"] = urllib.parse.unquote(xsrf)
        self.min_gap, self._last = min_gap, 0.0

    def _pace(self):
        """Wait so requests are at least min_gap seconds apart (plus a little randomness)."""
        wait = self.min_gap + random.uniform(0, 0.8) - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def call(self, method, url, *, headers=None, params=None, json=None, tries=5):
        """Make one API call. Retries on rate limits and server errors; stops if blocked."""
        for attempt in range(1, tries + 1):
            self._pace()
            rid = str(uuid.uuid4())
            h = {**self.base, "request_id": rid, "requestid": rid, **(headers or {})}
            try:
                r = self.s.request(method, url, headers=h, params=params, json=json, timeout=25)
            except self.cr.errors.RequestsError as e:
                err = f"network: {e}"
            else:
                # Bot check: no point retrying, the cookie needs refreshing
                if r.headers.get("x-amzn-waf-action"):
                    raise Blocked(f"AWS WAF '{r.headers.get('x-amzn-waf-action')}' (HTTP {r.status_code}) on {url}. "
                                  "The aws-waf-token in cookies.txt is missing/expired - copy a fresh cookie "
                                  "header from your browser and re-run; finished pages are kept.")
                # Not logged in / not allowed
                if r.status_code in (401, 403):
                    raise Blocked(f"HTTP {r.status_code} on {url}: {r.text[:300]}")
                # Too many requests or server error: wait (as told, if told) and retry
                if r.status_code == 429 or r.status_code >= 500:
                    err = f"HTTP {r.status_code}"
                    ra = r.headers.get("retry-after")
                    if ra and ra.isdigit():
                        time.sleep(int(ra))
                elif r.ok:
                    try:
                        return r.json()
                    except ValueError:
                        err = "non-JSON 200"
                else:
                    raise RuntimeError(f"HTTP {r.status_code} {url}: {r.text[:300]}")
            # Wait longer after each failure (2s, 4s, 8s...) before trying again
            backoff = min(60, 2 ** attempt) + random.uniform(0, 1)
            print(f"   retry {attempt}/{tries} after {err}; sleeping {backoff:.0f}s", flush=True)
            time.sleep(backoff)
        raise RuntimeError(f"gave up on {url} after {tries} tries")
