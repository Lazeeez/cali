"""Zero-config SDK capture hook (`cali.wrap`) & multi-turn agent-loop recorder (`cali.record_agent_loop`)."""

from __future__ import annotations

import copy
import inspect
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from cali.contract import Contract, InvariantSpec, SeedCase, ToolSpec, save_contract


def _to_dict(obj: Any) -> dict[str, Any] | None:
    """Convert a dict or Pydantic v2 model (via model_dump) into a plain dict copy."""
    if isinstance(obj, dict):
        return copy.deepcopy(obj)
    model_dump = getattr(obj, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(exclude_none=True)
        if isinstance(dumped, dict):
            return dumped
    return None


def _strip_nones(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: _strip_nones(v) for k, v in val.items() if v is not None}
    if isinstance(val, list):
        return [_strip_nones(v) for v in val]
    return val


def _canonical_message(msg: dict[str, Any]) -> str:
    return json.dumps(_strip_nones(msg), sort_keys=True, ensure_ascii=False, default=str)


def _messages_extend_prefix(
    prefix: list[dict[str, Any]], candidate: list[dict[str, Any]]
) -> bool:
    """Return True iff `candidate` strictly extends `prefix` (len(candidate) > len(prefix) >= 1)."""
    if not prefix or len(candidate) <= len(prefix):
        return False
    return all(
        _canonical_message(p) == _canonical_message(c)
        for p, c in zip(prefix, candidate, strict=False)
    )


def _coerce_invariants(
    raw_invariants: list[InvariantSpec | dict[str, Any]] | None,
) -> list[InvariantSpec]:
    out: list[InvariantSpec] = []
    for item in raw_invariants or []:
        if isinstance(item, InvariantSpec):
            out.append(item)
        elif isinstance(item, dict) and "kind" in item:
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


def _merge_invariants(
    existing: list[InvariantSpec], incoming: list[InvariantSpec]
) -> list[InvariantSpec]:
    merged: list[InvariantSpec] = []
    seen: set[tuple[str, str | None, str | None, str]] = set()
    for inv in (*existing, *incoming):
        key = (inv.kind, inv.tool, inv.arg, json.dumps(inv.value, sort_keys=True, default=str))
        if key not in seen:
            seen.add(key)
            merged.append(inv)
    return merged


class TrajectoryRecorder:
    """Accumulates single-turn or multi-turn agent trajectories into a grounded Cali Contract."""

    def __init__(
        self,
        *,
        out_path: str | Path = "cali.yaml",
        contract_id: str = "captured_agent",
        domain: str = "captured_staging",
        system_prompt: str = "",
        max_seeds: int = 25,
        session_mode: bool = True,
        tool_choice: str = "auto",
        default_max_tokens: int = 1024,
        effort_level: str = "medium",
    ) -> None:
        self.out_path = Path(out_path)
        self.contract_id = contract_id
        self.domain = domain
        self.max_seeds = max_seeds
        self.session_mode = session_mode
        self.system_prompt: str = system_prompt
        self.tools: dict[str, ToolSpec] = {}
        self.seeds: list[SeedCase] = []
        self.tool_choice: str = tool_choice
        self.default_max_tokens: int = default_max_tokens
        self.effort_level: str = effort_level
        self._lock = threading.Lock()

    def __enter__(self) -> TrajectoryRecorder:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.seeds or self.tools:
            self.save()

    def _ingest_tools(self, raw_tools: list[Any] | None) -> None:
        for raw_item in raw_tools or []:
            if isinstance(raw_item, ToolSpec):
                if raw_item.name not in self.tools:
                    self.tools[raw_item.name] = raw_item
                continue
            item = _to_dict(raw_item)
            if item is None:
                continue
            fn = item.get("function") if isinstance(item.get("function"), dict) else item
            name = fn.get("name")
            if not name:
                continue
            tname = str(name)
            if tname not in self.tools:
                schema = (
                    fn.get("parameters")
                    or fn.get("inputSchema")
                    or fn.get("input_schema")
                    or {"type": "object"}
                )
                self.tools[tname] = ToolSpec(
                    name=tname,
                    description=str(fn.get("description", "")),
                    input_schema=copy.deepcopy(schema),
                )

    def _find_extending_seed_index_locked(self, non_sys_msgs: list[dict[str, Any]]) -> int | None:
        """Find the existing seed with the longest prefix matched by `non_sys_msgs`."""
        best_idx: int | None = None
        best_len = 0
        for idx, existing in enumerate(self.seeds):
            if _messages_extend_prefix(existing.messages, non_sys_msgs):
                if len(existing.messages) >= best_len:
                    best_len = len(existing.messages)
                    best_idx = idx
        return best_idx

    def _upsert_seed_locked(
        self,
        *,
        messages: list[dict[str, Any]],
        expected_tool: str | None,
        forbidden_tools: list[str] | None = None,
        require_tool_call: bool | None = None,
        invariants: list[InvariantSpec] | None = None,
        tags: list[str] | None = None,
        auto_save: bool = True,
    ) -> SeedCase | None:
        if not messages:
            return None

        resolved_require = bool(expected_tool) if require_tool_call is None else bool(require_tool_call)
        new_invs = list(invariants or [])
        new_forb = [str(t) for t in (forbidden_tools or [])]
        new_tags = list(tags or [])
        if len(messages) > 1 and "multi_turn" not in new_tags:
            new_tags.append("multi_turn")

        match_idx = (
            self._find_extending_seed_index_locked(messages) if self.session_mode else None
        )
        if match_idx is not None:
            existing = self.seeds[match_idx]
            merged_tags = list(dict.fromkeys([*existing.tags, *new_tags]))
            merged_forb = list(dict.fromkeys([*existing.forbidden_tools, *new_forb]))
            merged_invs = _merge_invariants(existing.invariants, new_invs)
            promoted = SeedCase(
                id=existing.id,
                messages=messages,
                expected_tool=expected_tool,
                forbidden_tools=merged_forb,
                require_tool_call=resolved_require,
                invariants=merged_invs,
                tags=merged_tags,
            )
            self.seeds[match_idx] = promoted
            if auto_save:
                save_contract(self._build_contract_locked(), self.out_path)
            return promoted

        if len(self.seeds) >= self.max_seeds:
            return None

        seed = SeedCase(
            id=f"captured_{len(self.seeds) + 1:03d}",
            messages=messages,
            expected_tool=expected_tool,
            forbidden_tools=list(dict.fromkeys(new_forb)),
            require_tool_call=resolved_require,
            invariants=new_invs,
            tags=list(dict.fromkeys(new_tags)),
        )
        self.seeds.append(seed)
        if auto_save:
            save_contract(self._build_contract_locked(), self.out_path)
        return seed

    def record_turn(
        self,
        messages: list[Any],
        tools: list[Any] | None = None,
        response_tool_name: str | None = None,
        *,
        system_prompt: str | None = None,
        expected_tool: str | None = None,
        forbidden_tools: list[str] | None = None,
        require_tool_call: bool | None = None,
        invariants: list[InvariantSpec | dict[str, Any]] | None = None,
        tags: list[str] | None = None,
        tool_choice: str | None = None,
        max_tokens: int | None = None,
        effort_level: str | None = None,
        auto_save: bool = True,
    ) -> SeedCase | None:
        """Record one agent-loop turn (LangGraph, OpenAI Agents SDK, Anthropic SDK, or custom)."""
        with self._lock:
            self._ingest_tools(tools)
            if isinstance(system_prompt, str) and system_prompt and not self.system_prompt:
                self.system_prompt = system_prompt
            if isinstance(tool_choice, str) and tool_choice:
                self.tool_choice = tool_choice
            if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0:
                self.default_max_tokens = max_tokens
            if isinstance(effort_level, str) and effort_level:
                self.effort_level = effort_level

            non_sys: list[dict[str, Any]] = []
            for raw_m in messages or []:
                m = _to_dict(raw_m)
                if m is None:
                    continue
                if m.get("role") == "system":
                    if not self.system_prompt:
                        self.system_prompt = str(m.get("content", ""))
                else:
                    non_sys.append(m)

            resolved_tool = response_tool_name if response_tool_name is not None else expected_tool
            turn_tags = list(tags) if tags is not None else ["captured_live", "agent_loop"]
            return self._upsert_seed_locked(
                messages=non_sys,
                expected_tool=str(resolved_tool) if resolved_tool else None,
                forbidden_tools=forbidden_tools,
                require_tool_call=require_tool_call,
                invariants=_coerce_invariants(invariants),
                tags=turn_tags,
                auto_save=auto_save,
            )

    def _build_contract_locked(self) -> Contract:
        return Contract(
            id=self.contract_id,
            name=self.contract_id,
            domain=self.domain,
            system_prompt=self.system_prompt
            or "You are a precise tool-calling assistant. Follow all schema constraints and policies.",
            tools=list(self.tools.values()),
            seeds=list(self.seeds),
            tool_choice=self.tool_choice,
            default_max_tokens=self.default_max_tokens,
            effort_level=self.effort_level,
        )

    def build_contract(self) -> Contract:
        with self._lock:
            return self._build_contract_locked()

    def save(self) -> Path:
        with self._lock:
            return save_contract(self._build_contract_locked(), self.out_path)


class _ContractRecorder(TrajectoryRecorder):
    """Internal SDK capture recorder supporting Chat Completions & Responses API wrappers."""

    @staticmethod
    def _extract_expected_tool_from_chat_resp(resp: Any) -> str | None:
        try:
            choices = getattr(resp, "choices", None)
            if choices is None and isinstance(resp, dict):
                choices = resp.get("choices")
            if not choices:
                return None
            first = choices[0]
            msg = getattr(first, "message", None) if not isinstance(first, dict) else first.get("message")
            tcalls = getattr(msg, "tool_calls", None) if not isinstance(msg, dict) else msg.get("tool_calls")
            if not tcalls:
                return None
            tc0 = tcalls[0]
            fn = getattr(tc0, "function", None) if not isinstance(tc0, dict) else tc0.get("function")
            name = getattr(fn, "name", None) if not isinstance(fn, dict) else fn.get("name")
            return str(name) if name else None
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _extract_expected_tool_from_responses_resp(resp: Any) -> str | None:
        try:
            output = getattr(resp, "output", None)
            if output is None and isinstance(resp, dict):
                output = resp.get("output")
            for item in output or []:
                itype = getattr(item, "type", None) if not isinstance(item, dict) else item.get("type")
                if itype == "function_call":
                    name = getattr(item, "name", None) if not isinstance(item, dict) else item.get("name")
                    if name:
                        return str(name)
        except Exception:  # noqa: BLE001
            return None
        return None

    def record_chat(self, kwargs: dict[str, Any], resp: Any) -> None:
        with self._lock:
            self._ingest_tools(kwargs.get("tools"))
            if isinstance(kwargs.get("tool_choice"), str):
                self.tool_choice = kwargs["tool_choice"]
            mt = kwargs.get("max_completion_tokens") or kwargs.get("max_tokens")
            if isinstance(mt, int) and not isinstance(mt, bool) and mt > 0:
                self.default_max_tokens = mt
            if isinstance(kwargs.get("reasoning_effort"), str):
                self.effort_level = kwargs["reasoning_effort"]

            raw_msgs = list(kwargs.get("messages") or [])
            non_sys: list[dict[str, Any]] = []
            for raw_m in raw_msgs:
                m = _to_dict(raw_m)
                if m is None:
                    continue
                if m.get("role") == "system":
                    if not self.system_prompt:
                        self.system_prompt = str(m.get("content", ""))
                else:
                    non_sys.append(m)

            if non_sys:
                exp_tool = self._extract_expected_tool_from_chat_resp(resp)
                self._upsert_seed_locked(
                    messages=non_sys,
                    expected_tool=exp_tool,
                    require_tool_call=bool(exp_tool),
                    tags=["captured_live", "chat_completions"],
                    auto_save=True,
                )

    def record_responses(self, kwargs: dict[str, Any], resp: Any) -> None:
        with self._lock:
            self._ingest_tools(kwargs.get("tools"))
            if isinstance(kwargs.get("instructions"), str) and not self.system_prompt:
                self.system_prompt = kwargs["instructions"]
            if isinstance(kwargs.get("tool_choice"), str):
                self.tool_choice = kwargs["tool_choice"]
            mt = kwargs.get("max_output_tokens")
            if isinstance(mt, int) and not isinstance(mt, bool) and mt > 0:
                self.default_max_tokens = mt
            reasoning = kwargs.get("reasoning")
            if isinstance(reasoning, dict) and isinstance(reasoning.get("effort"), str):
                self.effort_level = reasoning["effort"]

            raw_in = kwargs.get("input")
            msgs: list[dict[str, Any]] = []
            if isinstance(raw_in, str):
                msgs = [{"role": "user", "content": raw_in}]
            elif isinstance(raw_in, list):
                for raw_item in raw_in:
                    item = _to_dict(raw_item)
                    if item is None:
                        continue
                    if item.get("type") == "function_call":
                        raw_args = item.get("arguments", "{}")
                        tc_entry = {
                            "id": str(item.get("call_id") or item.get("id") or "call_0"),
                            "type": "function",
                            "function": {
                                "name": str(item.get("name", "")),
                                "arguments": (
                                    raw_args if isinstance(raw_args, str) else json.dumps(raw_args)
                                ),
                            },
                        }
                        if (
                            msgs
                            and msgs[-1].get("role") == "assistant"
                            and isinstance(msgs[-1].get("tool_calls"), list)
                        ):
                            msgs[-1]["tool_calls"].append(tc_entry)
                        else:
                            msgs.append({"role": "assistant", "content": "", "tool_calls": [tc_entry]})
                    elif item.get("type") == "function_call_output":
                        msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": str(item.get("call_id", "call_0")),
                                "content": str(item.get("output", "")),
                            }
                        )
                    elif item.get("role") == "system":
                        if not self.system_prompt:
                            self.system_prompt = str(item.get("content", ""))
                    elif "role" in item:
                        msgs.append({"role": str(item["role"]), "content": str(item.get("content", ""))})

            if msgs:
                exp_tool = self._extract_expected_tool_from_responses_resp(resp)
                self._upsert_seed_locked(
                    messages=msgs,
                    expected_tool=exp_tool,
                    require_tool_call=bool(exp_tool),
                    tags=["captured_live", "responses_api"],
                    auto_save=True,
                )


