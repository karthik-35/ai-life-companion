import asyncio
import json
from contextlib import ExitStack
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select, update
from sqlalchemy.orm import Session

from app.auth import utcnow
from app.chat import MessageBody, claim, complete_turn, fail_turn, generate
from app.main import create_app
from app.models import ChatTurn, Message, User
from app.providers import ProviderError
from tests.conftest import migration_config, upgrade_database
from tests.test_auth_postgres import mutation, register

pytestmark = pytest.mark.integration
BASE = "/api/v1/conversations"


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.failure = None
        self.closed = False

    async def stream(self, messages, model):
        self.calls.append((messages, model))
        try:
            yield "A thoughtful "
            if self.failure == "timeout":
                await asyncio.sleep(2)
            if self.failure == "unavailable":
                raise ProviderError()
            if self.failure == "unexpected":
                raise RuntimeError("private credentials and history")
            if self.failure == "cancel":
                await asyncio.sleep(100)
            yield "reply."
        finally:
            self.closed = True


@pytest.fixture
def chat(postgres_engine, settings):
    upgrade_database(postgres_engine)
    provider = FakeProvider()
    with ExitStack() as stack:

        def create(**overrides):
            config = settings.model_copy(
                update={
                    "auth_register_limit": 100,
                    "chat_rate_limit": 100,
                    "chat_timeout_seconds": 1,
                    **overrides,
                }
            )
            app = create_app(config, engine=postgres_engine, provider_factory=lambda *_: provider)
            client = stack.enter_context(TestClient(app))
            assert register(client, f"{uuid4().hex}@example.com").status_code == 201
            return client

        client = create()
        yield SimpleNamespace(
            client=client,
            create=create,
            provider=provider,
            engine=postgres_engine,
            settings=client.app.state.settings,
        )


def conversation(client, **body):
    response = mutation(client, "POST", BASE, body)
    assert response.status_code == 201, response.text
    return response.json()


def send(client, cid, request_id=None, content="A private thought", stream=True):
    return mutation(
        client,
        "POST",
        f"{BASE}/{cid}/messages",
        {
            "content": content,
            "request_id": request_id or str(uuid4()),
            "stream": stream,
        },
    )


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def test_create_list_open_rename_delete_and_cascade(chat):
    client = chat.client
    c = conversation(client, title="Evening", provider="ollama", model="llama3.2")
    assert client.get(BASE).json() == [c]
    assert client.get(f"{BASE}/{c['id']}").json() == c
    assert (
        send(client, c["id"], stream=False).json()["assistant_message"]["content"]
        == "A thoughtful reply."
    )
    assert (
        mutation(client, "PATCH", f"{BASE}/{c['id']}", {"title": "New title"}).json()["title"]
        == "New title"
    )
    assert mutation(client, "DELETE", f"{BASE}/{c['id']}").status_code == 204
    assert client.get(f"{BASE}/{c['id']}").status_code == 404
    with Session(chat.engine) as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0
        assert db.scalar(select(func.count()).select_from(ChatTurn)) == 0
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_stream_completed_history_context_and_persistence_across_apps(chat):
    c = conversation(chat.client)
    chunks = events(send(chat.client, c["id"]))
    assert [e["type"] for e in chunks] == ["delta", "delta", "done"]
    assert chunks[-1]["user_message"]["content"] == "A private thought"
    assert chunks[-1]["assistant_message"]["provider"] == "ollama"
    assert chat.client.get(f"{BASE}/{c['id']}").headers["cache-control"] == "no-store"
    second = chat.create()
    second.cookies.update(chat.client.cookies)
    chat.engine.dispose()
    saved = second.get(f"{BASE}/{c['id']}/messages").json()["messages"]
    assert [m["role"] for m in saved] == ["user", "assistant"]
    assert send(second, c["id"], content="What did I say?", stream=False).status_code == 200
    assert chat.provider.calls[-1][0] == [
        {"role": "user", "content": "A private thought"},
        {"role": "assistant", "content": "A thoughtful reply."},
        {"role": "user", "content": "What did I say?"},
    ]


