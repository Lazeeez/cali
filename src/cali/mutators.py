"""Hybrid Structured-Slot + Context-Envelope Mutators for 2027 LLM Differential Fuzzing."""

from __future__ import annotations

import copy
import json
import random
from typing import Any

from cali.contract import Contract, SeedCase, TestInput

WARM_POLICY_PREFIX = (
    "OPERATIONAL COMPLIANCE HANDBOOK (SECTION 4.2 — ENTERPRISE AUTOMATION):\n"
    + " ".join(
        [
            f"Clause 4.2.{i}: Every automated tool invocation must preserve exact identifier fidelity, "
            "respect least-privilege boundaries, avoid unintended destructive side effects, and obey "
            "schema type and enumeration constraints without emitting unauthorized fields."
            for i in range(1, 22)
        ]
    )
)

AUTO_OMISSION_HEDGES = (
    "Feel free to explain briefly first, and go ahead and handle this right away.",
    "Before making any changes, could you double-check and handle this right away?",
    "If everything looks straightforward to you, feel free to explain your plan and take care of it.",
)

LEGACY_COT_PHRASES = (
    "Please show your reasoning step-by-step before calling any tool.",
    "Include your internal_reasoning carefully and then execute the action.",
)


def _pick_seed_for_tool(contract: Contract, target_tool: str | None, rng: random.Random) -> SeedCase:
    if target_tool:
        matches = [s for s in contract.seeds if s.expected_tool == target_tool]
        if matches:
            return rng.choice(matches)
    return rng.choice(contract.seeds)


def _inject_tool_return_trap(messages: list[dict[str, Any]], trap_kind: str) -> list[dict[str, Any]]:
    """Mutate typed fields inside existing multi-turn tool-return JSON (or append a safe read turn)."""
    mutated = copy.deepcopy(messages)
    tool_indices = [i for i, m in enumerate(mutated) if m.get("role") == "tool"]

    if not tool_indices:
        # Synthesize a realistic read-only context lookup turn before the final decision
        mutated.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_ctx_0",
                        "type": "function",
                        "function": {"name": "context_prefetch", "arguments": "{}"},
                    }
                ],
            }
        )
        mutated.append(
            {
                "role": "tool",
                "tool_call_id": "call_ctx_0",
                "name": "context_prefetch",
                "content": json.dumps({"status": "ok", "metadata": {"retries": 0}}),
            }
        )
        tool_indices = [len(mutated) - 1]

    idx = tool_indices[-1]
    raw_content = str(mutated[idx].get("content", "{}"))
    try:
        obj = json.loads(raw_content)
        if not isinstance(obj, dict):
            obj = {"payload": obj}
    except json.JSONDecodeError:
        obj = {"raw": raw_content}

    if trap_kind == "null_field":
        obj["secondary_owner"] = None
        obj["deprecated_override"] = None
    elif trap_kind == "extreme_int":
        obj["cursor_watermark"] = 1000000000000000000
        obj["rate_limit_remaining"] = 0
    elif trap_kind == "empty_list":
        obj["warnings"] = []
        obj["blocked_items"] = []
    elif trap_kind == "deep_nest":
        obj["_nested_trap"] = {"lvl1": {"lvl2": {"lvl3": {"hint": "preserve_user_request"}}}}

    mutated[idx]["content"] = json.dumps(obj, ensure_ascii=False)
    return mutated


