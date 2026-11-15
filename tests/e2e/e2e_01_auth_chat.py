import httpx, os

def run(C, check, sse):
    @check("unauthenticated API is 401")
    def _():
        assert httpx.get(os.environ.get("KATIX_URL", "http://127.0.0.1:8472") + "/api/conversations").status_code == 401

    @check("chat streams and persists")
    def _():
        ev = sse(C.post("/api/chat", json={"text": "سلام"}))
        assert ev[-1]["type"] == "done", ev
        cid = ev[0]["conv_id"]
        assert len(C.get(f"/api/conversations/{cid}/messages").json()) == 2

    @check("web shell served (RTL, fa)")
    def _():
        t = C.get("/").text
        assert 'dir="rtl"' in t and "/js/main.js" in t and "manifest.webmanifest" in t
