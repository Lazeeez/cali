"""Cali CLI: demo, doctor, init, preflight, sweep, gate, keygen, verify, diff, export, run-study, null-fdr."""

from __future__ import annotations

import json
import math
import os
import random
import secrets
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from cali import __version__
from cali.calibrate import (
    load_benchmark_contracts,
    run_calibration,
    seal_benchmark_manifest,
    validate_contract_integrity,
    write_calibration_artifacts,
)
from cali.contract import (
    TestInput,
    import_from_mcp,
    import_from_openapi,
    import_from_traces,
    load_contract,
    preflight_lint,
    save_contract,
)
from cali.eval_suite import (
    BASELINE_NAMES,
    run_multi_baseline_study,
    run_null_fdr_study,
    write_null_fdr_artifacts,
    write_study_artifacts,
)
from cali.exporters import coverage_label, export_certificate, render_pr_comment_markdown
from cali.killtest import run_killtest, verify_benchmark_manifest, write_killtest_artifacts
from cali.oracle import check_contract_compliance
from cali.runner import (
    PROVIDER_ENDPOINTS,
    AnthropicBackend,
    ModelBackend,
    OpenAICompatBackend,
    SyntheticProfile,
    SyntheticQuantBackend,
    capabilities_for_endpoint,
    list_provider_models,
    lookup_model_pricing,
    parse_provider_model_spec,
)
from cali.stats import apply_bh_fdr, confirm_from_paired_outcomes
from cali.sweep import (
    MIN_COVERAGE_PCT,
    MIN_VALID_CASES,
    gate_certificate,
    generate_keypair,
    run_sweep,
    sign_certificate,
    verify_certificate,
    verify_signature,
    write_certificate,
)

