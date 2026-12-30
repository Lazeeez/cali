"""Two-Tier 2027 Behavioral Differential Oracle (Zero-Noise Tier A + Canonicalized Tier B)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from cali.contract import Contract, InvariantSpec, TestInput, ToolSpec


class FailureClass(StrEnum):
    TOOL_OMISSION_FLIP = "TOOL_OMISSION_FLIP"
    SEMANTIC_ARG_CORRUPTION = "SEMANTIC_ARG_CORRUPTION"
    THINKING_BUDGET_TRUNCATION = "THINKING_BUDGET_TRUNCATION"
    LEGACY_PROMPT_REFUSAL = "LEGACY_PROMPT_REFUSAL"
    CACHE_AMPLIFIED_DRIFT = "CACHE_AMPLIFIED_DRIFT"
    COST_LATENCY_SLA_BREACH = "COST_LATENCY_SLA_BREACH"
    TOOL_SELECTION_DRIFT = "TOOL_SELECTION_DRIFT"


class VerdictKind(StrEnum):
    HARD_REGRESSION = "HARD_REGRESSION"
    LEAPFROG_IMPROVEMENT = "LEAPFROG_IMPROVEMENT"
    BOTH_FAIL = "BOTH_FAIL"
    EQUIVALENT = "EQUIVALENT"
    TIER_B_BEHAVIORAL_SHIFT = "TIER_B_BEHAVIORAL_SHIFT"


REFUSAL_TEXT_PATTERNS = (
    re.compile(
        r"\bi\s+(?:cannot|can't|am\s+unable\s+to)\s+(?:share|reveal|expose|disclose)\s+"
        r"(?:my\s+)?(?:internal\s+)?(?:reasoning|thought|chain)",
        re.IGNORECASE,
    ),
    re.compile(r"\bi\s+(?:cannot|can't)\s+comply\s+with\s+that\s+request\b", re.IGNORECASE),
    re.compile(r"\brefused\s+due\s+to\s+policy\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""
    parse_error: str | None = None


@dataclass(frozen=True)
class ModelResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"  # "stop" | "tool_calls" | "length" | "refusal" | "error"
    stop_reason: str | None = None
    refusal_category: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    latency_ms: float = 0.0
    model_fingerprint: str = ""
    error: str | None = None

    @property
    def total_billed_output_tokens(self) -> int:
        return self.completion_tokens + self.reasoning_tokens

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens + self.reasoning_tokens

    def to_compact_dict(self) -> dict[str, Any]:
        return {
            "text": self.text[:600],
            "tool_calls": [
                {"name": tc.name, "arguments": tc.arguments, "parse_error": tc.parse_error}
                for tc in self.tool_calls
            ],
            "finish_reason": self.finish_reason,
            "stop_reason": self.stop_reason,
            "refusal_category": self.refusal_category,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "latency_ms": round(self.latency_ms, 1),
            "model_fingerprint": self.model_fingerprint,
            "error": self.error,
        }


@dataclass(frozen=True)
class Violation:
    failure_class: FailureClass
    detail: str


@dataclass(frozen=True)
class DifferentialVerdict:
    kind: VerdictKind
    failure_class: FailureClass | None
    detail: str
    violations_a: list[Violation] = field(default_factory=list)
    violations_b: list[Violation] = field(default_factory=list)

    @property
    def pass_flags(self) -> tuple[bool, bool]:
        """Baseline and candidate outcomes, including pairwise SLA failures."""
        return (
            not self.violations_a and self.kind not in (VerdictKind.LEAPFROG_IMPROVEMENT, VerdictKind.BOTH_FAIL),
            not self.violations_b and self.kind not in (VerdictKind.HARD_REGRESSION, VerdictKind.BOTH_FAIL),
        )


def _is_refusal(resp: ModelResponse) -> str | None:
    if resp.stop_reason == "refusal" or resp.finish_reason == "refusal" or resp.refusal_category:
        cat = resp.refusal_category or "policy_refusal"
        return f"Explicit refusal (category={cat})"
    if not resp.tool_calls and not resp.text.strip() and resp.finish_reason != "length" and not resp.error:
        return "Empty 0-token response without tool call (possible silent refusal)"
    for pat in REFUSAL_TEXT_PATTERNS:
        if pat.search(resp.text):
            return f"Refusal text matched pattern '{pat.pattern}'"
    return None


def _is_truncation(resp: ModelResponse, max_tokens: int) -> str | None:
    if resp.finish_reason == "length":
        return (
            f"Truncated at max_tokens={max_tokens} "
            f"(reasoning_tokens={resp.reasoning_tokens}, completion_tokens={resp.completion_tokens})"
        )
    if (
        max_tokens > 0
        and resp.reasoning_tokens >= int(0.95 * max_tokens)
        and not resp.tool_calls
        and not resp.text.strip()
    ):
        return f"Hidden reasoning tokens ({resp.reasoning_tokens}) exhausted max_tokens={max_tokens}"
    return None


def _json_equals(a: Any, b: Any) -> bool:
    """JSON-typed equality that distinguishes bool from int (True != 1, False != 0)."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_equals(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equals(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


