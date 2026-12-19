"""Interleaved reasoning replay (MSWEA_INTERLEAVED_REASONING / OPENHANDS_REASONING_REPLAY_FIELD)."""

from unittest.mock import MagicMock, patch

import pytest

from minisweagent.models.litellm_model import LitellmModel


def _response(reasoning_content=None, psf=None):
    tool_call = MagicMock()
    tool_call.function.name = "bash"
    tool_call.function.arguments = '{"command": "ls"}'
    tool_call.id = "call_1"
    response = MagicMock()
    response.choices = [MagicMock()]
    msg = response.choices[0].message
    msg.tool_calls = [tool_call]
    msg.reasoning_content = reasoning_content
    msg.provider_specific_fields = psf or {}
    msg.reasoning = None
    msg.model_dump.return_value = {"role": "assistant", "content": "", "reasoning_content": reasoning_content}
    response.model_dump.return_value = {}
    return response


def _two_turns(monkeypatch, env, first):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with (
        patch("minisweagent.models.litellm_model.litellm.completion") as completion,
        patch("minisweagent.models.litellm_model.litellm.completion_cost", return_value=0.001),
    ):
        completion.return_value = first
        model = LitellmModel(model_name="hosted_vllm/m", cost_tracking="ignore_errors")
        messages = [{"role": "user", "content": "task"}]
        messages.append(model.query(messages))
        completion.return_value = _response()
        model.query(messages)
        return messages[-1], completion.call_args.kwargs["messages"][-1]


@pytest.mark.parametrize(("field", "other"), [("reasoning", "reasoning_content"), ("reasoning_content", "reasoning")])
def test_replay_under_configured_field(monkeypatch, field, other):
    stored, sent = _two_turns(
        monkeypatch,
        {"MSWEA_INTERLEAVED_REASONING": "1", "OPENHANDS_REASONING_REPLAY_FIELD": field},
        _response(reasoning_content="I should list files."),
    )
    assert stored[field] == "I should list files."
    assert other not in stored
    assert sent[field] == "I should list files."  # re-sent with the history
    assert "extra" not in sent


def test_replay_reads_provider_specific_fields(monkeypatch):
    stored, _ = _two_turns(
        monkeypatch,
        {"MSWEA_INTERLEAVED_REASONING": "1", "OPENHANDS_REASONING_REPLAY_FIELD": "reasoning"},
        _response(psf={"reasoning": "from psf"}),
    )
    assert stored["reasoning"] == "from psf"


def test_enabled_by_default(monkeypatch):
    for k in ("MSWEA_INTERLEAVED_REASONING", "OPENHANDS_INTERLEAVED_REASONING", "OPENHANDS_REASONING_REPLAY_FIELD"):
        monkeypatch.delenv(k, raising=False)
    stored, sent = _two_turns(monkeypatch, {}, _response(reasoning_content="cot"))
    assert stored["reasoning"] == "cot" and "reasoning_content" not in stored
    assert sent["reasoning"] == "cot"


@pytest.mark.parametrize(
    "env",
    [
        {"MSWEA_INTERLEAVED_REASONING": "0"},
        {"MSWEA_INTERLEAVED_REASONING": "false"},
        {"OPENHANDS_INTERLEAVED_REASONING": "0"},
    ],
)
def test_disabled_keeps_upstream_message(monkeypatch, env):
    monkeypatch.delenv("MSWEA_INTERLEAVED_REASONING", raising=False)
    monkeypatch.delenv("OPENHANDS_INTERLEAVED_REASONING", raising=False)
    stored, _ = _two_turns(monkeypatch, env, _response(reasoning_content="cot"))
    assert stored["reasoning_content"] == "cot" and "reasoning" not in stored
