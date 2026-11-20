async def test_root(client):
    resp = await client.get("/")
    assert resp.status_code == 200
    assert resp.json() == "Ollama is running"


async def test_version(client):
    resp = await client.get("/api/version")
    assert resp.json() == {"version": "0.6.0"}


async def test_tags(client):
    resp = await client.get("/api/tags")
    body = resp.json()
    assert body["models"][0]["name"] == "mscopilot"


async def test_show_known_model(client):
    resp = await client.post("/api/show", json={"model": "mscopilot"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["capabilities"] == ["completion"]
    assert "tools" not in body["capabilities"]


async def test_show_unknown_model(client):
    resp = await client.post("/api/show", json={"model": "nope"})
    assert resp.status_code == 404


async def test_show_accepts_name_field(client):
    """一部のOllamaクライアントは "model" ではなく "name" を送ってくる。"""
    resp = await client.post("/api/show", json={"name": "mscopilot"})
    assert resp.status_code == 200


async def test_healthz(client):
    resp = await client.get("/healthz")
    body = resp.json()
    assert body["status"] == "READY"
    assert body["queue_length"] == 0


async def test_bridge_reset(client):
    resp = await client.post("/bridge/reset")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