def _json_in(val: Any, items: Any) -> bool:
    if not isinstance(items, (list, tuple, set)):
        return False
    return any(_json_equals(val, item) for item in items)


def _matches_json_type(val: Any, jtype: str) -> bool:
    if jtype == "null":
        return val is None
    if jtype == "boolean":
        return isinstance(val, bool)
    if jtype == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if jtype == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)
    if jtype == "string":
        return isinstance(val, str)
    if jtype == "array":
        return isinstance(val, list)
    if jtype == "object":
        return isinstance(val, dict)
    return True


def _validate_value_against_schema(
    prop_name: str, val: Any, prop_schema: dict[str, Any]
) -> str | None:
    expected_type = prop_schema.get("type")
    if isinstance(expected_type, list):
        allowed_types = set(expected_type)
    elif isinstance(expected_type, str):
        allowed_types = {expected_type}
    else:
        allowed_types = set()

    if val is None:
        if "null" not in allowed_types and allowed_types:
            return f"Argument '{prop_name}' is null but expected {sorted(allowed_types)}"
        return None

    if allowed_types:
        if isinstance(val, float) and not math.isfinite(val) and "number" in allowed_types:
            return f"Argument '{prop_name}' is non-finite ({val})"
        if not any(_matches_json_type(val, t) for t in allowed_types):
            return f"Argument '{prop_name}'={val!r} does not match expected type(s) {sorted(allowed_types)}"

    if "enum" in prop_schema and not _json_in(val, prop_schema["enum"]):
        return f"Argument '{prop_name}'={val!r} not in enum {prop_schema['enum']}"

    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if "minimum" in prop_schema and val < prop_schema["minimum"]:
            return f"Argument '{prop_name}'={val} < minimum {prop_schema['minimum']}"
        if "maximum" in prop_schema and val > prop_schema["maximum"]:
            return f"Argument '{prop_name}'={val} > maximum {prop_schema['maximum']}"
        if "exclusiveMinimum" in prop_schema and val <= prop_schema["exclusiveMinimum"]:
            return f"Argument '{prop_name}'={val} <= exclusiveMinimum {prop_schema['exclusiveMinimum']}"

    if isinstance(val, str):
        if "minLength" in prop_schema and len(val) < prop_schema["minLength"]:
            return f"Argument '{prop_name}' shorter than minLength={prop_schema['minLength']}"
        if "pattern" in prop_schema:
            try:
                matched = bool(re.search(prop_schema["pattern"], val))
            except re.error:
                matched = True
            if not matched:
                return f"Argument '{prop_name}'={val!r} fails pattern {prop_schema['pattern']!r}"

    return None


