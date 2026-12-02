from __future__ import annotations

import os
from copy import deepcopy
from dataclasses import dataclass
from time import time
from typing import Any

from agent_baseline import LIVE_INSTRUCTIONS, answer_recall, invoke_live, recall_fields, register_thread
from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager,
    UserProfileStore,
    confident_profile_updates,
    estimate_tokens,
    extract_profile_updates,
    parse_profile,
    profile_context_text,
    update_profile_text,
)
from model_provider import build_chat_model


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Agent with recent turns, compacted history, and a persistent profile."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_ttl_seconds = int(os.getenv("PROFILE_TTL_SECONDS", "0"))
        if self.profile_ttl_seconds < 0:
            raise ValueError("PROFILE_TTL_SECONDS must be non-negative")
        if not 0 <= self.config.confidence_threshold <= 1:
            raise ValueError("PROFILE_CONFIDENCE_THRESHOLD must be between 0 and 1")
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            # The current user message must always be available in full.
            keep_messages=max(1, self.config.compact_keep_messages),
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.thread_scopes: dict[str, set[str]] = {}
        self.langchain_agent = (
            self._maybe_build_langchain_agent() if self.config.live_mode and not force_offline else None
        )

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = register_thread(self.thread_scopes, user_id, thread_id)
        if self.langchain_agent is None:
            return self._reply_offline(user_id, key, message)
        return self._reply_live(user_id, key, message)

    def token_usage(self, thread_id: str) -> int:
        return sum(self.thread_tokens.get(key, 0) for key in self.thread_scopes.get(thread_id, ()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(self.thread_prompt_tokens.get(key, 0) for key in self.thread_scopes.get(thread_id, ()))

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self.thread_scopes.get(thread_id, ()))

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        profile = self.profile_store.read_text(user_id)
        updated = self._updated_profile(profile, message)
        if updated != profile:
            self.profile_store.write_text(user_id, updated)

        self.compact_memory.append(thread_id, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(thread_id, "assistant", response)
        self._record_turn(thread_id, message, response, prompt_tokens)
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _reply_live(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        profile = self.profile_store.read_text(user_id)
        updated = self._updated_profile(profile, message)
        memory = self.compact_memory
        pending = CompactMemoryManager(
            threshold_tokens=memory.threshold_tokens,
            keep_messages=memory.keep_messages,
            state={thread_id: deepcopy(memory.context(thread_id))},
        )
        pending.append(thread_id, "user", message)
        context = pending.context(thread_id)
        instructions = LIVE_INSTRUCTIONS + " Ưu tiên hồ sơ hiện tại nếu bản tóm tắt hoặc lượt cũ mâu thuẫn."
        prompt = [{"role": "system", "content": instructions}]
        if updated:
            prompt.append({"role": "system", "content": "Hồ sơ hiện tại:\n" + profile_context_text(updated)})
        if context["summary"]:
            prompt.append({"role": "system", "content": "Tóm tắt lượt cũ:\n" + context["summary"]})
        prompt.extend(context["messages"])

        response, provider_tokens = invoke_live(self.langchain_agent, prompt)
        prompt_tokens = sum(estimate_tokens(turn["content"]) for turn in prompt)
        pending.append(thread_id, "assistant", response)
        if updated != profile:
            self.profile_store.write_text(user_id, updated)
        memory.state[thread_id] = pending.context(thread_id)
        self._record_turn(thread_id, message, response, prompt_tokens)
        return {
            "response": response, "prompt_tokens": prompt_tokens, "mode": "live",
            "provider_input_tokens": provider_tokens,
        }

    def _record_turn(self, thread_id: str, message: str, response: str, prompt_tokens: int) -> None:
        self.thread_tokens[thread_id] = self.thread_tokens.get(thread_id, 0) + (
            estimate_tokens(message) + estimate_tokens(response)
        )
        self.thread_prompt_tokens[thread_id] = self.thread_prompt_tokens.get(thread_id, 0) + prompt_tokens

    def _updated_profile(self, profile: str, message: str) -> str:
        updates = confident_profile_updates(message, self.config.confidence_threshold)
        return update_profile_text(
            profile, updates,
            now=int(time()) if self.profile_ttl_seconds else 0,
            ttl_seconds=self.profile_ttl_seconds,
        )

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(thread_id)
        return (
            estimate_tokens(profile_context_text(self.profile_store.read_text(user_id)))
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(turn["content"]) for turn in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        fields = recall_fields(message)
        if not fields:
            return answer_recall(fields, {})
        context = self.compact_memory.context(thread_id)
        facts = parse_profile(context["summary"])
        for turn in context["messages"]:
            if turn["role"] == "user":
                facts.update(extract_profile_updates(turn["content"]))
        # A different thread may have corrected a fact after this context was compacted.
        facts.update(parse_profile(self.profile_store.read_text(user_id)))
        return answer_recall(fields, facts)

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
