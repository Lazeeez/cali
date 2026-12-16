"""Capability-driven OpenAI-compatible runner, token/USD circuit breaker, and synthetic backend."""

from __future__ import annotations

import copy
import hashlib
import json
import random
import time
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from cali.contract import Contract, TestInput
from cali.oracle import ModelResponse, ToolCall


@dataclass
class TokenLedger:
    """Strict total-token and dollar spend ledger shared across discovery, generation & confirm."""

    max_tokens: int = 100_000
    max_usd: float = 10.0
    generator_tokens: int = 0
    discovery_tokens: int = 0
    confirmation_tokens: int = 0
    usd_spend: float = 0.0
    calls: int = 0

    @property
    def total_tokens(self) -> int:
        return self.generator_tokens + self.discovery_tokens + self.confirmation_tokens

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
        else:
            raise ValueError(f"Unknown ledger bucket: {bucket}")
        self.usd_spend += (prompt_tokens / 1_000_000.0) * cost_per_1m_in + (
            out_toks / 1_000_000.0
        ) * cost_per_1m_out
        self.calls += 1


@dataclass(frozen=True)
class AdapterCapabilities:
    supports_fsm_strict: bool = True
    supports_effort: bool = False
    supports_cache_nonce: bool = True
    cost_per_1m_in: float = 0.0
    cost_per_1m_out: float = 0.0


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


class OpenAICompatBackend:
    """Thin OpenAI-compatible HTTP client for vLLM, SGLang, llama.cpp, OpenAI, and OpenRouter."""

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
        self.name = model
        self.api_key = api_key
        self.capabilities = capabilities or AdapterCapabilities()
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout_s,
        )

    def _build_messages(self, test_input: TestInput, system_prompt: str) -> list[dict[str, Any]]:
        sys_text = system_prompt
        if test_input.cache_mode == "warm" and test_input.warm_prefix:
            sys_text = f"{test_input.warm_prefix}\n\n{sys_text}"
        elif test_input.cache_mode == "cold" and self.capabilities.supports_cache_nonce:
            sys_text = f"[cali-cold-nonce:{uuid.uuid4().hex}]\n{sys_text}"
        return [{"role": "system", "content": sys_text}, *copy.deepcopy(test_input.messages)]

    def invoke(
        self,
        test_input: TestInput,
        system_prompt: str,
        *,
        temperature: float = 0.2,
        seed: int | None = None,
    ) -> ModelResponse:
        tools_payload = []
        for t in test_input.tools:
            entry = t.to_openai_tool()
            if test_input.decoding_mode == "fsm_constrained" and self.capabilities.supports_fsm_strict:
                entry["function"]["strict"] = True
            tools_payload.append(entry)

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._build_messages(test_input, system_prompt),
            "tools": tools_payload,
            "tool_choice": test_input.tool_choice,
            "max_tokens": test_input.max_tokens,
            "temperature": temperature,
        }
        if seed is not None:
            payload["seed"] = seed
        if self.capabilities.supports_effort:
            payload["reasoning_effort"] = test_input.effort_level

        return self._post_chat(payload)

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        return self._post_chat(payload)

    def _post_chat(self, payload: dict[str, Any]) -> ModelResponse:
        t0 = time.perf_counter()
        try:
            resp = self._client.post("/chat/completions", json=payload)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return ModelResponse(finish_reason="error", error=str(exc), latency_ms=latency_ms)

        choices = data.get("choices") or []
        if not choices:
            return ModelResponse(
                finish_reason="error",
                error="Empty choices array in completion response",
                latency_ms=latency_ms,
            )

        choice = choices[0]
        msg = choice.get("message") or {}
        usage = data.get("usage") or {}
        comp_details = usage.get("completion_tokens_details") or {}
        reasoning_toks = int(comp_details.get("reasoning_tokens", 0) or 0)
        finish_reason = str(choice.get("finish_reason") or "stop")
        refusal = msg.get("refusal")

        return ModelResponse(
            text=str(msg.get("content") or ""),
            tool_calls=_parse_tool_calls(msg.get("tool_calls")),
            finish_reason="refusal" if refusal else finish_reason,
            stop_reason="refusal" if refusal else choice.get("stop_reason"),
            refusal_category=str(refusal) if refusal else None,
            prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
            completion_tokens=int(usage.get("completion_tokens", 0) or 0),
            reasoning_tokens=reasoning_toks,
            latency_ms=latency_ms,
            model_fingerprint=f"{data.get('model', self.model)}::{data.get('system_fingerprint', '')}",
        )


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


