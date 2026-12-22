"""Unit tests for multi-provider routing (Anthropic, Gemini, OpenRouter, DeepSeek, Groq, vLLM, Ollama)."""

from __future__ import annotations

import pytest

from cali.cli import _build_live_backend
from cali.runner import (
    PROVIDER_ENDPOINTS,
    AnthropicBackend,
    OpenAICompatBackend,
    capabilities_for_endpoint,
    lookup_model_pricing,
    parse_provider_model_spec,
    parse_provider_models_payload,
)


def test_parse_provider_model_spec_handles_all_providers_and_ollama_tags() -> None:
    assert parse_provider_model_spec("anthropic:claude-sonnet-4-6@high") == (
        "anthropic",
        "claude-sonnet-4-6",
        "high",
    )
    assert parse_provider_model_spec("gemini:gemini-2.5-flash") == ("gemini", "gemini-2.5-flash", None)
    assert parse_provider_model_spec("openrouter:deepseek/deepseek-r1") == (
        "openrouter",
        "deepseek/deepseek-r1",
        None,
    )
    # Ollama tags contain a second colon that must be preserved inside the model name
    assert parse_provider_model_spec("ollama:qwen3:14b") == ("ollama", "qwen3:14b", None)
    assert parse_provider_model_spec("gpt-6-luna@low", default_provider="openai") == (
        "openai",
        "gpt-6-luna",
        "low",
    )


def test_multiprovider_pricing_and_safe_strict_capabilities() -> None:
    assert len(PROVIDER_ENDPOINTS) == 18
    # Artificial Analysis late-2026 frontier & open-weights rate cards + dot/hyphen normalization
    assert lookup_model_pricing("claude-fable-5-2") == (8.00, 40.00)
    assert lookup_model_pricing("claude-opus-5-6") == (4.00, 20.00)
    assert lookup_model_pricing("anthropic/claude-sonnet-5.5") == (2.00, 10.00)
    assert lookup_model_pricing("claude-haiku-5-5") == (0.10, 0.50)
    assert lookup_model_pricing("gemini-4-carbon") == (4.00, 20.00)
    assert lookup_model_pricing("gemini-4-neon") == (3.00, 15.00)
    assert lookup_model_pricing("gemini-helium") == (1.50, 7.50)
    assert lookup_model_pricing("gemini-3.8-flash") == (0.75, 3.75)
    assert lookup_model_pricing("grok-4.7") == (2.00, 6.00)
    assert lookup_model_pricing("deepseek-v4.1-flash-1214") == (0.14, 0.28)
    assert lookup_model_pricing("meta/muse-ember-1.1") == (0.07, 0.35)
    assert lookup_model_pricing("mistral-large-4") == (0.70, 2.10)
    assert lookup_model_pricing("qwen4-max") == (1.50, 4.50)
    assert lookup_model_pricing("qwen4-flash") == (0.15, 0.45)
    assert lookup_model_pricing("glm-5.4") == (1.40, 5.08)
    assert lookup_model_pricing("kimi-k3.1-pro") == (0.23, 8.00)
    assert lookup_model_pricing("minimax-m4") == (1.20, 3.10)
    assert lookup_model_pricing("nvidia/nemotron-3.5-lightning") == (0.03, 0.15)
    assert lookup_model_pricing("command-a-plus") == (0.15, 0.60)
    assert lookup_model_pricing("amazon/nova-2-lite") == (0.30, 1.20)
    # Legacy rate cards remain supported
    assert lookup_model_pricing("claude-sonnet-4-6") == (3.00, 15.00)
    assert lookup_model_pricing("gemini-2.5-flash") == (0.30, 2.50)
    assert lookup_model_pricing("meta-llama/llama-3.3-70b-instruct") == (0.59, 0.79)

    # Third-party OpenAI-compat APIs disable OpenAI-only strict:true so tool calls never 400
    for url, model in (
        ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash"),
        ("https://api.x.ai/v1", "grok-4.7"),
        ("https://api.mistral.ai/v1", "mistral-large-4"),
        ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "qwen4-max"),
        ("https://api.moonshot.ai/v1", "kimi-k3.1-pro"),
        ("https://api.z.ai/api/paas/v4", "glm-5.4"),
        ("https://api.minimax.io/v1", "minimax-m4"),
        ("https://api.cohere.ai/compatibility/v1", "command-a-plus"),
        ("https://api.fireworks.ai/inference/v1", "qwen4-35b"),
        ("https://api.cerebras.ai/v1", "llama-4-maverick"),
        ("https://api.groq.com/openai/v1", "llama-4-maverick"),
    ):
        caps = capabilities_for_endpoint(url, model)
        assert caps.supports_fsm_strict is False
        assert caps.use_responses_api is False

    # OpenAI & vLLM keep FSM strict enabled
    oai_caps = capabilities_for_endpoint("https://api.openai.com/v1", "gpt-6.2-sol")
    assert oai_caps.supports_fsm_strict is True
    assert oai_caps.use_responses_api is True


def test_parse_provider_models_payload_handles_openai_anthropic_and_ollama() -> None:
    oai = parse_provider_models_payload({"data": [{"id": "gpt-6.3-astra"}, {"id": "models/gemini-4-neon"}]})
    assert oai == ["gemini-4-neon", "gpt-6.3-astra"]
    oll = parse_provider_models_payload({"models": [{"name": "qwen3:32b"}, {"name": "qwen3:14b"}]})
    assert oll == ["qwen3:14b", "qwen3:32b"]


