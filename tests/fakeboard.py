"""A fake board speaking the HTTP API of firmware/player.h (docs/http-api.md), for tests."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class FakeBoard:
    def __init__(self, w=13, h=11, token=None):
        self.w, self.h, self.token = w, h, token
        self.lib, self.playing, self.flags, self.requests = {}, "", {}, []
        self.drop_upload = False           # close the connection halfway through the next upload body
        board = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def handle_any(self, method):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                board.requests.append((method, u.path, q))
                if board.token and self.headers.get("X-Token") != board.token:
                    return self.reply(401, {"ok": False, "error": "token"})
                n = int(self.headers.get("Content-Length") or 0)
                if u.path == "/api/upload" and board.drop_upload:
                    board.drop_upload = False
                    self.rfile.read(n // 2)
                    self.connection.close()
                    return
                body = self.rfile.read(n) if n else b""
                if u.path == "/api/status":
                    return self.reply(200, {"playing": board.playing, "flags": ",".join(f"{k}={v}" for k, v in board.flags.items()) or "-",
                                            "w": board.w, "h": board.h, "version": "LPS2", "free_kb": 1000})
                if u.path == "/api/list":
                    return self.reply(200, {"names": list(board.lib), "free_kb": 1000})
                if u.path == "/api/upload" and method == "POST":
                    if body[:4] != b"LPS2":
                        return self.reply(400, {"ok": False, "error": "not an LPS2 scene (build it with tools/scenes.py)"})
                    if body[6:8] != bytes([board.w, board.h]):
                        return self.reply(400, {"ok": False, "error": f"made for {body[6]}x{body[7]}"})
                    board.lib[q["name"]] = body
                    board.playing = q["name"]
                    return self.reply(200, {"ok": True, "free_kb": 1000})
                if u.path == "/api/play" and method == "POST":
                    if q.get("name") not in board.lib:
                        return self.reply(404, {"ok": False, "error": "no such animation"})
                    board.playing = q["name"]
                    return self.reply(200, {"ok": True})
                if u.path == "/api/delete" and method == "POST":
                    board.lib.pop(q.get("name"), None)
                    return self.reply(200, {"ok": True})
                if u.path == "/api/flags" and method == "POST":
                    for kv in filter(None, q.get("set", "").split(",")):
                        k, _, v = kv.partition("=")
                        board.flags[k] = v or "true"
                    for k in filter(None, q.get("clear", "").split(",")):
                        board.flags.clear() if k == "*" else board.flags.pop(k, None)
                    return self.reply(200, {"ok": True, "flags": ",".join(board.flags) or "-"})
                self.reply(404, {"ok": False, "error": "not found"})

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.host = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
