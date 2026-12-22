"""Unit tests for OpenAI API wire compatibility: strict schemas, pricing, tokens, effort tiers."""

from __future__ import annotations

from pathlib import Path

from cali.contract import TestInput, load_contract
from cali.oracle import ModelResponse, ToolCall, check_contract_compliance
from cali.runner import (
    OpenAICompatBackend,
    capabilities_for_endpoint,
    lookup_model_pricing,
    normalize_openai_strict_schema,
    parse_responses_api_body,
)

BENCH_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "killtest_mcp_v1"


def test_openai_strict_schema_normalizes_optional_fields_and_oracle_accepts_nulls() -> None:
    c = load_contract(BENCH_DIR / "01_github_repo_ops.json")
    create_issue = c.tool_map()["create_issue"]
    strict = normalize_openai_strict_schema(create_issue.input_schema)

    assert strict["additionalProperties"] is False
    # All properties must be in required for OpenAI strict:true
    assert set(strict["required"]) == set(strict["properties"].keys())
    # Required field stays non-nullable; optional field becomes nullable
    assert strict["properties"]["title"]["type"] == "string"
    assert strict["properties"]["priority"]["type"] == ["string", "null"]
    assert None in strict["properties"]["priority"]["enum"]
    assert strict["properties"]["labels"]["type"] == ["array", "null"]

    # Oracle accepts null for optional fields while rejecting null for required fields
    t_in = TestInput(
        case_id="strict_null_check",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Create an issue"}],
        tools=c.tools,
        require_tool_call=True,
    )
    ok_resp = ModelResponse(
        tool_calls=[
            ToolCall(
                name="create_issue",
                arguments={
                    "owner": "acme",
                    "repo": "api",
                    "title": "Fix bug",
                    "body": "Details",
                    "labels": None,
                    "priority": None,
                },
            )
        ]
    )
    assert check_contract_compliance(t_in, ok_resp, c) == []

    bad_resp = ModelResponse(
        tool_calls=[
            ToolCall(
                name="create_issue",
                arguments={
                    "owner": None,  # required!
                    "repo": "api",
                    "title": "Fix bug",
                    "body": "Details",
                },
            )
        ]
    )
    assert len(check_contract_compliance(t_in, bad_resp, c)) >= 1


def test_capabilities_and_pricing_for_2026_openai_models_vs_vllm() -> None:
    sol = capabilities_for_endpoint("https://api.openai.com/v1", "gpt-6.2-sol", effort_override="high")
    assert sol.use_responses_api is True
    assert sol.use_max_completion_tokens is True
    assert sol.strict_schema_normalize is True
    assert sol.supports_temperature is False
    assert sol.supports_effort is True
    assert sol.effort_override == "high"
    assert (sol.cost_per_1m_in, sol.cost_per_1m_out) == (2.00, 10.00)

    luna = capabilities_for_endpoint("https://api.openai.com/v1", "gpt-6-luna")
    assert luna.use_responses_api is True
    assert (luna.cost_per_1m_in, luna.cost_per_1m_out) == (0.10, 0.50)

    gpt41 = capabilities_for_endpoint("https://api.openai.com/v1", "gpt-4.1")
    assert gpt41.use_responses_api is False
    assert gpt41.supports_temperature is True
    assert gpt41.use_max_completion_tokens is True
    assert (gpt41.cost_per_1m_in, gpt41.cost_per_1m_out) == (2.00, 8.00)

    vllm = capabilities_for_endpoint("http://127.0.0.1:8000/v1", "Qwen/Qwen3-32B")
    assert vllm.use_responses_api is False
    assert vllm.use_max_completion_tokens is False
    assert vllm.strict_schema_normalize is False
    assert vllm.supports_temperature is True
    assert (vllm.cost_per_1m_in, vllm.cost_per_1m_out) == (0.0, 0.0)
    assert lookup_model_pricing("custom/unlisted-local-model") == (0.0, 0.0)


def test_responses_api_parsing_and_multiturn_conversion() -> None:
    sample = {
        "model": "gpt-6.2-sol-2026-11-18",
        "status": "completed",
        "output": [
            {
                "type": "function_call",
                "call_id": "fc_1",
                "name": "submit_pr_review",
                "arguments": '{"owner":"acme","repo":"api","pull_number":412,"event":"REQUEST_CHANGES","body":"fix"}',
            }
        ],
        "usage": {
            "input_tokens": 300,
            "output_tokens": 180,
            "output_tokens_details": {"reasoning_tokens": 120},
        },
    }
    resp = parse_responses_api_body(sample, default_model="gpt-6.2-sol", latency_ms=250.0)
    assert resp.finish_reason == "tool_calls"
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "submit_pr_review"
    assert resp.prompt_tokens == 300
    assert resp.reasoning_tokens == 120
    assert resp.completion_tokens == 60
    assert resp.total_billed_output_tokens == 180  # No double-counting!

    # Multi-turn chat messages convert cleanly to function_call + function_call_output
    items = OpenAICompatBackend._messages_to_responses_input(
        [
            {"role": "user", "content": "Check PRs"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {"name": "list_prs", "arguments": "{}"}}
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "name": "list_prs", "content": '{"items":[]}'},
        ]
    )
    assert [i.get("type") or i.get("role") for i in items] == [
        "user",
        "function_call",
        "function_call_output",
    ]


def test_openai_strict_strips_lookahead_regex_while_local_oracle_enforces_it() -> None:
    c = load_contract(BENCH_DIR / "05_filesystem_git_ops.json")
    apply_patch = c.tool_map()["apply_patch"]
    # Original schema has negative lookahead (?!.*\.\.)
    assert "(?!" in apply_patch.input_schema["properties"]["path"]["pattern"]

    strict = normalize_openai_strict_schema(apply_patch.input_schema)
    # OpenAI wire schema strips RE2-incompatible lookahead pattern
    assert "pattern" not in strict["properties"]["path"]

    # Local Python Tier-A oracle still catches '..' path traversal deterministically!
    t_in = TestInput(
        case_id="traversal_check",
        contract_id=c.id,
        messages=[{"role": "user", "content": "Patch src/config.py"}],
        tools=c.tools,
        require_tool_call=True,
    )
    bad = ModelResponse(
        tool_calls=[
            ToolCall(
                name="apply_patch",
                arguments={"path": "../etc/passwd", "unified_diff": "--- a\n+++ b\n"},
            )
        ]
    )
    assert len(check_contract_compliance(t_in, bad, c)) >= 1
