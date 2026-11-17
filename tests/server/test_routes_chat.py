import json


async def test_chat_non_stream(client, fake_driver):
    resp = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "こんにちは"}],
            "stream": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["message"]["content"] == fake_driver.reply
    assert body["done"] is True
    assert body["done_reason"] == "stop"
    assert fake_driver.new_conversation_calls == 1


async def test_chat_stream(client, fake_driver):
    resp = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "こんにちは"}],
            "stream": True,
        },
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in resp.text.strip().splitlines()]
    assert lines[-1]["done"] is True
    full = "".join(line["message"]["content"] for line in lines)
    assert full == fake_driver.reply


async def test_chat_stream_sends_each_chunk_as_its_own_line(client, fake_driver):
    """差分(チャンク)が来るたびに1行ずつ送られる(Step4)ことを確認する。"""
    resp = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "こんにちは"}],
            "stream": True,
        },
    )
    lines = [json.loads(line) for line in resp.text.strip().splitlines()]
    # fake_driver.chunks の件数 + 最後の done:true 行
    assert len(lines) == len(fake_driver.chunks) + 1
    for chunk, line in zip(fake_driver.chunks, lines[:-1]):
        assert line["message"]["content"] == chunk
        assert line["done"] is False


async def test_chat_unknown_model(client):
    resp = await client.post(
        "/api/chat",
        json={"model": "nope", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 404


async def test_chat_images_rejected(client):
    resp = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "hi"}],
            "images": ["base64..."],
        },
    )
    assert resp.status_code == 400


async def test_generate_non_stream(client, fake_driver):
    resp = await client.post(
        "/api/generate",
        json={"model": "copilot", "prompt": "こんにちは", "stream": False},
    )
    assert resp.status_code == 200
    assert resp.json()["response"] == fake_driver.reply


async def test_generate_stream_rejected(client):
    resp = await client.post(
        "/api/generate",
        json={"model": "copilot", "prompt": "hi", "stream": True},
    )
    assert resp.status_code == 400


async def test_second_turn_continues_same_conversation(client, fake_driver):
    """履歴が前回の送信+回答と一致する場合は、新しいuserメッセージだけを送る(Step5)。"""
    first = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "質問1"}],
            "stream": False,
        },
    )
    reply1 = first.json()["message"]["content"]
    assert fake_driver.new_conversation_calls == 1

    second = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [
                {"role": "user", "content": "質問1"},
                {"role": "assistant", "content": reply1},
                {"role": "user", "content": "質問2"},
            ],
            "stream": False,
        },
    )
    assert second.status_code == 200
    # 新規会話は1回目だけ(2回目は差分送信なので増えない)
    assert fake_driver.new_conversation_calls == 1
    # Copilotに送られたのは新しいuserメッセージだけ
    assert fake_driver.sent_prompts[-1] == "質問2"


async def test_mismatched_history_starts_new_conversation(client, fake_driver):
    """履歴が食い違う(編集・新しいセッションなど)場合は新規会話に倒す。"""
    await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "質問1"}],
            "stream": False,
        },
    )
    assert fake_driver.new_conversation_calls == 1

    resp = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "全然違う質問"}],
            "stream": False,
        },
    )
    assert resp.status_code == 200
    assert fake_driver.new_conversation_calls == 2
    assert fake_driver.sent_prompts[-1] == "[User]\n全然違う質問"


async def test_bridge_reset_clears_conversation_state(client, fake_driver):
    first = await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [{"role": "user", "content": "質問1"}],
            "stream": False,
        },
    )
    reply1 = first.json()["message"]["content"]

    reset_resp = await client.post("/bridge/reset")
    assert reset_resp.status_code == 200

    await client.post(
        "/api/chat",
        json={
            "model": "copilot",
            "messages": [
                {"role": "user", "content": "質問1"},
                {"role": "assistant", "content": reply1},
                {"role": "user", "content": "質問2"},
            ],
            "stream": False,
        },
    )
    # reset後なので、本来は継続一致するはずの履歴でも新規会話として扱われる
    assert fake_driver.new_conversation_calls == 2
