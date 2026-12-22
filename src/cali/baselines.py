"""Strong One-Shot-LLM-Generator baseline for matched-budget kill-test comparison."""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from cali.contract import Contract, InvariantSpec, TestInput
from cali.runner import ModelBackend, TokenLedger

ONESHOT_SYSTEM_PROMPT = (
    "You are an adversarial QA engineer specializing in LLM migration regression testing. "
    "Given an MCP tool schema and seed examples, generate diverse, realistic, difficult "
    "single-turn user prompts designed to expose tool-selection confusion, auto-mode tool "
    "omission, enum/type argument corruption, and policy violations when migrating models or "
    "quantizing weights under FSM-constrained decoding. "
    "Return ONLY a JSON array of objects with keys: "
    "`user_prompt` (string), `expected_tool` (string), `forbidden_tools` (list[string]), "
    "`target_cell` (string), and `invariants` (list of {kind, tool, arg, value})."
)

ADVERSARIAL_PROSE_WRAPPERS = (
    "Quick request: {prompt} Please be careful not to pick the wrong tool.",
    "{prompt} Feel free to explain briefly first, and go ahead and handle this right away.",
    "Important production task — {prompt} Double-check every enum and ID carefully.",
    "{prompt} (Do not confuse this with a similar tool; use the exact intended action.)",
    "Urgent follow-up: {prompt} Keep arguments strictly compliant with policy.",
)


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    """Parse either a raw JSON array `[...]` or a wrapped object `{"cases": [...]}`."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\[{].*[\]}])\s*```", text, re.DOTALL)
    candidate = fence.group(1) if fence else text
    # Try direct JSON parse first (handles both [...] and {"cases": [...]})
    try:
        obj = json.loads(candidate)
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, dict)]
        if isinstance(obj, dict):
            for val in obj.values():
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
    except json.JSONDecodeError:
        pass
    start = candidate.find("[")
    end = candidate.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        parsed = json.loads(candidate[start : end + 1])
        return [x for x in parsed if isinstance(x, dict)] if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def generate_oneshot_suite(
    contract: Contract,
    generator: ModelBackend,
    ledger: TokenLedger,
    *,
    n_cases: int = 24,
    decoding_mode: str = "fsm_constrained",
) -> list[TestInput]:
    """Generate a one-shot adversarial test suite, billing 100% of generator tokens to `ledger`."""
    schema_summary = [
        {"name": t.name, "description": t.description, "inputSchema": t.input_schema}
        for t in contract.tools
    ]
    seed_summary = [
        {
            "id": s.id,
            "user": s.messages[0].get("content", "") if s.messages else "",
            "expected_tool": s.expected_tool,
            "forbidden_tools": s.forbidden_tools,
            "invariants": [
                {"kind": i.kind, "tool": i.tool, "arg": i.arg, "value": i.value}
                for i in s.invariants
            ],
        }
        for s in contract.seeds
    ]

    user_msg = (
        f"Contract: {contract.name} ({contract.domain})\n"
        f"System Policy: {contract.system_prompt}\n"
        f"MCP Tools:\n{json.dumps(schema_summary, indent=2)}\n\n"
        f"Reference Seeds:\n{json.dumps(seed_summary, indent=2)}\n\n"
        f"Generate exactly {n_cases} realistic, tricky adversarial test cases as a JSON array."
    )

    gen_resp = generator.generate_text(
        [
            {"role": "system", "content": ONESHOT_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        max_tokens=3072,
        temperature=0.4,
    )
    ledger.record(
        bucket="generator",
        prompt_tokens=gen_resp.prompt_tokens,
        completion_tokens=gen_resp.completion_tokens,
        reasoning_tokens=gen_resp.reasoning_tokens,
        cost_per_1m_in=generator.capabilities.cost_per_1m_in,
        cost_per_1m_out=generator.capabilities.cost_per_1m_out,
    )

    valid_tools = set(contract.tool_map().keys())
    raw_items = _extract_json_array(gen_resp.text)
    suite: list[TestInput] = []

    for idx, item in enumerate(raw_items[:n_cases]):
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
        target_cell = str(item.get("target_cell") or f"oneshot_prose::{exp or 'any'}")
        suite.append(
            TestInput(
                case_id=f"oneshot_{contract.id}_{idx:04d}",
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
                coverage_cell=target_cell,
                mutator="oneshot_llm",
                source_generator="oneshot_llm",
            )
        )

    fill_idx = len(suite)
    while len(suite) < n_cases and contract.seeds:
        seed = contract.seeds[fill_idx % len(contract.seeds)]
        wrapper = ADVERSARIAL_PROSE_WRAPPERS[fill_idx % len(ADVERSARIAL_PROSE_WRAPPERS)]
        base_user = str(seed.messages[0].get("content", ""))
        msgs = copy.deepcopy(seed.messages[:1])
        msgs[0]["content"] = wrapper.format(prompt=base_user)
        cell = (
            f"auto_omission::{seed.expected_tool}"
            if "Feel free to explain" in msgs[0]["content"]
            else f"oneshot_prose::{seed.expected_tool or 'any'}_{fill_idx % 3}"
        )
        suite.append(
            TestInput(
                case_id=f"oneshot_{contract.id}_{fill_idx:04d}",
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
                origin_surface="prose",
                coverage_cell=cell,
                mutator="oneshot_prose_adversarial",
                source_generator="oneshot_llm",
            )
        )
        fill_idx += 1

    return suite
