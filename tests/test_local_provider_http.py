"""Exercise actual HTTP clients without sending data to a hosted provider."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from cali.runner import AnthropicBackend, OpenAICompatBackend


@pytest.fixture
def endpoint(monkeypatch):
    requests = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, body = responses.pop(0) if responses else (400, b"unexpected replay")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests, responses
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize("body", [b"not-json", b"[]", b"{}", b'{"choices":[null],"content":[null],"output":[null]}'])
def test_malformed_success_is_not_replayed(endpoint, body):
    url, requests, responses = endpoint
    responses.extend([(200, body)] * 3)
    with OpenAICompatBackend(url, "local") as chat, AnthropicBackend("local", base_url=url, api_key="test") as claude:
        for call in (chat._post_chat, chat._post_responses, claude._post_messages):
            result = call({"model": "local"})
            assert result.finish_reason == "error" and result.error
    assert [path for path, _ in requests] == ["/v1/chat/completions", "/v1/responses", "/v1/messages"]


@pytest.mark.parametrize(("preset", "model"), [
    ("llamacpp", "qwen3-32b-fp16"),
    ("sglang", "Qwen/Qwen3-32B"),
    ("vllm", "Qwen/Qwen3-32B"),
    ("ollama", "qwen3:32b"),
])
def test_studio_local_presets_reach_the_configured_endpoint(endpoint, monkeypatch, preset, model):
    from cali import cli

    url, requests, responses = endpoint
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.delenv("CALI_API_KEY", raising=False)
    monkeypatch.delenv(f"{preset.upper()}_API_KEY", raising=False)
    responses.append((200, b'{"choices":[{"message":{"content":"ready"}}]}'))
    with cli._build_live_backend(model, default_provider=preset, url_override=url) as client:
        cli._apply_pricing_overrides([(model, client)], [f"{model}=0,0"])
        result = client.generate_text([{"role": "user", "content": "hello"}])
    assert result.text == "ready" and not result.error
    assert len(requests) == 1
    path, body = requests[0]
    assert path == "/v1/chat/completions" and body["model"] == model


def test_temporary_failure_retries_the_same_request(endpoint, monkeypatch):
    url, requests, responses = endpoint
    responses.extend([(503, b"busy"), (200, b'{"choices":[{"message":{"content":"ready"}}]}')])
    delays = []
    monkeypatch.setattr("cali.runner.time.sleep", delays.append)
    with OpenAICompatBackend(url, "local") as client:
        result = client.generate_text([{"role": "user", "content": "hello"}])
    assert result.text == "ready" and not result.error
    assert len(requests) == 2 and requests[0] == requests[1]
    assert delays == [1.5]
