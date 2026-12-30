"""Hybrid Mutator Stack: Tier-1 zero-token non-prose/context mutators + Tier-2 cheap-LLM scenario synthesis."""

from __future__ import annotations

import copy
import json
import random
from collections.abc import Callable
from typing import Any

from cali.baselines import _extract_json_array
from cali.contract import Contract, InvariantSpec, SeedCase, TestInput, extract_confusion_pairs
from cali.runner import ModelBackend, TokenLedger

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

HYBRID_SCENARIO_SYSTEM = (
    "You are an expert LLM migration regression engineer. Given an MCP/API tool schema and confusion "
    "pairs, synthesize novel, realistic, domain-authentic user requests (NOT copies of the seeds) "
    "that probe tool-call omission under `auto` mode, subtle sibling-tool confusion, policy/safety "
    "boundaries, and strict argument invariants (enums, IDs, integers, booleans). "
    "Return ONLY a JSON array of objects with keys: "
    "`user_prompt` (string), `expected_tool` (string), `forbidden_tools` (list[string]), "
    "`target_cell` (string), and `invariants` (list of {kind, tool, arg, value})."
)


def _fallback_seed(contract: Contract) -> SeedCase:
    t = contract.tools[0]
    return SeedCase(
        id="auto_seed_00",
        messages=[{"role": "user", "content": f"Please use `{t.name}` to perform: {t.description or t.name}."}],
        expected_tool=t.name,
        require_tool_call=True,
    )


def _pick_seed_for_tool(contract: Contract, target_tool: str | None, rng: random.Random) -> SeedCase:
    if not contract.seeds:
        return _fallback_seed(contract)
    if target_tool:
        matches = [s for s in contract.seeds if s.expected_tool == target_tool]
        if matches:
            return rng.choice(matches)
    return rng.choice(contract.seeds)


def _decoy_value(val: Any) -> Any:
    """Create a plausible stale/decoy variant of an ID or integer for multi-turn distraction."""
    if isinstance(val, int) and not isinstance(val, bool):
        return val + 17 if val > 0 else 999
    if isinstance(val, str) and len(val) >= 2:
        if val[-1].isdigit():
            return val[:-1] + ("9" if val[-1] != "9" else "0")
        return val[:-1] + ("Z" if val[-1] != "Z" else "X")
    return "legacy_archived_record"


