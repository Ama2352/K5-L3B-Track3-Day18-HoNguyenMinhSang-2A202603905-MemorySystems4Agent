from __future__ import annotations

import argparse
import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import LabConfig, load_config
from memory_store import estimate_tokens


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def _matched_count(answer: str, expected: list[str]) -> int:
    normalized = unicodedata.normalize("NFC", answer).casefold()
    return sum(
        bool(value) and unicodedata.normalize("NFC", value).casefold() in normalized
        for value in expected
    )


def recall_points(answer: str, expected: list[str]) -> float:
    matched = _matched_count(answer, expected)
    if not matched:
        return 0.0
    return 1.0 if matched == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Award up to four points for coverage and one for concise matching answers."""
    matched = _matched_count(answer, expected)
    if not matched:
        return 0.0
    return 4.0 * matched / len(expected) + float(estimate_tokens(answer) <= 45)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    memory_before = sum(agent.memory_file_size(user) for user in users)
    threads = []
    recall_scores = []
    quality_scores = []
    for index, conversation in enumerate(conversations):
        user = conversation["user_id"]
        training_thread = f"conversation-{index}-training"
        threads.append(training_thread)
        for message in conversation["turns"]:
            agent.reply(user, training_thread, message)

        for question_index, item in enumerate(conversation["recall_questions"]):
            recall_thread = f"conversation-{index}-recall-{question_index}"
            threads.append(recall_thread)
            answer = agent.reply(user, recall_thread, item["question"])["response"]
            expected = item["expected_contains"]
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))

    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=mean(recall_scores) if recall_scores else 0.0,
        response_quality=mean(quality_scores) if quality_scores else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user) for user in users) - memory_before,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    lines = [
        "| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | "
        "Response quality | Memory growth (bytes) | Compactions |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row.agent_name} | {row.agent_tokens_only} | {row.prompt_tokens_processed} | "
            f"{row.recall_score:.4f} | {row.response_quality:.2f} | "
            f"{row.memory_growth_bytes} | {row.compactions} |"
        )
    return "\n".join(lines)


def run_live_comparison(config: LabConfig) -> None:
    """Compare both agents on an isolated, synthetic two-turn conversation."""
    print(f"## Bonus B3 ({config.model.provider}, {config.model.model_name})")
    print("| Agent | Mode | Fresh-thread recall | Estimated prompt tokens | Provider input tokens | Seconds |")
    print("|---|---|---:|---:|---:|---:|")
    expected = ["Mai Anh", "Quy Nhơn"]
    with TemporaryDirectory(prefix="memory-lab-live-") as state_dir:
        for agent_type, label in ((BaselineAgent, "Baseline"), (AdvancedAgent, "Advanced")):
            for mode in ("offline", "live"):
                isolated = replace(config, state_dir=Path(state_dir) / f"{label}-{mode}")
                agent = agent_type(isolated, force_offline=mode == "offline")
                start = perf_counter()
                learned = agent.reply("demo", "learn", "Mình tên là Mai Anh. Mình đang sống ở Quy Nhơn.")
                recall = agent.reply("demo", "recall", "Mình tên gì và đang sống ở đâu?")
                elapsed = perf_counter() - start
                if learned["mode"] != mode or recall["mode"] != mode:
                    raise RuntimeError(f"The {mode} path was not selected.")
                estimated = agent.prompt_token_usage("learn") + agent.prompt_token_usage("recall")
                token_counts = [turn.get("provider_input_tokens") for turn in (learned, recall)]
                actual = sum(token_counts) if all(count is not None for count in token_counts) else None
                score = recall_points(recall["response"], expected)
                print(f"| {label} | {mode} | {score:.1f} | {estimated} | "
                      f"{actual if actual is not None else '—'} | {elapsed:.2f} |")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare memory systems on the lab datasets.")
    parser.add_argument("--live", action="store_true", help="Run the optional synthetic offline/live comparison.")
    args = parser.parse_args()
    config = load_config(Path(__file__).resolve().parents[2])
    if args.live:
        if not config.live_mode:
            parser.error("--live needs a configured LLM_PROVIDER and LAB_FORCE_OFFLINE=0")
        run_live_comparison(config)
        return
    suites = (
        ("Standard", "conversations.json"),
        ("Long-Context Stress", "advanced_long_context.json"),
    )
    agents = (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent))
    for label, filename in suites:
        conversations = load_conversations(config.data_dir / filename)
        with TemporaryDirectory(prefix="memory-lab-") as state_dir:
            rows = []
            for name, agent_type in agents:
                isolated = replace(config, state_dir=Path(state_dir) / name, live_mode=False)
                agent = agent_type(isolated, force_offline=True)
                rows.append(run_agent_benchmark(name, agent, conversations, isolated))

        turns = sum(len(conversation["turns"]) for conversation in conversations)
        questions = sum(len(conversation["recall_questions"]) for conversation in conversations)
        print(f"## {label} ({len(conversations)} conversations, {turns} turns, {questions} recall questions)")
        print()
        print(format_rows(rows))
        print()


if __name__ == "__main__":
    main()
