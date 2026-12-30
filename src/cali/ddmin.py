"""Budget-Safe, Cache-Aware Coarse-to-Fine Delta Debugging (`ddmin`) for LLM Counterexamples."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field

from cali.contract import Contract, TestInput
from cali.oracle import FailureClass, VerdictKind, evaluate_pair
from cali.runner import ModelBackend, TokenLedger, invoke_pair_billed


@dataclass(frozen=True)
class ShrinkStep:
    granularity: str  # "tool_json_key" | "paragraph" | "sentence"
    removed_preview: str
    accepted: bool
    chars_after: int


@dataclass
class ShrinkResult:
    minimized_input: TestInput
    original_chars: int
    shrunk_chars: int
    reduction_pct: float
    screening_calls: int
    reconfirmed: bool
    prefix_locked: bool
    steps: list[ShrinkStep] = field(default_factory=list)


def _measure_chars(test_input: TestInput) -> int:
    return len(json.dumps(test_input.messages, ensure_ascii=False))


def _reproduces_once(
    candidate: TestInput,
    target_failure_class: FailureClass,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    *,
    seed: int,
    cold_control_passed_both: bool,
    prefix_locked: bool = False,
) -> bool | None:
    if prefix_locked:
        pair = invoke_pair_billed(
            candidate,
            contract,
            base_backend,
            cand_backend,
            ledger,
            bucket="shrink",
            temperature=0.2,
            seed=seed,
            run_warm_setup=True,
        )
        if pair is None:
            return None
        ra, rb, cold_ok = pair
        effective_cold = cold_control_passed_both and cold_ok
    else:
        if ledger.exhausted():
            return None
        ra = base_backend.invoke(candidate, contract.system_prompt, temperature=0.2, seed=seed)
        rb = cand_backend.invoke(candidate, contract.system_prompt, temperature=0.2, seed=seed)
        ledger.record(
            bucket="shrink",
            prompt_tokens=ra.prompt_tokens,
            completion_tokens=ra.completion_tokens,
            reasoning_tokens=ra.reasoning_tokens,
            cost_per_1m_in=base_backend.capabilities.cost_per_1m_in,
            cost_per_1m_out=base_backend.capabilities.cost_per_1m_out,
        )
        ledger.record(
            bucket="shrink",
            prompt_tokens=rb.prompt_tokens,
            completion_tokens=rb.completion_tokens,
            reasoning_tokens=rb.reasoning_tokens,
            cost_per_1m_in=cand_backend.capabilities.cost_per_1m_in,
            cost_per_1m_out=cand_backend.capabilities.cost_per_1m_out,
        )
        effective_cold = cold_control_passed_both

    if ra.error or rb.error:
        return False

    verdict = evaluate_pair(
        candidate, ra, rb, contract, cold_control_passed_both=effective_cold
    )
    return verdict.kind == VerdictKind.HARD_REGRESSION and verdict.failure_class == target_failure_class


def shrink_counterexample(
    original: TestInput,
    target_failure_class: FailureClass,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    *,
    max_screen_calls: int = 14,
    reconfirm_k: int = 6,
) -> ShrinkResult:
    """Coarse-to-fine prefix-locked delta debugging: tool JSON keys -> paragraphs -> sentences.

    Screens intermediate shrink steps at n=1 (budget-capped) and runs ONE final re-confirmation
    pass on the minimized trigger, rolling back cleanly to `original` if re-confirmation fails.
    """
    orig_chars = _measure_chars(original)
    prefix_locked = (
        target_failure_class == FailureClass.CACHE_AMPLIFIED_DRIFT
        or original.cache_mode == "warm"
    )
    cold_flag = target_failure_class == FailureClass.CACHE_AMPLIFIED_DRIFT

    current = copy.deepcopy(original)
    steps: list[ShrinkStep] = []
    screen_calls = 0

    def try_candidate(cand: TestInput, granularity: str, preview: str) -> bool:
        nonlocal current, screen_calls
        if screen_calls >= max_screen_calls or ledger.exhausted():
            return False
        if prefix_locked:
            cand.cache_mode = original.cache_mode
            cand.warm_prefix = original.warm_prefix
        screen_calls += 1
        ok = bool(
            _reproduces_once(
                cand,
                target_failure_class,
                contract,
                base_backend,
                cand_backend,
                ledger,
                seed=90_000 + screen_calls,
                cold_control_passed_both=cold_flag,
                prefix_locked=prefix_locked,
            )
        )
        if ok:
            current = cand
        steps.append(
            ShrinkStep(
                granularity=granularity,
                removed_preview=preview[:80],
                accepted=ok,
                chars_after=_measure_chars(current),
            )
        )
        return ok

    # Stage 1: Prune individual keys from tool-return JSON payloads (isolates exact trap key!)
    for msg_idx, msg in enumerate(current.messages):
        if msg.get("role") != "tool":
            continue
        try:
            obj = json.loads(str(msg.get("content", "{}")))
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or len(obj) <= 1:
            continue
        for key in list(obj.keys()):
            if screen_calls >= max_screen_calls or ledger.exhausted():
                break
            cur_obj = json.loads(str(current.messages[msg_idx].get("content", "{}")))
            if key not in cur_obj or len(cur_obj) <= 1:
                continue
            trial = copy.deepcopy(current)
            trial_obj = dict(cur_obj)
            trial_obj.pop(key)
            trial.messages[msg_idx]["content"] = json.dumps(trial_obj, ensure_ascii=False)
            try_candidate(trial, "tool_json_key", f"tool_json.{key}")

    # Stage 2: Prune paragraphs in the primary user message
    user_indices = [i for i, m in enumerate(current.messages) if m.get("role") == "user"]
    if user_indices:
        uidx = user_indices[0]
        paragraphs = [p for p in str(current.messages[uidx].get("content", "")).split("\n\n") if p.strip()]
        if len(paragraphs) > 1:
            kept = list(paragraphs)
            i = 0
            while i < len(kept) and len(kept) > 1 and screen_calls < max_screen_calls and not ledger.exhausted():
                trial_paras = kept[:i] + kept[i + 1 :]
                trial = copy.deepcopy(current)
                trial.messages[uidx]["content"] = "\n\n".join(trial_paras)
                if try_candidate(trial, "paragraph", kept[i]):
                    kept = trial_paras
                else:
                    i += 1

        # Stage 3: Prune sentences/clauses inside the user message
        sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+", str(current.messages[uidx].get("content", "")))
            if s.strip()
        ]
        if len(sentences) > 1:
            kept_s = list(sentences)
            i = 0
            while i < len(kept_s) and len(kept_s) > 1 and screen_calls < max_screen_calls and not ledger.exhausted():
                trial_sents = kept_s[:i] + kept_s[i + 1 :]
                trial = copy.deepcopy(current)
                trial.messages[uidx]["content"] = " ".join(trial_sents)
                if try_candidate(trial, "sentence", kept_s[i]):
                    kept_s = trial_sents
                else:
                    i += 1

    # Single final Stage-2 re-confirmation if we actually shrank the input
    shrunk_chars = _measure_chars(current)
    reconfirmed = True
    if shrunk_chars < orig_chars:
        hits = 0
        ran = 0
        for r in range(reconfirm_k):
            if ledger.exhausted():
                break
            res = _reproduces_once(
                current,
                target_failure_class,
                contract,
                base_backend,
                cand_backend,
                ledger,
                seed=95_000 + r,
                cold_control_passed_both=cold_flag,
                prefix_locked=prefix_locked,
            )
            if res is None:
                break
            ran += 1
            if res:
                hits += 1
        # Require enough reconfirm checks and >= 60% reproduction; otherwise roll back to unshrunk original
        min_reconfirm = max(2, reconfirm_k // 2)
        if ran < min_reconfirm or (hits / ran) < 0.60:
            reconfirmed = False
            current = copy.deepcopy(original)
            shrunk_chars = orig_chars

    reduction = 100.0 * (orig_chars - shrunk_chars) / max(1, orig_chars)
    return ShrinkResult(
        minimized_input=current,
        original_chars=orig_chars,
        shrunk_chars=shrunk_chars,
        reduction_pct=round(reduction, 1),
        screening_calls=screen_calls,
        reconfirmed=reconfirmed,
        prefix_locked=prefix_locked,
        steps=steps,
    )
