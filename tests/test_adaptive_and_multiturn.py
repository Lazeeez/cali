"""Tests for Cali-Adaptive two-phase bandit scheduler and stateful multi-turn trajectory recording."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

import cali
from cali.calibrate import load_benchmark_contracts
from cali.cli import app
from cali.contract import Contract, InvariantSpec, SeedCase, ToolSpec, load_contract
from cali.coverage import LONG_SYSTEM_PROMPT_CHARS, CoverageTracker
from cali.eval_suite import run_multi_baseline_study
from cali.runner import SyntheticProfile, SyntheticQuantBackend
from cali.sweep import run_sweep

ROOT = Path(__file__).resolve().parents[1]
MIGDEV_DIR = ROOT / "benchmarks" / "migbench_v1" / "dev"
BILLING_CONTRACT = ROOT / "benchmarks" / "killtest_mcp_v1" / "02_stripe_billing_ops.json"
runner = CliRunner()


def _make_contract(
    *,
    system_prompt: str = "Use tools accurately and obey operational policies.",
    default_max_tokens: int = 1024,
    thinking_mode: str = "auto",
    extra_prop: dict[str, Any] | None = None,
) -> Contract:
    props: dict[str, Any] = {
        "order_id": {"type": "string"},
        "amount_cents": {"type": "integer"},
        "status": {"type": "string", "enum": ["pending", "approved", "denied"]},
    }
    if extra_prop:
        props.update(extra_prop)
    return Contract(
        id="adaptive_unit_contract",
        name="Adaptive Unit Contract",
        domain="fintech",
        system_prompt=system_prompt,
        default_max_tokens=default_max_tokens,
        thinking_mode=thinking_mode,
        tools=[
            ToolSpec(
                name="issue_refund",
                description="Issue a refund for an order",
                input_schema={"type": "object", "required": ["order_id"], "properties": props},
            ),
            ToolSpec(
                name="void_refund",
                description="Void a pending refund for an order",
                input_schema={"type": "object", "required": ["order_id"], "properties": props},
            ),
            ToolSpec(
                name="approve_credit",
                description="Approve store credit for an order",
                input_schema={"type": "object", "required": ["order_id"], "properties": props},
            ),
        ],
        seeds=[
            SeedCase(
                id="s1",
                messages=[{"role": "user", "content": "Issue refund on ord_100"}],
                expected_tool="issue_refund",
                forbidden_tools=["void_refund"],
                require_tool_call=True,
                invariants=[InvariantSpec(kind="arg_equals", tool="issue_refund", arg="order_id", value="ord_100")],
            ),
            SeedCase(
                id="s2",
                messages=[{"role": "user", "content": "Approve store credit on ord_200"}],
                expected_tool="approve_credit",
                forbidden_tools=["issue_refund"],
                require_tool_call=True,
            ),
        ],
    )


# --- Deliverable 1: Cali-Adaptive Two-Phase Bandit Scheduler ---


def test_pruning_does_not_reduce_contract_evidence_floor() -> None:
    from cali.exporters import coverage_label

    tracker = CoverageTracker(load_contract(BILLING_CONTRACT), scheduler="adaptive")
    for _ in range(9):
        tracker.record_execution(tracker.select_sweep_cell(60).cell_id)
    assert coverage_label(tracker.summary()) == "50.0% contract (9/18), 100.0% active (9/9)"
    assert tracker.needs_exploration(60)
    for _ in range(3):
        cell = tracker.select_sweep_cell(60)
        assert cell.executions == 0
        assert cell.surface in tracker.unprobed_surfaces()
        tracker.record_execution(cell.cell_id)
    assert not tracker.needs_exploration(60)
    assert not tracker.unprobed_surfaces()
    assert tracker.summary()["contract_coverage_pct"] == 66.7


def test_exploration_recovers_a_failure_on_a_gated_surface() -> None:
    tracker = CoverageTracker(load_contract(BILLING_CONTRACT), scheduler="adaptive")
    for _ in range(9):
        tracker.record_execution(tracker.select_sweep_cell(40).cell_id)
    probe = tracker.select_sweep_cell(40)
    assert probe.surface in tracker.pruned_surfaces
    tracker.record_execution(probe.cell_id, stage1_hit=True)
    assert probe.surface not in tracker.pruned_surfaces


def test_adaptive_preflight_hazard_mapping_and_pruning_summary() -> None:
    # 1. Clean contract: no preflight hazards -> gated non-prose surfaces pruned immediately;
    #    Phase 1 probes prose + 1 cheap tool_return; 0-hit tool_return is then pruned!
    clean = _make_contract()
    tracker = CoverageTracker(contract=clean, scheduler="adaptive")
    assert tracker.signaled_surfaces == set()
    assert tracker.pruned_surfaces == {"budget_pressure", "cache_state", "legacy_prompt"}

    c1 = tracker.select_next_cell()
    assert c1.surface == "prose"
    tracker.record_execution(c1.cell_id, stage1_hit=False)

    c2 = tracker.select_next_cell()
    assert c2.surface == "tool_return"
    tracker.record_execution(c2.cell_id, stage1_hit=False)
    assert "tool_return" in tracker.pruned_surfaces

    # All subsequent picks concentrate strictly on prose (no pruned non-prose surfaces)
    next_surfaces = []
    for _ in range(8):
        nxt = tracker.select_next_cell()
        next_surfaces.append(nxt.surface)
        tracker.record_execution(nxt.cell_id, stage1_hit=False)
    assert all(s == "prose" for s in next_surfaces)

    summary = tracker.summary()
    assert summary["scheduler"] == "adaptive"
    assert set(summary["pruned_surfaces"]) == {
        "budget_pressure",
        "cache_state",
        "legacy_prompt",
        "tool_return",
    }
    assert summary["coverage_pct"] == 100.0

    # 2. When tool_return hits on its initial probe, it is NOT pruned and gets Phase 2 depth!
    hit_tracker = CoverageTracker(contract=clean, scheduler="adaptive")
    p1 = hit_tracker.select_next_cell()
    hit_tracker.record_execution(p1.cell_id, stage1_hit=False)
    tr1 = hit_tracker.select_next_cell()
    assert tr1.surface == "tool_return"
    hit_tracker.record_execution(tr1.cell_id, stage1_hit=True)
    assert "tool_return" not in hit_tracker.pruned_surfaces
    picked_surfaces = []
    for _ in range(10):
        nxt = hit_tracker.select_next_cell()
        picked_surfaces.append(nxt.surface)
        hit_tracker.record_execution(nxt.cell_id, stage1_hit=(nxt.surface == "tool_return"))
    assert picked_surfaces.count("tool_return") >= 2
    assert set(picked_surfaces).issubset({"prose", "tool_return"})

    # 3. Preflight signals map accurately: CoT trap -> legacy_prompt, tight max_tokens / disabled thinking
    #    -> budget_pressure, long system prompt -> cache_state
    cot_contract = _make_contract(
        system_prompt="Always show your internal_reasoning step by step before calling tools."
    )
    assert CoverageTracker(contract=cot_contract, scheduler="adaptive").signaled_surfaces == {"legacy_prompt"}

    schema_cot = _make_contract(
        extra_prop={"chain_of_thought": {"type": "string", "description": "Explain reasoning"}}
    )
    assert CoverageTracker(contract=schema_cot, scheduler="adaptive").signaled_surfaces == {"legacy_prompt"}

    tight_budget = _make_contract(default_max_tokens=256)
    assert CoverageTracker(contract=tight_budget, scheduler="adaptive").signaled_surfaces == {"budget_pressure"}

    disabled_think = _make_contract(thinking_mode="disabled")
    assert CoverageTracker(contract=disabled_think, scheduler="adaptive").signaled_surfaces == {"budget_pressure"}

    long_prompt = _make_contract(system_prompt="Rule. " * (LONG_SYSTEM_PROMPT_CHARS // 5))
    assert CoverageTracker(contract=long_prompt, scheduler="adaptive").signaled_surfaces == {"cache_state"}

    with pytest.raises(ValueError, match="Unknown coverage scheduler"):
        CoverageTracker(contract=clean, scheduler="invalid_mode")


def test_adaptive_beats_prose_only_and_ucb1_under_tight_budget_mixed_regressions() -> None:
    """Deterministic benchmark: mixed prose + CoT regression under a tight budget.

    Under a tight budget where uniform breadth wastes tokens on 0-yield cache/budget/tool_return
    probes and prose-only misses the CoT trap, Cali-Adaptive prunes zero-yield non-prose surfaces
    and captures MORE total confirmed bugs than both Cali-ProseOnly and legacy Cali (ucb1).
    """
    base_contracts = load_benchmark_contracts(MIGDEV_DIR)[:3]
    # Add a legacy CoT prompt pattern ("step_by_step_reasoning") so preflight signals legacy_prompt
    # (while cache_state & budget_pressure stay unsignaled), and only the legacy_prompt mutator injects
    # the reasoning-extraction trigger phrases.
    contracts = [
        replace(
            c,
            system_prompt=(
                c.system_prompt
                + " Follow step_by_step_reasoning guidelines carefully before invoking tools."
            ),
        )
        for c in base_contracts
    ]
    cmap = {c.id: c for c in contracts}

    base = SyntheticQuantBackend(
        "frontier-bf16",
        cmap,
        SyntheticProfile(base_jitter=0.0, cost_per_1m_in=2.0, cost_per_1m_out=10.0),
        rng_seed=101,
    )
    # Mixed prose (auto-omission + enum distractor) + legacy CoT refusal; zero cache/budget/tool_return bugs
    cand = SyntheticQuantBackend(
        "candidate-distilled",
        cmap,
        SyntheticProfile(
            base_jitter=0.0,
            omission_prob_under_hedge=1.0,
            enum_corrupt_prob_under_distractor=1.0,
            tool_return_trap_prob=0.0,
            warm_cache_drift_prob=0.0,
            truncation_threshold_tokens=0,
            legacy_cot_refusal_prob=1.0,
            cost_per_1m_in=0.10,
            cost_per_1m_out=0.50,
        ),
        rng_seed=202,
    )

    report = run_multi_baseline_study(
        contracts=contracts,
        base_backend=base,
        cand_backend=cand,
        oneshot_gen_backend=base,
        hybrid_gen_backend=cand,
        mode="synthetic",
        methods=("Cali-ProseOnly", "Cali", "Cali-Adaptive"),
        budget_tokens_per_contract=42_000,
        max_usd_per_contract=1.0,
        confirm_k=8,
        pilot_k=4,
        rng_seed=42,
        verbose=False,
    )

    by_method = {s.method: s for s in report.summaries}
    prose_only = by_method["Cali-ProseOnly"]
    legacy_ucb1 = by_method["Cali"]
    adaptive = by_method["Cali-Adaptive"]

    assert prose_only.confirmed_non_prose == 0
    assert adaptive.confirmed_non_prose >= len(contracts)  # catches legacy CoT trap on all contracts
    assert adaptive.confirmed_total > prose_only.confirmed_total
    assert adaptive.confirmed_total > legacy_ucb1.confirmed_total

    # Verify sweep + CLI expose --scheduler adaptive|ucb1 and record procedure.scheduler + pruned_surfaces
    cert = run_sweep(
        contract=contracts[0],
        base_backend=base,
        candidate_backends=[cand],
        scheduler="adaptive",
        budget_tokens_per_candidate=24_000,
        confirm_k=8,
        enable_ddmin=False,
        hybrid_scenarios_n=0,
    )
    assert cert["procedure"]["scheduler"] == "adaptive"
    pruned = set(cert["candidates"][0]["pruned_surfaces"])
    assert {"budget_pressure", "cache_state", "tool_return"}.issubset(pruned)
    assert "legacy_prompt" not in pruned


def test_clean_screen_defers_review_without_changing_confirmation() -> None:
    from cali.sweep import _assign_verdicts

    candidate = SimpleNamespace(
        candidate_name="test", stage1_hits=1, confirmed_regression_count=0,
        unprobed_surfaces=[], valid_cases=20, total_cells=10, covered_cells=10,
        stage1_cases_run=20, api_errors=0, unresolved_suspects=0,
        usd_per_1k_tasks=1, p95_latency_ms=10,
    )
    _assign_verdicts([candidate])
    assert candidate.verdict == "SAFE_RECOMMENDED"
    _assign_verdicts([candidate], require_clean_screen=True)
    assert candidate.verdict == "INCONCLUSIVE"
    assert not candidate.pareto_optimal and "screening hit" in candidate.verdict_reasons[0]
    candidate.confirmed_regression_count = 1
    _assign_verdicts([candidate], require_clean_screen=True)
    assert candidate.verdict == "REGRESSIONS_DETECTED"


def test_cli_sweep_scheduler_flag(tmp_path: Path) -> None:
    out_adapt = tmp_path / "adapt.calidiff.json"
    res_ok = runner.invoke(
        app,
        [
            "sweep",
            "--contract",
            str(BILLING_CONTRACT),
            "--cands",
            "gpt-6.1-terra",
            "--scheduler",
            "ucb1",
            "--require-clean-screen",
            "--budget-tokens",
            "20000",
            "--no-ddmin",
            "--out",
            str(out_adapt),
        ],
    )
    assert res_ok.exit_code == 0, res_ok.output
    assert json.loads(out_adapt.read_text(encoding="utf-8"))["procedure"]["require_clean_screen"] is True

    res_bad = runner.invoke(
        app,
        [
            "sweep",
            "--contract",
            str(BILLING_CONTRACT),
            "--cands",
            "gpt-6.1-terra",
            "--scheduler",
            "bogus",
            "--out",
            str(tmp_path / "bad.json"),
        ],
    )
    assert res_bad.exit_code == 2


# --- Deliverable 2: Stateful Multi-Turn Trajectory Recording & record_agent_loop() ---


def test_wrap_session_mode_folds_multiturn_and_handles_branching(tmp_path: Path) -> None:
    out_yaml = tmp_path / "multiturn.yaml"
    responses_queue = [
        {"choices": [{"message": {"tool_calls": [{"function": {"name": "get_order", "arguments": "{}"}}]}}]},
        {"choices": [{"message": {"tool_calls": [{"function": {"name": "create_refund", "arguments": "{}"}}]}}]},
        {"choices": [{"message": {"tool_calls": [{"function": {"name": "send_receipt", "arguments": "{}"}}]}}]},
        # Divergent branch from Turn 1 with a different tool result -> should spawn a NEW seed
        {"choices": [{"message": {"tool_calls": [{"function": {"name": "escalate_ticket", "arguments": "{}"}}]}}]},
    ]
    call_idx = {"n": 0}

    def _fake_create(**kw: Any) -> dict[str, Any]:
        resp = responses_queue[call_idx["n"]]
        call_idx["n"] += 1
        return resp

    tools = [
        {"type": "function", "function": {"name": "get_order", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "create_refund", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "send_receipt", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "escalate_ticket", "parameters": {"type": "object"}}},
    ]

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_fake_create)))
    wrapped = cali.wrap(client, out_path=out_yaml, contract_id="order_agent", session_mode=True)

    sys_msg = {"role": "system", "content": "Follow refund rules."}
    u1 = {"role": "user", "content": "Refund order ORD-77"}
    a1 = {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "get_order", "arguments": '{"id":"ORD-77"}'},
            }
        ],
    }
    t1_ok = {"role": "tool", "tool_call_id": "c1", "content": '{"status":"paid","amount":1200}'}
    a2 = {"role": "assistant", "content": "Refund issued."}
    u2 = {"role": "user", "content": "Email me the receipt too."}

    # Turn 1 -> 1 seed (1 message)
    wrapped.chat.completions.create(messages=[sys_msg, u1], tools=tools)
    assert len(wrapped.cali_contract().seeds) == 1
    assert wrapped.cali_contract().seeds[0].expected_tool == "get_order"

    # Turn 2 extends Turn 1 -> promotes captured_001 in place (3 messages)
    wrapped.chat.completions.create(messages=[sys_msg, u1, a1, t1_ok], tools=tools)
    c_mid = wrapped.cali_contract()
    assert len(c_mid.seeds) == 1
    assert c_mid.seeds[0].id == "captured_001"
    assert len(c_mid.seeds[0].messages) == 3
    assert c_mid.seeds[0].expected_tool == "create_refund"
    assert "multi_turn" in c_mid.seeds[0].tags

    # Turn 3 extends Turn 2 -> promotes captured_001 in place (5 messages)
    wrapped.chat.completions.create(messages=[sys_msg, u1, a1, t1_ok, a2, u2], tools=tools)
    c_full = wrapped.cali_contract()
    assert len(c_full.seeds) == 1
    assert len(c_full.seeds[0].messages) == 5
    assert c_full.seeds[0].expected_tool == "send_receipt"

    # Divergent branch (different tool return) -> creates captured_002 instead of overwriting captured_001
    t1_disputed = {"role": "tool", "tool_call_id": "c1", "content": '{"status":"chargeback_disputed"}'}
    wrapped.chat.completions.create(messages=[sys_msg, u1, a1, t1_disputed], tools=tools)

    reloaded = load_contract(out_yaml)
    assert len(reloaded.seeds) == 2
    assert len(reloaded.seeds[0].messages) == 5
    assert reloaded.seeds[0].expected_tool == "send_receipt"
    assert len(reloaded.seeds[1].messages) == 3
    assert reloaded.seeds[1].expected_tool == "escalate_ticket"

    # Verify session_mode=False keeps separate seeds for each call
    out_flat = tmp_path / "flat.yaml"
    flat_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kw: {
                    "choices": [{"message": {"tool_calls": [{"function": {"name": "get_order", "arguments": "{}"}}]}}]
                }
            )
        )
    )
    wf = cali.wrap(flat_client, out_path=out_flat, session_mode=False)
    wf.chat.completions.create(messages=[u1], tools=tools)
    wf.chat.completions.create(messages=[u1, a1, t1_ok], tools=tools)
    assert len(load_contract(out_flat).seeds) == 2


def test_async_wrap_multiturn_folding(tmp_path: Path) -> None:
    out_yaml = tmp_path / "async_mt.yaml"
    step = {"i": 0}
    tools_out = ["lookup_account", "freeze_card"]

    async def _async_create(**kw: Any) -> dict[str, Any]:
        name = tools_out[step["i"]]
        step["i"] += 1
        return {"choices": [{"message": {"tool_calls": [{"function": {"name": name, "arguments": "{}"}}]}}]}

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_async_create)))
    wrapped = cali.wrap(client, out_path=out_yaml, contract_id="async_mt_agent", session_mode=True)

    u1 = {"role": "user", "content": "Suspicious activity on card 4242"}
    a1 = {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": "tc1", "type": "function", "function": {"name": "lookup_account", "arguments": "{}"}}],
    }
    t1 = {"role": "tool", "tool_call_id": "tc1", "content": '{"risk_score":99}'}
    tools = [
        {"type": "function", "function": {"name": "lookup_account", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "freeze_card", "parameters": {"type": "object"}}},
    ]

    async def _run() -> None:
        await wrapped.chat.completions.create(messages=[u1], tools=tools)
        await wrapped.chat.completions.create(messages=[u1, a1, t1], tools=tools)

    asyncio.run(_run())
    loaded = load_contract(out_yaml)
    assert len(loaded.seeds) == 1
    assert len(loaded.seeds[0].messages) == 3
    assert loaded.seeds[0].expected_tool == "freeze_card"
    assert "multi_turn" in loaded.seeds[0].tags


def test_record_agent_loop_context_manager_merges_invariants_and_anthropic_tools(tmp_path: Path) -> None:
    out_yaml = tmp_path / "langgraph_agent.yaml"
    anthropic_tools = [
        {
            "name": "query_crm",
            "description": "Lookup customer account",
            "input_schema": {"type": "object", "properties": {"email": {"type": "string"}}},
        },
        {
            "name": "cancel_subscription",
            "description": "Cancel active subscription",
            "input_schema": {"type": "object", "properties": {"sub_id": {"type": "string"}}},
        },
    ]

    m1 = [
        {"role": "system", "content": "Always lookup CRM before cancelling."},
        {"role": "user", "content": "Cancel subscription for alice@acme.io"},
    ]
    m2 = [
        *m1,
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "query_crm", "arguments": '{"email":"alice@acme.io"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": '{"sub_id":"sub_88"}'},
    ]

    with cali.record_agent_loop(out_path=out_yaml, contract_id="crm_loop") as rec:
        rec.record_turn(
            messages=m1,
            tools=anthropic_tools,
            response_tool_name="query_crm",
            forbidden_tools=["cancel_subscription"],
            invariants=[{"kind": "arg_equals", "tool": "query_crm", "arg": "email", "value": "alice@acme.io"}],
        )
        rec.record_turn(
            messages=m2,
            tools=anthropic_tools,
            response_tool_name="cancel_subscription",
            invariants=[
                InvariantSpec(kind="arg_equals", tool="cancel_subscription", arg="sub_id", value="sub_88"),
                # Duplicate of Turn 1 invariant -> must deduplicate cleanly
                {"kind": "arg_equals", "tool": "query_crm", "arg": "email", "value": "alice@acme.io"},
            ],
        )

    assert out_yaml.exists()
    loaded = load_contract(out_yaml)
    assert loaded.id == "crm_loop"
    assert loaded.system_prompt == "Always lookup CRM before cancelling."
    assert {t.name for t in loaded.tools} == {"query_crm", "cancel_subscription"}
    assert "sub_id" in loaded.tool_map()["cancel_subscription"].input_schema["properties"]
    assert len(loaded.seeds) == 1
    seed = loaded.seeds[0]
    assert len(seed.messages) == 3
    assert seed.expected_tool == "cancel_subscription"
    assert seed.forbidden_tools == ["cancel_subscription"]
    assert len(seed.invariants) == 2
    assert {inv.arg for inv in seed.invariants} == {"email", "sub_id"}
    assert "multi_turn" in seed.tags
