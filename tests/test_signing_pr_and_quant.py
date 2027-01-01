from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from cali.cli import app
from cali.exporters import render_pr_comment_markdown
from cali.runner import PROVIDER_ENDPOINTS, parse_quant_tag
from cali.sweep import generate_keypair, sign_certificate, verify_certificate, verify_signature


def _make_sample_cert() -> dict:
    sample = Path(__file__).resolve().parents[1] / "web" / "src" / "data" / "sample_cert.calidiff.json"
    if sample.exists():
        return json.loads(sample.read_text(encoding="utf-8"))
    # Fallback synthetic minimal cert
    import hashlib

    from cali.sweep import _canonical_bytes

    cert = {
        "schema_version": "calidiff/v1",
        "decoding_mode": "temp=0",
        "contract": {"id": "demo", "name": "Demo Contract", "tool_count": 3},
        "base_model": {"name": "gpt-6.2-sol", "usd_per_1k_tasks": 1.25},
        "candidates": [
            {
                "candidate_name": "qwen3-14b-q4_k_m",
                "verdict": "SAFE_RECOMMENDED",
                "confirmed_regression_count": 0,
                "confirmed_regression_ucb95": 0.05,
                "coverage_pct": 94.0,
                "usd_per_1k_tasks": 0.12,
                "p95_latency_ms": 420.0,
                "counterexamples": [],
            }
        ],
    }
    cert["certificate_sha256"] = hashlib.sha256(_canonical_bytes(cert)).hexdigest()
    return cert


def test_ed25519_sign_cli_and_embedded_pubkey(tmp_path: Path) -> None:
    priv_pem, pub_pem = generate_keypair()
    priv_file = tmp_path / "cali.key"
    pub_file = tmp_path / "cali.pub"
    priv_file.write_text(priv_pem, encoding="utf-8")
    pub_file.write_text(pub_pem, encoding="utf-8")

    cert = _make_sample_cert()
    cert_file = tmp_path / "sample.calidiff.json"
    cert_file.write_text(json.dumps(cert, indent=2), encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(app, ["sign", str(cert_file), "--key", str(priv_file)])
    assert res.exit_code == 0, res.output

    signed = json.loads(cert_file.read_text(encoding="utf-8"))
    assert signed["signature"]["algorithm"] == "ed25519"
    assert isinstance(signed["signature"].get("public_key_b64"), str)
    assert len(signed["signature"]["public_key_b64"]) >= 40
    assert verify_certificate(signed)[0] is True
    assert verify_signature(signed, pub_pem)[0] is True

    vres = runner.invoke(app, ["verify", str(cert_file), "--pubkey", str(pub_file)])
    assert vres.exit_code == 0, vres.output
    assert "SIGNATURE VERIFIED" in vres.output


def test_pr_comment_cli_and_markdown(tmp_path: Path) -> None:
    priv_pem, _ = generate_keypair()
    cert = sign_certificate(_make_sample_cert(), priv_pem)
    cert_file = tmp_path / "signed.calidiff.json"
    cert_file.write_text(json.dumps(cert, indent=2), encoding="utf-8")

    md = render_pr_comment_markdown(cert)
    assert "<!-- cali-migration-gate -->" in md
    assert "Ed25519 signed" in md
    assert "https://lazeeez.github.io/cali/" in md

    out_md = tmp_path / "comment.md"
    runner = CliRunner()
    res = runner.invoke(app, ["pr-comment", str(cert_file), "--out", str(out_md)])
    assert res.exit_code == 0, res.output
    assert out_md.read_text(encoding="utf-8") == md


def test_local_provider_keys_are_optional_and_respect_overrides(monkeypatch) -> None:
    from cali import cli

    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.delenv("CALI_API_KEY", raising=False)
    for provider in ("vllm", "ollama", "llamacpp", "sglang"):
        endpoint, variable = PROVIDER_ENDPOINTS[provider]
        monkeypatch.delenv(variable, raising=False)
        assert cli._resolve_api_key(endpoint, provider=provider) == "EMPTY"
        monkeypatch.setenv(variable, "test-key")
        assert cli._resolve_api_key(endpoint, provider=provider) == "test-key"


def test_local_quantization_presets_and_tags() -> None:
    assert "llamacpp" in PROVIDER_ENDPOINTS
    assert "sglang" in PROVIDER_ENDPOINTS
    assert parse_quant_tag("qwen3:14b-q4_k_m") == "q4_k_m"
    assert parse_quant_tag("llama-3.3-70b-AWQ") == "awq"
    assert parse_quant_tag("deepseek-r1-fp8") == "fp8"
    assert parse_quant_tag("gpt-6.2-sol") is None
