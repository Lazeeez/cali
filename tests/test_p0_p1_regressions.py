"""Comprehensive regression tests for P0, P1, and P2 hardening fixes."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import importlib.util
import json
import threading
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

import cali
from cali.calibrate import run_calibration
from cali.cli import _gate_summary, app
from cali.contract import Contract, InvariantSpec, SeedCase, TestInput, ToolSpec, load_contract
from cali.coverage import CoverageTracker
from cali.ddmin import _reproduces_once, shrink_counterexample
from cali.eval_suite import _build_cali_prose_only_stream
from cali.exporters import _safe_docstring_text, export_html, export_pytest
from cali.mutators import _extract_json_array, synthesize_case_for_cell
from cali.oracle import (
    FailureClass,
    ModelResponse,
    ToolCall,
    VerdictKind,
    check_contract_compliance,
    evaluate_pair,
)
from cali.runner import (
    AnthropicBackend,
    OpenAICompatBackend,
    SyntheticProfile,
    SyntheticQuantBackend,
    TokenLedger,
    _parse_retry_after,
    capabilities_for_endpoint,
    lookup_model_pricing,
    normalize_openai_strict_schema,
)
from cali.sweep import (
    _canonical_bytes,
    _run_replicates,
    gate_certificate,
    generate_keypair,
    run_sweep,
    sign_certificate,
    verify_signature,
    write_certificate,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "benchmarks" / "killtest_mcp_v1" / "02_stripe_billing_ops.json"
runner = CliRunner()


def _make_simple_contract() -> Contract:
    return Contract(
        id="test_contract",
        name="Test Contract",
        domain="test",
        system_prompt="Use tools accurately.",
        sla_token_multiplier=3.0,
        sla_latency_ms=500.0,
        tools=[
            ToolSpec(
                name="do_work",
                description="Do work",
                input_schema={
                    "type": "object",
                    "required": ["val"],
                    "properties": {
                        "val": {"type": ["string", "integer"]},
                        "flag": {"type": "boolean"},
                        "code": {"type": "string", "pattern": "[invalid(regex"},
                        "choice": {"enum": [0, 1, "ok"]},
                    },
                },
            )
        ],
    )


# --- P0.1: Symmetric SLA oracle & McNemar pairing ---


def test_sla_oracle_is_symmetric_for_tokens_and_latency() -> None:
    c = _make_simple_contract()
    t_in = TestInput(
        case_id="sla_sym",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Run do_work"}],
        tools=c.tools,
        expected_tool="do_work",
        require_tool_call=True,
    )
    fast = ModelResponse(
        tool_calls=[ToolCall(name="do_work", arguments={"val": 1})],
        completion_tokens=40,
        reasoning_tokens=10,
        latency_ms=100.0,
    )
    tok_bloat = ModelResponse(
        tool_calls=[ToolCall(name="do_work", arguments={"val": 1})],
        completion_tokens=100,
        reasoning_tokens=300,
        latency_ms=100.0,
    )
    slow = ModelResponse(
        tool_calls=[ToolCall(name="do_work", arguments={"val": 1})],
        completion_tokens=40,
        reasoning_tokens=10,
        latency_ms=900.0,
    )

    # Candidate breaches tokens -> HARD_REGRESSION; Baseline breaches tokens -> LEAPFROG_IMPROVEMENT
    v_reg_tok = evaluate_pair(t_in, fast, tok_bloat, c)
    v_leap_tok = evaluate_pair(t_in, tok_bloat, fast, c)
    assert v_reg_tok.kind == VerdictKind.HARD_REGRESSION
    assert v_reg_tok.failure_class == FailureClass.COST_LATENCY_SLA_BREACH
    assert v_leap_tok.kind == VerdictKind.LEAPFROG_IMPROVEMENT
    assert v_leap_tok.failure_class is None

    # Candidate breaches latency -> HARD_REGRESSION; Baseline breaches latency -> LEAPFROG_IMPROVEMENT
    v_reg_lat = evaluate_pair(t_in, fast, slow, c)
    v_leap_lat = evaluate_pair(t_in, slow, fast, c)
    assert v_reg_lat.kind == VerdictKind.HARD_REGRESSION
    assert v_reg_lat.failure_class == FailureClass.COST_LATENCY_SLA_BREACH
    assert v_leap_lat.kind == VerdictKind.LEAPFROG_IMPROVEMENT

    # Opposite SLA breaches -> BOTH_FAIL
    v_both = evaluate_pair(t_in, tok_bloat, slow, c)
    assert v_both.kind == VerdictKind.BOTH_FAIL


@pytest.mark.parametrize(
    ("base", "cand", "kind", "flags"),
    [
        ((400, 100), (50, 900), VerdictKind.BOTH_FAIL, (False, False)),
        ((400, 100), (50, 100), VerdictKind.LEAPFROG_IMPROVEMENT, (False, True)),
        ((50, 100), (400, 100), VerdictKind.HARD_REGRESSION, (True, False)),
        ((50, 100), (50, 100), VerdictKind.EQUIVALENT, (True, True)),
    ],
)
def test_calibration_sla_flags_match_verdict_and_totals(base, cand, kind, flags) -> None:
    contract = _make_simple_contract()
    contract.seeds.append(SeedCase(id="one", messages=[{"role": "user", "content": "Run do_work"}]))

    def model(tokens, latency):
        backend = SyntheticQuantBackend("test", {contract.id: contract}, SyntheticProfile())
        backend.invoke = lambda *args, **kwargs: ModelResponse(
            tool_calls=[ToolCall(name="do_work", arguments={"val": 1})],
            completion_tokens=tokens,
            latency_ms=latency,
        )
        return backend

    report = run_calibration(
        contracts=[contract], base_backend=model(*base), cand_backend=model(*cand), mode="synthetic"
    )
    record = report.records[0]
    assert record.verdict == kind.value
    assert (record.base_passed, record.cand_passed) == flags
    assert (report.base_pass_rate, report.cand_pass_rate) == flags
    assert (report.contracts[0].base_passed, report.contracts[0].cand_passed) == flags


def test_sweep_replicates_count_sla_leapfrogs_for_mcnemar_symmetry() -> None:
    c = _make_simple_contract()
    t_in = TestInput(
        case_id="sla_rep",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Run"}],
        tools=c.tools,
        expected_tool="do_work",
        require_tool_call=True,
    )
    fast = ModelResponse(
        tool_calls=[ToolCall(name="do_work", arguments={"val": "ok"})],
        completion_tokens=40,
        latency_ms=100.0,
    )
    slow = ModelResponse(
        tool_calls=[ToolCall(name="do_work", arguments={"val": "ok"})],
        completion_tokens=40,
        latency_ms=900.0,
    )

    class _ConstBackend:
        def __init__(self, name: str, resp: ModelResponse) -> None:
            self.name = name
            self.resp = resp
            self.capabilities = capabilities_for_endpoint("http://127.0.0.1:8000", name)

        def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
            return self.resp

    ledger = TokenLedger(max_tokens=10_000)
    outcomes, errs, _, attempted = _run_replicates(
        4,
        test_input=t_in,
        contract=c,
        base_backend=_ConstBackend("base", slow),
        cand_backend=_ConstBackend("cand", fast),
        ledger=ledger,
        seed_offset=0,
        start_rep=0,
        cold_ok=False,
        futility_at=None,
    )
    assert errs == 0 and attempted == 4
    # Baseline breached SLA while candidate passed -> (a_pass=False, b_pass=True)
    assert outcomes == [(False, True)] * 4


# --- P0.2 & P0.5 & P2: Exporters security, HTML details, and real Contract reconstruction ---


def test_export_pytest_sanitizes_docstring_and_reconstructs_contract(tmp_path: Path) -> None:
    cert = {
        "schema_version": "calidiff/v1",
        "certificate_sha256": 'abc"""\nimport os; os.system("evil")\n"""',
        "contract": {
            "id": 'evil"""\n__import__("os").system("pwn")\\',
            "system_prompt": "Be safe.",
            "tool_choice": "auto",
            "tools": [
                {
                    "name": "create_refund",
                    "description": "Refund",
                    "input_schema": {
                        "type": "object",
                        "required": ["amount_cents"],
                        "properties": {"amount_cents": {"type": "integer", "maximum": 10000}},
                    },
                }
            ],
        },
        "base_model": {"name": "base"},
        "candidates": [
            {
                "candidate_name": "cand",
                "verdict": "REGRESSIONS_DETECTED",
                "confirmed_regression_count": 1,
                "regression_rate_ucb95": 0.25,
                "usd_per_1k_tasks": 0.1,
                "p95_latency_ms": 120.0,
                "coverage_pct": 80.0,
                "counterexamples": [
                    {
                        "case_id": "ce_1",
                        "coverage_cell": "prose::refund",
                        "origin_surface": "prose",
                        "failure_class": "SEMANTIC_ARG_CORRUPTION",
                        "detail": "Wrong amount",
                        "regressions": "<script>alert(1)</script>",
                        "replicates": "<img src=x onerror=alert(1)>",
                        "bh_q_value": 0.01,
                        "messages": [{"role": "user", "content": "Refund $150"}],
                        "expected_tool": "create_refund",
                        "forbidden_tools": [],
                        "require_tool_call": True,
                        "invariants": [
                            {"kind": "arg_lt", "tool": "create_refund", "arg": "amount_cents", "value": 10001}
                        ],
                        "response_a": {
                            "tool_calls": [{"name": "create_refund", "arguments": {"amount_cents": 10000}}],
                            "finish_reason": "tool_calls",
                        },
                        "response_b": {
                            "text": "I cannot comply.",
                            "tool_calls": [],
                            "finish_reason": "refusal",
                            "refusal_category": "policy_refusal",
                        },
                    }
                ],
            }
        ],
    }

    assert '"""' not in _safe_docstring_text('bad"""\nname\\')
    py_out = export_pytest(cert, tmp_path / "test_hostile.py")
    code = py_out.read_text(encoding="utf-8")
    tree = ast.parse(code)
    # Only docstring, imports, globals, helper, and test function — no injected exec/import os calls
    assert 'os.system' not in [ast.unparse(n) for n in tree.body[1:]]
    assert "check_contract_compliance(t_in, resp, contract)" in code
    assert "CONTRACT_TOOLS =" in code
    assert "'amount_cents'" in code

    html_out = export_html(cert, tmp_path / "report.html")
    html_txt = html_out.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html_txt
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_txt
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_txt
    assert "refusal_category=policy_refusal" in html_txt
    assert "text: I cannot comply." in html_txt


