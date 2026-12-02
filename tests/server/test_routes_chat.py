import json
import logging


async def test_chat_logs_structured_result(client, fake_driver, caplog):
    with caplog.at_level(logging.INFO, logger="mscopilot_bridge.request"):
        resp = await client.post(
            "/api/chat",
            json={
                "model": "mscopilot",
                "messages": [{"role": "user", "content": "こんにちは"}],
                "stream": False,
            },
        )
    assert resp.status_code == 200

    records = [json.loads(r.message) for r in caplog.records if r.name == "mscopilot_bridge.request"]
    assert len(records) == 1
    record = records[0]
    assert record["send_mode"] == "new"
    assert record["result"] == "ok"
    assert record["char_count"] == len("[User]\nこんにちは")
    assert "prompt" not in record  # DEBUGでなければ本文は出さない


async def test_chat_debug_log_includes_prompt_and_reply(client, fake_driver, caplog):
    request_logger = logging.getLogger("mscopilot_bridge.request")
    previous_level = request_logger.level
    request_logger.setLevel(logging.DEBUG)
    try:
        with caplog.at_level(logging.DEBUG, logger="mscopilot_bridge.request"):
            await client.post(
                "/api/chat",
                json={
                    "model": "mscopilot",
                    "messages": [{"role": "user", "content": "こんにちは"}],
                    "stream": False,
                },
            )
    finally:
        request_logger.setLevel(previous_level)

    debug_records = [
        json.loads(r.message)
        for r in caplog.records
        if r.name == "mscopilot_bridge.request" and r.levelno == logging.DEBUG
    ]
    assert len(debug_records) == 1
    assert debug_records[0]["prompt"] == "[User]\nこんにちは"
    assert debug_records[0]["reply"] == fake_driver.reply


async def test_chat_non_stream(client, fake_driver):
    resp = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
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
            "model": "mscopilot",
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
            "model": "mscopilot",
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
            "model": "mscopilot",
            "messages": [{"role": "user", "content": "hi"}],
            "images": ["base64..."],
        },
    )
    assert resp.status_code == 400


async def test_generate_non_stream(client, fake_driver):
    fake_driver.chunks = ["```\nこんにちは応答\n```\n"]
    resp = await client.post(
        "/api/generate",
        json={"model": "mscopilot", "prompt": "こんにちは", "stream": False},
    )
    assert resp.status_code == 200
    assert resp.json()["response"] == "こんにちは応答\n```\n"
    assert fake_driver.new_conversation_calls == 1
    # /api/generate はPromptBuilderでラップせず、生のプロンプトに
    # EDIT_SUFFIX_PROMPT を加えて送る(先頭が一致することだけ確認)
    assert fake_driver.sent_prompts[-1].startswith("こんにちは")
    # Continueはstreamの値に関わらずレスポンスを改行区切り(NDJSON)として
    # 読むため、stream:falseでも末尾に改行の付いた1行として返す必要がある。
    assert resp.headers["content-type"].startswith("application/x-ndjson")
    assert resp.text.endswith("\n")
    assert resp.text.count("\n") == 1


async def test_generate_without_code_block_is_rejected(client, fake_driver):
    """コードブロックが返らなかった場合はエラーにし、説明文をコードとして適用させない。"""
    fake_driver.chunks = ["ただの説明文です。コードはありません。"]
    resp = await client.post(
        "/api/generate",
        json={"model": "mscopilot", "prompt": "何か編集して", "stream": False},
    )
    assert resp.status_code == 500


async def test_generate_appends_edit_suffix_before_im_end_marker(client, fake_driver):
    fake_driver.chunks = ["```python\nprint(1)\n```\n"]
    await client.post(
        "/api/generate",
        json={
            "model": "mscopilot",
            "prompt": "<|im_start|>user\ninstruction<|im_end|>\n<|im_start|>assistant\n```python\n",
            "stream": False,
        },
    )
    sent = fake_driver.sent_prompts[-1]
    assert sent.index("instruction") < sent.index("コードブロック1つだけ") < sent.index("<|im_end|>")