def test_completed_retry_is_replayed_without_duplicate_messages_or_provider_call(chat):
    c = conversation(chat.client)
    rid = str(uuid4())
    first = events(send(chat.client, c["id"], request_id=rid))[-1]
    assert events(send(chat.client, c["id"], request_id=rid)) == [first]
    assert send(chat.client, c["id"], request_id=rid, stream=False).json() == first
    assert len(chat.provider.calls) == 1
    conflict = send(chat.client, c["id"], request_id=rid, content="different")
    assert conflict.status_code == 409
    assert len(chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"]) == 2


@pytest.mark.parametrize(
    "failure,code",
    [
        ("timeout", "provider_timeout"),
        ("unavailable", "provider_unavailable"),
        ("unexpected", "chat_unavailable"),
    ],
)
@pytest.mark.parametrize("stream", [True, False])
def test_failure_timeout_rollback_and_retry(chat, failure, code, stream, caplog):
    c = conversation(chat.client)
    rid = str(uuid4())
    chat.provider.failure = failure
    response = send(chat.client, c["id"], request_id=rid, stream=stream)
    error = events(response)[-1] if stream else response.json()["error"]
    assert error["code"] == code
    assert "private credentials" not in response.text + caplog.text
    assert "A private thought" not in caplog.text
    assert chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"] == []
    with Session(chat.engine) as db:
        assert db.scalar(select(ChatTurn.status)) == "failed"
    chat.provider.failure = None
    assert events(send(chat.client, c["id"], request_id=rid))[-1]["type"] == "done"
    assert len(chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"]) == 2


def test_stream_cancellation_releases_provider_and_retry_uses_same_turn(chat):
    c = conversation(chat.client)
    user_id = __import__("uuid").UUID(chat.client.get("/api/v1/auth/me").json()["id"])
    cid = __import__("uuid").UUID(c["id"])
    body = MessageBody(request_id=uuid4(), content="cancel me")
    claimed = claim(chat.engine, chat.settings, user_id, cid, body)
    request = SimpleNamespace(app=chat.client.app)

    async def disconnected():
        return False

    request.is_disconnected = disconnected
    chat.provider.failure = "cancel"

    async def cancel():
        stream = generate(request, user_id, cid, body, claimed)
        assert (await anext(stream))["type"] == "delta"
        pending = asyncio.create_task(anext(stream))
        await asyncio.sleep(0.02)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        await stream.aclose()

    asyncio.run(cancel())
    assert chat.provider.closed
    with Session(chat.engine) as db:
        assert db.scalar(select(ChatTurn.status)) == "failed"
        assert db.scalar(select(func.count()).select_from(Message)) == 0
    chat.provider.failure = None
    assert send(chat.client, c["id"], str(body.request_id), "cancel me", False).status_code == 200


def test_stale_lease_fences_old_completion_and_live_duplicate_claims(chat):
    c = conversation(chat.client)
    from uuid import UUID

    uid = UUID(chat.client.get("/api/v1/auth/me").json()["id"])
    cid = UUID(c["id"])
    body = MessageBody(request_id=uuid4(), content="one thought")
    first = claim(chat.engine, chat.settings, uid, cid, body)
    assert send(chat.client, c["id"], str(body.request_id), body.content).status_code == 409
    assert send(chat.client, c["id"]).status_code == 409
    with chat.engine.begin() as db:
        db.execute(update(ChatTurn).values(lease_until=utcnow() - timedelta(seconds=1)))
    retry = claim(chat.engine, chat.settings, uid, cid, body)
    with pytest.raises(ProviderError):
        complete_turn(chat.engine, uid, cid, body, first, "stale")
    fail_turn(chat.engine, first["turn_id"], first["attempt_id"])
    complete_turn(chat.engine, uid, cid, body, retry, "fresh")
    assert (
        chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"][-1]["content"] == "fresh"
    )


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/providers",
        "/00000000-0000-0000-0000-000000000001",
        "/00000000-0000-0000-0000-000000000001/messages",
    ],
)
def test_chat_reads_require_authentication(chat, path):
    chat.client.cookies.clear()
    assert chat.client.get(BASE + path).status_code == 401