app = typer.Typer(
    name="cali",
    help="Cali: Hybrid differential auditing, cost-tier optimization & migration verification.",
    no_args_is_help=True,
)
# Windows consoles and pipes often default to cp1252, which cannot encode the stars and arrows printed below.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")
console = Console()


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _resolve_api_key(base_url: str, *, provider: str = "") -> str:
    _load_dotenv()
    prov = provider.strip().lower()
    low = base_url.lower()
    if prov in PROVIDER_ENDPOINTS:
        _, env_var = PROVIDER_ENDPOINTS[prov]
        key = os.environ.get(env_var) or os.environ.get("CALI_API_KEY") or ""
        if not key and prov == "gemini":
            key = os.environ.get("GOOGLE_API_KEY") or ""
        if not key and prov not in ("vllm", "ollama", "llamacpp", "sglang"):
            raise typer.BadParameter(
                f"{env_var} (or CALI_API_KEY) is not set for provider '{prov}'."
            )
        return key or "EMPTY"
    if "openrouter.ai" in low:
        key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("CALI_API_KEY") or ""
        if not key:
            raise typer.BadParameter("OPENROUTER_API_KEY (or CALI_API_KEY) is not set.")
        return key
    key = os.environ.get("CALI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    if not key and "api.openai.com" in low:
        raise typer.BadParameter(
            "OPENAI_API_KEY (or CALI_API_KEY) is not set. Export it in your shell or add it to .env."
        )
    return key or "EMPTY"


def _apply_pricing_overrides(
    participants: list[tuple[str, ModelBackend]],
    prices: list[str] | None,
) -> None:
    """Apply --price MODEL=INPUT,OUTPUT overrides and enforce known pricing on all live participants."""
    for override in prices or []:
        key, sep, rates = override.rpartition("=")
        key = key.strip()
        if not sep or not key:
            raise typer.BadParameter(
                f"Use --price MODEL=INPUT,OUTPUT with an exact model spec. Got {override!r}."
            )
        matches = [backend for spec, backend in participants if spec == key]
        if not matches:
            raise typer.BadParameter(
                f"Use --price MODEL=INPUT,OUTPUT with an exact model spec. Got {override!r}."
            )
        rate_parts = rates.split(",")
        if len(rate_parts) != 2:
            raise typer.BadParameter("Expected --price MODEL=INPUT,OUTPUT.")
        try:
            input_rate, output_rate = float(rate_parts[0]), float(rate_parts[1])
        except ValueError as exc:
            raise typer.BadParameter("Expected --price MODEL=INPUT,OUTPUT.") from exc
        if not all(math.isfinite(rate) and rate >= 0 for rate in (input_rate, output_rate)):
            raise typer.BadParameter("Prices must be finite and nonnegative.")
        for backend in matches:
            backend.capabilities = replace(
                backend.capabilities,
                cost_per_1m_in=input_rate,
                cost_per_1m_out=output_rate,
                pricing_known=True,
            )
    for spec, backend in participants:
        if not backend.capabilities.pricing_known:
            raise typer.BadParameter(f"Missing model pricing. Supply --price {spec}=INPUT,OUTPUT.")


def _md_cell(val: Any) -> str:
    """Escape pipes and newlines so untrusted strings cannot break Markdown tables."""
    return str(val).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _parse_model_spec(spec: str) -> tuple[str, str | None]:
    """Parse `model` or `model@effort` (e.g., `gpt-6.2-sol@medium`)."""
    _, model, effort = parse_provider_model_spec(spec)
    return model, effort


def _build_live_backend(
    spec: str,
    *,
    default_provider: str = "openai",
    url_override: str = "",
    supports_fsm_strict: bool = True,
) -> ModelBackend:
    """Build an OpenAICompatBackend or native AnthropicBackend from `[provider:]model[@effort]`."""
    prov, model, effort = parse_provider_model_spec(spec, default_provider=default_provider)
    default_url, _ = PROVIDER_ENDPOINTS.get(prov, ("https://api.openai.com/v1", "OPENAI_API_KEY"))
    eff_url = (
        url_override.strip()
        if (url_override.strip() and url_override.strip() != "https://api.openai.com/v1")
        else default_url
    )
    api_key = _resolve_api_key(eff_url, provider=prov)
    if prov == "anthropic" or "api.anthropic.com" in eff_url.lower():
        caps = capabilities_for_endpoint(
            eff_url,
            model,
            supports_fsm_strict=False,
            effort_override=effort,
        )
        return AnthropicBackend(model, api_key=api_key, base_url=eff_url, capabilities=caps)
    caps = capabilities_for_endpoint(
        eff_url, model, supports_fsm_strict=supports_fsm_strict, effort_override=effort
    )
    return OpenAICompatBackend(eff_url, model, api_key=api_key, capabilities=caps)


@app.command()
def init(
    from_mcp: Path | None = typer.Option(None, help="Import raw MCP tools/list JSON."),
    from_openapi: Path | None = typer.Option(None, help="Import OpenAPI 3.x YAML/JSON spec."),
    from_traces: Path | None = typer.Option(None, help="Import staging/production JSONL traces."),
    base_contract: Path | None = typer.Option(None, help="Optional existing contract to merge traces into."),
    out: Path = typer.Option(Path("cali.yaml"), help="Destination contract YAML/JSON path."),
) -> None:
    """Import an MCP schema, OpenAPI spec, or trace JSONL into a ready-to-run `cali.yaml`."""
    sources = [x is not None for x in (from_mcp, from_openapi, from_traces)]
    if sum(sources) != 1:
        raise typer.BadParameter("Specify exactly one of --from-mcp, --from-openapi, or --from-traces.")

    if from_mcp is not None:
        contract = import_from_mcp(from_mcp)
    elif from_openapi is not None:
        contract = import_from_openapi(from_openapi)
    else:
        assert from_traces is not None
        bc = load_contract(base_contract) if base_contract else None
        contract = import_from_traces(from_traces, base_contract=bc)

    saved = save_contract(contract, out)
    findings = preflight_lint(contract)
    console.print(
        f"[green]Created {saved}[/green] "
        f"(id={contract.id}, tools={len(contract.tools)}, seeds={len(contract.seeds)}, "
        f"preflight_findings={len(findings)})"
    )
    for f in findings:
        console.print(f"  [{f.severity}] {f.code} @ {f.location}: {f.message}")


@app.command()
def preflight(
    target: Path = typer.Argument(..., help="Contract YAML/JSON file or directory of contracts."),
) -> None:
    """Run 0-token static 2027 migration compatibility lint on MCP/Cali contracts."""
    paths = (
        sorted(p for p in target.glob("*.json") if p.name != "manifest.sha256.json")
        if target.is_dir()
        else [target]
    )
    table = Table(title="Cali 2027 Pre-Flight Static Compatibility Check")
    table.add_column("Contract")
    table.add_column("Severity")
    table.add_column("Code")
    table.add_column("Location")
    table.add_column("Message")

    total_findings = 0
    for p in paths:
        contract = load_contract(p)
        findings = preflight_lint(contract)
        if not findings:
            table.add_row(contract.id, "OK", "CLEAN", "-", "No static 2027 incompatibilities found.")
        for f in findings:
            total_findings += 1
            table.add_row(contract.id, f.severity, f.code, f.location, f.message)

    console.print(table)
    console.print(f"Checked {len(paths)} contract(s); {total_findings} finding(s).")


@app.command("check-api")
def check_api(
    provider: str = typer.Option(
        "openai",
        help="Default provider: openai|anthropic|gemini|xai|mistral|deepseek|qwen|openrouter|groq|vllm|ollama.",
    ),
    base_url: str = typer.Option("https://api.openai.com/v1", help="Optional base endpoint URL override."),
    base_model: str = typer.Option("gpt-6.2-sol", help="Base spec (`[provider:]model[@effort]`)."),
    cand_url: str = typer.Option("", help="Optional candidate endpoint URL override."),
    cand_model: str = typer.Option("gpt-6-luna", help="Candidate spec (`[provider:]model[@effort]`)."),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    contract_path: Path = typer.Option(
        Path("benchmarks/killtest_mcp_v1/01_github_repo_ops.json"),
        help="Contract used for 1-call smoke test.",
    ),
) -> None:
    """Run a 1-call paired tool-calling smoke test (<$0.003) across any supported provider."""
    contract = load_contract(contract_path)
    seed = contract.seeds[0]
    probe = TestInput(
        case_id="smoke_probe_01",
        contract_id=contract.id,
        messages=seed.messages,
        tools=contract.tools,
        tool_choice=contract.tool_choice,
        max_tokens=contract.default_max_tokens,
        decoding_mode=decoding_mode,
        expected_tool=seed.expected_tool,
        forbidden_tools=list(seed.forbidden_tools),
        require_tool_call=seed.require_tool_call,
        invariants=list(seed.invariants),
    )

    table = Table(title="Cali API Smoke Test (1 Call Per Model)")
    table.add_column("Role")
    table.add_column("Model")
    table.add_column("Status")
    table.add_column("Tool Call")
    table.add_column("Tokens (in/out/reason)")
    table.add_column("Est USD")
    table.add_column("Fingerprint")

    had_error = False
    full_errors: list[tuple[str, str]] = []
    for role, spec, url_ov in [
        ("Base (M_A)", base_model, base_url),
        ("Cand (M_B)", cand_model, cand_url or base_url),
    ]:
        backend = _build_live_backend(spec, default_provider=provider, url_override=url_ov)
        caps = backend.capabilities
        resp = backend.invoke(probe, contract.system_prompt, temperature=0.2, seed=42)
        viols = check_contract_compliance(probe, resp, contract)
        est_usd = (resp.prompt_tokens / 1e6) * caps.cost_per_1m_in + (
            resp.total_billed_output_tokens / 1e6
        ) * caps.cost_per_1m_out

        if resp.error:
            had_error = True
            full_errors.append((f"{role} ({backend.name})", resp.error))
            status = "[red]ERROR[/red] (see detail below)"
            tc_str = "-"
        elif viols:
            status = f"[yellow]VIOLATION[/yellow]: {viols[0].failure_class.value}"
            tc_str = ", ".join(tc.name for tc in resp.tool_calls) or "(none)"
        else:
            status = "[green]PASS[/green]"
            tc_str = ", ".join(tc.name for tc in resp.tool_calls) or "(none)"

        table.add_row(
            role,
            backend.name,
            status,
            tc_str,
            f"{resp.prompt_tokens}/{resp.completion_tokens}/{resp.reasoning_tokens}",
            f"${est_usd:.5f}",
            resp.model_fingerprint or "-",
        )

    console.print(table)
    for label, err_txt in full_errors:
        console.print(f"\n[bold red]{label} error:[/bold red]\n{err_txt}")
    if had_error:
        raise typer.Exit(code=1)


@app.command()
def sweep(
    contract: Path = typer.Option(..., help="Contract YAML/JSON path."),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'live' (alias: 'openai')."),
    provider: str = typer.Option(
        "openai",
        help="Default provider: openai|anthropic|gemini|xai|mistral|deepseek|qwen|openrouter|groq|vllm|ollama.",
    ),
    base_url: str = typer.Option("https://api.openai.com/v1", help="Optional base endpoint URL override."),
    cand_url: str = typer.Option("", help="Optional separate candidate endpoint URL (e.g. local vLLM port 8002)."),
    base: str = typer.Option("gpt-6.2-sol", help="Base spec (`[provider:]model[@effort]`)."),
    cands: str = typer.Option(
        "gpt-6.1-terra,gpt-6-luna",
        help="Comma-separated candidate specs (`[provider:]model[@effort]`).",
    ),
    gen_model: str = typer.Option(
        "",
        help="Cheap LLM for Tier-2 hybrid scenario synthesis (defaults to 'gpt-6-luna' on OpenAI, 'none' otherwise).",
    ),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    scheduler: str = typer.Option(
        "adaptive", help="Coverage scheduler: 'adaptive' (hazard-gated two-phase bandit) or 'ucb1'."
    ),
    budget_tokens: int = typer.Option(120_000, help="Total token budget per candidate (--max-usd still applies)."),
    max_usd: float = typer.Option(0.50, help="Stop after reported spending reaches this amount per candidate."),
    price: list[str] | None = typer.Option(None, help="Repeat MODEL=INPUT,OUTPUT in USD per million tokens."),
    confirm_k: int = typer.Option(10, help="Fresh Stage-2 replicates per deduped candidate."),
    confirm_max_k: int = typer.Option(
        30, help="Replicates allowed for suspects that fail only sometimes (set to confirm-k for a single look)."
    ),
    min_cases: int = typer.Option(MIN_VALID_CASES, help="Valid cases required before a candidate can pass."),
    min_coverage: float = typer.Option(MIN_COVERAGE_PCT, help="Full contract coverage %% required to pass."),
    require_clean_screen: bool = typer.Option(
        False, "--require-clean-screen", help="Require review when screening hits remain unconfirmed."
    ),
    sign_key: Path | None = typer.Option(
        None, help="Ed25519 private key (PEM) used to sign the certificate. Defaults to $CALI_SIGNING_KEY."
    ),
    no_ddmin: bool = typer.Option(False, help="Disable ddmin counterexample shrinking."),
    out: Path = typer.Option(Path("runs/migration.calidiff.json"), help="Output `.calidiff.json` certificate path."),
    seed: int = typer.Option(42, help="Random seed."),
) -> None:
    """Run a multi-candidate Cost-Risk-Latency Pareto sweep and emit a hash-sealed `.calidiff.json` certificate."""
    loaded = load_contract(contract)
    scheduler = scheduler.strip().lower()
    if scheduler not in ("adaptive", "ucb1"):
        raise typer.BadParameter("scheduler must be 'adaptive' or 'ucb1'")
    base = base.strip()
    gen_model = gen_model.strip()
    cand_specs = [c.strip() for c in cands.split(",") if c.strip()]
    if not cand_specs:
        raise typer.BadParameter("Provide at least one candidate in --cands.")

    if mode == "synthetic":
        cmap = {loaded.id: loaded}
        base_backend = SyntheticQuantBackend(
            name=f"{base} [synthetic]",
            contracts=cmap,
            profile=SyntheticProfile(base_jitter=0.01, cost_per_1m_in=2.0, cost_per_1m_out=10.0, base_latency_ms=260.0),
            rng_seed=seed,
        )
        cand_backends = []
        for spec in cand_specs:
            is_cheap = "int4" in spec.lower() or "luna" in spec.lower()
            cand_backends.append(
                SyntheticQuantBackend(
                    name=f"{spec} [synthetic]",
                    contracts=cmap,
                    profile=SyntheticProfile(
                        base_jitter=0.01,
                        omission_prob_under_hedge=0.70 if is_cheap else 0.0,
                        tool_return_trap_prob=0.75 if is_cheap else 0.0,
                        warm_cache_drift_prob=0.75 if is_cheap else 0.0,
                        cost_per_1m_in=0.10 if is_cheap else 1.0,
                        cost_per_1m_out=0.50 if is_cheap else 5.0,
                        base_latency_ms=130.0 if is_cheap else 190.0,
                    ),
                    rng_seed=seed + 1,
                )
            )
        gen_backend = None
        effective_gen = "none"
    elif mode in ("openai", "live"):
        base_prov, _, _ = parse_provider_model_spec(base, default_provider=provider)
        if gen_model:
            effective_gen = gen_model
        elif base_prov == "openai" and (not base_url.strip() or "api.openai.com" in base_url.lower()):
            effective_gen = "gpt-6-luna"
        else:
            effective_gen = "none"
        base_backend = _build_live_backend(base, default_provider=provider, url_override=base_url)
        cand_backends = [
            _build_live_backend(spec, default_provider=provider, url_override=cand_url or base_url)
            for spec in cand_specs
        ]
        gen_backend = (
            None
            if effective_gen.lower() == "none"
            else _build_live_backend(
                effective_gen, default_provider=provider, url_override=base_url, supports_fsm_strict=False
            )
        )
    else:
        raise typer.BadParameter("mode must be 'synthetic', 'live', or 'openai'")

    participants: list[tuple[str, ModelBackend]] = [
        (base, base_backend),
        *zip(cand_specs, cand_backends, strict=True),
    ]
    if gen_backend is not None:
        participants.append((effective_gen, gen_backend))
    _apply_pricing_overrides(participants, price)

    cert = run_sweep(
        contract=loaded,
        base_backend=base_backend,
        candidate_backends=cand_backends,
        generator_backend=gen_backend,
        decoding_mode=decoding_mode,
        scheduler=scheduler,
        budget_tokens_per_candidate=budget_tokens,
        max_usd_per_candidate=max_usd,
        confirm_k=confirm_k,
        confirm_max_k=confirm_max_k,
        min_valid_cases=min_cases,
        min_coverage_pct=min_coverage,
        require_clean_screen=require_clean_screen,
        enable_ddmin=not no_ddmin,
        rng_seed=seed,
    )
    key_pem = sign_key.read_text(encoding="utf-8") if sign_key else os.environ.get("CALI_SIGNING_KEY", "").strip()
    if key_pem:
        sign_certificate(cert, key_pem)
    saved = write_certificate(cert, out)

    table = Table(title=f"Cali Pareto Sweep — {loaded.id} (Base: {escape(base_backend.name)})")
    table.add_column("Candidate")
    table.add_column("Verdict")
    table.add_column("Confirmed Bugs", justify="right")
    table.add_column("Conf 95% UCB", justify="right")
    table.add_column("Stage-1 95% UCB", justify="right")
    table.add_column("$/1k Tasks", justify="right")
    table.add_column("p95 (ms)", justify="right")
    table.add_column("Coverage", justify="right")
    table.add_column("Pareto")

    for c in cert["candidates"]:
        table.add_row(
            escape(c["candidate_name"]),
            c["verdict"],
            str(c["confirmed_regression_count"]),
            f"{c['confirmed_regression_ucb95'] * 100:.1f}%",
            f"{c['regression_rate_ucb95'] * 100:.1f}%",
            f"${c['usd_per_1k_tasks']:.3f}",
            f"{c['p95_latency_ms']:.0f}",
            coverage_label(c),
            "★" if c["pareto_optimal"] else "-",
        )
    console.print(table)
    for c in cert["candidates"]:
        if c["verdict"] == "INCONCLUSIVE":
            console.print(
                f"[yellow]INCONCLUSIVE[/yellow] {escape(c['candidate_name'])}: "
                f"{escape('; '.join(c['verdict_reasons']))}"
            )
    signed = f"signed, key {cert['signature']['key_id']}" if key_pem else "not signed"
    console.print(f"Certificate: [cyan]{saved}[/cyan] (sha256={cert['certificate_sha256'][:16]}..., {signed})")


@app.command()
def gate(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    fail_on_regression: bool = typer.Option(True, help="Fail when no candidate passed and any regressed."),
    fail_on_inconclusive: bool = typer.Option(
        True, help="Fail when no candidate passed and any lacked evidence (API errors, budget, low coverage)."
    ),
    pubkey: Path | None = typer.Option(
        None, help="Trusted Ed25519 public key (PEM); requires a valid certificate signature."
    ),
) -> None:
    """CI gate: exit 1 unless at least one candidate passed with enough evidence."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    pub_pem = pubkey.read_text(encoding="utf-8") if pubkey is not None else None
    decision = gate_certificate(
        cert,
        fail_on_regression=fail_on_regression,
        fail_on_inconclusive=fail_on_inconclusive,
        public_key_pem=pub_pem,
    )
    if gh_out := os.environ.get("GITHUB_OUTPUT"):
        delim = f"CALI_EOF_{secrets.token_hex(8)}"
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(
                f"recommended<<{delim}\n{decision.recommended}\n{delim}\n"
                f"passed={str(decision.passed).lower()}\n"
            )
    if gh_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write(_gate_summary(cert, decision.message))
    if not decision.passed:
        print(f"::error::Cali Migration Gate failed: {decision.message}.")
        raise typer.Exit(code=1)
    recommended = escape(decision.recommended or "none")
    console.print(f"[green]Gate passed:[/green] {decision.message}; recommended: {recommended}")


def _gate_summary(cert: dict, message: str) -> str:
    base = cert.get("base_model") or {}
    cid = _md_cell((cert.get("contract") or {}).get("id", "unknown"))
    base_name = _md_cell(base.get("name", ""))
    lines = [
        f"## Cali Migration Certificate (`{cid}`)",
        f"- **Result:** {_md_cell(message)}",
        f"- **Base:** `{base_name}` (`${float(base.get('usd_per_1k_tasks', 0.0)):.3f}/1k tasks`)",
        f"- **Certificate SHA-256:** `{_md_cell(cert.get('certificate_sha256', ''))}`",
        "",
        (
            "| Candidate | Verdict | Bugs | Valid Cases | API Errors "
            "| Conf 95% UCB | Stage-1 95% UCB | $/1k | p95 (ms) | Cov% | Notes |"
        ),
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for c in cert.get("candidates") or []:
        conf_ucb = (
            f"{float(c['confirmed_regression_ucb95']) * 100:.1f}%"
            if c.get("confirmed_regression_ucb95") is not None
            else "-"
        )
        notes = _md_cell("; ".join(str(r) for r in (c.get("verdict_reasons") or [])))
        lines.append(
            f"| `{_md_cell(c['candidate_name'])}` | **{_md_cell(c['verdict'])}** | {c['confirmed_regression_count']} "
            f"| {c.get('valid_cases', '?')} | {c['api_errors']} | {conf_ucb} "
            f"| {float(c['regression_rate_ucb95']) * 100:.1f}% "
            f"| ${float(c['usd_per_1k_tasks']):.3f} | {float(c['p95_latency_ms']):.0f} "
            f"| {coverage_label(c)} | {notes} |"
        )
    return "\n".join(lines) + "\n"


@app.command()
def keygen(
    out_dir: Path = typer.Option(Path("."), help="Directory for `cali_signing_key.pem` and `cali_signing_key.pub`."),
) -> None:
    """Create an Ed25519 key pair for signing certificates."""
    private_path, public_path = out_dir / "cali_signing_key.pem", out_dir / "cali_signing_key.pub"
    if private_path.exists() or public_path.exists():
        raise typer.BadParameter(f"A signing key already exists in {out_dir}; refusing to overwrite it.")
    out_dir.mkdir(parents=True, exist_ok=True)
    private_pem, public_pem = generate_keypair()
    fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as fh:
        fh.write(private_pem)
    public_path.write_text(public_pem, encoding="ascii", newline="\n")
    console.print(f"Private key: {private_path} (keep secret; do not commit)\nPublic key:  {public_path}")


@app.command()
def seal(
    benchmark_dir: Path = typer.Argument(..., help="Directory of contract JSON files to SHA-256 seal."),
    name: str = typer.Option("", help="Optional benchmark label inside manifest.sha256.json."),
) -> None:
    """Audit all contracts structurally and write a SHA-256 `manifest.sha256.json`."""
    contracts = load_benchmark_contracts(benchmark_dir)
    all_errs: list[str] = []
    for c in contracts:
        all_errs.extend(validate_contract_integrity(c))
    if all_errs:
        for e in all_errs:
            console.print(f"[red]INTEGRITY ERROR:[/red] {e}")
        raise typer.Exit(code=1)
    manifest = seal_benchmark_manifest(benchmark_dir, benchmark_name=name or None)
    console.print(f"[green]Sealed {len(contracts)} contracts -> {manifest}[/green]")


@app.command()
def calibrate(
    benchmarks: Path = typer.Option(
        Path("benchmarks/migbench_v1/dev"), help="Directory of MigBench contracts to calibrate."
    ),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'openai'."),
    base_url: str = typer.Option("https://api.openai.com/v1", help="OpenAI-compatible endpoint URL."),
    base: str = typer.Option("gpt-6.2-sol", help="Base model spec (`model` or `model@effort`)."),
    cand: str = typer.Option("gpt-6-luna", help="Candidate model spec (`model` or `model@effort`)."),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    max_usd: float = typer.Option(0.60, help="Hard USD spend cap for calibration run."),
    price: list[str] | None = typer.Option(None, help="Repeat MODEL=INPUT,OUTPUT in USD per million tokens."),
    out: Path = typer.Option(Path("runs/calibrate_dev"), help="Output directory for JSON/MD report."),
    seed: int = typer.Option(42, help="Random seed."),
) -> None:
    """Evaluate every seed in a benchmark split on (M_A, M_B) to audit difficulty & baseline pass rate."""
    base = base.strip()
    cand = cand.strip()
    contracts = load_benchmark_contracts(benchmarks)
    cmap = {c.id: c for c in contracts}

    if mode == "synthetic":
        base_backend = SyntheticQuantBackend(
            name=f"{base} [synthetic]",
            contracts=cmap,
            profile=SyntheticProfile(base_jitter=0.0, cost_per_1m_in=2.0, cost_per_1m_out=10.0),
            rng_seed=seed,
        )
        cand_backend = SyntheticQuantBackend(
            name=f"{cand} [synthetic]",
            contracts=cmap,
            profile=SyntheticProfile(
                base_jitter=0.20,
                tool_return_trap_prob=0.50,
                cost_per_1m_in=0.10,
                cost_per_1m_out=0.50,
            ),
            rng_seed=seed + 1,
        )
    elif mode in ("openai", "live"):
        base_backend = _build_live_backend(base, url_override=base_url)
        cand_backend = _build_live_backend(cand, url_override=base_url)
    else:
        raise typer.BadParameter("mode must be 'synthetic', 'live', or 'openai'")

    _apply_pricing_overrides([(base, base_backend), (cand, cand_backend)], price)

    report = run_calibration(
        contracts=contracts,
        base_backend=base_backend,
        cand_backend=cand_backend,
        mode=mode,
        decoding_mode=decoding_mode,
        max_usd=max_usd,
        seed=seed,
    )
    jp, mp = write_calibration_artifacts(report, out)

    table = Table(
        title=f"Cali MigBench Calibration ({escape(report.base_model)} -> {escape(report.cand_model)})"
    )
    table.add_column("Contract")
    table.add_column("Seeds", justify="right")
    table.add_column("Base Pass", justify="right")
    table.add_column("Cand Pass", justify="right")
    table.add_column("Func Reg", justify="right")
    table.add_column("SLA Breach", justify="right")
    table.add_column("Both Fail", justify="right")
    for cs in report.contracts:
        table.add_row(
            cs.contract_id,
            str(cs.total_seeds),
            str(cs.base_passed),
            str(cs.cand_passed),
            str(cs.functional_regressions),
            str(cs.sla_breaches),
            str(cs.both_fail),
        )
    console.print(table)
    console.print(f"[bold]Verdict:[/bold] {report.verdict} — {report.rationale}")
    console.print(f"Total tokens: {report.total_tokens:,} | Est USD: ${report.usd_spend:.4f}")
    console.print(f"Reports: {jp} | {mp}")


@app.command("run-study")
def run_study(
    benchmarks: Path = typer.Option(
        Path("benchmarks/migbench_v1/dev"), help="Directory of sealed MigBench contracts."
    ),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'openai'."),
    provider: str = typer.Option("openai", help="Endpoint preset: openai | openrouter | vllm | ollama."),
    base_url: str = typer.Option("https://api.openai.com/v1", help="OpenAI-compatible base endpoint URL."),
    cand_url: str = typer.Option("", help="Optional separate candidate endpoint URL (e.g. dual vLLM servers)."),
    base: str = typer.Option("gpt-6.2-sol", help="Base model spec (`model` or `model@effort`)."),
    cand: str = typer.Option("gpt-6-luna", help="Candidate model spec (`model` or `model@effort`)."),
    gen_model: str = typer.Option("", help="Generator LLM for One-Shot baseline (defaults to base)."),
    hybrid_gen_model: str = typer.Option("", help="Cheap LLM for Cali-Hybrid (defaults to cand)."),
    methods: str = typer.Option(
        ",".join(BASELINE_NAMES),
        help="Comma-separated methods from Static-Eval,Random-Schema,One-Shot-LLM,Cali-ProseOnly,Cali,Cali-Adaptive.",
    ),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    budget_tokens: int = typer.Option(50_000, help="Matched total token budget per contract per method."),
    max_usd: float = typer.Option(0.35, help="Hard USD cap per contract per method."),
    price: list[str] | None = typer.Option(None, help="Repeat MODEL=INPUT,OUTPUT in USD per million tokens."),
    confirm_k: int = typer.Option(10, help="Fresh Stage-2 paired replicates per deduped candidate."),
    ddmin: bool = typer.Option(False, help="Enable RQ4 ddmin minimization telemetry on confirmed bugs."),
    resume: bool = typer.Option(False, help="Resume from checkpoint.json in --out if present."),
    out: Path = typer.Option(Path("runs/rq1_study"), help="Output directory for JSON/MD/LaTeX."),
    seed: int = typer.Option(42, help="Random seed."),
) -> None:
    """Run RQ1 multi-baseline matched-budget evaluation and generate Markdown + LaTeX tables."""
    base = base.strip()
    cand = cand.strip()
    gen_model = gen_model.strip()
    hybrid_gen_model = hybrid_gen_model.strip()
    contracts = verify_benchmark_manifest(benchmarks)
    cmap = {c.id: c for c in contracts}
    method_tuple = tuple(m.strip() for m in methods.split(",") if m.strip())

    og = gen_model or base
    hg = hybrid_gen_model or cand
    if mode == "synthetic":
        base_backend = SyntheticQuantBackend(
            f"{base} [synthetic]",
            cmap,
            SyntheticProfile(base_jitter=0.01, cost_per_1m_in=2.0, cost_per_1m_out=10.0),
            rng_seed=seed,
        )
        cand_backend = SyntheticQuantBackend(
            f"{cand} [synthetic]",
            cmap,
            SyntheticProfile(
                base_jitter=0.01,
                omission_prob_under_hedge=0.72,
                enum_corrupt_prob_under_distractor=0.68,
                tool_return_trap_prob=0.80,
                warm_cache_drift_prob=0.75,
                truncation_threshold_tokens=320,
                legacy_cot_refusal_prob=0.85,
                cost_per_1m_in=0.10,
                cost_per_1m_out=0.50,
            ),
            rng_seed=seed + 1,
        )
        oneshot_gen = base_backend
        hybrid_gen = cand_backend
    elif mode in ("openai", "live"):
        base_backend = _build_live_backend(base, default_provider=provider, url_override=base_url)
        cand_backend = _build_live_backend(
            cand, default_provider=provider, url_override=cand_url or base_url
        )
        oneshot_gen = _build_live_backend(
            og, default_provider=provider, url_override=base_url, supports_fsm_strict=False
        )
        hybrid_gen = _build_live_backend(
            hg, default_provider=provider, url_override=cand_url or base_url, supports_fsm_strict=False
        )
    else:
        raise typer.BadParameter("mode must be 'synthetic', 'live', or 'openai'")

    _apply_pricing_overrides(
        [(base, base_backend), (cand, cand_backend), (og, oneshot_gen), (hg, hybrid_gen)],
        price,
    )

    report = run_multi_baseline_study(
        contracts=contracts,
        base_backend=base_backend,
        cand_backend=cand_backend,
        oneshot_gen_backend=oneshot_gen,
        hybrid_gen_backend=hybrid_gen,
        mode=mode,
        methods=method_tuple,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens,
        max_usd_per_contract=max_usd,
        confirm_k=confirm_k,
        enable_rq4_ddmin=ddmin,
        checkpoint_path=out / "checkpoint.json",
        resume=resume,
        rng_seed=seed,
    )
    jp, mp, tp = write_study_artifacts(report, out)

    table = Table(
        title=f"Cali RQ1 Study ({escape(report.base_model)} -> {escape(report.cand_model)})"
    )
    table.add_column("Method")
    table.add_column("Tokens", justify="right")
    table.add_column("USD", justify="right")
    table.add_column("Func", justify="right")
    table.add_column("SLA", justify="right")
    table.add_column("Non-Prose", justify="right")
    table.add_column("Total", justify="right")
    table.add_column("Classes", justify="right")
    table.add_column("Bugs/$", justify="right")
    for s in report.summaries:
        table.add_row(
            s.method,
            f"{s.total_tokens:,}",
            f"${s.total_usd:.3f}",
            str(s.confirmed_functional),
            str(s.confirmed_sla),
            str(s.confirmed_non_prose),
            str(s.confirmed_total),
            str(s.distinct_failure_classes),
            f"{s.bugs_per_usd:.2f}",
        )
    console.print(table)
    console.print(f"Artifacts: {jp} | {mp} | {tp}")


@app.command("null-fdr")
def null_fdr(
    benchmarks: Path = typer.Option(
        Path("benchmarks/migbench_v1/dev"), help="Directory of sealed MigBench contracts."
    ),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'openai'."),
    base_url: str = typer.Option("https://api.openai.com/v1", help="OpenAI-compatible endpoint URL."),
    model: str = typer.Option("gpt-6-luna", help="Identical model spec tested against itself (M_A == M_B)."),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    budget_tokens: int = typer.Option(35_000, help="Token budget per contract."),
    max_usd: float = typer.Option(0.20, help="Hard USD cap per contract."),
    price: list[str] | None = typer.Option(None, help="Repeat MODEL=INPUT,OUTPUT in USD per million tokens."),
    confirm_k: int = typer.Option(10, help="Fresh Stage-2 replicates per deduped candidate."),
    out: Path = typer.Option(Path("runs/rq2_null_fdr"), help="Output directory for RQ2 report."),
    seed: int = typer.Option(77, help="Random seed."),
) -> None:
    """Run RQ2 real-world null-FDR calibration (M_A == M_B) measuring FDR <= 0.05 & K=50 savings."""
    model = model.strip()
    contracts = verify_benchmark_manifest(benchmarks)
    cmap = {c.id: c for c in contracts}

    if mode == "synthetic":
        ma = SyntheticQuantBackend(
            f"{model} [synthetic-null]",
            cmap,
            SyntheticProfile(base_jitter=0.18, cost_per_1m_in=0.10, cost_per_1m_out=0.50),
            rng_seed=seed,
        )
        mb = SyntheticQuantBackend(
            f"{model} [synthetic-null]",
            cmap,
            SyntheticProfile(base_jitter=0.18, cost_per_1m_in=0.10, cost_per_1m_out=0.50),
            rng_seed=seed + 1,
        )
    elif mode in ("openai", "live"):
        ma = _build_live_backend(model, url_override=base_url)
        mb = _build_live_backend(model, url_override=base_url)
    else:
        raise typer.BadParameter("mode must be 'synthetic', 'live', or 'openai'")

    _apply_pricing_overrides([(model, ma), (model, mb)], price)

    report = run_null_fdr_study(
        contracts=contracts,
        model_a=ma,
        model_b=mb,
        mode=mode,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens,
        max_usd_per_contract=max_usd,
        confirm_k=confirm_k,
        rng_seed=seed,
    )
    jp, mp = write_null_fdr_artifacts(report, out)
    console.print(
        f"[bold]RQ2 Null-FDR ({escape(report.model)} == {escape(report.model)}):[/bold] "
        f"Naive n=1 false alarms={report.naive_n1_false_alarms} "
        f"({report.naive_n1_false_alarm_rate * 100:.1f}%) -> "
        f"Cali confirmed FP=[cyan]{report.cali_confirmed_false_positives}[/cyan] "
        f"(Empirical FDR={report.cali_empirical_fdr:.4f}, "
        f"savings vs K=50: {report.confirm_savings_vs_k50_pct:.1f}%, spend=${report.total_usd:.4f})"
    )
    console.print(f"Reports: {jp} | {mp}")


@app.command()
def export(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    format: str = typer.Option(
        "pytest", "--format", "-f", help="pytest | promptfoo | inspect-ai | jsonl | html"
    ),
    out: Path = typer.Option(..., "--out", "-o", help="Destination exported file path."),
) -> None:
    """Export `.calidiff.json` counterexamples into CI tests or a standalone HTML report."""
    saved = export_certificate(certificate, format, out)
    console.print(f"[green]Exported ({format}) -> {saved}[/green]")


@app.command()
def sign(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    key: Path = typer.Option(..., "--key", "-k", help="Ed25519 private key PEM file (from `cali keygen`)."),
    out: Path | None = typer.Option(None, "--out", "-o", help="Output path (defaults to signing in place)."),
) -> None:
    """Sign an existing `.calidiff.json` certificate with an Ed25519 private key."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    ok, _, _ = verify_certificate(cert)
    if not ok:
        console.print("[bold red]Refusing to sign a tampered or missing-hash certificate.[/bold red]")
        raise typer.Exit(code=1)
    sign_certificate(cert, key.read_text(encoding="utf-8"))
    dest = out or certificate
    dest.write_text(json.dumps(cert, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    key_id = cert["signature"]["key_id"]
    console.print(f"[bold green]SIGNED[/bold green] `{dest}` (ed25519 key_id={key_id})")


@app.command("pr-comment")
def pr_comment(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    out: Path | None = typer.Option(None, "--out", "-o", help="Optional Markdown file output path."),
    studio_url: str = typer.Option("https://lazeeez.github.io/cali/", help="Cali Studio URL."),
) -> None:
    """Render a sticky GitHub PR scorecard Markdown comment from a `.calidiff.json` certificate."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    md = render_pr_comment_markdown(cert, studio_url=studio_url)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        console.print(f"[green]Wrote PR comment Markdown -> {out}[/green]")
    else:
        print(md, end="")


@app.command()
def verify(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    pubkey: Path | None = typer.Option(None, help="Trusted Ed25519 public key (PEM); also checks who signed it."),
) -> None:
    """Check a certificate's SHA-256, and its signature when you pass a trusted `--pubkey`."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    ok, expected, computed = verify_certificate(cert)
    if ok:
        if pubkey is None:
            console.print(
                f"[bold green]HASH VERIFIED[/bold green] `{certificate}` "
                f"(schema={cert.get('schema_version')}, sha256={expected[:16]}...)\n"
                "  This shows the file is intact, not who made it. Pass --pubkey to check a signature."
            )
            return
        signed, detail = verify_signature(cert, pubkey.read_text(encoding="utf-8"))
        if signed:
            console.print(f"[bold green]SIGNATURE VERIFIED[/bold green] `{certificate}` (sha256={expected[:16]}...)")
            return
        console.print(f"[bold red]SIGNATURE INVALID[/bold red] `{certificate}`: {detail}")
        raise typer.Exit(code=1)
    console.print(
        f"[bold red]TAMPERED / INVALID[/bold red] `{certificate}`\n"
        f"  expected: {expected or '(missing)'}\n"
        f"  computed: {computed or '(n/a)'}"
    )
    raise typer.Exit(code=1)


@app.command()
def diff(
    certificate: Path = typer.Argument(..., help="Path to `.calidiff.json` migration certificate."),
    limit: int = typer.Option(10, help="Maximum counterexamples to display."),
) -> None:
    """Inspect confirmed Base vs. Candidate counterexamples directly in the terminal."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    base_name = (cert.get("base_model") or {}).get("name", "base")
    shown = 0
    for cand in cert.get("candidates") or []:
        cname = cand.get("candidate_name", "candidate")
        for ce in cand.get("counterexamples") or []:
            if shown >= limit:
                break
            shown += 1
            ta = [t.get("name") for t in ((ce.get("response_a") or {}).get("tool_calls") or [])] or ["(prose)"]
            tb = [t.get("name") for t in ((ce.get("response_b") or {}).get("tool_calls") or [])] or ["(prose)"]
            console.print(
                f"\n[bold red]#{shown} {ce.get('failure_class')}[/bold red] "
                f"[cyan]{ce.get('case_id')}[/cyan] "
                f"(surface={ce.get('origin_surface')}, {ce.get('regressions')}/{ce.get('replicates')}, "
                f"q={float(ce.get('bh_q_value', 1.0)):.4f})"
            )
            console.print(f"  Detail: {ce.get('detail')}")
            console.print(f"  [green]Base ({escape(str(base_name))}):[/green] {ta}")
            console.print(f"  [red]Cand ({escape(str(cname))}):[/red] {tb}")
    if shown == 0:
        console.print(f"No confirmed regressions in {certificate}.")
        for cand in cert.get("candidates") or []:
            console.print(f"  {escape(str(cand.get('candidate_name')))}: {cand.get('verdict')}")


@app.command()
def demo(
    out_dir: Path = typer.Option(Path("runs/cali_demo"), help="Directory for demo outputs."),
) -> None:
    """Run a 3-second zero-API-key interactive showcase (sweep + HTML report + Pytest + verify)."""
    loaded = load_contract(Path(__file__).parent / "data" / "demo_billing_ops.json")
    cmap = {loaded.id: loaded}
    base_b = SyntheticQuantBackend(
        "gpt-6.2-sol",
        cmap,
        SyntheticProfile(base_jitter=0.01, cost_per_1m_in=2.0, cost_per_1m_out=10.0, base_latency_ms=260.0),
        rng_seed=11,
    )
    safe_b = SyntheticQuantBackend(
        "gpt-6.1-terra",
        cmap,
        SyntheticProfile(base_jitter=0.01, cost_per_1m_in=1.0, cost_per_1m_out=5.0, base_latency_ms=190.0),
        rng_seed=12,
    )
    buggy_b = SyntheticQuantBackend(
        "gpt-6-luna-int4",
        cmap,
        SyntheticProfile(
            base_jitter=0.01,
            omission_prob_under_hedge=0.75,
            tool_return_trap_prob=0.80,
            warm_cache_drift_prob=0.80,
            cost_per_1m_in=0.10,
            cost_per_1m_out=0.50,
            base_latency_ms=130.0,
        ),
        rng_seed=13,
    )

    cert = run_sweep(
        contract=loaded,
        base_backend=base_b,
        candidate_backends=[safe_b, buggy_b],
        budget_tokens_per_candidate=32_000,
        confirm_k=8,
        enable_ddmin=True,
        rng_seed=42,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    cert_path = write_certificate(cert, out_dir / "demo_billing.calidiff.json")
    html_path = export_certificate(cert_path, "html", out_dir / "demo_report.html")
    py_path = export_certificate(cert_path, "pytest", out_dir / "test_demo_regressions.py")
    ok, sha, _ = verify_certificate(cert)

    table = Table(title="Cali Quick Demo — Stripe Billing Pareto Sweep")
    table.add_column("Candidate")
    table.add_column("Verdict")
    table.add_column("Bugs", justify="right")
    table.add_column("Conf 95% UCB", justify="right")
    table.add_column("Stage-1 95% UCB", justify="right")
    table.add_column("$/1k Tasks", justify="right")
    table.add_column("Pareto", justify="center")
    for c in cert["candidates"]:
        table.add_row(
            c["candidate_name"],
            c["verdict"],
            str(c["confirmed_regression_count"]),
            f"{c['confirmed_regression_ucb95'] * 100:.1f}%",
            f"{c['regression_rate_ucb95'] * 100:.1f}%",
            f"${c['usd_per_1k_tasks']:.3f}",
            "★" if c["pareto_optimal"] else "-",
        )
    console.print(table)
    console.print(f"[green]Certificate SHA-256 ({'intact' if ok else 'INVALID'}):[/green] {sha[:16]}...")
    console.print(f"  Certificate : {cert_path}")
    console.print(f"  HTML Report : {html_path}  (open in browser)")
    console.print(f"  Pytest Suite: {py_path}")
    console.print("  Drop the `.calidiff.json` into https://lazeeez.github.io/cali/studio -> Inspect Certificate!")


@app.command()
def doctor() -> None:
    """Check Python environment, API credentials, provider presets, and sealed MigBench manifests."""
    _load_dotenv()
    table = Table(title=f"Cali Doctor (v{__version__})")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Details")

    table.add_row("Python Runtime", "[green]OK[/green]", sys.version.split()[0])
    provider_checks = (
        ("OpenAI", "OPENAI_API_KEY", "openai:gpt-6.3-astra, openai:gpt-6.2-sol, openai:gpt-6-luna"),
        ("Anthropic Claude", "ANTHROPIC_API_KEY", "anthropic:claude-opus-5-6, anthropic:claude-haiku-5-5"),
        ("Google Gemini", "GEMINI_API_KEY", "gemini:gemini-4-carbon, gemini:gemini-3.8-flash"),
        ("xAI Grok", "XAI_API_KEY", "xai:grok-4.7"),
        ("DeepSeek", "DEEPSEEK_API_KEY", "deepseek:deepseek-v4-pro, deepseek:deepseek-flash"),
        ("Mistral AI", "MISTRAL_API_KEY", "mistral:mistral-large-4, mistral:mistral-5-flash"),
        ("Alibaba Qwen", "DASHSCOPE_API_KEY", "qwen:qwen4-max, qwen:qwen4-flash"),
        ("Moonshot Kimi", "MOONSHOT_API_KEY", "moonshot:kimi-k3.1-pro, moonshot:kimi-k3"),
        ("Z.ai (GLM)", "ZAI_API_KEY", "zai:glm-5.4, zai:glm-5-flash"),
        ("MiniMax", "MINIMAX_API_KEY", "minimax:minimax-m4, minimax:minimax-m3.1-flash"),
        ("Cohere", "COHERE_API_KEY", "cohere:command-a-plus"),
        ("OpenRouter (300+)", "OPENROUTER_API_KEY", "openrouter:anthropic/claude-opus-5.6"),
        ("Fireworks / Cerebras", "FIREWORKS_API_KEY", "fireworks:accounts/fireworks/models/qwen4-35b"),
        ("Groq", "GROQ_API_KEY", "groq:llama-4-maverick, groq:llama-4-scout"),
    )
    for label, env_var, hint in provider_checks:
        is_set = bool(
            os.environ.get(env_var)
            or (env_var == "GEMINI_API_KEY" and os.environ.get("GOOGLE_API_KEY"))
            or (env_var == "FIREWORKS_API_KEY" and os.environ.get("CEREBRAS_API_KEY"))
        )
        table.add_row(
            label,
            "[green]SET[/green]" if is_set else "[dim]OPTIONAL[/dim]",
            f"{env_var} ready ({hint})" if is_set else f"Set {env_var} to use ({hint})",
        )
    for label, bdir in (
        ("MigBench-v1 Dev", Path("benchmarks/migbench_v1/dev")),
        ("MigBench-v1 Test", Path("benchmarks/migbench_v1/test")),
    ):
        if bdir.exists():
            try:
                cs = verify_benchmark_manifest(bdir)
                table.add_row(label, "[green]SEALED[/green]", f"{len(cs)} contracts SHA-256 verified")
            except Exception as exc:
                table.add_row(label, "[red]ERROR[/red]", str(exc))
        else:
            table.add_row(label, "[dim]NOT FOUND[/dim]", str(bdir))
    console.print(table)


@app.command()
def models(
    provider: str = typer.Option(
        "openai",
        help="Provider to query: openai|anthropic|gemini|xai|mistral|deepseek|qwen|openrouter|groq|vllm|ollama.",
    ),
    url: str = typer.Option("", help="Optional endpoint URL override."),
    search: str = typer.Option("", "--filter", help="Optional case-insensitive substring filter."),
    limit: int = typer.Option(60, help="Max models to display."),
) -> None:
    """Query a provider's live `/models` API to list every active model available on your key."""
    prov = provider.strip().lower()
    default_url, _ = PROVIDER_ENDPOINTS.get(prov, ("https://api.openai.com/v1", "OPENAI_API_KEY"))
    eff_url = url.strip() or default_url
    api_key = _resolve_api_key(eff_url, provider=prov)
    try:
        found = list_provider_models(prov, base_url=eff_url, api_key=api_key)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Failed to query {eff_url}/models:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if search.strip():
        needle = search.strip().lower()
        found = [m for m in found if needle in m.lower()]

    table = Table(title=f"Live Models — {prov} ({len(found)} total)")
    table.add_column("Cali Spec")
    table.add_column("Rate Card (in / out per 1M)")
    for mid in found[: max(1, limit)]:
        in_r, out_r = lookup_model_pricing(mid)
        rate_str = f"${in_r:.2f} / ${out_r:.2f}" if (in_r > 0 or out_r > 0) else "[dim]custom / pass-through[/dim]"
        table.add_row(f"{prov}:{mid}", rate_str)
    console.print(table)
    if len(found) > limit:
        console.print(f"[dim]Showing {limit} of {len(found)} models. Use --filter or --limit to refine.[/dim]")


@app.command("validate-fdr")
def validate_fdr(
    trials: int = typer.Option(200, help="Number of Monte Carlo null simulation trials."),
    jitter_rate: float = typer.Option(0.20, help="Identical stochastic failure rate on M_A and M_B."),
    candidates_per_trial: int = typer.Option(25, help="Stage-1 promoted candidates per trial."),
    confirm_k: int = typer.Option(12, help="Fresh Stage-2 paired replicates per candidate."),
    fdr_alpha: float = typer.Option(0.05, help="Target Benjamini-Hochberg FDR level."),
    seed: int = typer.Option(7, help="Random seed."),
) -> None:
    """Empirically verify sample-split McNemar + BH FDR <= alpha under identical noisy models."""
    rng = random.Random(seed)
    false_discovery_trials = 0
    total_confirmed_false = 0
    total_futility_saved = 0

    for t in range(trials):
        results = []
        for c in range(candidates_per_trial):
            outcomes = [
                (rng.random() >= jitter_rate, rng.random() >= jitter_rate)
                for _ in range(confirm_k)
            ]
            res = confirm_from_paired_outcomes(
                candidate_id=f"t{t}_c{c}",
                coverage_cell=f"cell_{c}",
                failure_class="TOOL_OMISSION_FLIP",
                outcomes=outcomes,
                pilot_k=4,
            )
            if res.stopped_early_futility:
                total_futility_saved += confirm_k - res.n_replicates
            results.append(res)

        fdr_out = apply_bh_fdr(results, fdr_alpha=fdr_alpha, min_regression_count=3)
        n_false = sum(1 for r in fdr_out if r.confirmed)
        total_confirmed_false += n_false
        if n_false > 0:
            false_discovery_trials += 1

    emp_fdr = false_discovery_trials / max(1, trials)
    console.print(
        f"[bold]Monte Carlo Null FDR Calibration[/bold] "
        f"(trials={trials}, jitter={jitter_rate:.2f}, K={confirm_k}, alpha={fdr_alpha})"
    )
    console.print(f"  Empirical FWER / Null FDR: [cyan]{emp_fdr:.4f}[/cyan] (target <= {fdr_alpha})")
    console.print(f"  Total false positives across {trials * candidates_per_trial} tests: {total_confirmed_false}")
    console.print(f"  Replicates saved by 0/4 early futility stop: {total_futility_saved}")
    if emp_fdr > fdr_alpha + 0.02:
        raise typer.Exit(code=1)


@app.command()
def killtest(
    benchmarks: Path = typer.Option(
        Path("benchmarks/killtest_mcp_v1"), help="Directory of sealed MCP benchmark contracts."
    ),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'openai'."),
    base_url: str = typer.Option("https://api.openai.com/v1", help="Base model OpenAI-compat URL."),
    base_model: str = typer.Option("gpt-6.2-sol", help="Baseline model spec (`model` or `model@effort`)."),
    cand_url: str = typer.Option("", help="Candidate model URL (defaults to base_url)."),
    cand_model: str = typer.Option("gpt-6-luna", help="Candidate model spec (`model` or `model@effort`)."),
    gen_url: str = typer.Option("", help="Generator LLM URL for One-Shot baseline (defaults to base_url)."),
    gen_model: str = typer.Option("", help="Generator LLM model ID (defaults to base_model)."),
    hybrid: bool = typer.Option(True, help="Enable Cali Hybrid Tier-2 cheap-LLM scenario synthesis."),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    budget_tokens: int = typer.Option(60_000, help="Matched total token budget per contract."),
    max_usd: float = typer.Option(0.40, help="Hard USD circuit breaker per contract."),
    price: list[str] | None = typer.Option(None, help="Repeat MODEL=INPUT,OUTPUT in USD per million tokens."),
    confirm_k: int = typer.Option(10, help="Fresh Stage-2 replicates per deduped candidate."),
    out: Path = typer.Option(Path("runs/killtest"), help="Output directory for JSON/MD report."),
    seed: int = typer.Option(42, help="Random seed."),
) -> None:
    """Run the matched-budget head-to-head benchmark: Cali vs. One-Shot-LLM-Generator."""
    base_model = base_model.strip()
    cand_model = cand_model.strip()
    gen_model = gen_model.strip()
    contracts = verify_benchmark_manifest(benchmarks)
    contract_map = {c.id: c for c in contracts}
    resolved_gen_spec = gen_model or base_model

    if mode == "synthetic":
        base_backend = SyntheticQuantBackend(
            name=f"{base_model} [synthetic-bf16]",
            contracts=contract_map,
            profile=SyntheticProfile(base_jitter=0.01),
            rng_seed=seed,
        )
        cand_backend = SyntheticQuantBackend(
            name=f"{cand_model} [synthetic-awq-int4]",
            contracts=contract_map,
            profile=SyntheticProfile(
                base_jitter=0.01,
                omission_prob_under_hedge=0.72,
                enum_corrupt_prob_under_distractor=0.68,
                tool_return_trap_prob=0.80,
                warm_cache_drift_prob=0.75,
                truncation_threshold_tokens=320,
                legacy_cot_refusal_prob=0.85,
            ),
            rng_seed=seed + 1,
        )
        gen_backend = base_backend
        hybrid_gen = cand_backend
    elif mode in ("openai", "live"):
        base_backend = _build_live_backend(base_model, default_provider="openai", url_override=base_url)
        cand_backend = _build_live_backend(
            cand_model, default_provider="openai", url_override=cand_url or base_url
        )
        gen_backend = _build_live_backend(
            resolved_gen_spec,
            default_provider="openai",
            url_override=gen_url or base_url,
            supports_fsm_strict=False,
        )
        hybrid_gen = _build_live_backend(
            cand_model,
            default_provider="openai",
            url_override=cand_url or base_url,
            supports_fsm_strict=False,
        )
    else:
        raise typer.BadParameter("mode must be 'synthetic', 'live', or 'openai'")

    _apply_pricing_overrides(
        [
            (base_model, base_backend),
            (cand_model, cand_backend),
            (resolved_gen_spec, gen_backend),
            (cand_model, hybrid_gen),
        ],
        price,
    )

    report = run_killtest(
        contracts=contracts,
        base_backend=base_backend,
        cand_backend=cand_backend,
        gen_backend=gen_backend,
        mode=mode,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens,
        max_usd_per_contract=max_usd,
        confirm_k=confirm_k,
        enable_hybrid_tier2=hybrid and mode in ("openai", "live"),
        hybrid_gen_backend=hybrid_gen,
        rng_seed=seed,
    )
    json_path, md_path = write_killtest_artifacts(report, out)

    s = report.summary
    total_usd = sum(r.usd_spend for r in report.cali_results) + sum(
        r.usd_spend for r in report.oneshot_results
    )
    console.print(f"\n[bold green]Verdict: {s['verdict']}[/bold green]")
    console.print(f"{s['rationale']}")
    console.print(f"Estimated total API spend: [cyan]${total_usd:.4f}[/cyan]\n")
    console.print(f"JSON report: {json_path}")
    console.print(f"Markdown report: {md_path}")


if __name__ == "__main__":
    app()
