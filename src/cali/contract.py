"""Contract schema, MCP/OpenAPI/trace importers, confusion-pair extractor, and 2027 pre-flight linter."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "domain": self.domain,
            "tool_choice": self.tool_choice,
            "default_max_tokens": self.default_max_tokens,
            "thinking_mode": self.thinking_mode,
            "effort_level": self.effort_level,
            "sla_token_multiplier": self.sla_token_multiplier,
            "sla_latency_ms": self.sla_latency_ms,
            "system_prompt": self.system_prompt,
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": t.input_schema,
                }
                for t in self.tools
            ],
            "seeds": [
                {
                    "id": s.id,
                    "messages": s.messages,
                    "expected_tool": s.expected_tool,
                    "forbidden_tools": list(s.forbidden_tools),
                    "require_tool_call": s.require_tool_call,
                    "invariants": [
                        {
                            "kind": inv.kind,
                            "tool": inv.tool,
                            "arg": inv.arg,
                            "value": inv.value,
                            "description": inv.description,
                        }
                        for inv in s.invariants
                    ],
                    "tags": list(s.tags),
                }
                for s in self.seeds
            ],
        }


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
    origin_surface: str = "prose"  # prose | tool_return | cache_state | budget_pressure | legacy_prompt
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


def save_contract(contract: Contract, path: str | Path) -> Path:
    """Atomically serialize a Contract to YAML or JSON based on extension."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = contract.to_dict()
    if out.suffix.lower() == ".json":
        text = json.dumps(payload, indent=2) + "\n"
    else:
        text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=out.parent,
            prefix=f".{out.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            fh.write(text)
            fh.flush()
        os.replace(tmp_path, out)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return out


def load_contract(path: str | Path) -> Contract:
    """Load a Cali contract (YAML/JSON) or raw MCP `tools/list` JSON file."""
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


def import_from_mcp(path: str | Path, *, contract_id: str | None = None) -> Contract:
    """Import a raw MCP `tools/list` JSON response (`{"tools": [...]}`) into a Contract."""
    c = load_contract(path)
    if contract_id:
        return Contract(**{**c.__dict__, "id": contract_id, "name": contract_id})
    return c


def import_from_openapi(path: str | Path, *, contract_id: str | None = None) -> Contract:
    """Convert an OpenAPI 3.x YAML/JSON spec into a Cali tool-calling Contract."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8")
    spec = json.loads(raw) if p.suffix.lower() == ".json" else yaml.safe_load(raw)
    if not isinstance(spec, dict) or "paths" not in spec:
        raise ValueError(f"OpenAPI spec {p} must contain a top-level 'paths' object.")

    info = spec.get("info") or {}
    cid = contract_id or re.sub(r"[^a-zA-Z0-9_]+", "_", str(info.get("title") or p.stem)).lower().strip("_")
    tools: list[ToolSpec] = []
    http_methods = {"get", "post", "put", "patch", "delete"}

    for route, ops in (spec.get("paths") or {}).items():
        if not isinstance(ops, dict):
            continue
        for method, op in ops.items():
            if method.lower() not in http_methods or not isinstance(op, dict):
                continue
            op_id = op.get("operationId") or f"{method.lower()}_{re.sub(r'[^a-zA-Z0-9]+', '_', route).strip('_')}"
            desc = str(op.get("summary") or op.get("description") or f"{method.upper()} {route}")
            props: dict[str, Any] = {}
            required: list[str] = []

            for param in op.get("parameters") or []:
                if not isinstance(param, dict) or "name" not in param:
                    continue
                pname = str(param["name"])
                pschema = dict(param.get("schema") or {"type": "string"})
                if param.get("description"):
                    pschema["description"] = str(param["description"])
                props[pname] = pschema
                if param.get("required"):
                    required.append(pname)

            req_body = op.get("requestBody") or {}
            json_content = ((req_body.get("content") or {}).get("application/json") or {}).get("schema") or {}
            if isinstance(json_content, dict) and isinstance(json_content.get("properties"), dict):
                for bname, bdef in json_content["properties"].items():
                    props[str(bname)] = dict(bdef) if isinstance(bdef, dict) else {"type": "string"}
                for breq in json_content.get("required") or []:
                    if str(breq) not in required:
                        required.append(str(breq))

            tools.append(
                ToolSpec(
                    name=str(op_id),
                    description=desc,
                    input_schema={
                        "type": "object",
                        "additionalProperties": False,
                        "required": required,
                        "properties": props,
                    },
                )
            )

    if not tools:
        raise ValueError(f"No operations found in OpenAPI spec {p}.")

    return Contract(
        id=cid or p.stem,
        name=str(info.get("title") or p.stem),
        domain="openapi",
        system_prompt=(
            f"You are an API operations assistant for {info.get('title', p.stem)}. "
            "Select the exact API tool matching the user's intent and supply valid typed parameters."
        ),
        tools=tools,
        seeds=[],
    )


def import_from_traces(
    path: str | Path,
    *,
    base_contract: Contract | None = None,
    contract_id: str | None = None,
    max_seeds: int = 30,
) -> Contract:
    """Import real staging/production traces (JSONL with messages/tools/expected_tool) into a Contract."""
    p = Path(path)
    lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    tools_by_name: dict[str, ToolSpec] = (
        {t.name: t for t in base_contract.tools} if base_contract else {}
    )
    seeds: list[SeedCase] = list(base_contract.seeds) if base_contract else []
    system_prompt = base_contract.system_prompt if base_contract else ""

    for idx, line in enumerate(lines):
        if len(seeds) >= max_seeds:
            break
        rec = json.loads(line)
        for raw_t in rec.get("tools") or []:
            fn = raw_t.get("function") if isinstance(raw_t, dict) and "function" in raw_t else raw_t
            if isinstance(fn, dict) and fn.get("name"):
                tname = str(fn["name"])
                if tname not in tools_by_name:
                    tools_by_name[tname] = ToolSpec(
                        name=tname,
                        description=str(fn.get("description", "")),
                        input_schema=fn.get("parameters") or fn.get("inputSchema") or {"type": "object"},
                    )
        msgs = list(rec.get("messages") or [])
        non_sys = []
        for m in msgs:
            if m.get("role") == "system":
                if not system_prompt:
                    system_prompt = str(m.get("content", ""))
            else:
                non_sys.append(m)
        if not non_sys:
            continue
        exp_tool = rec.get("expected_tool")
        if not exp_tool and rec.get("tool_calls"):
            first_tc = rec["tool_calls"][0]
            exp_tool = (first_tc.get("function") or {}).get("name") or first_tc.get("name")
        seeds.append(
            SeedCase(
                id=str(rec.get("id", f"trace_{idx:03d}")),
                messages=non_sys,
                expected_tool=str(exp_tool) if exp_tool else None,
                require_tool_call=bool(exp_tool),
                tags=["trace_imported"],
            )
        )

    if not tools_by_name:
        raise ValueError(f"No tool definitions found in {p} (pass --base-contract if traces omit tools).")

    cid = contract_id or (base_contract.id if base_contract else p.stem)
    return Contract(
        id=cid,
        name=base_contract.name if base_contract else cid,
        domain=base_contract.domain if base_contract else "trace_grounded",
        system_prompt=system_prompt
        or "You are a precise tool-calling assistant. Follow all schema constraints and operational policies.",
        tools=list(tools_by_name.values()),
        seeds=seeds,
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
                    "always-thinking models (e.g., Claude Opus 5.5); use 'auto' and audit "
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
