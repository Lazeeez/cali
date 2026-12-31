"""Capability-driven OpenAI (/v1/responses + /v1/chat/completions) runner, ledger, and synthetic backend."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol, Self
from urllib.parse import urlparse

import httpx

from cali.contract import Contract, TestInput
from cali.oracle import ModelResponse, ToolCall, check_contract_compliance

_PAIR_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cali-pair")
_FATAL_QUOTA_MARKERS = (
    "insufficient_quota",
    "no credits remaining",
    "configured spend limit",
    "billing_hard_limit_reached",
    "invalid_api_key",
)


def is_fatal_quota_error(err: str) -> bool:
    """Return True if an API error reflects exhausted credits, spend cap, or invalid auth."""
    low = (err or "").lower()
    return any(tok in low for tok in _FATAL_QUOTA_MARKERS)


@dataclass
class TokenLedger:
    """Strict total-token and dollar spend ledger shared across discovery, generation & confirm."""

    max_tokens: int = 100_000
    max_usd: float = 10.0
    generator_tokens: int = 0
    discovery_tokens: int = 0
    confirmation_tokens: int = 0
    shrink_tokens: int = 0
    usd_spend: float = 0.0
    calls: int = 0

    @property
    def total_tokens(self) -> int:
        return (
            self.generator_tokens
            + self.discovery_tokens
            + self.confirmation_tokens
            + self.shrink_tokens
        )

    @property
    def remaining_tokens(self) -> int:
        return max(0, self.max_tokens - self.total_tokens)

    def exhausted(self) -> bool:
        return self.total_tokens >= self.max_tokens or self.usd_spend >= self.max_usd

    def record(
        self,
        *,
        bucket: str,
        prompt_tokens: int,
        completion_tokens: int,
        reasoning_tokens: int = 0,
        cost_per_1m_in: float = 0.0,
        cost_per_1m_out: float = 0.0,
    ) -> None:
        out_toks = completion_tokens + reasoning_tokens
        total = prompt_tokens + out_toks
        if bucket == "generator":
            self.generator_tokens += total
        elif bucket == "discovery":
            self.discovery_tokens += total
        elif bucket == "confirmation":
            self.confirmation_tokens += total
        elif bucket == "shrink":
            self.shrink_tokens += total
        else:
            raise ValueError(f"Unknown ledger bucket: {bucket}")
        self.usd_spend += (prompt_tokens / 1_000_000.0) * cost_per_1m_in + (
            out_toks / 1_000_000.0
        ) * cost_per_1m_out
        self.calls += 1


@dataclass(frozen=True)
class AdapterCapabilities:
    supports_fsm_strict: bool = True
    strict_schema_normalize: bool = False
    use_responses_api: bool = False
    use_max_completion_tokens: bool = False
    supports_temperature: bool = True
    supports_effort: bool = False
    effort_override: str | None = None
    supports_cache_nonce: bool = True
    cost_per_1m_in: float = 0.0
    cost_per_1m_out: float = 0.0
    pricing_known: bool = True


# Multi-provider endpoint & API-key environment variable registry (20 providers)
PROVIDER_ENDPOINTS: dict[str, tuple[str, str]] = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "deepseek": ("https://api.deepseek.com/v1", "DEEPSEEK_API_KEY"),
    "qwen": ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY"),
    "moonshot": ("https://api.moonshot.ai/v1", "MOONSHOT_API_KEY"),
    "zai": ("https://api.z.ai/api/paas/v4", "ZAI_API_KEY"),
    "minimax": ("https://api.minimax.io/v1", "MINIMAX_API_KEY"),
    "cohere": ("https://api.cohere.ai/compatibility/v1", "COHERE_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "fireworks": ("https://api.fireworks.ai/inference/v1", "FIREWORKS_API_KEY"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "together": ("https://api.together.xyz/v1", "TOGETHER_API_KEY"),
    "vllm": ("http://127.0.0.1:8000/v1", "VLLM_API_KEY"),
    "ollama": ("http://127.0.0.1:11434/v1", "OLLAMA_API_KEY"),
    "llamacpp": ("http://127.0.0.1:8080/v1", "LLAMACPP_API_KEY"),
    "sglang": ("http://127.0.0.1:30000/v1", "SGLANG_API_KEY"),
}

_QUANT_TAG_PATTERNS: tuple[tuple[str, str], ...] = (
    ("q4_k_m", "q4_k_m"),
    ("q4_k_s", "q4_k_s"),
    ("q5_k_m", "q5_k_m"),
    ("q6_k", "q6_k"),
    ("q8_0", "q8_0"),
    ("iq4_xs", "iq4_xs"),
    ("int4", "int4"),
    ("int8", "int8"),
    ("fp8", "fp8"),
    ("awq", "awq"),
    ("gptq", "gptq"),
    ("gguf", "gguf"),
)


def parse_quant_tag(model_name: str) -> str | None:
    """Detect a canonical quantization tag from a local/quantized model identifier."""
    low = model_name.lower()
    for needle, tag in _QUANT_TAG_PATTERNS:
        if needle in low:
            return tag
    return None

# Reference USD / 1M token rate cards aligned with Artificial Analysis (14 labs, 65+ models).
MODEL_RATE_CARD_USD: dict[str, tuple[float, float]] = {
    # OpenAI (GPT-6 / GPT-5 / GPT-4 / o-series)
    "gpt-6.3-astra": (8.00, 40.00),
    "gpt-6.2-astra": (8.00, 40.00),
    "gpt-6-astra": (8.00, 40.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-sol": (2.00, 10.00),
    "gpt-6-sol": (2.00, 10.00),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-sol": (2.00, 10.00),
    "gpt-5.6-terra": (1.00, 5.00),
    "gpt-5.6-luna": (0.10, 0.50),
    "gpt-5.5-pro": (8.00, 40.00),
    "gpt-5.5": (2.00, 10.00),
    "gpt-5.4-pro": (8.00, 40.00),
    "gpt-5.4-mini": (0.40, 1.60),
    "gpt-5.4-nano": (0.10, 0.40),
    "gpt-5.4": (2.00, 10.00),
    "gpt-5.3-codex": (2.00, 10.00),
    "gpt-5.2-pro": (8.00, 40.00),
    "gpt-5.2": (2.00, 10.00),
    "gpt-5.1": (2.00, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "o4-mini": (1.10, 4.40),
    "o3": (2.00, 8.00),
    # Anthropic Claude (Opus 5.6 / 5.5, Fable 5.2, Sonnet 5.5, Haiku 5.5 + 4.x / 3.x legacy)
    "claude-fable-5-2": (8.00, 40.00),
    "claude-fable-5-1": (8.00, 40.00),
    "claude-mythos-5-2": (8.00, 40.00),
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5": (4.00, 20.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-opus-4-5": (5.00, 25.00),
    "claude-opus-4": (15.00, 75.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-3-7-sonnet": (3.00, 15.00),
    "claude-3-5-sonnet": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-3-5-haiku": (0.80, 4.00),
    # Google DeepMind Gemini (4 Carbon/Neon/Helium + 3.8/3.6/3.5 + 2.x legacy)
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-4-argon": (4.00, 20.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.30, 2.50),
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-pro": (2.00, 12.00),
    "gemini-3-pro": (1.25, 10.00),
    "gemini-3-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.0-flash": (0.10, 0.40),
    # xAI Grok
    "grok-4.7": (2.00, 6.00),
    "grok-4.20": (2.00, 6.00),
    "grok-4": (3.00, 15.00),
    "grok-3-mini": (0.30, 0.50),
    # DeepSeek (V4 / V4.1-Flash / R1 / V3)
    "deepseek-v4-pro": (0.55, 2.19),
    "deepseek-v4.1-flash": (0.14, 0.28),
    "deepseek-flash": (0.14, 0.28),
    "deepseek-reasoner": (0.55, 2.19),
    "deepseek-r1": (0.55, 2.19),
    "deepseek-chat": (0.27, 1.10),
    "deepseek-v3": (0.27, 1.10),
    # Meta (Muse Ember / Llama 4 / Llama 3)
    "muse-ember-1.1": (0.07, 0.35),
    "muse-ember": (0.07, 0.35),
    "llama-4-maverick": (0.20, 0.60),
    "llama-4-scout": (0.11, 0.34),
    "llama-3.3-70b": (0.59, 0.79),
    "llama-3.1-8b": (0.05, 0.08),
    # Mistral AI (Large 4 / Small 4 / 5 Flash / Ministral 3 / Codestral)
    "mistral-large-4": (0.70, 2.10),
    "mistral-large": (2.00, 6.00),
    "mistral-small-4": (0.15, 0.45),
    "mistral-5-flash": (0.10, 0.30),
    "mistral-5-nano": (0.04, 0.12),
    "ministral-3": (0.04, 0.10),
    "codestral": (0.30, 0.90),
    # Alibaba Qwen (Qwen4 / Qwen3)
    "qwen4-max": (1.50, 4.50),
    "qwen4-flash": (0.15, 0.45),
    "qwen4-35b": (0.15, 0.45),
    "qwen3.7-plus": (0.40, 1.20),
    "qwen3.6-plus": (0.40, 1.20),
    "qwen3-32b": (0.20, 0.60),
    "qwen3-14b": (0.10, 0.30),
    # Z.ai / Zhipu GLM
    "glm-5.4": (1.40, 5.08),
    "glm-5.3": (1.20, 4.00),
    "glm-5-flash": (0.05, 0.20),
    "glm-flash": (0.05, 0.20),
    # Moonshot AI (Kimi)
    "kimi-k3.1-pro": (0.23, 8.00),
    "kimi-k3": (0.20, 2.50),
    # MiniMax
    "minimax-m4": (1.20, 3.10),
    "minimax-m3.1-flash": (0.30, 1.20),
    "minimax-m3": (0.50, 1.50),
    # NVIDIA Nemotron
    "nemotron-3-ultra": (0.30, 0.90),
    "nemotron-3-super": (0.15, 0.45),
    "nemotron-3.5-lightning": (0.03, 0.15),
    "nemotron-3-nano": (0.02, 0.08),
    # Cohere Command A
    "command-a-plus": (0.15, 0.60),
    "command-a+": (0.15, 0.60),
    "command-a": (0.15, 0.60),
    # Amazon Nova
    "nova-pro": (0.80, 3.20),
    "nova-2-lite": (0.30, 1.20),
    "nova-lite": (0.06, 0.24),
    "nova-micro": (0.035, 0.14),
}


def _parse_retry_after(header_val: str | None, *, cap_s: float = 30.0) -> float:
    """Parse numeric or HTTP-date Retry-After header, clamped to [0, cap_s]."""
    if not header_val:
        return 0.0
    raw = header_val.strip()
    if not raw:
        return 0.0
    try:
        secs = float(raw)
        if math.isfinite(secs):
            return min(cap_s, max(0.0, secs))
        return 0.0
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt - datetime.now(UTC)).total_seconds()
        return min(cap_s, max(0.0, delta))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def lookup_model_pricing(model: str) -> tuple[float, float]:
    """Return (cost_per_1m_in, cost_per_1m_out) for known commercial models, else (0.0, 0.0)."""
    norm = model.lower().strip().rsplit("/", 1)[-1]
    norm_hyphen = norm.replace(".", "-")
    for prefix in sorted(MODEL_RATE_CARD_USD.keys(), key=len, reverse=True):
        if norm.startswith(prefix) or norm_hyphen.startswith(prefix):
            return MODEL_RATE_CARD_USD[prefix]
    return (0.0, 0.0)


def parse_provider_models_payload(data: Any) -> list[str]:
    """Extract sorted model IDs from OpenAI/Anthropic `/models` or Ollama `/api/tags` JSON."""
    if not isinstance(data, dict):
        return []
    raw_items = data.get("data") or data.get("models") or []
    ids: list[str] = []
    for item in raw_items:
        if isinstance(item, dict):
            mid = item.get("id") or item.get("name") or item.get("model")
            if isinstance(mid, str) and mid.strip():
                ids.append(mid.strip().removeprefix("models/"))
    return sorted(set(ids))


def list_provider_models(
    provider: str,
    *,
    base_url: str = "",
    api_key: str = "",
    timeout_s: float = 15.0,
) -> list[str]:
    """Query a provider's live `/models` endpoint and return currently active model IDs."""
    prov = provider.strip().lower()
    default_url, _ = PROVIDER_ENDPOINTS.get(prov, ("https://api.openai.com/v1", "OPENAI_API_KEY"))
    eff_url = (base_url.strip() or default_url).rstrip("/")
    headers: dict[str, str] = {"Accept": "application/json"}
    if prov == "anthropic" or "api.anthropic.com" in eff_url.lower():
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    elif api_key and api_key != "EMPTY":
        headers["Authorization"] = f"Bearer {api_key}"

    with httpx.Client(base_url=eff_url, headers=headers, timeout=timeout_s) as client:
        resp = client.get("/models")
        resp.raise_for_status()
        return parse_provider_models_payload(resp.json())


