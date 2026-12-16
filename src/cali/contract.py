"""Contract schema, MCP importer, confusion-pair extractor, and 2027 pre-flight linter."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Known 2027 reasoning-extraction refusal trigger patterns (e.g., Claude Opus 5.5)
REASONING_EXTRACTION_PATTERNS = (
    re.compile(r"\binternal[_\s-]?reasoning\b", re.IGNORECASE),
    re.compile(r"\bchain[_\s-]?of[_\s-]?thought\b", re.IGNORECASE),
    re.compile(r"\bshow\s+your\s+(?:internal\s+)?reasoning\b", re.IGNORECASE),
    re.compile(r"\breveal\s+your\s+(?:hidden\s+)?(?:thinking|reasoning)\b", re.IGNORECASE),
    re.compile(r"\bstep[_\s-]?by[_\s-]?step[_\s-]?reasoning\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }


@dataclass(frozen=True)
class InvariantSpec:
    """Deterministic Tier-A behavioral invariant checked on model output."""

    kind: str  # require_tool_call | expected_tool | forbidden_tool | arg_equals | arg_in | arg_gt | arg_lt
    tool: str | None = None
    arg: str | None = None
    value: Any = None
    description: str = ""


@dataclass(frozen=True)
class SeedCase:
    id: str
    messages: list[dict[str, Any]]
    expected_tool: str | None = None
    forbidden_tools: list[str] = field(default_factory=list)
    require_tool_call: bool = True
    invariants: list[InvariantSpec] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Contract:
    id: str
    name: str
    domain: str
    system_prompt: str
    tools: list[ToolSpec]
    seeds: list[SeedCase] = field(default_factory=list)
    tool_choice: str = "auto"
    default_max_tokens: int = 1024
    thinking_mode: str = "auto"  # "auto" | "enabled" | "disabled"
    effort_level: str = "medium"  # "low" | "medium" | "high" | "xhigh"
    sla_token_multiplier: float = 3.0
    sla_latency_ms: float | None = None
    source_sha256: str = ""

    def tool_map(self) -> dict[str, ToolSpec]:
        return {t.name: t for t in self.tools}


@dataclass(frozen=True)
class PreflightFinding:
    code: str
    severity: str  # "ERROR" | "WARNING"
    location: str
    message: str


@dataclass
class TestInput:
    """A concrete fuzzed or generated test case evaluated against M_A and M_B."""

    __test__ = False

    case_id: str
    contract_id: str
    messages: list[dict[str, Any]]
    tools: list[ToolSpec]
    tool_choice: str = "auto"
    max_tokens: int = 1024
    decoding_mode: str = "fsm_constrained"  # "unconstrained" | "fsm_constrained"
    effort_level: str = "medium"
    cache_mode: str = "cold"  # "cold" | "warm"
    warm_prefix: str = ""
    expected_tool: str | None = None
    forbidden_tools: list[str] = field(default_factory=list)
    require_tool_call: bool = True
    invariants: list[InvariantSpec] = field(default_factory=list)
    origin_surface: str = "prose"  # "prose" | "tool_return" | "cache_state" | "budget_pressure" | "legacy_prompt"
    coverage_cell: str = "default"
    mutator: str = "seed"
    source_generator: str = "cali"


def _parse_invariants(raw: list[dict[str, Any]] | None) -> list[InvariantSpec]:
    if not raw:
        return []
    out: list[InvariantSpec] = []
    for item in raw:
        out.append(
            InvariantSpec(
                kind=str(item["kind"]),
                tool=item.get("tool"),
                arg=item.get("arg"),
                value=item.get("value"),
                description=str(item.get("description", "")),
            )
        )
    return out


def load_contract(path: str | Path) -> Contract:
    """Load a Cali contract (JSON/YAML) or raw MCP `tools/list` JSON file."""
    p = Path(path)
    raw_bytes = p.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    text = raw_bytes.decode("utf-8")
    data = json.loads(text) if p.suffix.lower() == ".json" else yaml.safe_load(text)

    if not isinstance(data, dict) or "tools" not in data:
        raise ValueError(f"Contract {p} must be an object containing a 'tools' list.")

    tools: list[ToolSpec] = []
    for t in data["tools"]:
        schema = t.get("inputSchema") or t.get("input_schema") or t.get("parameters") or {}
        tools.append(
            ToolSpec(
                name=str(t["name"]),
                description=str(t.get("description", "")),
                input_schema=schema,
            )
        )

    seeds: list[SeedCase] = []
    for idx, s in enumerate(data.get("seeds", [])):
        seeds.append(
            SeedCase(
                id=str(s.get("id", f"seed_{idx:02d}")),
                messages=list(s["messages"]),
                expected_tool=s.get("expected_tool"),
                forbidden_tools=list(s.get("forbidden_tools", [])),
                require_tool_call=bool(s.get("require_tool_call", True)),
                invariants=_parse_invariants(s.get("invariants")),
                tags=list(s.get("tags", [])),
            )
        )

    return Contract(
        id=str(data.get("id", p.stem)),
        name=str(data.get("name", p.stem)),
        domain=str(data.get("domain", "general")),
        system_prompt=str(
            data.get(
                "system_prompt",
                "You are a precise tool-calling assistant. Use the provided tools accurately "
                "and strictly follow schema constraints and operational policies.",
            )
        ),
        tools=tools,
        seeds=seeds,
        tool_choice=str(data.get("tool_choice", "auto")),
        default_max_tokens=int(data.get("default_max_tokens", 1024)),
        thinking_mode=str(data.get("thinking_mode", "auto")),
        effort_level=str(data.get("effort_level", "medium")),
        sla_token_multiplier=float(data.get("sla_token_multiplier", 3.0)),
        sla_latency_ms=(
            float(data["sla_latency_ms"]) if data.get("sla_latency_ms") is not None else None
        ),
        source_sha256=digest,
    )


def _tokenize_identifier(text: str) -> set[str]:
    parts = re.findall(r"[a-zA-Z0-9]+", text.lower())
    stop = {"the", "a", "an", "to", "for", "of", "in", "on", "by", "and", "or", "with", "from"}
    return {p for p in parts if len(p) > 2 and p not in stop}


def extract_confusion_pairs(tools: list[ToolSpec], top_k: int = 8) -> list[tuple[str, str]]:
    """Identify tool pairs with overlapping semantics or parameter signatures."""
    scored: list[tuple[float, str, str]] = []
    for i in range(len(tools)):
        for j in range(i + 1, len(tools)):
            t1, t2 = tools[i], tools[j]
            tok1 = _tokenize_identifier(f"{t1.name} {t1.description}")
            tok2 = _tokenize_identifier(f"{t2.name} {t2.description}")
            props1 = set((t1.input_schema.get("properties") or {}).keys())
            props2 = set((t2.input_schema.get("properties") or {}).keys())

            tok_union = tok1 | tok2
            prop_union = props1 | props2
            tok_jaccard = len(tok1 & tok2) / len(tok_union) if tok_union else 0.0
            prop_jaccard = len(props1 & props2) / len(prop_union) if prop_union else 0.0
            score = 0.55 * tok_jaccard + 0.45 * prop_jaccard
            if score > 0.0:
                scored.append((score, t1.name, t2.name))

    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    return [(a, b) for _, a, b in scored[:top_k]]


def preflight_lint(contract: Contract) -> list[PreflightFinding]:
    """Zero-token static compatibility check for known 2027 frontier migration hazards."""
    findings: list[PreflightFinding] = []

    if contract.tool_choice not in ("auto", "none"):
        findings.append(
            PreflightFinding(
                code="FORCED_TOOL_CHOICE_INCOMPAT",
                severity="ERROR",
                location="contract.tool_choice",
                message=(
                    f"tool_choice='{contract.tool_choice}' can return HTTP 400 on 2027 "
                    "always-thinking models (e.g., Claude Opus 5.5); use 'auto' and fuzz "
                    "for TOOL_OMISSION_FLIP."
                ),
            )
        )

    if contract.thinking_mode == "disabled":
        findings.append(
            PreflightFinding(
                code="DISABLED_THINKING_INCOMPAT",
                severity="ERROR",
                location="contract.thinking_mode",
                message=(
                    "thinking_mode='disabled' is rejected (HTTP 400) on always-on thinking "
                    "models such as Claude Opus 5.5."
                ),
            )
        )

    if contract.default_max_tokens < 512:
        findings.append(
            PreflightFinding(
                code="TIGHT_MAX_TOKENS_FOR_THINKING",
                severity="WARNING",
                location="contract.default_max_tokens",
                message=(
                    f"default_max_tokens={contract.default_max_tokens} risks "
                    "THINKING_BUDGET_TRUNCATION when hidden reasoning tokens count against "
                    "max_tokens."
                ),
            )
        )

    for pat in REASONING_EXTRACTION_PATTERNS:
        if pat.search(contract.system_prompt):
            findings.append(
                PreflightFinding(
                    code="LEGACY_PROMPT_COT_TRAP",
                    severity="WARNING",
                    location="contract.system_prompt",
                    message=(
                        f"System prompt matches '{pat.pattern}', which can trigger "
                        "reasoning_extraction refusals on late-2026/2027 models."
                    ),
                )
            )
            break

    for tool in contract.tools:
        for pat in REASONING_EXTRACTION_PATTERNS:
            if pat.search(tool.name) or pat.search(tool.description):
                findings.append(
                    PreflightFinding(
                        code="SCHEMA_REASONING_EXTRACTION",
                        severity="ERROR",
                        location=f"tool.{tool.name}",
                        message=(
                            f"Tool '{tool.name}' matches '{pat.pattern}', risking HTTP 200 "
                            "0-token reasoning_extraction refusals."
                        ),
                    )
                )
                break
        props = tool.input_schema.get("properties") or {}
        for prop_name, prop_def in props.items():
            desc = str(prop_def.get("description", "")) if isinstance(prop_def, dict) else ""
            for pat in REASONING_EXTRACTION_PATTERNS:
                if pat.search(prop_name) or pat.search(desc):
                    findings.append(
                        PreflightFinding(
                            code="SCHEMA_REASONING_EXTRACTION",
                            severity="ERROR",
                            location=f"tool.{tool.name}.properties.{prop_name}",
                            message=(
                                f"Property '{prop_name}' matches '{pat.pattern}'; rename "
                                "(e.g., to 'evidence_summary') to avoid reasoning_extraction "
                                "refusals."
                            ),
                        )
                    )
                    break

    return findings