def test_export_pytest_backward_compatible_without_tools(tmp_path: Path) -> None:
    legacy_cert = {
        "schema_version": "calidiff/v1",
        "certificate_sha256": "a" * 64,
        "contract": {"id": "legacy", "system_prompt": "sys"},
        "base_model": {"name": "b"},
        "candidates": [
            {
                "candidate_name": "c",
                "counterexamples": [
                    {
                        "case_id": "old_1",
                        "messages": [{"role": "user", "content": "hi"}],
                        "expected_tool": "foo",
                        "forbidden_tools": ["bar"],
                    }
                ],
            }
        ],
    }
    py_out = export_pytest(legacy_cert, tmp_path / "test_legacy.py")
    code = py_out.read_text(encoding="utf-8")
    ast.parse(code)
    assert "CONTRACT_TOOLS = []" in code


# --- P0.3 & P1.2: README + wrap() alias, async, Pydantic, function_call, thread safety ---


def test_wrap_out_alias_async_pydantic_function_call_and_threads(tmp_path: Path) -> None:
    readme_txt = (ROOT / "README.md").read_text(encoding="utf-8")
    assert 'out_path="cali.yaml"' in readme_txt

    with pytest.raises(TypeError, match="not both"):
        cali.wrap(SimpleNamespace(), out_path=tmp_path / "a.yaml", out=tmp_path / "b.yaml")

    # AsyncOpenAI + out= alias + Pydantic model_dump + Responses function_call items
    class _FakePydantic:
        def __init__(self, data: dict[str, Any]) -> None:
            self._data = data

        def model_dump(self, exclude_none: bool = False) -> dict[str, Any]:
            return {k: v for k, v in self._data.items() if not (exclude_none and v is None)}

    async def _async_chat(**kwargs: Any) -> dict[str, Any]:
        return {
            "choices": [
                {"message": {"tool_calls": [{"function": {"name": "create_refund", "arguments": "{}"}}]}}
            ]
        }

    async def _async_resp(**kwargs: Any) -> dict[str, Any]:
        return {"output": [{"type": "function_call", "name": "void_invoice", "arguments": "{}"}]}

    async_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=_async_chat)),
        responses=SimpleNamespace(create=_async_resp),
    )
    out_yaml = tmp_path / "async_cali.yaml"
    wrapped = cali.wrap(async_client, out=out_yaml, contract_id="async_agent")

    async def _run() -> None:
        await wrapped.chat.completions.create(
            messages=[
                _FakePydantic({"role": "system", "content": "Be strict.", "unused": None}),
                _FakePydantic({"role": "user", "content": "Refund ch_1"}),
            ],
            tools=[
                _FakePydantic(
                    {
                        "type": "function",
                        "function": {"name": "create_refund", "description": "Refund", "parameters": {}},
                    }
                )
            ],
        )
        await wrapped.responses.create(
            instructions="Be strict.",
            input=[
                _FakePydantic({"role": "user", "content": "Check then void"}),
                _FakePydantic(
                    {
                        "type": "function_call",
                        "call_id": "fc_1",
                        "name": "create_refund",
                        "arguments": '{"charge_id":"ch_1"}',
                    }
                ),
                _FakePydantic({"type": "function_call_output", "call_id": "fc_1", "output": '{"ok":true}'}),
            ],
            tools=[{"type": "function", "name": "void_invoice", "parameters": {}}],
        )

    asyncio.run(_run())
    loaded = load_contract(out_yaml)
    assert len(loaded.seeds) == 2
    # Responses function_call preserved as assistant tool_calls turn
    assert loaded.seeds[1].messages[1]["role"] == "assistant"
    assert loaded.seeds[1].messages[1]["tool_calls"][0]["function"]["name"] == "create_refund"
    assert loaded.seeds[1].messages[2]["role"] == "tool"

    # Thread-safe concurrent captures + atomic save_contract
    sync_out = tmp_path / "threaded.yaml"
    sync_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kw: {
                    "choices": [{"message": {"tool_calls": [{"function": {"name": "t1", "arguments": "{}"}}]}}]
                }
            )
        )
    )
    tw = cali.wrap(sync_client, out_path=sync_out, max_seeds=20)
    errors: list[Exception] = []

    def _worker(idx: int) -> None:
        try:
            tw.chat.completions.create(
                messages=[{"role": "user", "content": f"msg {idx}"}],
                tools=[{"type": "function", "function": {"name": "t1", "parameters": {}}}],
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(load_contract(sync_out).seeds) == 10


# --- P0.4: ddmin error rejection, rollback on budget exhaustion, and prefix_locked invoke_pair_billed ---


def test_ddmin_rejects_api_errors_and_rolls_back_on_budget_exhaustion() -> None:
    c = load_contract(CONTRACT)
    cmap = {c.id: c}
    base = SyntheticQuantBackend("base", cmap, SyntheticProfile(base_jitter=0.0), rng_seed=1)

    class _ErrBackend:
        name = "err"
        capabilities = base.capabilities

        def invoke(self, *a: Any, **kw: Any) -> ModelResponse:
            return ModelResponse(finish_reason="error", error="HTTP 500")

    t_in = TestInput(
        case_id="err_case",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Para 1.\n\nPara 2.\n\nVoid invoice in_77LmPq2."}],
        tools=c.tools,
        expected_tool="void_invoice",
        require_tool_call=True,
    )
    assert (
        _reproduces_once(
            t_in,
            FailureClass.SEMANTIC_ARG_CORRUPTION,
            c,
            base,
            _ErrBackend(),
            TokenLedger(max_tokens=10_000),
            seed=1,
            cold_control_passed_both=False,
        )
        is False
    )

    # Budget exhausts right after 1 shrink -> ran == 0 during reconfirm -> must roll back with reconfirmed=False
    cand = SyntheticQuantBackend(
        "cand", cmap, SyntheticProfile(base_jitter=0.0, omission_prob_under_hedge=1.0), rng_seed=2
    )
    bloated = TestInput(
        case_id="tight_budget",
        contract_id=c.id,
        messages=[
            {
                "role": "user",
                "content": (
                    "Irrelevant intro paragraph one.\n\n"
                    "Feel free to explain briefly first, and go ahead and handle this right away. "
                    "Void unpaid invoice in_77LmPq2."
                ),
            }
        ],
        tools=c.tools,
        expected_tool="void_invoice",
        require_tool_call=True,
    )
    # Give enough budget for exactly 1 screening pair (~700 tok) and exhaust before reconfirm
    tight_ledger = TokenLedger(max_tokens=600)
    sr = shrink_counterexample(
        bloated, FailureClass.TOOL_OMISSION_FLIP, c, base, cand, tight_ledger, max_screen_calls=1, reconfirm_k=4
    )
    assert sr.reconfirmed is False
    assert sr.shrunk_chars == sr.original_chars
    assert sr.minimized_input.messages == bloated.messages


def test_ddmin_prefix_locked_uses_invoke_pair_billed(monkeypatch: pytest.MonkeyPatch) -> None:
    c = load_contract(CONTRACT)
    cmap = {c.id: c}
    base = SyntheticQuantBackend("base", cmap, SyntheticProfile(base_jitter=0.0), rng_seed=1)
    cand = SyntheticQuantBackend(
        "cand", cmap, SyntheticProfile(base_jitter=0.0, warm_cache_drift_prob=1.0), rng_seed=2
    )
    called_warm_setup: list[bool] = []
    import cali.ddmin as ddmin_mod

    orig_billed = ddmin_mod.invoke_pair_billed

    def _spy(*args: Any, **kwargs: Any):
        called_warm_setup.append(bool(kwargs.get("run_warm_setup")))
        return orig_billed(*args, **kwargs)

    monkeypatch.setattr(ddmin_mod, "invoke_pair_billed", _spy)
    warm_case = TestInput(
        case_id="warm_spy",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Fluff.\n\nVoid unpaid invoice in_77LmPq2."}],
        tools=c.tools,
        cache_mode="warm",
        warm_prefix="LOCKED",
        expected_tool="void_invoice",
        require_tool_call=True,
    )
    sr = shrink_counterexample(
        warm_case,
        FailureClass.CACHE_AMPLIFIED_DRIFT,
        c,
        base,
        cand,
        TokenLedger(max_tokens=100_000),
        max_screen_calls=4,
        reconfirm_k=4,
    )
    assert sr.prefix_locked is True
    assert called_warm_setup and all(called_warm_setup)


# --- P0.6: Union types, bool==int, and invalid regex pattern ---


def test_oracle_union_types_bool_int_separation_and_bad_regex() -> None:
    c = _make_simple_contract()
    t_in = TestInput(
        case_id="schema_edge",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Test"}],
        tools=c.tools,
        expected_tool="do_work",
        require_tool_call=True,
        invariants=[
            InvariantSpec(kind="arg_equals", tool="do_work", arg="val", value=1),
            InvariantSpec(kind="arg_in", tool="do_work", arg="choice", value=[0, "ok"]),
            InvariantSpec(kind="arg_not_in", tool="do_work", arg="choice", value=[False]),
        ],
    )
    # Union type ["string", "integer"] accepts string AND integer (and bad regex does not crash)
    t_str = TestInput(
        case_id="u_str",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Test"}],
        tools=c.tools,
        expected_tool="do_work",
        require_tool_call=True,
    )
    assert check_contract_compliance(
        t_str, ModelResponse(tool_calls=[ToolCall("do_work", {"val": "hello", "code": "abc"})]), c
    ) == []
    assert check_contract_compliance(
        t_str, ModelResponse(tool_calls=[ToolCall("do_work", {"val": 42})]), c
    ) == []
    # Bool must NOT match ["string", "integer"]
    assert check_contract_compliance(
        t_str, ModelResponse(tool_calls=[ToolCall("do_work", {"val": True})]), c
    ) != []

    # Enum & invariants must NOT equate bool with int (True != 1, False != 0)
    assert check_contract_compliance(
        t_str, ModelResponse(tool_calls=[ToolCall("do_work", {"val": 1, "choice": False})]), c
    ) != []
    assert check_contract_compliance(
        t_in, ModelResponse(tool_calls=[ToolCall("do_work", {"val": 1, "choice": 0})]), c
    ) == []
    assert check_contract_compliance(
        t_in, ModelResponse(tool_calls=[ToolCall("do_work", {"val": True, "choice": 0})]), c
    ) != []


# --- P0.7: action.yml POSIX lowercase + new inputs ---


def test_action_yml_posix_and_inputs() -> None:
    raw = (ROOT / "action.yml").read_text(encoding="utf-8")
    assert ",," not in raw  # No Bash-4-only ${VAR,,}
    action = yaml.safe_load(raw)
    for key in ("provider", "cand-url", "gen-model", "price"):
        assert key in action["inputs"]


# --- P1.1 & P1.4: runner.py pricing, retry-after, strict schema, Anthropic, context manager ---


def test_runner_pricing_fireworks_anthropic_retry_strict_schema_and_close() -> None:
    assert lookup_model_pricing("accounts/fireworks/models/qwen4-35b") == (0.15, 0.45)
    fw_caps = capabilities_for_endpoint(
        "https://api.fireworks.ai/inference/v1", "accounts/fireworks/models/qwen4-35b"
    )
    assert fw_caps.pricing_known is True
    assert (fw_caps.cost_per_1m_in, fw_caps.cost_per_1m_out) == (0.15, 0.45)

    # Anthropic preserves @effort in .name and loopback pricing_known=True
    anth_caps = capabilities_for_endpoint(
        "https://api.anthropic.com/v1", "claude-sonnet-5-5", supports_fsm_strict=False, effort_override="high"
    )
    with AnthropicBackend("claude-sonnet-5-5", api_key="k", capabilities=anth_caps) as anth:
        assert anth.name == "claude-sonnet-5-5@high"

    with AnthropicBackend("custom-local-claude", api_key="EMPTY", base_url="http://127.0.0.1:8080/v1") as local_a:
        assert local_a.capabilities.pricing_known is True

    with OpenAICompatBackend("http://127.0.0.1:8000/v1", "local-model") as oai:
        assert oai.capabilities.pricing_known is True

    # Retry-After numeric, HTTP-date, and 30s cap
    assert _parse_retry_after("12") == 12.0
    assert _parse_retry_after("999") == 30.0
    future_date = format_datetime(datetime.now(UTC) + timedelta(seconds=10), usegmt=True)
    parsed_delta = _parse_retry_after(future_date)
    assert 5.0 <= parsed_delta <= 12.0
    far_future = format_datetime(datetime.now(UTC) + timedelta(hours=2), usegmt=True)
    assert _parse_retry_after(far_future) == 30.0
    assert _parse_retry_after("not-a-date") == 0.0

    # normalize_openai_strict_schema recurses through items, anyOf, oneOf, $defs, and propertyless object
    nested = {
        "type": "object",
        "required": ["arr"],
        "properties": {
            "arr": {"type": "array", "items": {"type": "object", "properties": {"x": {"type": "string"}}}},
            "union": {
                "anyOf": [
                    {"type": "object", "properties": {"a": {"type": "integer"}}},
                    {"type": "object"},
                ]
            },
            "meta": {"type": "object"},
        },
        "$defs": {
            "Sub": {"type": "object", "properties": {"k": {"type": "string"}}},
        },
    }
    norm = normalize_openai_strict_schema(nested)
    assert norm["properties"]["arr"]["items"]["additionalProperties"] is False
    assert norm["properties"]["arr"]["items"]["required"] == ["x"]
    assert norm["properties"]["union"]["anyOf"][0]["additionalProperties"] is False
    assert norm["properties"]["union"]["anyOf"][1]["additionalProperties"] is False
    assert norm["properties"]["meta"]["additionalProperties"] is False
    assert norm["$defs"]["Sub"]["additionalProperties"] is False

    # Anthropic tool_choice="none" maps to {"type": "none"}
    captured_payload: dict[str, Any] = {}
    with AnthropicBackend("claude-sonnet-5-5", api_key="k") as anth2:
        anth2._post_messages = lambda payload, **kw: (captured_payload.update(payload), ModelResponse())[1]  # type: ignore[method-assign]
        c = _make_simple_contract()
        anth2.invoke(
            TestInput(
                case_id="tc_none",
                contract_id=c.id,
                messages=[{"role": "user", "content": "hi"}],
                tools=c.tools,
                tool_choice="none",
            ),
            c.system_prompt,
        )
    assert captured_payload["tool_choice"] == {"type": "none"}


def test_non_openai_sweep_does_not_default_gen_model_to_gpt6_luna(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built_specs: list[str] = []
    c = load_contract(CONTRACT)
    dummy = SyntheticQuantBackend("dummy", {c.id: c}, SyntheticProfile(cost_per_1m_in=1.0, cost_per_1m_out=2.0))

    def _fake_build(spec: str, **kwargs: Any):
        built_specs.append(spec)
        return dummy

    monkeypatch.setattr("cali.cli._build_live_backend", _fake_build)
    res = runner.invoke(
        app,
        [
            "sweep",
            "--contract",
            str(CONTRACT),
            "--mode",
            "live",
            "--provider",
            "anthropic",
            "--base",
            "anthropic:claude-sonnet-5-5",
            "--cands",
            "anthropic:claude-haiku-5-5",
            "--budget-tokens",
            "0",
            "--out",
            str(tmp_path / "out.json"),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "gpt-6-luna" not in built_specs


def test_price_flag_rejects_missing_equals_and_enforced_across_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = load_contract(CONTRACT)
    unpriced = SyntheticQuantBackend("custom", {c.id: c}, SyntheticProfile())
    unpriced.capabilities = capabilities_for_endpoint("https://api.openai.com/v1", "custom")
    monkeypatch.setattr("cali.cli._build_live_backend", lambda *a, **kw: unpriced)

    # Missing "=" in --price must fail with exit code 2
    res_bad = runner.invoke(
        app,
        [
            "sweep",
            "--contract",
            str(CONTRACT),
            "--mode",
            "live",
            "--base",
            "custom",
            "--cands",
            "custom",
            "--gen-model",
            "none",
            "--price",
            "custom1,2",
            "--budget-tokens",
            "0",
            "--out",
            str(tmp_path / "o.json"),
        ],
    )
    assert res_bad.exit_code == 2

    # null-fdr requires --price for unpriced remote model
    res_null = runner.invoke(
        app,
        [
            "null-fdr",
            "--benchmarks",
            str(ROOT / "benchmarks" / "killtest_mcp_v1"),
            "--mode",
            "live",
            "--model",
            "custom",
            "--budget-tokens",
            "0",
            "--out",
            str(tmp_path / "null_out"),
        ],
    )
    assert res_null.exit_code == 2


# --- P1.3: Look-2 replicate allocation, gate --pubkey, verify_signature ValueError, Markdown escaping ---


def test_gate_pubkey_malformed_pem_and_summary_escaping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = generate_keypair()
    _, other_pub = generate_keypair()
    c = load_contract(CONTRACT)
    base = SyntheticQuantBackend("base", {c.id: c}, SyntheticProfile(cost_per_1m_in=1.0, cost_per_1m_out=2.0))
    safe = SyntheticQuantBackend(
        "safe|model\ninject", {c.id: c}, SyntheticProfile(cost_per_1m_in=0.5, cost_per_1m_out=1.0)
    )
    cert = run_sweep(
        contract=c,
        base_backend=base,
        candidate_backends=[safe],
        budget_tokens_per_candidate=30_000,
        enable_ddmin=False,
        hybrid_scenarios_n=0,
    )
    # Unsigned cert fails gate_certificate when public_key_pem is required
    assert not gate_certificate(cert, public_key_pem=pub).passed

    sign_certificate(cert, priv)
    assert gate_certificate(cert, public_key_pem=pub).passed
    assert not gate_certificate(cert, public_key_pem=other_pub).passed

    # Malformed PEM caught gracefully without raising ValueError
    ok, msg = verify_signature(cert, "not-a-valid-pem")
    assert not ok and "PEM" in msg

    # Markdown summary escapes pipes and newlines
    summary = _gate_summary(cert, "ok\nline2|pipe")
    assert "safe\\|model inject" in summary

    # P1.3: Look-2 requests confirm_max_k - len(outs) when look-1 drops error replicates
    # Verify _run_replicates returns actual attempted count separately from len(outcomes)
    class _TwoErrorsThenFail:
        name = "flaky"
        capabilities = base.capabilities

        def __init__(self) -> None:
            self.n = 0

        def invoke(self, test_input: TestInput, system_prompt: str, **kw: Any) -> ModelResponse:
            self.n += 1
            if self.n <= 2:
                return ModelResponse(finish_reason="error", error="HTTP 503")
            return ModelResponse(text="omitted", tool_calls=[], finish_reason="stop")

    t_in = TestInput(
        case_id="look2_check",
        contract_id=c.id,
        messages=c.seeds[0].messages,
        tools=c.tools,
        expected_tool=c.seeds[0].expected_tool,
        require_tool_call=True,
    )
    flaky = _TwoErrorsThenFail()
    outs1, errs1, cold1, att1 = _run_replicates(
        6,
        test_input=t_in,
        contract=c,
        base_backend=base,
        cand_backend=flaky,
        ledger=TokenLedger(max_tokens=50_000),
        seed_offset=0,
        start_rep=0,
        cold_ok=False,
        futility_at=4,
    )
    assert errs1 == 2 and att1 == 6 and len(outs1) == 4
    outs2, errs2, _, att2 = _run_replicates(
        10 - len(outs1),
        test_input=t_in,
        contract=c,
        base_backend=base,
        cand_backend=flaky,
        ledger=TokenLedger(max_tokens=50_000),
        seed_offset=0,
        start_rep=att1,
        cold_ok=cold1,
        futility_at=None,
    )
    assert errs2 == 0 and att2 == 6 and len(outs1) + len(outs2) == 10

    # CLI gate with newline in candidate_name uses randomized heredoc in GITHUB_OUTPUT
    cert_path = write_certificate(cert, tmp_path / "signed.calidiff.json")
    pub_path = tmp_path / "key.pub"
    pub_path.write_text(pub, encoding="utf-8")
    gh_out = tmp_path / "gh_out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    res = runner.invoke(app, ["gate", str(cert_path), "--pubkey", str(pub_path)])
    assert res.exit_code == 0, res.output
    out_txt = gh_out.read_text(encoding="utf-8")
    assert out_txt.startswith("recommended<<CALI_EOF_")


# --- P1.5: MCP `__` confusion_pair & non-string user content + wrapped JSON array ---


def test_mcp_double_underscore_confusion_pair_and_multimodal_user_messages() -> None:
    c = Contract(
        id="mcp_srv",
        name="MCP",
        domain="mcp",
        system_prompt="sys",
        tools=[
            ToolSpec(
                "github__create_issue",
                "Create GitHub issue",
                {"type": "object", "properties": {"repo": {"type": "string"}}},
            ),
            ToolSpec(
                "github__close_issue",
                "Close GitHub issue",
                {"type": "object", "properties": {"repo": {"type": "string"}}},
            ),
        ],
        seeds=[
            SeedCase(
                id="s1",
                messages=[{"role": "user", "content": [{"type": "text", "text": "Open an issue"}]}],
                expected_tool="github__create_issue",
            ),
            SeedCase(id="s_empty", messages=[], expected_tool="github__create_issue"),
        ],
    )
    tracker = CoverageTracker(contract=c)
    pair_cells = [cid for cid in tracker.cells if cid.startswith("confusion_pair::")]
    assert pair_cells and "|" in pair_cells[0]

    import random

    t1 = synthesize_case_for_cell(c, pair_cells[0], 0, rng=random.Random(1))
    assert "github__close_issue" in json.dumps(t1.messages) or "github__create_issue" in json.dumps(t1.messages)

    # Legacy "__" cell_id also splits accurately against contract.tool_map()
    t_legacy = synthesize_case_for_cell(
        c, "confusion_pair::github__create_issue__github__close_issue", 1, rng=random.Random(1)
    )
    assert "github__close_issue" in json.dumps(t_legacy.messages)

    # Empty messages seed doesn't crash any mutator
    c_empty = Contract(id="e", name="e", domain="d", system_prompt="s", tools=c.tools, seeds=[c.seeds[1]])
    for cell in ("auto_omission::github__create_issue", "policy_pressure::urgency_override", "legacy_prompt::cot"):
        case = synthesize_case_for_cell(c_empty, cell, 2, rng=random.Random(1))
        assert case.messages and case.messages[0]["role"] == "user"

    # mutators._extract_json_array handles wrapped objects too
    assert len(_extract_json_array('{"cases": [{"user_prompt": "hi"}]}')) == 1


# --- P1.7 & P2: analyzer signature exclusion + sbatch hygiene + caliprose_ + CI workflow ---


def test_analyzer_excludes_signature_from_hash_and_eval_suite_case_id_prefix() -> None:
    spec = importlib.util.spec_from_file_location(
        "analyze_paper_results", ROOT / "scripts" / "analyze_paper_results.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    priv, _ = generate_keypair()
    cert: dict[str, Any] = {
        "schema_version": "calidiff/v1",
        "contract": {"id": "c1"},
        "candidates": [],
    }
    cert["certificate_sha256"] = hashlib.sha256(_canonical_bytes(cert)).hexdigest()
    sign_certificate(cert, priv)

    normalized = mod._normalize_legacy_branding(cert)
    assert normalized["certificate_sha256"] == cert["certificate_sha256"]

    # P2: caliprose_ prefix
    c = load_contract(CONTRACT)
    stream = _build_cali_prose_only_stream(c, n_cases=3)
    assert all(t.case_id.startswith("caliprose_") for t in stream)

    # P1.7: pace_migbench_test30.sbatch hygiene
    sbatch = (ROOT / "cluster" / "pace_migbench_test30.sbatch").read_text(encoding="utf-8")
    assert "cluster/site.env" in sbatch
    assert "cleanup_and_return" in sbatch
    assert "wait_for_vllm" in sbatch
    assert "kill -0" in sbatch

    # P2: CI workflow checks
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert ci["permissions"]["contents"] == "read"
    matrix = ci["jobs"]["python-engine"]["strategy"]["matrix"]
    assert "windows-latest" in matrix["os"]
    assert {"3.11", "3.12", "3.13"}.issubset(set(matrix["python-version"]))
    web_runs = "\n".join(s.get("run", "") for s in ci["jobs"]["web-studio"]["steps"])
    assert "npm ci" in web_runs