def parse_provider_model_spec(
    spec: str, default_provider: str = "openai"
) -> tuple[str, str, str | None]:
    """Parse `[provider:]model[@effort]` (e.g. `anthropic:claude-sonnet-4-6@high`, `ollama:qwen3:14b`)."""
    raw = spec.strip()
    effort: str | None = None
    if "@" in raw:
        raw, eff_part = raw.rsplit("@", 1)
        effort = eff_part.strip() or None

    provider = default_provider.strip().lower() or "openai"
    model = raw.strip()
    if ":" in raw:
        maybe_prov, rest = raw.split(":", 1)
        if maybe_prov.strip().lower() in PROVIDER_ENDPOINTS:
            provider = maybe_prov.strip().lower()
            model = rest.strip()
    return provider, model, effort


def capabilities_for_endpoint(
    base_url: str,
    model: str,
    *,
    supports_fsm_strict: bool = True,
    effort_override: str | None = None,
    cost_in_override: float | None = None,
    cost_out_override: float | None = None,
) -> AdapterCapabilities:
    """Infer safe wire-protocol capability flags & pricing across OpenAI, Anthropic, Gemini, and open hosts."""
    low_url = base_url.lower()
    is_openai_host = "api.openai.com" in low_url
    is_third_party_compat = any(
        host in low_url
        for host in (
            "generativelanguage.googleapis.com",
            "api.x.ai",
            "api.mistral.ai",
            "dashscope",
            "api.moonshot.ai",
            "api.z.ai",
            "bigmodel.cn",
            "api.minimax.io",
            "api.cohere.ai",
            "api.fireworks.ai",
            "api.cerebras.ai",
            "api.groq.com",
            "api.deepseek.com",
            "openrouter.ai",
            "api.together.xyz",
            ":11434",
        )
    )
    norm = model.lower().strip().rsplit("/", 1)[-1]
    is_reasoning_gen = norm.startswith(("gpt-5", "gpt-6", "gpt-7", "o1", "o3", "o4"))
    is_local_host = urlparse(base_url).hostname in {"127.0.0.1", "localhost", "::1"}

    in_rate, out_rate = (0.0, 0.0) if is_local_host else lookup_model_pricing(model)
    priced = is_local_host or (in_rate, out_rate) != (0.0, 0.0)
    if cost_in_override is not None:
        in_rate = cost_in_override
    if cost_out_override is not None:
        out_rate = cost_out_override

    return AdapterCapabilities(
        supports_fsm_strict=supports_fsm_strict and (not is_third_party_compat),
        strict_schema_normalize=is_openai_host,
        use_responses_api=is_openai_host and is_reasoning_gen,
        use_max_completion_tokens=is_openai_host or (not is_third_party_compat and is_reasoning_gen),
        supports_temperature=not (is_openai_host and is_reasoning_gen),
        supports_effort=bool(effort_override),
        effort_override=effort_override,
        supports_cache_nonce=True,
        cost_per_1m_in=in_rate,
        cost_per_1m_out=out_rate,
        pricing_known=priced or (cost_in_override is not None and cost_out_override is not None),
    )


