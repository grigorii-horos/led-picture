"""Talk to a picture over its HTTP API (docs/http-api.md): upload, play, delete, list, status, flags.
Only the standard library, so led.py and flags.py run without extra packages."""
import json
import urllib.error
import urllib.parse
import urllib.request


class BoardError(Exception):
    pass


class Board:
    def __init__(self, host, token=None, timeout=10):
        self.host, self.token, self.timeout = host, token, timeout

    def _call(self, method, path, params=None, body=None, timeout=None):
        url = f"http://{self.host}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"X-Token": self.token} if self.token else {}
        if body is not None:
            headers["Content-Type"] = "application/octet-stream"
        elif method == "POST":
            body = b""
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            data = e.read()
            try:
                msg = json.loads(data).get("error") or e.reason
            except ValueError:
                msg = e.reason
            if e.code == 401:
                msg = f"wrong or missing token ({msg})"
            raise BoardError(f"{self.host}: {msg}") from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise BoardError(f"cannot reach the picture at {self.host}: {reason}") from None
        try:
            out = json.loads(data)
        except ValueError:
            raise BoardError(f"{self.host}: not a picture's answer: {data[:80]!r}") from None
        if isinstance(out, dict) and out.get("ok") is False:
            raise BoardError(f"{self.host}: {out.get('error', 'failed')}")
        return out

    def status(self):
        return self._call("GET", "/api/status")

    def list(self):
        return self._call("GET", "/api/list")["names"]

    def upload(self, name, blob):
        """returns the library's free KB after it; the picture plays it right away"""
        return self._call("POST", "/api/upload", {"name": name}, body=bytes(blob),
                          timeout=max(self.timeout, 150))["free_kb"]   # > the board's own 120 s

    def play(self, name):
        self._call("POST", "/api/play", {"name": name})

    def delete(self, name):
        self._call("POST", "/api/delete", {"name": name})

    def flags(self, set="", clear=""):
        return self._call("POST", "/api/flags", {"set": set, "clear": clear}).get("flags")
