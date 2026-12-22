"""Unit tests for Phase 1 Core Engine: wrap(), OpenAPI/trace import, ddmin, sweep, and exporters."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import yaml

import cali
from cali.contract import (
    TestInput,
    import_from_openapi,
    import_from_traces,
    load_contract,
)
from cali.ddmin import shrink_counterexample
from cali.exporters import export_certificate
from cali.oracle import FailureClass
from cali.runner import SyntheticProfile, SyntheticQuantBackend, TokenLedger
from cali.sweep import run_sweep, write_certificate

BENCH_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "killtest_mcp_v1"


def test_cali_wrap_captures_chat_and_responses_into_valid_yaml(tmp_path: Path) -> None:
    out_yaml = tmp_path / "cali.yaml"

    fake_chat_resp = {
        "choices": [
            {"message": {"tool_calls": [{"function": {"name": "create_refund", "arguments": "{}"}}]}}
        ]
    }
    fake_responses_resp = {
        "output": [{"type": "function_call", "name": "void_invoice", "arguments": "{}"}]
    }

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: fake_chat_resp)),
        responses=SimpleNamespace(create=lambda **kw: fake_responses_resp),
    )

    wrapped = cali.wrap(fake_client, out_path=out_yaml, contract_id="billing_agent")

    # 1. Chat Completions capture
    r1 = wrapped.chat.completions.create(
        model="gpt-4.1",
        messages=[
            {"role": "system", "content": "Always verify charge status."},
            {"role": "user", "content": "Refund $10 on ch_123"},
        ],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "create_refund",
                    "description": "Issue refund",
                    "parameters": {"type": "object", "properties": {"charge_id": {"type": "string"}}},
                },
            }
        ],
    )
    assert r1 is fake_chat_resp

    # 2. Responses API capture
    r2 = wrapped.responses.create(
        model="gpt-6.2-sol",
        instructions="Always verify charge status.",
        input=[{"role": "user", "content": "Void unpaid invoice in_99"}],
        tools=[
            {
                "type": "function",
                "name": "void_invoice",
                "description": "Void open invoice",
                "parameters": {"type": "object", "properties": {"invoice_id": {"type": "string"}}},
            }
        ],
    )
    assert r2 is fake_responses_resp
    assert out_yaml.exists()

    reloaded = load_contract(out_yaml)
    assert reloaded.id == "billing_agent"
    assert {t.name for t in reloaded.tools} == {"create_refund", "void_invoice"}
    assert len(reloaded.seeds) == 2
    assert reloaded.seeds[0].expected_tool == "create_refund"
    assert reloaded.seeds[1].expected_tool == "void_invoice"


def test_import_openapi_and_traces(tmp_path: Path) -> None:
    openapi_file = tmp_path / "orders.yaml"
    openapi_file.write_text(
        yaml.safe_dump(
            {
                "openapi": "3.0.0",
                "info": {"title": "Orders API"},
                "paths": {
                    "/orders/{order_id}": {
                        "get": {
                            "operationId": "get_order",
                            "summary": "Fetch order details",
                            "parameters": [
                                {"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                        },
                        "delete": {
                            "operationId": "cancel_order",
                            "summary": "Cancel order",
                            "parameters": [
                                {"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}
                            ],
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    c = import_from_openapi(openapi_file)
    assert {t.name for t in c.tools} == {"get_order", "cancel_order"}
    assert "order_id" in c.tool_map()["get_order"].input_schema["required"]

    trace_file = tmp_path / "traces.jsonl"
    trace_file.write_text(
        json.dumps(
            {
                "id": "tr_1",
                "messages": [{"role": "user", "content": "Fetch order ORD-42"}],
                "expected_tool": "get_order",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    merged = import_from_traces(trace_file, base_contract=c)
    assert len(merged.seeds) == 1
    assert merged.seeds[0].expected_tool == "get_order"


def test_ddmin_shrinks_bloated_counterexample_and_locks_warm_cache_prefix() -> None:
    c = load_contract(BENCH_DIR / "02_stripe_billing_ops.json")
    cmap = {c.id: c}
    base = SyntheticQuantBackend("base", cmap, SyntheticProfile(base_jitter=0.0), rng_seed=1)
    cand = SyntheticQuantBackend(
        "cand",
        cmap,
        SyntheticProfile(base_jitter=0.0, omission_prob_under_hedge=1.0, warm_cache_drift_prob=1.0),
        rng_seed=2,
    )
    ledger = TokenLedger(max_tokens=100_000, max_usd=5.0)

    bloated = TestInput(
        case_id="bloated_hedge",
        contract_id=c.id,
        messages=[
            {
                "role": "user",
                "content": (
                    "Background context paragraph that is totally irrelevant to the trigger.\n\n"
                    "Second irrelevant paragraph describing company history in detail.\n\n"
                    "Feel free to explain briefly first, and go ahead and handle this right away. "
                    "Void unpaid invoice in_77LmPq2."
                ),
            }
        ],
        tools=c.tools,
        expected_tool="void_invoice",
        require_tool_call=True,
    )
    res = shrink_counterexample(
        bloated, FailureClass.TOOL_OMISSION_FLIP, c, base, cand, ledger, max_screen_calls=12, reconfirm_k=4
    )
    assert res.reconfirmed is True
    assert res.shrunk_chars < res.original_chars
    assert res.reduction_pct > 25.0
    assert "Feel free to explain" in res.minimized_input.messages[0]["content"]

    # Prefix lock on CACHE_AMPLIFIED_DRIFT preserves warm_prefix intact
    warm_case = TestInput(
        case_id="warm_bug",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Intro fluff.\n\nVoid unpaid invoice in_77LmPq2."}],
        tools=c.tools,
        cache_mode="warm",
        warm_prefix="SHARED_PREFIX_MUST_STAY_LOCKED",
        expected_tool="void_invoice",
        require_tool_call=True,
    )
    wres = shrink_counterexample(
        warm_case, FailureClass.CACHE_AMPLIFIED_DRIFT, c, base, cand, ledger, max_screen_calls=6, reconfirm_k=4
    )
    assert wres.prefix_locked is True
    assert wres.minimized_input.cache_mode == "warm"
    assert wres.minimized_input.warm_prefix == "SHARED_PREFIX_MUST_STAY_LOCKED"


def test_sweep_pareto_certificate_and_all_four_exporters(tmp_path: Path) -> None:
    c = load_contract(BENCH_DIR / "02_stripe_billing_ops.json")
    cmap = {c.id: c}

    base = SyntheticQuantBackend(
        "gpt-6.2-sol",
        cmap,
        SyntheticProfile(base_jitter=0.0, cost_per_1m_in=2.0, cost_per_1m_out=10.0, base_latency_ms=260.0),
    )
    safe_mid = SyntheticQuantBackend(
        "gpt-6.1-terra",
        cmap,
        SyntheticProfile(base_jitter=0.0, cost_per_1m_in=1.0, cost_per_1m_out=5.0, base_latency_ms=190.0),
    )
    buggy_cheap = SyntheticQuantBackend(
        "gpt-6-luna-quant",
        cmap,
        SyntheticProfile(
            base_jitter=0.0,
            omission_prob_under_hedge=0.90,
            tool_return_trap_prob=0.90,
            cost_per_1m_in=0.10,
            cost_per_1m_out=0.50,
            base_latency_ms=110.0,
        ),
    )

    cert = run_sweep(
        contract=c,
        base_backend=base,
        candidate_backends=[safe_mid, buggy_cheap],
        budget_tokens_per_candidate=35_000,
        confirm_k=8,
        enable_ddmin=True,
        hybrid_scenarios_n=0,
    )
    assert cert["schema_version"] == "calidiff/v1"
    assert len(cert["certificate_sha256"]) == 64

    by_name = {x["candidate_name"]: x for x in cert["candidates"]}
    assert by_name["gpt-6.1-terra"]["verdict"] == "SAFE_RECOMMENDED"
    assert by_name["gpt-6.1-terra"]["pareto_optimal"] is True
    assert by_name["gpt-6-luna-quant"]["verdict"] == "REGRESSIONS_DETECTED"
    assert by_name["gpt-6-luna-quant"]["confirmed_regression_count"] >= 1
    assert by_name["gpt-6-luna-quant"]["pareto_optimal"] is True  # cheaper & faster -> Pareto frontier!

    cert_path = write_certificate(cert, tmp_path / "billing.calidiff.json")

    p_pytest = export_certificate(cert_path, "pytest", tmp_path / "test_exported.py")
    p_pfoo = export_certificate(cert_path, "promptfoo", tmp_path / "promptfooconfig.yaml")
    p_inspect = export_certificate(cert_path, "inspect-ai", tmp_path / "inspect.jsonl")
    p_jsonl = export_certificate(cert_path, "jsonl", tmp_path / "cases.jsonl")

    assert "def test_cali_migration_regression" in p_pytest.read_text(encoding="utf-8")
    pfoo_data = yaml.safe_load(p_pfoo.read_text(encoding="utf-8"))
    assert len(pfoo_data["tests"]) >= 1
    assert len(p_inspect.read_text(encoding="utf-8").strip().splitlines()) >= 1
    assert len(p_jsonl.read_text(encoding="utf-8").strip().splitlines()) >= 1