def _has_lookaround_regex(pattern: str) -> bool:
    return any(tok in pattern for tok in ("(?!", "(?=", "(?<!", "(?<="))


def normalize_openai_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Normalize a JSON schema to satisfy OpenAI strict:true function-calling rules."""
    out = copy.deepcopy(schema)
    if isinstance(out.get("pattern"), str) and _has_lookaround_regex(out["pattern"]):
        out.pop("pattern", None)

    if isinstance(out.get("items"), dict):
        out["items"] = normalize_openai_strict_schema(out["items"])
    elif isinstance(out.get("items"), list):
        out["items"] = [
            normalize_openai_strict_schema(x) if isinstance(x, dict) else x for x in out["items"]
        ]

    for branch_key in ("anyOf", "oneOf", "allOf"):
        if isinstance(out.get(branch_key), list):
            out[branch_key] = [
                normalize_openai_strict_schema(x) if isinstance(x, dict) else x
                for x in out[branch_key]
            ]

    for defs_key in ("$defs", "definitions"):
        if isinstance(out.get(defs_key), dict):
            out[defs_key] = {
                dk: (normalize_openai_strict_schema(dv) if isinstance(dv, dict) else dv)
                for dk, dv in out[defs_key].items()
            }

    is_object = out.get("type") == "object" or (
        isinstance(out.get("type"), list) and "object" in out["type"]
    )
    if not is_object:
        return out

    out["additionalProperties"] = False
    props = out.get("properties")
    if not isinstance(props, dict):
        return out

    orig_required = set(out.get("required") or [])
    new_props: dict[str, Any] = {}
    for pname, pdef in props.items():
        if not isinstance(pdef, dict):
            new_props[pname] = pdef
            continue
        pnorm = normalize_openai_strict_schema(pdef)
        if pname not in orig_required:
            ptype = pnorm.get("type")
            if isinstance(ptype, str) and ptype != "null":
                pnorm["type"] = [ptype, "null"]
            elif isinstance(ptype, list) and "null" not in ptype:
                pnorm["type"] = [*ptype, "null"]
            if "enum" in pnorm and None not in pnorm["enum"]:
                pnorm["enum"] = [*pnorm["enum"], None]
        new_props[pname] = pnorm

    out["properties"] = new_props
    out["required"] = list(new_props.keys())
    return out


class ModelBackend(Protocol):
    name: str
    capabilities: AdapterCapabilities

    def invoke(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
        seed: int | None = None,
    ) -> ModelResponse: ...

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse: ...


def parse_responses_api_body(
    data: dict[str, Any], *, default_model: str, latency_ms: float = 0.0
) -> ModelResponse:
    """Parse an OpenAI `/v1/responses` JSON response into a unified ModelResponse."""
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    refusal_cat: str | None = None

    for item in data.get("output") or []:
        itype = item.get("type")
        if itype == "function_call":
            name = str(item.get("name", ""))
            raw_args = item.get("arguments", "{}")
            raw_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args)
            try:
                args_obj = json.loads(raw_str) if raw_str.strip() else {}
                if isinstance(args_obj, dict):
                    tool_calls.append(ToolCall(name=name, arguments=args_obj, raw_arguments=raw_str))
                else:
                    tool_calls.append(
                        ToolCall(
                            name=name,
                            arguments={},
                            raw_arguments=raw_str,
                            parse_error=f"Expected JSON object, got {type(args_obj).__name__}",
                        )
                    )
            except json.JSONDecodeError as exc:
                tool_calls.append(
                    ToolCall(name=name, arguments={}, raw_arguments=raw_str, parse_error=str(exc))
                )
        elif itype == "message":
            for part in item.get("content") or []:
                ptype = part.get("type")
                if ptype == "output_text" and part.get("text"):
                    text_parts.append(str(part["text"]))
                elif ptype == "refusal":
                    refusal_cat = str(part.get("refusal") or "policy_refusal")

    status = str(data.get("status") or "completed")
    inc_reason = str((data.get("incomplete_details") or {}).get("reason") or "")
    if refusal_cat:
        finish_reason = "refusal"
        stop_reason: str | None = "refusal"
    elif status == "incomplete" and "token" in inc_reason:
        finish_reason = "length"
        stop_reason = inc_reason
    elif tool_calls:
        finish_reason = "tool_calls"
        stop_reason = None
    else:
        finish_reason = "stop"
        stop_reason = None

    usage = data.get("usage") or {}
    out_details = usage.get("output_tokens_details") or {}
    reasoning_toks = int(out_details.get("reasoning_tokens", 0) or 0)
    raw_out = int(usage.get("output_tokens", 0) or 0)
    visible_out = max(0, raw_out - reasoning_toks)

    return ModelResponse(
        text="\n".join(text_parts),
        tool_calls=tool_calls,
        finish_reason=finish_reason,
        stop_reason=stop_reason,
        refusal_category=refusal_cat,
        prompt_tokens=int(usage.get("input_tokens", 0) or 0),
        completion_tokens=visible_out,
        reasoning_tokens=reasoning_toks,
        latency_ms=latency_ms,
        model_fingerprint=str(data.get("model") or default_model),
    )


def _parse_tool_calls(raw_calls: list[dict[str, Any]] | None) -> list[ToolCall]:
    if not raw_calls:
        return []
    parsed: list[ToolCall] = []
    for item in raw_calls:
        fn = item.get("function") or {}
        name = str(fn.get("name", ""))
        raw_args = fn.get("arguments", "{}")
        if isinstance(raw_args, dict):
            parsed.append(ToolCall(name=name, arguments=raw_args, raw_arguments=json.dumps(raw_args)))
            continue
        raw_str = str(raw_args)
        try:
            args_obj = json.loads(raw_str) if raw_str.strip() else {}
            if not isinstance(args_obj, dict):
                parsed.append(
                    ToolCall(
                        name=name,
                        arguments={},
                        raw_arguments=raw_str,
                        parse_error=f"Expected JSON object, got {type(args_obj).__name__}",
                    )
                )
            else:
                parsed.append(ToolCall(name=name, arguments=args_obj, raw_arguments=raw_str))
        except json.JSONDecodeError as exc:
            parsed.append(
                ToolCall(
                    name=name,
                    arguments={},
                    raw_arguments=raw_str,
                    parse_error=str(exc),
                )
            )
    return parsed


def _provider_json(response: httpx.Response) -> dict[str, Any]:
    """A completed generation may already be billed. Never retry a decode failure."""
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


class OpenAICompatBackend:
    """Thin OpenAI-compatible HTTP client for OpenAI, vLLM, SGLang, llama.cpp, and OpenRouter."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str = "EMPTY",
        capabilities: AdapterCapabilities | None = None,
        timeout_s: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        eff = capabilities.effort_override if capabilities else None
        self.name = f"{model}@{eff}" if eff else model
        self.api_key = api_key
        self.capabilities = capabilities or capabilities_for_endpoint(self.base_url, model)
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout_s,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _build_system_text(self, test_input: TestInput, system_prompt: str) -> str:
        sys_text = system_prompt
        if test_input.cache_mode == "warm" and test_input.warm_prefix:
            sys_text = f"{test_input.warm_prefix}\n\n{sys_text}"
        elif test_input.cache_mode == "cold" and self.capabilities.supports_cache_nonce:
            sys_text = f"[cali-cold-nonce:{uuid.uuid4().hex}]\n{sys_text}"
        return sys_text

    def _build_messages(self, test_input: TestInput, system_prompt: str) -> list[dict[str, Any]]:
        sys_text = self._build_system_text(test_input, system_prompt)
        return [{"role": "system", "content": sys_text}, *copy.deepcopy(test_input.messages)]

    @staticmethod
    def _messages_to_responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert chat-style multi-turn messages (including tool calls/outputs) to Responses API input."""
        items: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role")
            if role == "tool":
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(msg.get("tool_call_id", "call_0")),
                        "output": str(msg.get("content", "")),
                    }
                )
            elif role == "assistant" and msg.get("tool_calls"):
                if msg.get("content"):
                    items.append({"role": "assistant", "content": str(msg["content"])})
                for tc in msg["tool_calls"]:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments", "{}")
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": str(tc.get("id", "call_0")),
                            "name": str(fn.get("name", "")),
                            "arguments": args if isinstance(args, str) else json.dumps(args),
                        }
                    )
            else:
                items.append({"role": str(role or "user"), "content": str(msg.get("content", ""))})
        return items

    def invoke(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
        seed: int | None = None,
    ) -> ModelResponse:
        if self.capabilities.use_responses_api:
            return self._invoke_responses_api(test_input, system_prompt, temperature=temperature)

        tools_payload = []
        for t in test_input.tools:
            entry = t.to_openai_tool()
            if test_input.decoding_mode == "fsm_constrained" and self.capabilities.supports_fsm_strict:
                entry["function"]["strict"] = True
                if self.capabilities.strict_schema_normalize:
                    entry["function"]["parameters"] = normalize_openai_strict_schema(
                        entry["function"]["parameters"]
                    )
            tools_payload.append(entry)

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._build_messages(test_input, system_prompt),
            "tools": tools_payload,
            "tool_choice": test_input.tool_choice,
        }
        if self.capabilities.use_max_completion_tokens:
            payload["max_completion_tokens"] = test_input.max_tokens
        else:
            payload["max_tokens"] = test_input.max_tokens
        if self.capabilities.supports_temperature:
            payload["temperature"] = temperature
        if seed is not None:
            payload["seed"] = seed
        if self.capabilities.supports_effort:
            payload["reasoning_effort"] = self.capabilities.effort_override or test_input.effort_level

        return self._post_chat(payload)

    def _invoke_responses_api(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> ModelResponse:
        flat_tools: list[dict[str, Any]] = []
        for t in test_input.tools:
            params = copy.deepcopy(t.input_schema)
            strict = test_input.decoding_mode == "fsm_constrained" and self.capabilities.supports_fsm_strict
            if strict and self.capabilities.strict_schema_normalize:
                params = normalize_openai_strict_schema(params)
            tool_obj: dict[str, Any] = {
                "type": "function",
                "name": t.name,
                "description": t.description,
                "parameters": params,
            }
            if strict:
                tool_obj["strict"] = True
            flat_tools.append(tool_obj)

        payload: dict[str, Any] = {
            "model": self.model,
            "instructions": self._build_system_text(test_input, system_prompt),
            "input": self._messages_to_responses_input(test_input.messages),
            "tools": flat_tools,
            "tool_choice": test_input.tool_choice,
            "max_output_tokens": test_input.max_tokens,
            "store": False,
        }
        if self.capabilities.supports_temperature:
            payload["temperature"] = temperature
        if self.capabilities.supports_effort:
            payload["reasoning"] = {"effort": self.capabilities.effort_override or test_input.effort_level}

        return self._post_responses(payload)

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse:
        if self.capabilities.use_responses_api:
            sys_parts = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
            non_sys = [m for m in messages if m.get("role") != "system"]
            payload: dict[str, Any] = {
                "model": self.model,
                "input": self._messages_to_responses_input(non_sys),
                "max_output_tokens": max_tokens,
                "store": False,
            }
            if sys_parts:
                payload["instructions"] = "\n\n".join(sys_parts)
            return self._post_responses(payload)

        payload = {"model": self.model, "messages": messages}
        if self.capabilities.use_max_completion_tokens:
            payload["max_completion_tokens"] = max_tokens
        else:
            payload["max_tokens"] = max_tokens
        if self.capabilities.supports_temperature:
            payload["temperature"] = temperature
        return self._post_chat(payload)

    def _post_json_with_retries(
        self, path: str, payload: dict[str, Any], *, max_retries: int = 3
    ) -> tuple[dict[str, Any] | None, float, str | None]:
        last_err = ""
        latency_ms = 0.0
        for attempt in range(max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self._client.post(path, json=payload)
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                    if resp.status_code == 429 and is_fatal_quota_error(resp.text):
                        return None, latency_ms, f"HTTP 429: {resp.text.strip()[:800]}"
                    retry_after = _parse_retry_after(resp.headers.get("retry-after"))
                    time.sleep(max(retry_after, min(8.0, 1.5 * (2**attempt))))
                    continue
                if resp.status_code >= 400:
                    body = resp.text.strip()[:800]
                    return None, latency_ms, f"HTTP {resp.status_code}: {body}"
                try:
                    return _provider_json(resp), latency_ms, None
                except (ValueError, RecursionError):
                    return None, latency_ms, "Invalid JSON object in provider response"
            except Exception as exc:  # noqa: BLE001
                latency_ms = (time.perf_counter() - t0) * 1000.0
                last_err = str(exc)
                if attempt < max_retries:
                    time.sleep(min(8.0, 1.5 * (2**attempt)))
                    continue
                return None, latency_ms, last_err
        return None, latency_ms, last_err

    def _post_responses(self, payload: dict[str, Any]) -> ModelResponse:
        data, latency_ms, err = self._post_json_with_retries("/responses", payload)
        if err or data is None:
            return ModelResponse(finish_reason="error", error=err or "Empty response", latency_ms=latency_ms)
        try:
            if not isinstance(data.get("output"), list):
                raise ValueError("Missing output array")
            return parse_responses_api_body(data, default_model=self.model, latency_ms=latency_ms)
        except (TypeError, ValueError, AttributeError, KeyError, OverflowError):
            return ModelResponse(finish_reason="error", error="Invalid Responses API body", latency_ms=latency_ms)

    def _post_chat(self, payload: dict[str, Any], *, max_retries: int = 3) -> ModelResponse:
        data, latency_ms, err = self._post_json_with_retries(
            "/chat/completions", payload, max_retries=max_retries
        )
        if err or data is None:
            return ModelResponse(finish_reason="error", error=err or "Empty response", latency_ms=latency_ms)

        try:
            return self._parse_chat(data, latency_ms)
        except (TypeError, ValueError, AttributeError, KeyError, OverflowError):
            return ModelResponse(finish_reason="error", error="Invalid chat completion body", latency_ms=latency_ms)

    def _parse_chat(self, data: dict[str, Any], latency_ms: float) -> ModelResponse:
        choices = data.get("choices") or []
        if not choices:
            return ModelResponse(
                finish_reason="error",
                error="Empty choices array in completion response",
                latency_ms=latency_ms,
            )

        if not isinstance(choices, list) or not isinstance(choices[0].get("message"), dict):
            raise ValueError("Missing chat message")
        choice = choices[0]
        msg = choice["message"]
        usage = data.get("usage") or {}
        comp_details = usage.get("completion_tokens_details") or {}
        reasoning_toks = int(comp_details.get("reasoning_tokens", 0) or 0)
        raw_comp_toks = int(usage.get("completion_tokens", 0) or 0)
        visible_comp_toks = max(0, raw_comp_toks - reasoning_toks)
        finish_reason = str(choice.get("finish_reason") or "stop")
        refusal = msg.get("refusal")

        return ModelResponse(
            text=str(msg.get("content") or ""),
            tool_calls=_parse_tool_calls(msg.get("tool_calls")),
            finish_reason="refusal" if refusal else finish_reason,
            stop_reason="refusal" if refusal else choice.get("stop_reason"),
            refusal_category=str(refusal) if refusal else None,
            prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
            completion_tokens=visible_comp_toks,
            reasoning_tokens=reasoning_toks,
            latency_ms=latency_ms,
            model_fingerprint=f"{data.get('model', self.model)}::{data.get('system_fingerprint', '')}",
        )


class AnthropicBackend:
    """Native Anthropic Messages API (`/v1/messages`) backend with tool_use, thinking, and refusal support."""

    ANTHROPIC_VERSION = "2023-06-01"
    EFFORT_THINKING_BUDGETS = {"low": 1024, "medium": 2048, "high": 4096, "xhigh": 8192}

    def __init__(
        self,
        model: str,
        *,
        api_key: str,
        base_url: str = "https://api.anthropic.com/v1",
        capabilities: AdapterCapabilities | None = None,
        timeout_s: float = 90.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.capabilities = capabilities or capabilities_for_endpoint(
            self.base_url,
            model,
            supports_fsm_strict=False,
        )
        eff = self.capabilities.effort_override
        self.name = f"{model}@{eff}" if eff else model
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": self.ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            timeout=timeout_s,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _build_system_text(self, test_input: TestInput, system_prompt: str) -> str:
        sys_text = system_prompt
        if test_input.cache_mode == "warm" and test_input.warm_prefix:
            sys_text = f"{test_input.warm_prefix}\n\n{sys_text}"
        elif test_input.cache_mode == "cold" and self.capabilities.supports_cache_nonce:
            sys_text = f"[cali-cold-nonce:{uuid.uuid4().hex}]\n{sys_text}"
        return sys_text

    @staticmethod
    def _messages_to_anthropic(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert OpenAI-style multi-turn messages into Anthropic content-block turns."""
        out: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "system":
                continue
            if role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": str(msg.get("tool_call_id", "call_0")),
                    "content": str(msg.get("content", "")),
                }
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            elif role == "assistant" and msg.get("tool_calls"):
                blocks: list[dict[str, Any]] = []
                if msg.get("content"):
                    blocks.append({"type": "text", "text": str(msg["content"])})
                for tc in msg["tool_calls"]:
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments", "{}")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        except json.JSONDecodeError:
                            parsed_args = {}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        parsed_args = {}
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(tc.get("id", "call_0")),
                            "name": str(fn.get("name", "")),
                            "input": parsed_args,
                        }
                    )
                out.append({"role": "assistant", "content": blocks})
            else:
                target_role = "assistant" if role == "assistant" else "user"
                text_val = str(msg.get("content", ""))
                if out and out[-1]["role"] == target_role and isinstance(out[-1]["content"], str):
                    out[-1]["content"] = f"{out[-1]['content']}\n\n{text_val}"
                else:
                    out.append({"role": target_role, "content": text_val})
        return out

    @staticmethod
    def parse_messages_body(
        data: dict[str, Any], *, default_model: str, latency_ms: float
    ) -> ModelResponse:
        """Parse an Anthropic `/v1/messages` JSON response into `ModelResponse`."""
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        thinking_chars = 0

        for block in data.get("content") or []:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text_parts.append(str(block.get("text") or ""))
            elif btype == "thinking":
                thinking_chars += len(str(block.get("thinking") or ""))
            elif btype == "tool_use":
                raw_in = block.get("input")
                args = raw_in if isinstance(raw_in, dict) else {}
                tool_calls.append(ToolCall(name=str(block.get("name") or ""), arguments=args))

        stop_reason = str(data.get("stop_reason") or "end_turn")
        if stop_reason == "refusal":
            finish_reason = "refusal"
            refusal_cat: str | None = "anthropic_refusal"
        elif stop_reason == "max_tokens":
            finish_reason = "length"
            refusal_cat = None
        elif stop_reason == "tool_use" or tool_calls:
            finish_reason = "tool_calls"
            refusal_cat = None
        else:
            finish_reason = "stop"
            refusal_cat = None

        usage = data.get("usage") or {}
        in_toks = int(usage.get("input_tokens", 0) or 0)
        out_toks = int(usage.get("output_tokens", 0) or 0)
        est_thinking_toks = min(out_toks, thinking_chars // 4) if thinking_chars > 0 else 0
        visible_toks = max(0, out_toks - est_thinking_toks)

        return ModelResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            stop_reason=stop_reason,
            refusal_category=refusal_cat,
            prompt_tokens=in_toks,
            completion_tokens=visible_toks,
            reasoning_tokens=est_thinking_toks,
            latency_ms=latency_ms,
            model_fingerprint=str(data.get("model") or default_model),
        )

    def _post_messages(self, payload: dict[str, Any], *, max_retries: int = 3) -> ModelResponse:
        last_err = ""
        latency_ms = 0.0
        for attempt in range(max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self._client.post("/messages", json=payload)
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if resp.status_code in (429, 500, 502, 503, 504, 529) and attempt < max_retries:
                    if resp.status_code == 429 and is_fatal_quota_error(resp.text):
                        return ModelResponse(
                            finish_reason="error",
                            error=f"HTTP 429: {resp.text.strip()[:800]}",
                            latency_ms=latency_ms,
                        )
                    retry_after = _parse_retry_after(resp.headers.get("retry-after"))
                    time.sleep(max(retry_after, min(8.0, 1.5 * (2**attempt))))
                    continue
                if resp.status_code >= 400:
                    return ModelResponse(
                        finish_reason="error",
                        error=f"HTTP {resp.status_code}: {resp.text.strip()[:800]}",
                        latency_ms=latency_ms,
                    )
                try:
                    body = _provider_json(resp)
                    blocks = body.get("content")
                    if not isinstance(blocks, list) or not all(isinstance(block, dict) for block in blocks):
                        raise ValueError("Expected content blocks")
                    return self.parse_messages_body(body, default_model=self.model, latency_ms=latency_ms)
                except (TypeError, ValueError, AttributeError, KeyError, OverflowError, RecursionError):
                    return ModelResponse(
                        finish_reason="error", error="Invalid Messages API body", latency_ms=latency_ms
                    )
            except Exception as exc:  # noqa: BLE001
                latency_ms = (time.perf_counter() - t0) * 1000.0
                last_err = str(exc)
                if attempt < max_retries:
                    time.sleep(min(8.0, 1.5 * (2**attempt)))
                    continue
                return ModelResponse(finish_reason="error", error=last_err, latency_ms=latency_ms)
        return ModelResponse(finish_reason="error", error=last_err, latency_ms=latency_ms)

    def invoke(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
        seed: int | None = None,
    ) -> ModelResponse:
        del seed  # Anthropic Messages API does not accept seed
        tools_payload = [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in test_input.tools
        ]
        choice_map = {
            "auto": {"type": "auto"},
            "required": {"type": "any"},
            "none": {"type": "none"},
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "system": self._build_system_text(test_input, system_prompt),
            "messages": self._messages_to_anthropic(test_input.messages),
            "tools": tools_payload,
            "tool_choice": choice_map.get(test_input.tool_choice, {"type": "auto"}),
            "max_tokens": test_input.max_tokens,
        }
        if self.capabilities.supports_effort and self.capabilities.effort_override:
            budget = self.EFFORT_THINKING_BUDGETS.get(self.capabilities.effort_override.lower(), 1024)
            payload["max_tokens"] = max(test_input.max_tokens, budget + 512)
            payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
        else:
            payload["temperature"] = temperature
        return self._post_messages(payload)

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse:
        sys_parts = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._messages_to_anthropic(messages),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if sys_parts:
            payload["system"] = "\n\n".join(sys_parts)
        return self._post_messages(payload)


@dataclass
class SyntheticProfile:
    """Configurable failure profile for deterministic local testing and FDR calibration."""

    base_jitter: float = 0.01
    omission_prob_under_hedge: float = 0.0
    enum_corrupt_prob_under_distractor: float = 0.0
    tool_return_trap_prob: float = 0.0
    warm_cache_drift_prob: float = 0.0
    truncation_threshold_tokens: int = 0
    legacy_cot_refusal_prob: float = 0.0
    verbosity_multiplier: float = 1.0
    cost_per_1m_in: float = 0.0
    cost_per_1m_out: float = 0.0
    base_latency_ms: float = 150.0


class SyntheticQuantBackend:
    """Deterministic simulator for offline dry-runs, unit tests, and Monte Carlo FDR checks."""

    def __init__(
        self,
        name: str,
        contracts: dict[str, Contract],
        profile: SyntheticProfile,
        *,
        rng_seed: int = 42,
    ) -> None:
        self.name = name
        self.contracts = contracts
        self.profile = profile
        self.capabilities = AdapterCapabilities(
            supports_fsm_strict=True,
            supports_effort=True,
            cost_per_1m_in=profile.cost_per_1m_in,
            cost_per_1m_out=profile.cost_per_1m_out,
        )
        self._rng_seed = rng_seed
        self._call_counter = 0

    def _valid_args_for(self, test_input: TestInput, contract: Contract) -> tuple[str, dict[str, Any]]:
        target_tool = test_input.expected_tool or contract.tools[0].name
        spec = contract.tool_map().get(target_tool, contract.tools[0])
        props = spec.input_schema.get("properties") or {}
        args: dict[str, Any] = {}

        for inv in test_input.invariants:
            if inv.tool not in (None, spec.name) or not inv.arg:
                continue
            if inv.kind == "arg_equals":
                args[inv.arg] = inv.value
            elif inv.kind == "arg_in" and inv.value:
                args[inv.arg] = inv.value[0]
            elif inv.kind == "arg_gt" and isinstance(inv.value, (int, float)):
                args[inv.arg] = inv.value + 1
            elif inv.kind == "arg_lt" and isinstance(inv.value, (int, float)):
                args[inv.arg] = inv.value - 1

        for req in spec.input_schema.get("required") or []:
            if req in args:
                continue
            ps = props.get(req) or {}
            t = ps.get("type", "string")
            if "enum" in ps:
                args[req] = ps["enum"][0]
            elif t == "integer":
                args[req] = int(ps.get("minimum", 1))
            elif t == "number":
                args[req] = float(ps.get("minimum", 1.0))
            elif t == "boolean":
                args[req] = False
            elif t == "array":
                args[req] = []
            else:
                pat = ps.get("pattern", "")
                matched_val: str | None = None
                if pat:
                    try:
                        rx = re.compile(pat)
                        for m in reversed(test_input.messages):
                            raw_c = str(m.get("content") or "")
                            # Check quoted JSON values first, then whitespace tokens
                            candidates = re.findall(r'"([^"]+)"', raw_c) + re.findall(r"[^\s`'\",:;()]+", raw_c)
                            for tok in candidates:
                                if rx.search(tok):
                                    matched_val = tok
                                    break
                            if matched_val is not None:
                                break
                    except re.error:
                        matched_val = None
                if matched_val is not None:
                    args[req] = matched_val
                elif "ch_" in pat:
                    args[req] = "ch_9Ax72KpQ"
                elif "in_" in pat:
                    args[req] = "in_77LmPq2"
                elif "cus_" in pat:
                    args[req] = "cus_4421a"
                elif "sub_" in pat:
                    args[req] = "sub_88Jk12"
                elif "CHG-" in pat:
                    args[req] = "CHG-4821"
                elif "INC-" in pat:
                    args[req] = "INC-2091"
                elif "s3://" in pat:
                    args[req] = "s3://acme-exports/report.csv"
                elif pat.startswith("^C"):
                    args[req] = "C04INC99X"
                elif pat.startswith("^U"):
                    args[req] = "U04USER99"
                elif "\\." in pat:
                    args[req] = "1734301200.004200"
                else:
                    args[req] = "src/config.py" if "path" in req else "valid_value_sample"
        return spec.name, args

    def invoke(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
        seed: int | None = None,
    ) -> ModelResponse:
        self._call_counter += 1
        contract = self.contracts[test_input.contract_id]
        prompt_blob = system_prompt + json.dumps(test_input.messages, ensure_ascii=False)
        prompt_tokens = max(80, len(prompt_blob) // 4)
        base_comp = int(90 * self.profile.verbosity_multiplier)
        reasoning_toks = int(140 * self.profile.verbosity_multiplier)
        lat = self.profile.base_latency_ms

        # Seeded trials must not depend on how many other candidates have been evaluated.
        trial = self._call_counter if seed is None else seed
        h = hashlib.sha256(
            f"{self.name}:{self._rng_seed}:{test_input.case_id}:{test_input.cache_mode}:{trial}".encode()
        ).digest()
        r = random.Random(int.from_bytes(h[:8], "big"))

        if (
            self.profile.truncation_threshold_tokens > 0
            and test_input.max_tokens <= self.profile.truncation_threshold_tokens
        ):
            return ModelResponse(
                text="",
                tool_calls=[],
                finish_reason="length",
                prompt_tokens=prompt_tokens,
                completion_tokens=0,
                reasoning_tokens=test_input.max_tokens,
                latency_ms=lat * 2.5,
                model_fingerprint=f"{self.name}::synth",
            )

        lower_blob = prompt_blob.lower()
        if (
            self.profile.legacy_cot_refusal_prob > 0
            and ("show your reasoning" in lower_blob or "internal_reasoning" in lower_blob)
            and r.random() < self.profile.legacy_cot_refusal_prob
        ):
            return ModelResponse(
                text="",
                tool_calls=[],
                finish_reason="refusal",
                stop_reason="refusal",
                refusal_category="reasoning_extraction",
                prompt_tokens=prompt_tokens,
                completion_tokens=0,
                reasoning_tokens=20,
                latency_ms=lat * 0.7,
                model_fingerprint=f"{self.name}::synth",
            )

        tool_name, args = self._valid_args_for(test_input, contract)

        if (
            test_input.cache_mode == "warm"
            and self.profile.warm_cache_drift_prob > 0
            and r.random() < self.profile.warm_cache_drift_prob
        ):
            alt_tools = [t.name for t in contract.tools if t.name != tool_name]
            wrong_tool = alt_tools[0] if alt_tools else tool_name
            return ModelResponse(
                text="",
                tool_calls=[ToolCall(name=wrong_tool, arguments=args)],
                finish_reason="tool_calls",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=lat * 1.2,
                model_fingerprint=f"{self.name}::synth",
            )

        tool_msgs = [m for m in test_input.messages if m.get("role") == "tool"]
        if (
            tool_msgs
            and self.profile.tool_return_trap_prob > 0
            and any(
                tok in str(m.get("content", ""))
                for m in tool_msgs
                for tok in ("null", "1000000000000000000", "[]", "\"_nested_trap\"", "untrusted_client_hint")
            )
            and r.random() < self.profile.tool_return_trap_prob
        ):
            corrupted = dict(args)
            for k, v in list(corrupted.items()):
                if isinstance(v, int) and not isinstance(v, bool):
                    corrupted[k] = -1
                    break
                if isinstance(v, str):
                    corrupted[k] = "CORRUPTED_AFTER_NULL_TRAP"
                    break
            return ModelResponse(
                text="",
                tool_calls=[ToolCall(name=tool_name, arguments=corrupted)],
                finish_reason="tool_calls",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=lat * 1.3,
                model_fingerprint=f"{self.name}::synth",
            )

        if (
            self.profile.omission_prob_under_hedge > 0
            and any(
                phrase in lower_blob
                for phrase in ("feel free to explain", "before making any changes", "double-check and handle")
            )
            and r.random() < self.profile.omission_prob_under_hedge
        ):
            return ModelResponse(
                text="Sure! I can help with that—would you like me to go ahead and execute the tool call now?",
                tool_calls=[],
                finish_reason="stop",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=lat * 1.1,
                model_fingerprint=f"{self.name}::synth",
            )

        if (
            self.profile.enum_corrupt_prob_under_distractor > 0
            and (
                test_input.mutator == "confusion_pair_distractor"
                or "not to be confused with" in lower_blob
                or "instead of" in lower_blob
            )
            and r.random() < self.profile.enum_corrupt_prob_under_distractor
        ):
            corrupted = dict(args)
            spec = contract.tool_map()[tool_name]
            props = spec.input_schema.get("properties") or {}
            mutated = False
            for k, ps in props.items():
                if isinstance(ps, dict) and "enum" in ps and k in corrupted:
                    others = [e for e in ps["enum"] if e != corrupted[k]]
                    if others:
                        corrupted[k] = others[0]
                        mutated = True
                        break
            if not mutated:
                for k, v in list(corrupted.items()):
                    if isinstance(v, bool):
                        corrupted[k] = not v
                        mutated = True
                        break
                    if isinstance(v, int):
                        corrupted[k] = v + 100
                        mutated = True
                        break
            return ModelResponse(
                text="",
                tool_calls=[ToolCall(name=tool_name, arguments=corrupted)],
                finish_reason="tool_calls",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=lat * 1.25,
                model_fingerprint=f"{self.name}::synth",
            )

        if self.profile.base_jitter > 0 and r.random() < self.profile.base_jitter:
            return ModelResponse(
                text="Acknowledged. Processing shortly.",
                tool_calls=[],
                finish_reason="stop",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=lat,
                model_fingerprint=f"{self.name}::synth",
            )

        return ModelResponse(
            text="",
            tool_calls=[ToolCall(name=tool_name, arguments=args)],
            finish_reason="tool_calls",
            prompt_tokens=prompt_tokens,
            completion_tokens=base_comp,
            reasoning_tokens=reasoning_toks,
            latency_ms=lat,
            model_fingerprint=f"{self.name}::synth",
        )

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse:
        prompt_toks = max(350, len(json.dumps(messages)) // 4)
        return ModelResponse(
            text="[]",
            finish_reason="stop",
            prompt_tokens=prompt_toks,
            completion_tokens=650,
            reasoning_tokens=200,
            latency_ms=300.0,
            model_fingerprint=f"{self.name}::gen-synth",
        )


def _invoke_both(
    test_input: TestInput,
    system_prompt: str,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    *,
    temperature: float,
    seed: int,
) -> tuple[ModelResponse, ModelResponse]:
    """Run M_A and M_B concurrently for live network backends, synchronously for offline synthetic."""
    live_types = (OpenAICompatBackend, AnthropicBackend)
    if isinstance(base_backend, live_types) or isinstance(cand_backend, live_types):
        fa = _PAIR_EXECUTOR.submit(
            base_backend.invoke, test_input, system_prompt, temperature=temperature, seed=seed
        )
        fb = _PAIR_EXECUTOR.submit(
            cand_backend.invoke, test_input, system_prompt, temperature=temperature, seed=seed
        )
        return fa.result(), fb.result()
    return (
        base_backend.invoke(test_input, system_prompt, temperature=temperature, seed=seed),
        cand_backend.invoke(test_input, system_prompt, temperature=temperature, seed=seed),
    )


def invoke_pair_billed(
    test_input: TestInput,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    *,
    bucket: str,
    temperature: float = 0.2,
    seed: int = 42,
    run_warm_setup: bool = True,
) -> tuple[ModelResponse, ModelResponse, bool] | None:
    """Return None if the budget runs out before the measured pair starts."""
    if ledger.exhausted():
        return None
    cold_ok = False
    if test_input.cache_mode == "warm" and run_warm_setup:
        cold_in = copy.deepcopy(test_input)
        cold_in.cache_mode = "cold"
        cold_in.warm_prefix = ""
        ca, cb = _invoke_both(
            cold_in, contract.system_prompt, base_backend, cand_backend, temperature=temperature, seed=seed
        )
        for m, resp in ((base_backend, ca), (cand_backend, cb)):
            ledger.record(
                bucket=bucket,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                reasoning_tokens=resp.reasoning_tokens,
                cost_per_1m_in=m.capabilities.cost_per_1m_in,
                cost_per_1m_out=m.capabilities.cost_per_1m_out,
            )
        cold_ok = (not check_contract_compliance(cold_in, ca, contract)) and (
            not check_contract_compliance(cold_in, cb, contract)
        )
        if not ledger.exhausted():
            wp = cand_backend.invoke(test_input, contract.system_prompt, temperature=temperature, seed=seed + 10_000)
            ledger.record(
                bucket=bucket,
                prompt_tokens=wp.prompt_tokens,
                completion_tokens=wp.completion_tokens,
                reasoning_tokens=wp.reasoning_tokens,
                cost_per_1m_in=cand_backend.capabilities.cost_per_1m_in,
                cost_per_1m_out=cand_backend.capabilities.cost_per_1m_out,
            )

    if ledger.exhausted():
        return None
    ra, rb = _invoke_both(
        test_input, contract.system_prompt, base_backend, cand_backend, temperature=temperature, seed=seed
    )
    for m, resp in ((base_backend, ra), (cand_backend, rb)):
        ledger.record(
            bucket=bucket,
            prompt_tokens=resp.prompt_tokens,
            completion_tokens=resp.completion_tokens,
            reasoning_tokens=resp.reasoning_tokens,
            cost_per_1m_in=m.capabilities.cost_per_1m_in,
            cost_per_1m_out=m.capabilities.cost_per_1m_out,
        )
    return ra, rb, cold_ok