@contextmanager
def record_agent_loop(
    out_path: str | Path = "cali.yaml",
    *,
    contract_id: str = "captured_agent",
    domain: str = "captured_staging",
    system_prompt: str = "",
    max_seeds: int = 25,
    session_mode: bool = True,
) -> Iterator[TrajectoryRecorder]:
    """Context manager for recording LangGraph, OpenAI Agents SDK, and Anthropic agent loops into `cali.yaml`."""
    recorder = TrajectoryRecorder(
        out_path=out_path,
        contract_id=contract_id,
        domain=domain,
        system_prompt=system_prompt,
        max_seeds=max_seeds,
        session_mode=session_mode,
    )
    try:
        yield recorder
    finally:
        if recorder.seeds or recorder.tools:
            recorder.save()


def wrap(
    client: Any,
    *,
    out_path: str | Path | None = None,
    out: str | Path | None = None,
    contract_id: str = "captured_agent",
    max_seeds: int = 25,
    session_mode: bool = True,
) -> Any:
    """Wrap an OpenAI-compatible SDK client (sync or async) to capture live traffic into `cali.yaml`.

    When `session_mode=True` (default), consecutive calls whose `messages` strictly extend a
    previously recorded seed's message prefix update/promote that `SeedCase` in place into a
    multi-turn trajectory instead of emitting fragmented duplicate seeds.
    """
    if out_path is not None and out is not None:
        raise TypeError("Specify either 'out_path' or 'out', not both.")
    resolved_out: str | Path = out_path if out_path is not None else (out if out is not None else "cali.yaml")
    recorder = _ContractRecorder(
        out_path=resolved_out,
        contract_id=contract_id,
        max_seeds=max_seeds,
        session_mode=session_mode,
    )

    chat = getattr(client, "chat", None)
    completions = getattr(chat, "completions", None) if chat is not None else None
    if completions is not None and callable(getattr(completions, "create", None)):
        orig_chat_create = completions.create

        if inspect.iscoroutinefunction(orig_chat_create):

            async def _wrapped_chat_create(*args: Any, **kwargs: Any) -> Any:
                resp = await orig_chat_create(*args, **kwargs)
                try:
                    recorder.record_chat(kwargs, resp)
                except Exception:  # noqa: BLE001
                    pass
                return resp

        else:

            def _wrapped_chat_create(*args: Any, **kwargs: Any) -> Any:
                resp = orig_chat_create(*args, **kwargs)
                try:
                    recorder.record_chat(kwargs, resp)
                except Exception:  # noqa: BLE001
                    pass
                return resp

        completions.create = _wrapped_chat_create

    responses = getattr(client, "responses", None)
    if responses is not None and callable(getattr(responses, "create", None)):
        orig_resp_create = responses.create

        if inspect.iscoroutinefunction(orig_resp_create):

            async def _wrapped_resp_create(*args: Any, **kwargs: Any) -> Any:
                resp = await orig_resp_create(*args, **kwargs)
                try:
                    recorder.record_responses(kwargs, resp)
                except Exception:  # noqa: BLE001
                    pass
                return resp

        else:

            def _wrapped_resp_create(*args: Any, **kwargs: Any) -> Any:
                resp = orig_resp_create(*args, **kwargs)
                try:
                    recorder.record_responses(kwargs, resp)
                except Exception:  # noqa: BLE001
                    pass
                return resp

        responses.create = _wrapped_resp_create

    client.cali_recorder = recorder
    client.cali_save = recorder.save
    client.cali_contract = recorder.build_contract
    return client
