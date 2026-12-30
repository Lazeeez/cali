"""Zero-config SDK capture hook: `cali.wrap(openai_client)` -> ready-to-run `cali.yaml`."""

from __future__ import annotations

import copy
import inspect
import json
import threading
from pathlib import Path
from typing import Any

from cali.contract import Contract, SeedCase, ToolSpec, save_contract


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


class _ContractRecorder:
    """Accumulates live staging traffic into a grounded Cali Contract."""

    def __init__(
        self,
        *,
        out_path: str | Path = "cali.yaml",
        contract_id: str = "captured_agent",
        max_seeds: int = 25,
    ) -> None:
        self.out_path = Path(out_path)
        self.contract_id = contract_id
        self.max_seeds = max_seeds
        self.system_prompt: str = ""
        self.tools: dict[str, ToolSpec] = {}
        self.seeds: list[SeedCase] = []
        self.tool_choice: str = "auto"
        self.default_max_tokens: int = 1024
        self.effort_level: str = "medium"
        self._lock = threading.Lock()

    def _ingest_tools(self, raw_tools: list[Any] | None) -> None:
        for raw_item in raw_tools or []:
            item = _to_dict(raw_item)
            if item is None:
                continue
            fn = item.get("function") if isinstance(item.get("function"), dict) else item
            name = fn.get("name")
            if not name:
                continue
            tname = str(name)
            if tname not in self.tools:
                self.tools[tname] = ToolSpec(
                    name=tname,
                    description=str(fn.get("description", "")),
                    input_schema=copy.deepcopy(
                        fn.get("parameters") or fn.get("inputSchema") or {"type": "object"}
                    ),
                )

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

            if non_sys and len(self.seeds) < self.max_seeds:
                exp_tool = self._extract_expected_tool_from_chat_resp(resp)
                self.seeds.append(
                    SeedCase(
                        id=f"captured_{len(self.seeds) + 1:03d}",
                        messages=non_sys,
                        expected_tool=exp_tool,
                        require_tool_call=bool(exp_tool),
                        tags=["captured_live", "chat_completions"],
                    )
                )
                save_contract(self._build_contract_locked(), self.out_path)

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

            if msgs and len(self.seeds) < self.max_seeds:
                exp_tool = self._extract_expected_tool_from_responses_resp(resp)
                self.seeds.append(
                    SeedCase(
                        id=f"captured_{len(self.seeds) + 1:03d}",
                        messages=msgs,
                        expected_tool=exp_tool,
                        require_tool_call=bool(exp_tool),
                        tags=["captured_live", "responses_api"],
                    )
                )
                save_contract(self._build_contract_locked(), self.out_path)

    def _build_contract_locked(self) -> Contract:
        return Contract(
            id=self.contract_id,
            name=self.contract_id,
            domain="captured_staging",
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


def wrap(
    client: Any,
    *,
    out_path: str | Path | None = None,
    out: str | Path | None = None,
    contract_id: str = "captured_agent",
    max_seeds: int = 25,
) -> Any:
    """Wrap an OpenAI-compatible SDK client (sync or async) to capture live traffic into `cali.yaml`.

    Transparently proxies `client.chat.completions.create` and `client.responses.create`
    without changing return values or throwing on recorder errors.
    """
    if out_path is not None and out is not None:
        raise TypeError("Specify either 'out_path' or 'out', not both.")
    resolved_out: str | Path = out_path if out_path is not None else (out if out is not None else "cali.yaml")
    recorder = _ContractRecorder(out_path=resolved_out, contract_id=contract_id, max_seeds=max_seeds)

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