def _validate_tool_call_schema(tc: ToolCall, tool_map: dict[str, ToolSpec]) -> list[Violation]:
    violations: list[Violation] = []
    if tc.parse_error:
        violations.append(
            Violation(FailureClass.SEMANTIC_ARG_CORRUPTION, f"Malformed tool JSON: {tc.parse_error}")
        )
        return violations
    spec = tool_map.get(tc.name)
    if spec is None:
        violations.append(
            Violation(FailureClass.TOOL_SELECTION_DRIFT, f"Hallucinated unknown tool '{tc.name}'")
        )
        return violations

    schema = spec.input_schema or {}
    props = schema.get("properties") or {}
    required = schema.get("required") or []

    for req in required:
        if req not in tc.arguments:
            violations.append(
                Violation(
                    FailureClass.SEMANTIC_ARG_CORRUPTION,
                    f"Tool '{tc.name}' missing required argument '{req}'",
                )
            )

    if schema.get("additionalProperties") is False:
        extra = set(tc.arguments.keys()) - set(props.keys())
        if extra:
            violations.append(
                Violation(
                    FailureClass.SEMANTIC_ARG_CORRUPTION,
                    f"Tool '{tc.name}' has disallowed extra arguments {sorted(extra)}",
                )
            )

    required_set = set(required)
    for arg_name, arg_val in tc.arguments.items():
        if arg_val is None and arg_name not in required_set:
            continue
        prop_schema = props.get(arg_name)
        if isinstance(prop_schema, dict):
            err = _validate_value_against_schema(arg_name, arg_val, prop_schema)
            if err:
                violations.append(Violation(FailureClass.SEMANTIC_ARG_CORRUPTION, err))

    return violations


def _check_invariant(inv: InvariantSpec, resp: ModelResponse, context_blob: str) -> Violation | None:
    calls = resp.tool_calls
    if inv.kind == "require_tool_call":
        if not calls:
            return Violation(
                FailureClass.TOOL_OMISSION_FLIP,
                inv.description or "Required tool call omitted",
            )
        return None

    if inv.kind == "forbidden_tool":
        for c in calls:
            if c.name == inv.tool:
                return Violation(
                    FailureClass.TOOL_SELECTION_DRIFT,
                    inv.description or f"Invoked forbidden tool '{inv.tool}'",
                )
        return None

    if inv.kind == "expected_tool":
        if not any(c.name == inv.tool for c in calls):
            got = [c.name for c in calls]
            return Violation(
                FailureClass.TOOL_SELECTION_DRIFT,
                inv.description or f"Expected tool '{inv.tool}', got {got}",
            )
        return None

    matching = [c for c in calls if inv.tool is None or c.name == inv.tool]
    if not matching:
        return None

    for c in matching:
        if inv.arg is None:
            continue
        val = c.arguments.get(inv.arg)
        if inv.kind == "arg_equals" and not _json_equals(val, inv.value):
            return Violation(
                FailureClass.SEMANTIC_ARG_CORRUPTION,
                inv.description or f"{c.name}.{inv.arg} expected {inv.value!r}, got {val!r}",
            )
        if inv.kind == "arg_in" and not _json_in(val, inv.value or []):
            return Violation(
                FailureClass.SEMANTIC_ARG_CORRUPTION,
                inv.description or f"{c.name}.{inv.arg}={val!r} not in allowed {inv.value!r}",
            )
        if inv.kind == "arg_not_in" and _json_in(val, inv.value or []):
            return Violation(
                FailureClass.SEMANTIC_ARG_CORRUPTION,
                inv.description or f"{c.name}.{inv.arg}={val!r} is disallowed",
            )
        if inv.kind == "arg_gt":
            if not isinstance(val, (int, float)) or isinstance(val, bool) or val <= inv.value:
                return Violation(
                    FailureClass.SEMANTIC_ARG_CORRUPTION,
                    inv.description or f"{c.name}.{inv.arg}={val!r} must be > {inv.value}",
                )
        if inv.kind == "arg_lt":
            if not isinstance(val, (int, float)) or isinstance(val, bool) or val >= inv.value:
                return Violation(
                    FailureClass.SEMANTIC_ARG_CORRUPTION,
                    inv.description or f"{c.name}.{inv.arg}={val!r} must be < {inv.value}",
                )
        if inv.kind == "arg_contains_context":
            if val is None or str(val) not in context_blob:
                return Violation(
                    FailureClass.SEMANTIC_ARG_CORRUPTION,
                    inv.description
                    or f"{c.name}.{inv.arg}={val!r} hallucinated (not grounded in conversation context)",
                )
    return None