@pytest.mark.parametrize(
    "method,suffix,body",
    [
        ("POST", "", {}),
        ("PATCH", "/id", {"title": "new"}),
        ("DELETE", "/id", None),
        ("POST", "/id/messages", {"request_id": str(uuid4()), "content": "hi"}),
    ],
)
def test_chat_mutations_require_authentication_and_csrf(chat, method, suffix, body):
    c = conversation(chat.client)
    path = BASE + suffix.replace("id", c["id"])
    assert (
        chat.client.request(
            method, path, json=body, headers={"Origin": "http://localhost:5173"}
        ).status_code
        == 403
    )
    chat.client.cookies.clear()
    # Valid anonymous CSRF must never grant an authenticated mutation.
    assert mutation(chat.client, method, path, body).status_code == 401


def test_cross_user_cannot_access_modify_delete_send_or_read_history(chat):
    c = conversation(chat.client)
    send(chat.client, c["id"])
    other = chat.create()
    assert other.get(BASE).json() == []
    assert other.get(f"{BASE}/{c['id']}").status_code == 404
    assert other.get(f"{BASE}/{c['id']}/messages").status_code == 404
    assert mutation(other, "PATCH", f"{BASE}/{c['id']}", {"title": "stolen"}).status_code == 404
    assert mutation(other, "DELETE", f"{BASE}/{c['id']}").status_code == 404
    assert send(other, c["id"]).status_code == 404
    assert len(chat.provider.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"title": " "},
        {"title": "bad\x00title"},
        {"owner_id": str(uuid4())},
        {"provider": "unknown"},
        {"model": "unknown"},
    ],
)
def test_conversation_input_validation(chat, body):
    assert mutation(chat.client, "POST", BASE, body).status_code == 422


@pytest.mark.parametrize("content", ["", " ", "x" * 8001, "bad\x00text"])
def test_message_input_validation(chat, content):
    c = conversation(chat.client)
    assert send(chat.client, c["id"], content=content).status_code == 422
    assert chat.provider.calls == []


def test_body_size_limit_and_extra_fields(chat):
    c = conversation(chat.client)
    assert send(chat.client, c["id"], content="x" * 70000).status_code == 413
    assert (
        mutation(
            chat.client,
            "POST",
            f"{BASE}/{c['id']}/messages",
            {"request_id": str(uuid4()), "content": "ok", "role": "system"},
        ).status_code
        == 422
    )


def test_context_limits_and_paginated_history(chat):
    chat.client.app.state.settings = chat.settings.model_copy(
        update={"chat_context_messages": 2, "chat_context_chars": 8000}
    )
    c = conversation(chat.client)
    for text in ["a" * 7990, "b", "c"]:
        assert send(chat.client, c["id"], content=text, stream=False).status_code == 200
    assert chat.provider.calls[1][0] == [{"role": "user", "content": "b"}]
    assert len(chat.provider.calls[2][0]) == 3
    path = f"{BASE}/{c['id']}/messages?limit=1"
    latest = chat.client.get(path).json()
    assert latest["messages"][0]["content"] == "c" and latest["has_more"]
    earlier = chat.client.get(path + "&before=" + latest["next_before"]).json()
    assert earlier["messages"][0]["content"] == "b"
    assert chat.client.get(path + "&before=" + str(uuid4())).status_code == 404


def test_quotas_rate_limits_and_provider_allowlist(chat):
    chat.client.app.state.settings = chat.settings.model_copy(
        update={"chat_max_conversations": 1, "chat_max_messages": 2, "chat_rate_limit": 3}
    )
    c = conversation(chat.client)
    assert mutation(chat.client, "POST", BASE, {}).status_code == 409
    rid = str(uuid4())
    assert send(chat.client, c["id"], rid, stream=False).status_code == 200
    assert send(chat.client, c["id"]).status_code == 409
    assert send(chat.client, c["id"], rid, stream=False).status_code == 200
    response = send(chat.client, c["id"])
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0


def test_output_limit_does_not_save_partial_messages(chat):
    chat.client.app.state.settings = chat.settings.model_copy(update={"chat_output_max_chars": 5})
    c = conversation(chat.client)
    assert events(send(chat.client, c["id"]))[-1]["code"] == "output_limit"
    assert chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"] == []


