"""Replay Studio's rendered Action inputs against an offline HTTP fixture."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import yaml
from typer.testing import CliRunner

from cali import cli

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "src/cali/data/demo_billing_ops.json"


class Stub(BaseHTTPRequestHandler):
    seen: set[str] = set()

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.respond({"data": [{"id": name} for name in self.server.models]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.add(body["model"])
        if self.path == "/v1/messages":
            self.respond({"type": "message", "role": "assistant", "stop_reason": "end_turn",
                          "content": [{"type": "text", "text": "Please clarify."}],
                          "usage": {"input_tokens": 2000, "output_tokens": 10}})
        elif self.path == "/v1/chat/completions":
            self.respond({"choices": [{"message": {"role": "assistant", "content": "Please clarify."},
                                       "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 2000, "completion_tokens": 10}})
        else:
            self.send_error(404)

    def respond(self, value):
        data = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def run(templates, server, out):
    import httpx

    from cali.runner import PROVIDER_ENDPOINTS

    expected = {"openai", "gemini", "anthropic", "ollama", "llamacpp", "sglang", "vllm"}
    if set(templates) != expected:
        raise ValueError("Wrong set of Studio providers")
    runner = CliRunner()
    endpoint = f"http://127.0.0.1:{server.server_port}/v1"
    for preset, yaml_text in templates.items():
        workflow = yaml.safe_load(yaml_text)
        steps = workflow["jobs"]["migration-gate"]["steps"]
        action = next(step for step in steps if step.get("uses", "").startswith("Lazeeez/cali@"))
        values = action["with"]
        provider = values["provider"]
        url, key = PROVIDER_ENDPOINTS[preset]
        assert provider == preset and key in action["env"], preset
        assert values["base-url"].rstrip("/") == url.rstrip("/"), (preset, url)
        candidates = values["candidates"].split(",")
        server.models = [values["base-model"], *candidates]
        Stub.seen.clear()
        if url.startswith("http://127.0.0.1"):
            assert any("/models" in step.get("run", "") for step in steps)
            httpx.get(endpoint + "/models", trust_env=False).raise_for_status()
        certificate = out / f"{preset}.calidiff.json"
        # Only the endpoint and the contract path are fixture-specific.
        args = ["sweep", "--mode", "live", "--provider", provider, "--contract", str(CONTRACT),
                "--base-url", endpoint, "--base", values["base-model"], "--cands", values["candidates"],
                "--budget-tokens", values["budget-tokens"], "--max-usd", values["max-usd"],
                "--out", str(certificate)]
        for entry in values.get("price", "").split(";"):
            if entry:
                args.extend(["--price", entry])
        with patch.dict(os.environ, {key: "fixture", "NO_PROXY": "127.0.0.1"}, clear=False):
            result = runner.invoke(cli.app, args)
        if result.exit_code != 0:
            raise RuntimeError(f"{preset} sweep failed: {result.output}") from result.exception
        assert Stub.seen == set(server.models), (preset, Stub.seen)
        assert len(json.loads(certificate.read_text())["candidates"]) == len(candidates)
        result = runner.invoke(cli.app, ["verify", str(certificate)])
        if result.exit_code:
            raise RuntimeError(f"{preset} verify failed: {result.output}") from result.exception
        print(f"{preset}: {len(Stub.seen)} models reached the stub, certificate verified")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch.object(cli, "_load_dotenv", lambda: None):
                run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), server, Path(tmp))
        finally:
            server.shutdown()
            worker.join()