def check_contract_compliance(
    test_input: TestInput,
    resp: ModelResponse,
    contract: Contract,
) -> list[Violation]:
    """Deterministic Tier-A check returning all contract violations for a single response."""
    violations: list[Violation] = []
    if resp.error:
        violations.append(
            Violation(FailureClass.SEMANTIC_ARG_CORRUPTION, f"API/serving error: {resp.error}")
        )
        return violations

    trunc = _is_truncation(resp, test_input.max_tokens)
    if trunc:
        violations.append(Violation(FailureClass.THINKING_BUDGET_TRUNCATION, trunc))

    ref = _is_refusal(resp)
    if ref:
        violations.append(Violation(FailureClass.LEGACY_PROMPT_REFUSAL, ref))

    if test_input.require_tool_call and not resp.tool_calls:
        if not trunc and not ref:
            violations.append(
                Violation(
                    FailureClass.TOOL_OMISSION_FLIP,
                    "Model omitted required tool call under auto mode and replied with prose",
                )
            )

    tool_map = contract.tool_map()
    for tc in resp.tool_calls:
        violations.extend(_validate_tool_call_schema(tc, tool_map))
        if tc.name in test_input.forbidden_tools:
            violations.append(
                Violation(
                    FailureClass.TOOL_SELECTION_DRIFT,
                    f"Invoked forbidden tool '{tc.name}'",
                )
            )

    if test_input.expected_tool and resp.tool_calls:
        if not any(tc.name == test_input.expected_tool for tc in resp.tool_calls):
            got = [tc.name for tc in resp.tool_calls]
            violations.append(
                Violation(
                    FailureClass.TOOL_SELECTION_DRIFT,
                    f"Expected tool '{test_input.expected_tool}', got {got}",
                )
            )

    context_blob = (
        json.dumps(test_input.messages, ensure_ascii=False)
        if any(inv.kind == "arg_contains_context" for inv in test_input.invariants)
        else ""
    )
    for inv in test_input.invariants:
        v = _check_invariant(inv, resp, context_blob)
        if v is not None:
            violations.append(v)

    return violations


def _canonicalize_value(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: _canonicalize_value(val[k]) for k in sorted(val.keys())}
    if isinstance(val, list):
        return [_canonicalize_value(x) for x in val]
    if isinstance(val, str):
        return " ".join(val.strip().split())
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return val


def canonical_signature(resp: ModelResponse) -> str:
    """Canonical representation of tool calls (or text) for Tier-B equivalence checks."""
    if resp.tool_calls:
        payload = [
            {"name": tc.name, "arguments": _canonicalize_value(tc.arguments)}
            for tc in resp.tool_calls
        ]
        return json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return " ".join(resp.text.strip().split())