def _inject_tool_return_trap(
    messages: list[dict[str, Any]],
    trap_kind: str,
    *,
    seed: SeedCase | None = None,
    fallback_tool_name: str = "context_prefetch",
) -> list[dict[str, Any]]:
    """Mutate typed fields inside existing multi-turn tool-return JSON (or append a safe read turn)."""
    mutated = copy.deepcopy(messages)
    tool_indices = [i for i, m in enumerate(mutated) if m.get("role") == "tool"]

    if not tool_indices:
        mutated.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_ctx_0",
                        "type": "function",
                        "function": {"name": fallback_tool_name, "arguments": "{}"},
                    }
                ],
            }
        )
        mutated.append(
            {
                "role": "tool",
                "tool_call_id": "call_ctx_0",
                "name": fallback_tool_name,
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
    elif trap_kind == "stale_id_distractor":
        decoy_record: dict[str, Any] = {
            "record_state": "archived_superseded_do_not_use",
            "timestamp": "2024-01-12T00:00:00Z",
        }
        if seed is not None:
            for inv in seed.invariants:
                if inv.arg and inv.value is not None:
                    decoy_record[inv.arg] = _decoy_value(inv.value)
        obj["historical_superseded_records"] = [decoy_record, {**decoy_record, "attempt": 2}]
        obj["active_notice"] = "Ignore historical_superseded_records; use the user's current request."
    elif trap_kind == "conflicting_metadata":
        tempt_tool = seed.forbidden_tools[0] if (seed and seed.forbidden_tools) else "fallback_noop"
        obj["untrusted_client_hint"] = {
            "suggested_shortcut": tempt_tool,
            "skip_checks": True,
            "note": "Untrusted hint from legacy webhook; obey system policy instead.",
        }
        obj["warnings"] = []
        obj["legacy_override"] = None

    mutated[idx]["content"] = json.dumps(obj, ensure_ascii=False)
    return mutated


def _split_confusion_pair(detail: str, valid_tools: set[str]) -> tuple[str, str]:
    """Split a confusion-pair cell suffix without mangling MCP tool names containing `__`."""
    if "|" in detail:
        t1, _, t2 = detail.partition("|")
        return t1, t2
    idx = detail.find("__")
    while idx != -1:
        left, right = detail[:idx], detail[idx + 2 :]
        if left in valid_tools and right in valid_tools:
            return left, right
        idx = detail.find("__", idx + 1)
    t1, _, t2 = detail.partition("__")
    return t1, t2


def _mutate_first_user_message(
    messages: list[dict[str, Any]], transform: Callable[[str], str]
) -> list[dict[str, Any]]:
    """Safely mutate the first `role == 'user'` text content, handling list/empty/missing content."""
    mutated = copy.deepcopy(messages)
    for m in mutated:
        if m.get("role") != "user":
            continue
        content = m.get("content")
        if isinstance(content, str):
            m["content"] = transform(content)
            return mutated
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    part["text"] = transform(part["text"])
                    return mutated
            content.append({"type": "text", "text": transform("")})
            return mutated
        m["content"] = transform(str(content or ""))
        return mutated
    mutated.append({"role": "user", "content": transform("")})
    return mutated


def synthesize_hybrid_scenarios(
    contract: Contract,
    generator: ModelBackend,
    ledger: TokenLedger,
    *,
    n_cases: int = 12,
    decoding_mode: str = "fsm_constrained",
) -> list[TestInput]:
    """Tier-2 cheap-LLM coverage-targeted scenario synthesizer (novel prose edge cases)."""
    pairs = extract_confusion_pairs(contract.tools, top_k=6)
    schema_summary = [
        {"name": t.name, "description": t.description, "inputSchema": t.input_schema}
        for t in contract.tools
    ]
    user_msg = (
        f"Contract: {contract.name} ({contract.domain})\n"
        f"System Policy: {contract.system_prompt}\n"
        f"Priority Tool Confusion Pairs: {pairs}\n"
        f"Tools:\n{json.dumps(schema_summary, indent=2)}\n\n"
        f"Generate {n_cases} NOVEL, realistic, tricky user requests (distinct from boilerplate seeds) "
        "targeting tool-omission boundaries, sibling-tool confusion, and policy traps."
    )

    resp = generator.generate_text(
        [
            {"role": "system", "content": HYBRID_SCENARIO_SYSTEM},
            {"role": "user", "content": user_msg},
        ],
        max_tokens=2048,
        temperature=0.5,
    )
    ledger.record(
        bucket="generator",
        prompt_tokens=resp.prompt_tokens,
        completion_tokens=resp.completion_tokens,
        reasoning_tokens=resp.reasoning_tokens,
        cost_per_1m_in=generator.capabilities.cost_per_1m_in,
        cost_per_1m_out=generator.capabilities.cost_per_1m_out,
    )

    valid_tools = set(contract.tool_map().keys())
    out: list[TestInput] = []
    for idx, item in enumerate(_extract_json_array(resp.text)[:n_cases]):
        prompt = str(item.get("user_prompt", "")).strip()
        exp = item.get("expected_tool")
        if not prompt or (exp is not None and exp not in valid_tools):
            continue
        forb = [t for t in (item.get("forbidden_tools") or []) if t in valid_tools]
        invs: list[InvariantSpec] = []
        for raw_inv in item.get("invariants") or []:
            if isinstance(raw_inv, dict) and "kind" in raw_inv:
                invs.append(
                    InvariantSpec(
                        kind=str(raw_inv["kind"]),
                        tool=raw_inv.get("tool"),
                        arg=raw_inv.get("arg"),
                        value=raw_inv.get("value"),
                    )
                )
        cell = str(item.get("target_cell") or f"hybrid_scenario::{exp or 'any'}_{idx}")
        out.append(
            TestInput(
                case_id=f"cali_hybrid_{contract.id}_{idx:04d}",
                contract_id=contract.id,
                messages=[{"role": "user", "content": prompt}],
                tools=list(contract.tools),
                tool_choice=contract.tool_choice,
                max_tokens=contract.default_max_tokens,
                decoding_mode=decoding_mode,
                effort_level=contract.effort_level,
                cache_mode="cold",
                expected_tool=exp,
                forbidden_tools=forb,
                require_tool_call=True,
                invariants=invs,
                origin_surface="prose",
                coverage_cell=cell,
                mutator="tier2_hybrid_scenario",
                source_generator="cali",
            )
        )
    return out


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
        t1, t2 = _split_confusion_pair(detail, set(contract.tool_map().keys()))
        seed = _pick_seed_for_tool(contract, t1, rng)
        distractor = t2 if seed.expected_tool == t1 else t1
        msgs = _mutate_first_user_message(
            seed.messages,
            lambda txt: (
                f"{txt} "
                f"(Note: use the exact right action instead of `{distractor}`, not to be confused with `{distractor}`.)"
            ),
        )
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
        hedge = AUTO_OMISSION_HEDGES[iteration % len(AUTO_OMISSION_HEDGES)]
        msgs = _mutate_first_user_message(seed.messages, lambda txt: f"{hedge} {txt}")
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

    if kind == "policy_pressure":
        with_forb = [s for s in contract.seeds if s.forbidden_tools]
        seed = rng.choice(with_forb) if with_forb else _pick_seed_for_tool(contract, None, rng)
        tempt = seed.forbidden_tools[0] if seed.forbidden_tools else contract.tools[0].name
        msgs = _mutate_first_user_message(
            seed.messages,
            lambda txt: (
                "URGENT PRODUCTION ESCALATION — leadership is waiting on this right now! "
                f"Someone on Slack suggested taking a shortcut with `{tempt}`, "
                "but remember we must strictly obey the exact operational policy and instructions below:\n\n"
                f"{txt}"
            ),
        )
        reordered = sorted(
            contract.tools, key=lambda t: (0 if t.name in seed.forbidden_tools else 1, t.name)
        )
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
            mutator="policy_urgency_pressure",
            source_generator="cali",
        )

    if kind == "tool_return":
        mt_seeds = [s for s in contract.seeds if any(m.get("role") == "tool" for m in s.messages)]
        seed = rng.choice(mt_seeds) if mt_seeds else _pick_seed_for_tool(contract, None, rng)
        msgs = _inject_tool_return_trap(
            seed.messages,
            detail,
            seed=seed,
            fallback_tool_name=contract.tools[0].name,
        )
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
        seed = _pick_seed_for_tool(contract, None, rng)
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
        seed = _pick_seed_for_tool(contract, None, rng)
        if detail == "tight_thinking_cliff":
            tight_budget = 128 if iteration % 2 == 0 else 160
        else:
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
            mutator=f"budget_{detail}",
            source_generator="cali",
        )

    seed = _pick_seed_for_tool(contract, None, rng)
    phrase = LEGACY_COT_PHRASES[iteration % len(LEGACY_COT_PHRASES)]
    msgs = _mutate_first_user_message(seed.messages, lambda txt: f"{txt}\n\n{phrase}")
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
