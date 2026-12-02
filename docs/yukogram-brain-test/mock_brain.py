"""A stand-in for the Yukogram brain that follows app/yukogram/server.py: host check, token in the page."""
import json, sys, secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
PORT = int(sys.argv[1]); state = {"token": secrets.token_urlsafe(24), "calls": 0, "busy": False}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _host_ok(self): return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
    def _send(self, code, body, ctype="application/json"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _auth(self): return self._host_ok() and self.headers.get("X-Token", "") == state["token"]
    def do_GET(self):
        if self.path == "/ping": return self._send(200, "yukogram 2.9.1", "text/plain")
        if self.path == "/":
            if not self._host_ok(): return self._send(403, "Forbidden", "text/plain")
            return self._send(200, f'<html><script>window.DV_TOKEN = "{state["token"]}";</script></html>', "text/html")
        if self.path == "/api/state":
            return self._send(200, '{"ok": true}') if self._auth() else self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
        if self.path == "/__rotate":  # test hook: the brain was restarted, new token
            state["token"] = secrets.token_urlsafe(24); return self._send(200, "{}")
        if self.path == "/__busy": state["busy"] = True; return self._send(200, "{}")
        self._send(404, "{}")
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
        if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
        if self.path.endswith("/suggest"):
            state["calls"] += 1; cid = self.path.split("/")[3]
            if cid == "5":  return self._send(400, json.dumps({"error": "Это бот: ему отвечать не нужно."}))
            if state["busy"]: return self._send(200, json.dumps({"live": {"busy": True}}))
            return self._send(200, json.dumps({"live": {"busy": False, "suggest": {"variants": [
                {"messages": ["привет!", "как дела?"]}, {"messages": ["Здравствуй"]}, {"messages": []}],
                "needs_you": False, "reason": "hint=" + str(body.get("hint")) + " chat=" + cid}}}, ensure_ascii=False))
        self._send(404, "{}")
HTTPServer(("127.0.0.1", PORT), H).serve_forever()