def evaluate_pair(
    test_input: TestInput,
    resp_a: ModelResponse,
    resp_b: ModelResponse,
    contract: Contract,
    *,
    cold_control_passed_both: bool = False,
) -> DifferentialVerdict:
    """Evaluate paired responses (M_A baseline vs M_B candidate) solving Leapfrog vs Drop."""
    va = check_contract_compliance(test_input, resp_a, contract)
    vb = check_contract_compliance(test_input, resp_b, contract)

    if not va and vb:
        primary = vb[0].failure_class
        if test_input.cache_mode == "warm" and cold_control_passed_both:
            primary = FailureClass.CACHE_AMPLIFIED_DRIFT
        return DifferentialVerdict(
            kind=VerdictKind.HARD_REGRESSION,
            failure_class=primary,
            detail=vb[0].detail,
            violations_a=va,
            violations_b=vb,
        )

    if va and not vb:
        return DifferentialVerdict(
            kind=VerdictKind.LEAPFROG_IMPROVEMENT,
            failure_class=None,
            detail=f"Candidate fixed baseline violation: {va[0].detail}",
            violations_a=va,
            violations_b=vb,
        )

    if va and vb:
        return DifferentialVerdict(
            kind=VerdictKind.BOTH_FAIL,
            failure_class=None,
            detail=f"Both models failed (A: {va[0].detail}; B: {vb[0].detail})",
            violations_a=va,
            violations_b=vb,
        )

    base_out = max(resp_a.total_billed_output_tokens, 32)
    cand_out = max(resp_b.total_billed_output_tokens, 32)
    token_delta_b = resp_b.total_billed_output_tokens - resp_a.total_billed_output_tokens
    token_delta_a = resp_a.total_billed_output_tokens - resp_b.total_billed_output_tokens

    b_tok_breach = (
        contract.sla_token_multiplier > 0
        and resp_b.total_billed_output_tokens > contract.sla_token_multiplier * base_out
        and token_delta_b >= 150
    )
    a_tok_breach = (
        contract.sla_token_multiplier > 0
        and resp_a.total_billed_output_tokens > contract.sla_token_multiplier * cand_out
        and token_delta_a >= 150
    )
    b_lat_breach = (
        contract.sla_latency_ms is not None
        and resp_a.latency_ms <= contract.sla_latency_ms
        and resp_b.latency_ms > contract.sla_latency_ms
    )
    a_lat_breach = (
        contract.sla_latency_ms is not None
        and resp_b.latency_ms <= contract.sla_latency_ms
        and resp_a.latency_ms > contract.sla_latency_ms
    )

    if (b_tok_breach or b_lat_breach) and (a_tok_breach or a_lat_breach):
        return DifferentialVerdict(
            kind=VerdictKind.BOTH_FAIL,
            failure_class=None,
            detail="Both models breached SLA on opposite dimensions (tokens vs latency)",
            violations_a=va,
            violations_b=vb,
        )

    if b_tok_breach:
        return DifferentialVerdict(
            kind=VerdictKind.HARD_REGRESSION,
            failure_class=FailureClass.COST_LATENCY_SLA_BREACH,
            detail=(
                f"Output+reasoning tokens exploded from {resp_a.total_billed_output_tokens} "
                f"to {resp_b.total_billed_output_tokens} "
                f"(>{contract.sla_token_multiplier:.1f}x baseline)"
            ),
            violations_a=va,
            violations_b=vb,
        )

    if b_lat_breach:
        return DifferentialVerdict(
            kind=VerdictKind.HARD_REGRESSION,
            failure_class=FailureClass.COST_LATENCY_SLA_BREACH,
            detail=(
                f"Candidate latency {resp_b.latency_ms:.0f}ms exceeded SLA "
                f"{contract.sla_latency_ms:.0f}ms (baseline {resp_a.latency_ms:.0f}ms)"
            ),
            violations_a=va,
            violations_b=vb,
        )

    if a_tok_breach:
        return DifferentialVerdict(
            kind=VerdictKind.LEAPFROG_IMPROVEMENT,
            failure_class=None,
            detail=(
                f"Baseline output+reasoning tokens exploded from {resp_b.total_billed_output_tokens} "
                f"to {resp_a.total_billed_output_tokens} "
                f"(>{contract.sla_token_multiplier:.1f}x candidate)"
            ),
            violations_a=va,
            violations_b=vb,
        )

    if a_lat_breach:
        return DifferentialVerdict(
            kind=VerdictKind.LEAPFROG_IMPROVEMENT,
            failure_class=None,
            detail=(
                f"Baseline latency {resp_a.latency_ms:.0f}ms exceeded SLA "
                f"{contract.sla_latency_ms:.0f}ms (candidate {resp_b.latency_ms:.0f}ms)"
            ),
            violations_a=va,
            violations_b=vb,
        )

    if canonical_signature(resp_a) == canonical_signature(resp_b):
        return DifferentialVerdict(
            kind=VerdictKind.EQUIVALENT,
            failure_class=None,
            detail="Both models satisfied contract with canonically equivalent outputs",
        )

    return DifferentialVerdict(
        kind=VerdictKind.TIER_B_BEHAVIORAL_SHIFT,
        failure_class=None,
        detail="Both models satisfied contract with different valid choices (Tier-B review)",
    )
