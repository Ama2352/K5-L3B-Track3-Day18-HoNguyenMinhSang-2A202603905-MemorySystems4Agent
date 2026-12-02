from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_baseline import answer_recall, recall_fields, register_thread
from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_updates,
    parse_profile,
    profile_lines,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Offline agent with recent turns, compacted history, and a persistent profile."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            # The current user message must always be available in full.
            keep_messages=max(1, self.config.compact_keep_messages),
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.thread_scopes: dict[str, set[str]] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, register_thread(self.thread_scopes, user_id, thread_id), message)

    def token_usage(self, thread_id: str) -> int:
        return sum(self.thread_tokens.get(key, 0) for key in self.thread_scopes.get(thread_id, ()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(self.thread_prompt_tokens.get(key, 0) for key in self.thread_scopes.get(thread_id, ()))

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self.thread_scopes.get(thread_id, ()))

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        updates = extract_profile_updates(message)
        if updates:
            profile = self.profile_store.read_text(user_id)
            facts = parse_profile(profile)
            corrected = {**facts, **updates}
            if corrected != facts:
                fact_lines = set(profile_lines(facts))
                notes = [
                    line for line in profile.splitlines()
                    if line != "# User" and line.strip() and line not in fact_lines
                ]
                body = ["# User", "", *profile_lines(corrected)]
                if notes:
                    body.extend(["", *notes])
                self.profile_store.write_text(user_id, "\n".join(body) + "\n")

        self.compact_memory.append(thread_id, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(thread_id, "assistant", response)
        self.thread_tokens[thread_id] = self.thread_tokens.get(thread_id, 0) + (
            estimate_tokens(message) + estimate_tokens(response)
        )
        self.thread_prompt_tokens[thread_id] = self.thread_prompt_tokens.get(thread_id, 0) + prompt_tokens
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(thread_id)
        return (
            estimate_tokens(self.profile_store.read_text(user_id))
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
        """Reserved for the optional live mode."""
        raise NotImplementedError