async def test_generate_strips_leading_code_fence_for_continue_edit(client, fake_driver):
    """Continueの編集(completion型)テンプレート向けに、先頭の開始フェンスだけ外す。"""
    fake_driver.chunks = ['```python\nprint("hi")\n```\n']
    resp = await client.post(
        "/api/generate",
        json={
            "model": "mscopilot",
            "prompt": '```python\nprint("bye")\n```\n\nrewrite: ```python\n',
            "stream": False,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["response"] == 'print("hi")\n```\n'


async def test_generate_reuses_conversation_and_chat_still_continues(client, fake_driver):
    """編集リクエスト(/api/generate)はMS Copilot側の会話を使い回す(/bridge/reset
    が押されるまで新規会話を開かない)ため、間に挟んでもチャットの差分送信
    (継続判定)は壊れない。"""
    first = await client.post(
        "/api/chat",
        json={"model": "mscopilot", "messages": [{"role": "user", "content": "質問1"}], "stream": False},
    )
    reply1 = first.json()["message"]["content"]
    assert fake_driver.new_conversation_calls == 1

    await client.post("/api/generate", json={"model": "mscopilot", "prompt": "何かの編集指示", "stream": False})
    # 既に会話が開いているので、編集リクエストでは新規会話を開かない
    assert fake_driver.new_conversation_calls == 1

    second = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
            "messages": [
                {"role": "user", "content": "質問1"},
                {"role": "assistant", "content": reply1},
                {"role": "user", "content": "質問2"},
            ],
            "stream": False,
        },
    )
    assert second.status_code == 200
    # generateを挟んでも継続判定は保たれ、新しいuserメッセージだけが送られる
    assert fake_driver.new_conversation_calls == 1
    assert fake_driver.sent_prompts[-1] == "質問2"


async def test_generate_before_any_chat_starts_the_conversation(client, fake_driver):
    """チャットより先に編集リクエストが来た場合は、それが会話を開く。
    その後最初のチャットは(差分送信できないため)履歴全体を送るが、
    新しい会話は開かず、編集リクエストが開いた会話を使い回す。"""
    fake_driver.chunks = ["```\n編集結果\n```\n"]
    await client.post("/api/generate", json={"model": "mscopilot", "prompt": "何かの編集指示", "stream": False})
    assert fake_driver.new_conversation_calls == 1

    resp = await client.post(
        "/api/chat",
        json={"model": "mscopilot", "messages": [{"role": "user", "content": "質問1"}], "stream": False},
    )
    assert resp.status_code == 200
    assert fake_driver.new_conversation_calls == 1
    assert "質問1" in fake_driver.sent_prompts[-1]


async def test_generate_too_long_input_rejected(client):
    resp = await client.post(
        "/api/generate",
        json={"model": "mscopilot", "prompt": "a" * 20_000, "stream": False},
    )
    assert resp.status_code == 400


async def test_generate_stream_rejected(client):
    resp = await client.post(
        "/api/generate",
        json={"model": "mscopilot", "prompt": "hi", "stream": True},
    )
    assert resp.status_code == 400


async def test_second_turn_continues_same_conversation(client, fake_driver):
    """履歴が前回の送信+回答と一致する場合は、新しいuserメッセージだけを送る(Step5)。"""
    first = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
            "messages": [{"role": "user", "content": "質問1"}],
            "stream": False,
        },
    )
    reply1 = first.json()["message"]["content"]
    assert fake_driver.new_conversation_calls == 1

    second = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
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
    # MS Copilotに送られたのは新しいuserメッセージだけ
    assert fake_driver.sent_prompts[-1] == "質問2"


async def test_mismatched_history_resends_full_history_without_new_conversation(client, fake_driver):
    """履歴が食い違う(編集・新しいセッションなど)場合は履歴をまとめ直して送るが、
    MS Copilot側の会話自体は/bridge/resetが押されるまで使い回す。"""
    await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
            "messages": [{"role": "user", "content": "質問1"}],
            "stream": False,
        },
    )
    assert fake_driver.new_conversation_calls == 1

    resp = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
            "messages": [{"role": "user", "content": "全然違う質問"}],
            "stream": False,
        },
    )
    assert resp.status_code == 200
    # 会話は使い回すので新規会話は増えない
    assert fake_driver.new_conversation_calls == 1
    assert fake_driver.sent_prompts[-1] == "[User]\n全然違う質問"


async def test_bridge_reset_clears_conversation_state(client, fake_driver):
    first = await client.post(
        "/api/chat",
        json={
            "model": "mscopilot",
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
            "model": "mscopilot",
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


async def test_bridge_reset_also_affects_generate(client, fake_driver):
    """/bridge/resetは編集リクエスト(/api/generate)にも効く
    (次の送信がチャット・編集のどちらでも新規会話を開く)。"""
    await client.post(
        "/api/chat",
        json={"model": "mscopilot", "messages": [{"role": "user", "content": "質問1"}], "stream": False},
    )
    assert fake_driver.new_conversation_calls == 1

    await client.post("/bridge/reset")

    await client.post("/api/generate", json={"model": "mscopilot", "prompt": "何かの編集指示", "stream": False})
    assert fake_driver.new_conversation_calls == 2
