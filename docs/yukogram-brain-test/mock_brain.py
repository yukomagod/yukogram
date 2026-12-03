"""A stand-in for the Yukogram brain that follows app/yukogram/server.py: host check, token in the page."""
import json, sys, secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPServer
PORT = int(sys.argv[1]); state = {"token": secrets.token_urlsafe(24), "calls": 0, "busy": False, "chats": {}}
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
        if self.path == "/api/promises":
            if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
            return self._send(200, json.dumps({"open": [{"id": "a1", "chat": "42", "chat_name": "Тест", "text": "позвонить", "due": 1893456000}], "done": [], "summary": {}}, ensure_ascii=False))
        if self.path == "/api/people/42":
            if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
            return self._send(200, json.dumps({"key": "42", "name": "Тест", "card": "Любит шутки", "count": 120, "mine": 60, "kind": "private"}, ensure_ascii=False))
        if self.path == "/api/state":
            if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
            return self._send(200, json.dumps({"ok": True, "tones": [
                {"id": "me", "emoji": "🎯", "name": "Как я"}, {"id": "short", "emoji": "✂️", "name": "Коротко"},
                {"id": "fun", "emoji": "😂", "name": "С юмором"}]}, ensure_ascii=False))
        if self.path.startswith("/api/events"):
            if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            def ev(o): self.wfile.write(("data: " + json.dumps(o, ensure_ascii=False) + "\n\n").encode()); self.wfile.flush()
            self.wfile.write(b"retry: 2000\n\n"); self.wfile.flush()
            ev({"type": "state", "state": {"ok": True}}); time.sleep(0.3)
            self.wfile.write(b": ping\n\n"); self.wfile.flush()
            ev({"type": "notify", "chat_id": "42", "title": "Тест 42", "body": "Похоже на развод", "level": "warn"}); time.sleep(0.3)
            ev({"type": "live", "chat_id": "42", "live": {"busy": False, "suggest": {"variants": [{"messages": ["ок"]}], "needs_you": False}}}); time.sleep(0.3)
            ev({"type": "live", "chat_id": "7", "live": {"busy": True}})
            time.sleep(0.4); return  # the connection ends: the client has to come back
        if self.path.startswith("/api/chats/") and self.path.count("/") == 3:
            if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
            cid = self.path.split("/")[3]; cfg = state["chats"].get(cid, {"mode": "off", "tone": "me"})
            return self._send(200, json.dumps({"chat": {"id": cid, "name": "Тест " + cid, **cfg}, "messages": [], "live": {}}, ensure_ascii=False))
        if self.path == "/__rotate":  # test hook: the brain was restarted, new token
            state["token"] = secrets.token_urlsafe(24); return self._send(200, "{}")
        if self.path == "/__busy": state["busy"] = True; return self._send(200, "{}")
        self._send(404, "{}")
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
        if not self._auth(): return self._send(403, '{"error": "Нет доступа. Обнови страницу."}')
        if self.path.endswith("/summary"):
            return self._send(200, json.dumps({"text": "Договорились встретиться завтра."}, ensure_ascii=False))
        if self.path == "/api/pause":
            return self._send(200, json.dumps({"ok": True, "settings": {"paused": bool(body.get("paused"))}}))
        if self.path.endswith("/card/build"):
            return self._send(400, json.dumps({"error": "С этим человеком пока нет переписки."}, ensure_ascii=False))
        if self.path.endswith("/config"):
            cid = self.path.split("/")[3]
            if cid == "5" and body.get("mode") != "off": return self._send(400, json.dumps({"error": "Это бот: ему отвечать не нужно."}, ensure_ascii=False))
            cfg = {"mode": body.get("mode", "off"), "tone": body.get("tone", "me")}; state["chats"][cid] = cfg
            return self._send(200, json.dumps({"chat": {"id": cid, "name": "Тест " + cid, **cfg}}, ensure_ascii=False))
        if self.path.endswith("/suggest"):
            state["calls"] += 1; cid = self.path.split("/")[3]
            if cid == "5":  return self._send(400, json.dumps({"error": "Это бот: ему отвечать не нужно."}))
            if state["busy"]: return self._send(200, json.dumps({"live": {"busy": True}}))
            return self._send(200, json.dumps({"live": {"busy": False, "suggest": {"variants": [
                {"messages": ["привет!", "как дела?"]}, {"messages": ["Здравствуй"]}, {"messages": []}],
                "needs_you": False, "reason": "hint=" + str(body.get("hint")) + " chat=" + cid}}}, ensure_ascii=False))
        self._send(404, "{}")
HTTPServer(("127.0.0.1", PORT), H).serve_forever()
