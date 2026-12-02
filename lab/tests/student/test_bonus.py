from __future__ import annotations

from types import SimpleNamespace

import pytest

import agent_advanced
import agent_baseline
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from memory_store import parse_profile


def test_confidence_threshold_controls_persistent_recall(config):
    question = "Hiện tại mình đang ở đâu?"
    tentative = "Có lẽ mình sống ở Huế."
    confirmed = "Mình đang sống ở Đà Nẵng."

    config.confidence_threshold = 0.3
    permissive = AdvancedAgent(config, force_offline=True)
    permissive.reply("loose", "learn", tentative)
    assert "Huế" in permissive.reply("loose", "recall", question)["response"]

    config.confidence_threshold = 0.7
    strict = AdvancedAgent(config, force_offline=True)
    strict.reply("strict", "learn", tentative)
    assert "Huế" not in strict.reply("strict", "unconfirmed", question)["response"]
    assert strict.memory_file_size("strict") == 0

    strict.reply("strict", "learn", confirmed + " Có lẽ mình sống ở Huế.")
    assert parse_profile(strict.profile_store.read_text("strict"))["location"] == "Đà Nẵng"
    assert "Đà Nẵng" in strict.reply("strict", "confirmed", question)["response"]


def test_memory_decay_refresh_expiry_and_restart(config, monkeypatch):
    clock = [100]
    monkeypatch.setattr(agent_advanced, "time", lambda: clock[0], raising=False)
    monkeypatch.setenv("PROFILE_TTL_SECONDS", "10")
    agent = AdvancedAgent(config, force_offline=True)
    agent.reply("reader", "learn", "Mình tên là Mai Anh. Mình ở Vinh.")

    clock[0] = 106
    agent.reply("reader", "refresh", "Mình vẫn ở Vinh.")
    clock[0] = 110
    restarted = AdvancedAgent(config, force_offline=True)
    result = restarted.reply("reader", "first", "Mình tên gì và hiện ở đâu?")["response"]
    assert "Mai Anh" not in result and "Vinh" in result
    assert parse_profile(restarted.profile_store.read_text("reader")) == {"location": "Vinh"}

    clock[0] = 115
    assert "Vinh" in restarted.reply("reader", "before", "Mình đang ở đâu?")["response"]
    clock[0] = 116
    assert "Vinh" not in restarted.reply("reader", "after", "Mình đang ở đâu?")["response"]

    monkeypatch.setenv("PROFILE_TTL_SECONDS", "0")
    permanent = AdvancedAgent(config, force_offline=True)
    permanent.reply("reader", "learn", "Mình ở Bắc Ninh.")
    clock[0] += 1_000
    assert "Bắc Ninh" in permanent.reply("reader", "later", "Mình đang ở đâu?")["response"]

    monkeypatch.setenv("PROFILE_TTL_SECONDS", "10")
    upgraded = AdvancedAgent(config, force_offline=True)
    assert "Bắc Ninh" in upgraded.reply("reader", "old-profile", "Mình đang ở đâu?")["response"]


def test_live_provider_context_and_force_offline(config, monkeypatch):
    config.live_mode = True
    calls = []

    class Model:
        def invoke(self, messages):
            calls.append(messages)
            return SimpleNamespace(content="Đã nhận.", usage_metadata={"input_tokens": 42})

    def build(provider):
        assert provider is config.model
        return Model()

    monkeypatch.setattr(agent_advanced, "build_chat_model", build, raising=False)
    monkeypatch.setattr(agent_baseline, "build_chat_model", build, raising=False)
    baseline = BaselineAgent(config)
    advanced = AdvancedAgent(config)
    offline = AdvancedAgent(config, force_offline=True)
    for agent in (baseline, advanced):
        agent.reply("reader", "learn", "Mình tên là Mai Anh.")
        result = agent.reply("reader", "recall", "Mình tên gì?")
        assert result["mode"] == "live"
        assert result["provider_input_tokens"] == 42
        assert calls[-1][-1] == {"role": "user", "content": "Mình tên gì?"}
        assert sum(turn["content"] == "Mình tên gì?" for turn in calls[-1]) == 1
    assert "Mai Anh" not in str(calls[1])
    assert "Mai Anh" in str(calls[3])
    assert offline.reply("reader", "offline", "Mình tên gì?")["mode"] == "offline"
    assert len(calls) == 4


@pytest.mark.parametrize("module,agent_type", [
    (agent_baseline, BaselineAgent), (agent_advanced, AdvancedAgent),
])
def test_failed_live_call_does_not_remember_unsent_turn(config, monkeypatch, module, agent_type):
    config.live_mode = True

    class FlakyModel:
        def invoke(self, messages):
            if any("Mai Anh" in turn["content"] for turn in messages):
                raise RuntimeError("Provider unavailable")
            return SimpleNamespace(content="Đã nhận.")

    monkeypatch.setattr(module, "build_chat_model", lambda _: FlakyModel(), raising=False)
    agent = agent_type(config)
    with pytest.raises(RuntimeError, match="Provider unavailable"):
        agent.reply("reader", "thread", "Mình tên là Mai Anh.")
    assert agent.token_usage("thread") == agent.memory_file_size("reader") == 0
    assert agent.reply("reader", "thread", "Mình tên gì?")["mode"] == "live"