def test_anthropic_multiturn_conversion_and_response_parsing() -> None:
    msgs = [
        {"role": "user", "content": "Check charge ch_123 and refund $10."},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_charge", "arguments": '{"charge_id":"ch_123"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "name": "get_charge", "content": '{"status":"paid"}'},
    ]
    converted = AnthropicBackend._messages_to_anthropic(msgs)
    assert len(converted) == 3
    assert converted[1]["role"] == "assistant"
    assert converted[1]["content"][0]["type"] == "tool_use"
    assert converted[1]["content"][0]["input"] == {"charge_id": "ch_123"}
    assert converted[2]["role"] == "user"
    assert converted[2]["content"][0]["type"] == "tool_result"
    assert converted[2]["content"][0]["tool_use_id"] == "call_1"

    # Normal tool_use + thinking response
    parsed = AnthropicBackend.parse_messages_body(
        {
            "model": "claude-sonnet-4-6",
            "stop_reason": "tool_use",
            "content": [
                {"type": "thinking", "thinking": "x" * 160},
                {"type": "tool_use", "id": "tu_1", "name": "create_refund", "input": {"amount_cents": 1000}},
            ],
            "usage": {"input_tokens": 500, "output_tokens": 90},
        },
        default_model="claude-sonnet-4-6",
        latency_ms=420.0,
    )
    assert parsed.finish_reason == "tool_calls"
    assert parsed.tool_calls[0].name == "create_refund"
    assert parsed.tool_calls[0].arguments == {"amount_cents": 1000}
    assert parsed.reasoning_tokens == 40
    assert parsed.completion_tokens == 50

    # Refusal stop_reason (e.g. Claude Opus reasoning-extraction refusal)
    refused = AnthropicBackend.parse_messages_body(
        {
            "model": "claude-opus-5",
            "stop_reason": "refusal",
            "content": [{"type": "text", "text": "Cannot reveal internal reasoning."}],
            "usage": {"input_tokens": 200, "output_tokens": 12},
        },
        default_model="claude-opus-5",
        latency_ms=250.0,
    )
    assert refused.finish_reason == "refusal"
    assert refused.stop_reason == "refusal"
    assert refused.refusal_category == "anthropic_refusal"


def test_cross_provider_backend_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")
    monkeypatch.setenv("XAI_API_KEY", "xai-test")
    monkeypatch.setenv("MISTRAL_API_KEY", "mis-test")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "qwen-test")
    monkeypatch.setenv("MOONSHOT_API_KEY", "moon-test")
    monkeypatch.setenv("ZAI_API_KEY", "zai-test")
    monkeypatch.setenv("MINIMAX_API_KEY", "mm-test")
    monkeypatch.setenv("COHERE_API_KEY", "coh-test")
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test")
    monkeypatch.setenv("CEREBRAS_API_KEY", "cer-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")

    anth = _build_live_backend("anthropic:claude-sonnet-5-5@medium")
    assert isinstance(anth, AnthropicBackend)
    assert anth.model == "claude-sonnet-5-5"
    assert anth.capabilities.effort_override == "medium"

    gem = _build_live_backend("gemini:gemini-3.8-flash")
    assert isinstance(gem, OpenAICompatBackend)
    assert "generativelanguage.googleapis.com" in gem.base_url
    assert gem.model == "gemini-3.8-flash"

    xai = _build_live_backend("xai:grok-4.7")
    assert isinstance(xai, OpenAICompatBackend)
    assert "api.x.ai" in xai.base_url
    assert xai.capabilities.supports_fsm_strict is False

    mis = _build_live_backend("mistral:mistral-large-4")
    assert isinstance(mis, OpenAICompatBackend)
    assert "api.mistral.ai" in mis.base_url

    qw = _build_live_backend("qwen:qwen4-max")
    assert isinstance(qw, OpenAICompatBackend)
    assert "dashscope" in qw.base_url

    kimi = _build_live_backend("moonshot:kimi-k3.1-pro")
    assert isinstance(kimi, OpenAICompatBackend)
    assert "api.moonshot.ai" in kimi.base_url

    glm = _build_live_backend("zai:glm-5.4")
    assert isinstance(glm, OpenAICompatBackend)
    assert "api.z.ai" in glm.base_url

    mm = _build_live_backend("minimax:minimax-m4")
    assert isinstance(mm, OpenAICompatBackend)
    assert "api.minimax.io" in mm.base_url

    coh = _build_live_backend("cohere:command-a-plus")
    assert isinstance(coh, OpenAICompatBackend)
    assert "api.cohere.ai" in coh.base_url

    fw = _build_live_backend("fireworks:qwen4-35b")
    assert isinstance(fw, OpenAICompatBackend)
    assert "api.fireworks.ai" in fw.base_url

    cer = _build_live_backend("cerebras:llama-4-maverick")
    assert isinstance(cer, OpenAICompatBackend)
    assert "api.cerebras.ai" in cer.base_url

    or_b = _build_live_backend("openrouter:deepseek/deepseek-flash")
    assert isinstance(or_b, OpenAICompatBackend)
    assert "openrouter.ai" in or_b.base_url

    oll = _build_live_backend("ollama:qwen3:14b")
    assert isinstance(oll, OpenAICompatBackend)
    assert ":11434" in oll.base_url
    assert oll.model == "qwen3:14b"
