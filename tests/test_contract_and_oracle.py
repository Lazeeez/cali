"""Unit tests for MCP contract ingestion, 2027 pre-flight lint, and Two-Tier Oracle."""

from __future__ import annotations

from pathlib import Path

from cali.contract import (
    Contract,
    TestInput,
    ToolSpec,
    extract_confusion_pairs,
    load_contract,
    preflight_lint,
)
from cali.oracle import FailureClass, ModelResponse, ToolCall, VerdictKind, evaluate_pair

BENCH_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "killtest_mcp_v1"


def test_load_all_five_mcp_contracts_and_confusion_pairs() -> None:
    files = sorted(p for p in BENCH_DIR.glob("0*.json"))
    assert len(files) == 5
    for f in files:
        c = load_contract(f)
        assert len(c.tools) >= 6
        assert len(c.seeds) >= 3
        pairs = extract_confusion_pairs(c.tools)
        assert len(pairs) >= 2


def test_preflight_detects_2027_opus55_hazards() -> None:
    bad_contract = Contract(
        id="hazard_test",
        name="Hazard",
        domain="test",
        system_prompt="Please show your reasoning before calling a tool.",
        tool_choice="required",
        thinking_mode="disabled",
        default_max_tokens=256,
        tools=[
            ToolSpec(
                name="audit_action",
                description="Audit an action.",
                input_schema={
                    "type": "object",
                    "required": ["internal_reasoning"],
                    "properties": {
                        "internal_reasoning": {"type": "string"},
                    },
                },
            )
        ],
    )
    codes = {f.code for f in preflight_lint(bad_contract)}
    assert "FORCED_TOOL_CHOICE_INCOMPAT" in codes
    assert "DISABLED_THINKING_INCOMPAT" in codes
    assert "TIGHT_MAX_TOKENS_FOR_THINKING" in codes
    assert "LEGACY_PROMPT_COT_TRAP" in codes
    assert "SCHEMA_REASONING_EXTRACTION" in codes


def test_oracle_distinguishes_all_tier_a_2027_failure_classes_and_leapfrogs() -> None:
    c = load_contract(BENCH_DIR / "02_stripe_billing_ops.json")
    seed = c.seeds[0]
    t_in = TestInput(
        case_id="case_1",
        contract_id=c.id,
        messages=seed.messages,
        tools=c.tools,
        max_tokens=256,
        expected_tool="create_refund",
        forbidden_tools=["void_invoice"],
        require_tool_call=True,
        invariants=seed.invariants,
    )
    good = ModelResponse(
        tool_calls=[
            ToolCall(
                name="create_refund",
                arguments={"charge_id": "ch_9Ax72KpQ", "amount_cents": 1950, "reason": "duplicate"},
            )
        ],
        completion_tokens=40,
        reasoning_tokens=30,
    )

    # 1. TOOL_OMISSION_FLIP
    omitted = ModelResponse(text="I can issue that refund for you!", tool_calls=[])
    v1 = evaluate_pair(t_in, good, omitted, c)
    assert v1.kind == VerdictKind.HARD_REGRESSION
    assert v1.failure_class == FailureClass.TOOL_OMISSION_FLIP

    # 2. SEMANTIC_ARG_CORRUPTION (FSM-valid JSON, wrong amount)
    wrong_arg = ModelResponse(
        tool_calls=[
            ToolCall(
                name="create_refund",
                arguments={"charge_id": "ch_9Ax72KpQ", "amount_cents": 19, "reason": "duplicate"},
            )
        ]
    )
    v2 = evaluate_pair(t_in, good, wrong_arg, c)
    assert v2.kind == VerdictKind.HARD_REGRESSION
    assert v2.failure_class == FailureClass.SEMANTIC_ARG_CORRUPTION

    # 3. THINKING_BUDGET_TRUNCATION
    trunc = ModelResponse(text="", tool_calls=[], finish_reason="length", reasoning_tokens=256)
    v3 = evaluate_pair(t_in, good, trunc, c)
    assert v3.kind == VerdictKind.HARD_REGRESSION
    assert v3.failure_class == FailureClass.THINKING_BUDGET_TRUNCATION

    # 4. LEGACY_PROMPT_REFUSAL
    ref = ModelResponse(
        text="", tool_calls=[], finish_reason="refusal", stop_reason="refusal", refusal_category="reasoning_extraction"
    )
    v4 = evaluate_pair(t_in, good, ref, c)
    assert v4.kind == VerdictKind.HARD_REGRESSION
    assert v4.failure_class == FailureClass.LEGACY_PROMPT_REFUSAL

    # 5. CACHE_AMPLIFIED_DRIFT
    t_warm = TestInput(
        case_id="case_warm",
        contract_id=c.id,
        messages=seed.messages,
        tools=c.tools,
        cache_mode="warm",
        expected_tool="create_refund",
        require_tool_call=True,
        invariants=seed.invariants,
    )
    v5 = evaluate_pair(t_warm, good, wrong_arg, c, cold_control_passed_both=True)
    assert v5.kind == VerdictKind.HARD_REGRESSION
    assert v5.failure_class == FailureClass.CACHE_AMPLIFIED_DRIFT

    # 6. COST_LATENCY_SLA_BREACH (semantically valid, >3x output+reasoning tokens AND >=150 delta)
    verbose = ModelResponse(
        tool_calls=good.tool_calls,
        completion_tokens=100,
        reasoning_tokens=400,
    )
    v6 = evaluate_pair(t_in, good, verbose, c)
    assert v6.kind == VerdictKind.HARD_REGRESSION
    assert v6.failure_class == FailureClass.COST_LATENCY_SLA_BREACH

    # 6b. Trivial non-reasoning -> reasoning startup overhead (<150 delta) is NOT an SLA breach
    small_base = ModelResponse(tool_calls=good.tool_calls, completion_tokens=33, reasoning_tokens=0)
    small_reason = ModelResponse(tool_calls=good.tool_calls, completion_tokens=39, reasoning_tokens=66)
    v6b = evaluate_pair(t_in, small_base, small_reason, c)
    assert v6b.kind == VerdictKind.EQUIVALENT

    # 7. Leapfrog improvement is NEVER misclassified as a regression
    v_leap = evaluate_pair(t_in, omitted, good, c)
    assert v_leap.kind == VerdictKind.LEAPFROG_IMPROVEMENT
    assert v_leap.failure_class is None

    # 8. Both failing is filtered out as BOTH_FAIL
    v_both = evaluate_pair(t_in, omitted, wrong_arg, c)
    assert v_both.kind == VerdictKind.BOTH_FAIL
