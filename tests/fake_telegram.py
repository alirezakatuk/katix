import json
import httpx


class FakeTelegram:
    """In-memory Telegram Bot API. Use .client() to get an httpx.AsyncClient wired to it."""

    def __init__(self):
        self.sent = []          # (method, params)
        self.updates = []
        self.fail_send = False
        self.files = {}

    def push(self, update):
        self.updates.append(update)

    def msg(self, text, uid=42, chat=42, update_id=None, chat_type="private"):
        uid_ = update_id or (len(self.updates) + 1)
        return {"update_id": uid_, "message": {"message_id": uid_, "from": {"id": uid}, "chat": {"id": chat, "type": chat_type}, "text": text}}

    def handler(self, request: httpx.Request):
        method = request.url.path.rsplit("/", 1)[-1]
        if "/file/" in request.url.path:
            return httpx.Response(200, content=self.files.get(method, b"OGGDATA"))
        ctype = request.headers.get("content-type", "")
        p = {} if "multipart" in ctype else json.loads(request.content or b"{}")
        if "multipart" in ctype:
            self.sent.append((method, {"multipart_bytes": len(request.content)}))
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "getFile":
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "voice/" + p["file_id"] + ".oga"}})
        if method == "getUpdates":
            out = [u for u in self.updates if u["update_id"] >= p.get("offset", 0)]
            return httpx.Response(200, json={"ok": True, "result": out})
        if method == "sendMessage" and self.fail_send:
            return httpx.Response(200, json={"ok": False, "description": "boom"})
        self.sent.append((method, p))
        return httpx.Response(200, json={"ok": True, "result": True})

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))

    def texts(self):
        return [p["text"] for m, p in self.sent if m == "sendMessage"]