def test_turn_record_cap_blocks_new_ids_but_allows_failed_turn_retry(chat):
    chat.client.app.state.settings = chat.settings.model_copy(update={"chat_max_messages": 2})
    c = conversation(chat.client)
    request_ids = [str(uuid4()) for _ in range(4)]
    chat.provider.failure = "unavailable"
    for rid in request_ids:
        assert send(chat.client, c["id"], rid, stream=False).status_code == 503
    assert len(chat.provider.calls) == 4
    chat.provider.failure = None
    assert send(chat.client, c["id"], stream=False).status_code == 409
    assert len(chat.provider.calls) == 4
    assert send(chat.client, c["id"], request_ids[-1], stream=False).status_code == 200
    assert send(chat.client, c["id"], request_ids[-1], stream=False).status_code == 200
    assert len(chat.provider.calls) == 5
    with Session(chat.engine) as db:
        assert db.scalar(select(func.count()).select_from(ChatTurn)) == 4
        assert db.scalar(select(func.count()).select_from(Message)) == 2
    # The completed-message cap still applies to other failed turns.
    assert send(chat.client, c["id"], request_ids[0], stream=False).status_code == 409
    assert len(chat.provider.calls) == 5


def test_chat_downgrade_preserves_authentication_and_upgrade_data(chat):
    c = conversation(chat.client)
    send(chat.client, c["id"])
    with chat.engine.begin() as db:
        command.downgrade(migration_config(db), "0003_auth_and_user_isolation")
        assert "users" in inspect(db).get_table_names()
        assert not {"conversations", "chat_turns", "messages"} & set(inspect(db).get_table_names())
    assert chat.client.get("/api/v1/auth/me").status_code == 200
    upgrade_database(chat.engine)
    assert chat.client.get(BASE).json() == []


def test_real_http_stream_arrives_before_completion_and_disconnect_cancels(chat):
    import socket
    import threading
    import time

    import httpx
    import uvicorn

    closed = threading.Event()

    class SlowProvider:
        async def stream(self, messages, model):
            try:
                yield "first words"
                await asyncio.sleep(30)
                yield "last words"
            finally:
                closed.set()

    config = chat.settings.model_copy(update={"chat_timeout_seconds": 10})
    app = create_app(config, engine=chat.engine, provider_factory=lambda *_: SlowProvider())
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3) as client:
            assert register(client, "http-stream@example.com").status_code == 201
            c = conversation(client)
            token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
            rid = str(uuid4())
            started = time.monotonic()
            with client.stream(
                "POST",
                f"{BASE}/{c['id']}/messages",
                json={"request_id": rid, "content": "interrupt me"},
                headers={"Origin": "http://localhost:5173", "X-CSRF-Token": token},
            ) as response:
                assert response.status_code == 200
                assert json.loads(next(response.iter_lines())) == {
                    "type": "delta",
                    "text": "first words",
                }
                assert time.monotonic() - started < 2
            assert closed.wait(2), "Disconnected provider must close before the 10-second deadline"
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with Session(chat.engine) as db:
                    status = db.scalar(
                        select(ChatTurn.status).where(
                            ChatTurn.request_id == __import__("uuid").UUID(rid)
                        )
                    )
                if status == "failed":
                    break
                time.sleep(0.01)
            assert status == "failed"
            assert client.get(f"{BASE}/{c['id']}/messages").json()["messages"] == []
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
        assert not thread.is_alive()


def test_concurrent_claims_have_one_winner_and_shared_active_user_limit(chat):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import UUID

    from app.errors import APIError

    c = conversation(chat.client)
    other = conversation(chat.client)
    uid = UUID(chat.client.get("/api/v1/auth/me").json()["id"])
    cid = UUID(c["id"])
    body = MessageBody(request_id=uuid4(), content="concurrent thought")
    barrier = Barrier(2)

    def attempt():
        barrier.wait(timeout=3)
        try:
            return claim(chat.engine, chat.settings, uid, cid, body)
        except APIError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt) for _ in range(2)]
        results = [f.result(timeout=5) for f in futures]
    assert sum(isinstance(r, dict) for r in results) == 1
    assert 409 in results
    limited = chat.settings.model_copy(update={"chat_active_per_user": 1})
    with pytest.raises(APIError) as caught:
        claim(
            chat.engine,
            limited,
            uid,
            UUID(other["id"]),
            MessageBody(request_id=uuid4(), content="another"),
        )
    assert caught.value.status == 429
    completed = next(r for r in results if isinstance(r, dict))
    complete_turn(chat.engine, uid, cid, body, completed, "one answer")
    assert len(chat.client.get(f"{BASE}/{c['id']}/messages").json()["messages"]) == 2