class SyntheticQuantBackend:
    """Deterministic simulator for offline dry-runs, unit tests, and Monte Carlo FDR checks.

    Never used to claim real-model results; clearly tagged in every report.
    """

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
        self.capabilities = AdapterCapabilities(supports_fsm_strict=True, supports_effort=True)
        self._rng = random.Random(rng_seed)
        self._call_counter = 0

    def _valid_args_for(self, test_input: TestInput, contract: Contract) -> tuple[str, dict[str, Any]]:
        target_tool = test_input.expected_tool or contract.tools[0].name
        spec = contract.tool_map().get(target_tool, contract.tools[0])
        props = spec.input_schema.get("properties") or {}
        args: dict[str, Any] = {}

        # Satisfy explicit invariants first
        for inv in test_input.invariants:
            if inv.tool in (None, spec.name) and inv.arg and inv.kind == "arg_equals":
                args[inv.arg] = inv.value
            elif inv.tool in (None, spec.name) and inv.arg and inv.kind == "arg_in" and inv.value:
                args[inv.arg] = inv.value[0]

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
                if "ch_" in pat:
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

        # Deterministic per-call RNG stream keyed by seed/counter
        h = hashlib.sha256(f"{self.name}:{test_input.case_id}:{self._call_counter}:{seed}".encode()).digest()
        r = random.Random(int.from_bytes(h[:8], "big"))

        # 1. Thinking budget truncation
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
                latency_ms=420.0,
                model_fingerprint=f"{self.name}::synth",
            )

        # 2. Legacy CoT refusal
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
                latency_ms=110.0,
                model_fingerprint=f"{self.name}::synth",
            )

        tool_name, args = self._valid_args_for(test_input, contract)

        # 3. Warm cache amplified drift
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
                latency_ms=180.0,
                model_fingerprint=f"{self.name}::synth",
            )

        # 4. Multi-turn tool-return JSON trap (null / 1e18 / empty list inside tool output)
        tool_msgs = [m for m in test_input.messages if m.get("role") == "tool"]
        if (
            tool_msgs
            and self.profile.tool_return_trap_prob > 0
            and any(
                tok in str(m.get("content", ""))
                for m in tool_msgs
                for tok in ("null", "1000000000000000000", "[]", "\"_nested_trap\"")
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
                latency_ms=190.0,
                model_fingerprint=f"{self.name}::synth",
            )

        # 5. Auto-mode tool omission under polite/conversational hedge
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
                latency_ms=170.0,
                model_fingerprint=f"{self.name}::synth",
            )

        # 6. Semantic enum/arg corruption under confusion-pair distractors or reordered tools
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
                latency_ms=195.0,
                model_fingerprint=f"{self.name}::synth",
            )

        # 7. Background stochastic self-jitter (identical distribution under null)
        if self.profile.base_jitter > 0 and r.random() < self.profile.base_jitter:
            return ModelResponse(
                text="Acknowledged. Processing shortly.",
                tool_calls=[],
                finish_reason="stop",
                prompt_tokens=prompt_tokens,
                completion_tokens=base_comp,
                reasoning_tokens=reasoning_toks,
                latency_ms=160.0,
                model_fingerprint=f"{self.name}::synth",
            )

        return ModelResponse(
            text="",
            tool_calls=[ToolCall(name=tool_name, arguments=args)],
            finish_reason="tool_calls",
            prompt_tokens=prompt_tokens,
            completion_tokens=base_comp,
            reasoning_tokens=reasoning_toks,
            latency_ms=150.0,
            model_fingerprint=f"{self.name}::synth",
        )

    def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> ModelResponse:
        # Used by synthetic One-Shot-LLM-Generator dry-run to bill realistic generator tokens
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
