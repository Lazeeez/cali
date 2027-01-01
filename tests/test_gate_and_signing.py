"""The migration gate must never pass a candidate it could not test, and signatures must prove authorship."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import random
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

from cali.calibrate import seal_benchmark_manifest
from cali.cli import app
from cali.contract import load_contract
from cali.exporters import export_certificate
from cali.killtest import verify_benchmark_manifest
from cali.oracle import ModelResponse
from cali.runner import (
    SyntheticProfile,
    SyntheticQuantBackend,
    TokenLedger,
    capabilities_for_endpoint,
    invoke_pair_billed,
)
from cali.sweep import (
    _canonical_bytes,
    gate_certificate,
    generate_keypair,
    run_sweep,
    sign_certificate,
    verify_certificate,
    verify_signature,
    write_certificate,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "benchmarks" / "killtest_mcp_v1" / "02_stripe_billing_ops.json"
runner = CliRunner()


def _backend(name: str, seed: int = 1, **profile) -> SyntheticQuantBackend:
    c = load_contract(CONTRACT)
    profile = {"base_jitter": 0.0, "cost_per_1m_in": 1.0, "cost_per_1m_out": 5.0, **profile}
    return SyntheticQuantBackend(name, {c.id: c}, SyntheticProfile(**profile), rng_seed=seed)


class _Failing:
    """Wraps a backend so that some calls return an API error or a dropped tool call."""

    def __init__(self, inner, *, error_rate: float = 0.0, drop_rate: float = 0.0, seed: int = 0) -> None:
        self.inner, self.error_rate, self.drop_rate = inner, error_rate, drop_rate
        self.rng = random.Random(seed)
        self.name, self.capabilities = inner.name, inner.capabilities

    def invoke(self, *args, **kwargs):
        resp = self.inner.invoke(*args, **kwargs)
        if self.rng.random() < self.error_rate:
            return replace(resp, error="HTTP 401: invalid api key", tool_calls=[])
        if self.rng.random() < self.drop_rate:
            return replace(resp, tool_calls=[], text="I will look into that.")
        return resp


def _sweep(*candidates, **kwargs):
    kwargs = {"budget_tokens_per_candidate": 60_000, "enable_ddmin": False, "hybrid_scenarios_n": 0, **kwargs}
    return run_sweep(
        contract=load_contract(CONTRACT), base_backend=_backend("base"), candidate_backends=list(candidates), **kwargs
    )


@pytest.mark.parametrize(("budget", "calls"), [(0, 0), (20, 2), (30, 3)])
def test_exhausted_setup_stops_before_measured_pair(monkeypatch, budget, calls) -> None:
    backend = _backend("model")
    monkeypatch.setattr(backend, "invoke", lambda *a, **kw: ModelResponse(prompt_tokens=10))
    monkeypatch.setattr("cali.runner.check_contract_compliance", lambda *a: [])
    ledger = TokenLedger(max_tokens=budget)
    result = invoke_pair_billed(
        SimpleNamespace(cache_mode="warm"), load_contract(CONTRACT), backend, backend, ledger, bucket="discovery"
    )
    assert result is None
    assert ledger.calls == calls


def test_unpriced_remote_requires_explicit_rates(tmp_path, monkeypatch) -> None:
    backend = _backend("custom")
    backend.capabilities = capabilities_for_endpoint("https://api.openai.com/v1", "custom")
    assert capabilities_for_endpoint("http://127.0.0.1:8000", "custom").pricing_known
    with pytest.raises(ValueError, match="Missing model pricing"):
        _sweep(backend)
    monkeypatch.setattr("cali.cli._build_live_backend", lambda *a, **kw: backend)
    args = [
        "sweep", "--contract", str(CONTRACT), "--mode", "live", "--base", "custom", "--cands", "custom",
        "--gen-model", "none", "--budget-tokens", "0", "--out", str(tmp_path / "out.json"),
    ]
    for bad in ([], ["--price", "custom=nan,1"], ["--price", "custom=1,-2"], ["--price", "typo=1,2"]):
        assert runner.invoke(app, args + bad).exit_code == 2
    assert runner.invoke(app, args + ["--price", "custom=1,2"]).exit_code == 0
    assert backend.capabilities.pricing_known and backend.capabilities.cost_per_1m_out == 2


def test_synthetic_sweep_does_not_depend_on_candidate_position(tmp_path) -> None:
    def reports(order):
        out = tmp_path / "sweep.json"
        result = runner.invoke(
            app, ["sweep", "--contract", str(CONTRACT), "--cands", order, "--out", str(out), "--no-ddmin"]
        )
        assert result.exit_code == 0, result.output
        return {c["candidate_name"]: c for c in json.loads(out.read_text(encoding="utf-8"))["candidates"]}

    assert reports("alpha,beta") == reports("beta,alpha")


def test_candidate_whose_calls_all_fail_is_inconclusive_and_fails_the_gate() -> None:
    cert = _sweep(_Failing(_backend("broken"), error_rate=1.0))
    cand = cert["candidates"][0]
    assert cand["verdict"] == "INCONCLUSIVE"
    assert cand["valid_cases"] == 0
    assert cand["regression_rate_ucb95"] == 1.0
    assert cand["pareto_optimal"] is False
    decision = gate_certificate(cert)
    assert not decision.passed and decision.recommended == ""


@pytest.mark.parametrize("kwargs", [{"budget_tokens_per_candidate": 0}, {"max_usd_per_candidate": 0.0}])
def test_no_budget_is_inconclusive(kwargs) -> None:
    cert = _sweep(_backend("healthy"), **kwargs)
    assert cert["candidates"][0]["verdict"] == "INCONCLUSIVE"
    assert not gate_certificate(cert).passed


def test_broken_candidate_never_displaces_a_healthy_one() -> None:
    cert = _sweep(_Failing(_backend("broken"), error_rate=1.0), _backend("healthy"))
    assert [c["verdict"] for c in cert["candidates"]] == ["INCONCLUSIVE", "SAFE_RECOMMENDED"]
    assert cert["candidates"][1]["pareto_optimal"] is True
    decision = gate_certificate(cert)
    assert decision.passed and decision.recommended == "healthy"


def test_adaptive_sweep_enforces_the_contract_floor(monkeypatch) -> None:
    from cali.coverage import CoverageTracker
    from cali.exporters import render_pr_comment_markdown

    cert = _sweep(_backend("healthy"), min_coverage_pct=60)
    report = cert["candidates"][0]
    assert report["covered_cells"] == 12 and report["total_cells"] == 18
    assert "66.7% contract (12/18)" in render_pr_comment_markdown(cert)
    assert gate_certificate(cert).passed

    # Simulate a scheduler that never reaches a pruned cell despite enough valid calls.
    monkeypatch.setattr(CoverageTracker, "select_sweep_cell", lambda tracker, _: tracker.select_next_cell())
    limited = _sweep(_backend("healthy"), min_coverage_pct=60)
    report = limited["candidates"][0]
    assert report["valid_cases"] >= 10
    assert report["coverage_pct"] == 100 and report["contract_coverage_pct"] == 50
    assert report["verdict"] == "INCONCLUSIVE"
    assert not gate_certificate(limited).passed


def test_partial_api_errors_are_not_scored_as_regressions() -> None:
    cert = _sweep(_Failing(_backend("flaky-network"), error_rate=0.3, seed=3))
    cand = cert["candidates"][0]
    assert cand["confirmed_regression_count"] == 0
    assert cand["verdict"] == "INCONCLUSIVE"


def test_gate_flags_and_old_certificates() -> None:
    inconclusive = _sweep(_Failing(_backend("broken"), error_rate=1.0))
    assert gate_certificate(inconclusive, fail_on_inconclusive=False).passed
    regressed = _sweep(_Failing(_backend("bad"), drop_rate=1.0))
    assert regressed["candidates"][0]["verdict"] == "REGRESSIONS_DETECTED"
    assert not gate_certificate(regressed).passed
    assert gate_certificate(regressed, fail_on_regression=False).passed

    # A pre-0.3 certificate has no evidence fields, so its "pass" is not trusted.
    old = _sweep(_backend("healthy"))
    del old["candidates"][0]["valid_cases"]
    old["certificate_sha256"] = hashlib.sha256(_canonical_bytes(old)).hexdigest()
    assert verify_certificate(old)[0] and not gate_certificate(old).passed


def test_second_look_finds_intermittent_regressions() -> None:
    """A model that drops 40% of tool calls is caught more often with the second look than without it."""

    def detected(max_k: int) -> int:
        found = 0
        for seed in range(12):
            cand = _Failing(_backend("intermittent"), drop_rate=0.4, seed=seed)
            cert = _sweep(cand, confirm_max_k=max_k, budget_tokens_per_candidate=250_000, max_usd_per_candidate=50.0)
            found += cert["candidates"][0]["verdict"] == "REGRESSIONS_DETECTED"
        return found

    single, two_look = detected(10), detected(30)
    assert two_look >= 11
    assert two_look >= single


def test_signature_proves_authorship_but_hash_alone_does_not(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    _, other_public = generate_keypair()
    cert = sign_certificate(_sweep(_Failing(_backend("bad"), drop_rate=1.0)), private_pem)
    path = write_certificate(cert, tmp_path / "c.calidiff.json")
    cert = json.loads(path.read_text(encoding="utf-8"))
    assert verify_certificate(cert)[0]
    assert verify_signature(cert, public_pem)[0]
    assert not verify_signature(cert, other_public)[0]

    # Forge a clean result and recompute the public hash: the hash passes, the signature does not.
    cert["candidates"][0].update(confirmed_regression_count=0, verdict="SAFE_RECOMMENDED")
    cert["certificate_sha256"] = hashlib.sha256(_canonical_bytes(cert)).hexdigest()
    assert verify_certificate(cert)[0]
    assert not verify_signature(cert, public_pem)[0]
    del cert["signature"]
    assert not verify_signature(cert, public_pem)[0]


def test_cli_keygen_sweep_verify_and_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CALI_SIGNING_KEY", raising=False)
    assert runner.invoke(app, ["keygen", "--out-dir", str(tmp_path)]).exit_code == 0
    key, pub = tmp_path / "cali_signing_key.pem", tmp_path / "cali_signing_key.pub"
    before = key.read_bytes()
    assert runner.invoke(app, ["keygen", "--out-dir", str(tmp_path)]).exit_code != 0
    assert key.read_bytes() == before

    out = tmp_path / "cert.calidiff.json"
    args = ["sweep", "--contract", str(CONTRACT), "--cands", "safe-model", "--sign-key", str(key), "--out", str(out)]
    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    assert runner.invoke(app, ["verify", str(out), "--pubkey", str(pub)]).exit_code == 0

    gh_out, gh_summary = tmp_path / "out.txt", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(gh_summary))
    res = runner.invoke(app, ["gate", str(out), "--pubkey", str(pub)])
    assert res.exit_code == 0, res.output
    gh_out_txt = gh_out.read_text(encoding="utf-8")
    assert "recommended<<CALI_EOF_" in gh_out_txt
    assert "\nsafe-model [synthetic]\n" in gh_out_txt
    assert "passed=true\n" in gh_out_txt
    assert "SAFE_RECOMMENDED" in gh_summary.read_text(encoding="utf-8")

    empty = tmp_path / "empty.calidiff.json"
    args = ["sweep", "--contract", str(CONTRACT), "--cands", "m", "--budget-tokens", "0", "--out", str(empty)]
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, ["gate", str(empty)]).exit_code == 1


def test_exported_pytest_file_imports_and_collects(tmp_path: Path) -> None:
    cert = _sweep(_Failing(_backend("bad"), drop_rate=1.0), enable_ddmin=True)
    path = write_certificate(cert, tmp_path / "c.calidiff.json")
    exported = export_certificate(path, "pytest", tmp_path / "test_exported.py")
    ast.parse(exported.read_text(encoding="utf-8"))
    env_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(exported)],
        capture_output=True, text=True, cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "CALI_TARGET_MODEL": ""},
    )
    assert env_run.returncode == 0, env_run.stdout + env_run.stderr
    assert "skipped" in env_run.stdout


def test_seals_survive_crlf_checkout_but_not_edits(tmp_path: Path) -> None:
    raw = CONTRACT.read_bytes().replace(b"\r\n", b"\n")
    target = tmp_path / CONTRACT.name
    target.write_bytes(raw)
    seal_benchmark_manifest(tmp_path)
    target.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert len(verify_benchmark_manifest(tmp_path)) == 1
    target.write_bytes(raw.replace(b"\n", b"\r\n") + b" ")
    with pytest.raises(ValueError, match="mismatch"):
        verify_benchmark_manifest(tmp_path)


def test_action_passes_inputs_through_the_environment() -> None:
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    for step in action["runs"]["steps"]:
        assert "${{" not in step.get("run", ""), f"{step['name']} interpolates input into a shell script"
    assert action["inputs"]["fail-on-inconclusive"]["default"] == "true"
    assert action["inputs"]["require-clean-screen"]["default"] == "false"
    sweep = next(step for step in action["runs"]["steps"] if "sweep_args" in step.get("run", ""))
    assert sweep["env"]["REQUIRE_CLEAN_SCREEN"] == "${{ inputs.require-clean-screen }}"
    assert "true) sweep_args+=(--require-clean-screen)" in sweep["run"]
