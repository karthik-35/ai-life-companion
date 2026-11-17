import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.providers import HTTPProvider, MockProvider, ProviderError, get_provider


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    async def aclose(self):
        self.closed = True


def collect(provider):
    async def run():
        return [
            text
            async for text in provider.stream(
                [{"role": "user", "content": "private text"}], "test-model"
            )
        ]

    return asyncio.run(run())


@pytest.mark.parametrize("name", ["openai", "ollama"])
def test_provider_wire_contract_and_progressive_frames(name, settings, caplog):
    config = settings.model_copy(
        update={"openai_api_key": __import__("pydantic").SecretStr("test-only-key")}
    )
    if name == "openai":
        stream = Chunks(
            [
                b'data: {"type":"response.output_text.delta","delta":"hel',
                b'lo"}\n\n',
                b'data: {"type":"response.output_text.delta","delta":" world"}\n\n',
                b'data: {"type":"response.completed","response":{"status":"completed"}}\n\n',
            ]
        )
    else:
        stream = Chunks(
            [
                b'{"message":{"content":"hello"},"done":false}\n',
                b'{"message":{"content":" world"},"done":true,"done_reason":"stop"}\n',
            ]
        )

    def handle(request):
        body = json.loads(request.content)
        assert body["stream"] is True and body["model"] == "test-model"
        if name == "openai":
            assert request.url == "https://api.openai.com/v1/responses"
            assert request.headers["Authorization"] == "Bearer test-only-key"
            assert body["store"] is False and body["max_output_tokens"] == 1024
            assert body["input"] == [{"role": "user", "content": "private text"}]
            assert "tools" not in body
        else:
            assert request.url.path == "/api/chat"
            assert "authorization" not in request.headers
            assert body["messages"][0]["role"] == "system"
            assert body["messages"][-1]["content"] == "private text"
            assert body["options"]["num_predict"] == 1024
        return httpx.Response(200, stream=stream)

    assert collect(HTTPProvider(config, name, httpx.MockTransport(handle))) == ["hello", " world"]
    assert stream.closed
    assert "private text" not in caplog.text and "test-only-key" not in caplog.text


@pytest.mark.parametrize("name", ["openai", "ollama"])
@pytest.mark.parametrize(
    "failure",
    ["timeout", "offline", "http", "malformed", "truncated", "limit", "oversized", "emptyframe"],
)
def test_provider_failures_are_sanitized(name, failure, settings):
    from pydantic import SecretStr

    config = settings.model_copy(update={"openai_api_key": SecretStr("test-only-key")})

    def handle(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("private upstream detail")
        if failure == "offline":
            raise httpx.ConnectError("private upstream detail")
        if failure == "http":
            return httpx.Response(429, text="private upstream detail")
        if failure == "malformed":
            data = b"data: invalid\n" if name == "openai" else b"invalid\n"
        elif failure == "oversized":
            data = b"x" * 262145
        elif failure == "emptyframe":
            data = b"data: []\n" if name == "openai" else b"[]\n"
        elif failure == "limit":
            data = (
                b'data: {"type":"response.incomplete"}\n'
                if name == "openai"
                else b'{"done":true,"done_reason":"length"}\n'
            )
        else:
            data = (
                b'data: {"type":"response.output_text.delta","delta":"partial"}\n'
                if name == "openai"
                else b'{"message":{"content":"partial"}}\n'
            )
        return httpx.Response(200, stream=Chunks([data]))

    with pytest.raises(ProviderError) as caught:
        collect(HTTPProvider(config, name, httpx.MockTransport(handle)))
    assert "private" not in str(caught.value) + caught.value.message
    assert caught.value.code == ("provider_timeout" if failure == "timeout" else caught.value.code)


def test_missing_key_does_not_make_request(settings):
    def handle(request):
        pytest.fail("Unconfigured OpenAI must not contact the network")

    with pytest.raises(ProviderError):
        collect(HTTPProvider(settings, "openai", httpx.MockTransport(handle)))


def test_mock_requires_explicit_opt_in(settings):
    with pytest.raises(ProviderError):
        get_provider(settings, "mock")
    assert isinstance(
        get_provider(settings.model_copy(update={"chat_enable_mock": True}), "mock"), MockProvider
    )
    assert "private text" in "".join(collect(MockProvider()))


@pytest.mark.parametrize(
    "override",
    [
        {"chat_default_provider": "mock"},
        {"ollama_base_url": "http://user:secret@localhost:11434"},
        {"ollama_base_url": "file:///etc/passwd"},
        {"openai_models": ["bad model"]},
        {"chat_timeout_seconds": 181},
        {"chat_context_chars": 1},
    ],
)
def test_invalid_chat_configuration_rejected(override):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **override)


def test_mock_prohibited_in_production():
    with pytest.raises(ValidationError, match="Mock chat is prohibited"):
        Settings(
            _env_file=None,
            alc_environment="production",
            chat_enable_mock=True,
            database_url="postgresql+psycopg://alc:test_only@localhost/test",
            cors_origins=["https://example.com"],
        )