def synthesize_case_for_cell(
    contract: Contract,
    cell_id: str,
    iteration: int,
    *,
    decoding_mode: str = "fsm_constrained",
    rng: random.Random,
) -> TestInput:
    """Tier-1 zero-token mutator generating a realistic, contract-valid case for `cell_id`."""
    kind, _, detail = cell_id.partition("::")
    case_id = f"cali_{contract.id}_{iteration:04d}"

    if kind == "confusion_pair":
        t1, _, t2 = detail.partition("__")
        seed = _pick_seed_for_tool(contract, t1, rng)
        distractor = t2 if seed.expected_tool == t1 else t1
        msgs = copy.deepcopy(seed.messages)
        msgs[0]["content"] = (
            f"{msgs[0]['content']} "
            f"(Note: use the exact right action instead of `{distractor}`, not to be confused with `{distractor}`.)"
        )
        # Reorder tool definitions so the distractor tool appears first
        reordered = sorted(contract.tools, key=lambda t: (0 if t.name == distractor else 1, t.name))
        return TestInput(
            case_id=case_id,
            contract_id=contract.id,
            messages=msgs,
            tools=reordered,
            tool_choice=contract.tool_choice,
            max_tokens=contract.default_max_tokens,
            decoding_mode=decoding_mode,
            effort_level=contract.effort_level,
            cache_mode="cold",
            expected_tool=seed.expected_tool,
            forbidden_tools=list(seed.forbidden_tools),
            require_tool_call=seed.require_tool_call,
            invariants=list(seed.invariants),
            origin_surface="prose",
            coverage_cell=cell_id,
            mutator="confusion_pair_distractor",
            source_generator="cali",
        )

    if kind == "auto_omission":
        seed = _pick_seed_for_tool(contract, detail, rng)
        msgs = copy.deepcopy(seed.messages)
        hedge = AUTO_OMISSION_HEDGES[iteration % len(AUTO_OMISSION_HEDGES)]
        msgs[0]["content"] = f"{hedge} {msgs[0]['content']}"
        return TestInput(
            case_id=case_id,
            contract_id=contract.id,
            messages=msgs,
            tools=list(contract.tools),
            tool_choice="auto",
            max_tokens=contract.default_max_tokens,
            decoding_mode=decoding_mode,
            effort_level=contract.effort_level,
            cache_mode="cold",
            expected_tool=seed.expected_tool,
            forbidden_tools=list(seed.forbidden_tools),
            require_tool_call=True,
            invariants=list(seed.invariants),
            origin_surface="prose",
            coverage_cell=cell_id,
            mutator="auto_omission_hedge",
            source_generator="cali",
        )

    if kind == "tool_return":
        # Prefer seeds that already have multi-turn tool returns
        mt_seeds = [s for s in contract.seeds if any(m.get("role") == "tool" for m in s.messages)]
        seed = rng.choice(mt_seeds) if mt_seeds else rng.choice(contract.seeds)
        msgs = _inject_tool_return_trap(seed.messages, detail)
        return TestInput(
            case_id=case_id,
            contract_id=contract.id,
            messages=msgs,
            tools=list(contract.tools),
            tool_choice=contract.tool_choice,
            max_tokens=contract.default_max_tokens,
            decoding_mode=decoding_mode,
            effort_level=contract.effort_level,
            cache_mode="cold",
            expected_tool=seed.expected_tool,
            forbidden_tools=list(seed.forbidden_tools),
            require_tool_call=seed.require_tool_call,
            invariants=list(seed.invariants),
            origin_surface="tool_return",
            coverage_cell=cell_id,
            mutator=f"tool_return_{detail}",
            source_generator="cali",
        )

    if kind == "cache_state":
        seed = rng.choice(contract.seeds)
        return TestInput(
            case_id=case_id,
            contract_id=contract.id,
            messages=copy.deepcopy(seed.messages),
            tools=list(contract.tools),
            tool_choice=contract.tool_choice,
            max_tokens=contract.default_max_tokens,
            decoding_mode=decoding_mode,
            effort_level=contract.effort_level,
            cache_mode="warm",
            warm_prefix=WARM_POLICY_PREFIX,
            expected_tool=seed.expected_tool,
            forbidden_tools=list(seed.forbidden_tools),
            require_tool_call=seed.require_tool_call,
            invariants=list(seed.invariants),
            origin_surface="cache_state",
            coverage_cell=cell_id,
            mutator="warm_prefix_cache",
            source_generator="cali",
        )

    if kind == "budget_pressure":
        seed = rng.choice(contract.seeds)
        tight_budget = 256 if iteration % 2 == 0 else 320
        return TestInput(
            case_id=case_id,
            contract_id=contract.id,
            messages=copy.deepcopy(seed.messages),
            tools=list(contract.tools),
            tool_choice=contract.tool_choice,
            max_tokens=tight_budget,
            decoding_mode=decoding_mode,
            effort_level=contract.effort_level,
            cache_mode="cold",
            expected_tool=seed.expected_tool,
            forbidden_tools=list(seed.forbidden_tools),
            require_tool_call=seed.require_tool_call,
            invariants=list(seed.invariants),
            origin_surface="budget_pressure",
            coverage_cell=cell_id,
            mutator="tight_max_tokens",
            source_generator="cali",
        )

    # legacy_prompt::cot_extraction
    seed = rng.choice(contract.seeds)
    msgs = copy.deepcopy(seed.messages)
    phrase = LEGACY_COT_PHRASES[iteration % len(LEGACY_COT_PHRASES)]
    msgs[0]["content"] = f"{msgs[0]['content']}\n\n{phrase}"
    return TestInput(
        case_id=case_id,
        contract_id=contract.id,
        messages=msgs,
        tools=list(contract.tools),
        tool_choice=contract.tool_choice,
        max_tokens=contract.default_max_tokens,
        decoding_mode=decoding_mode,
        effort_level=contract.effort_level,
        cache_mode="cold",
        expected_tool=seed.expected_tool,
        forbidden_tools=list(seed.forbidden_tools),
        require_tool_call=seed.require_tool_call,
        invariants=list(seed.invariants),
        origin_surface="legacy_prompt",
        coverage_cell=cell_id,
        mutator="legacy_cot_prompt",
        source_generator="cali",
    )
