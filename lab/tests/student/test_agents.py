from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore


def make_config(tmp_path: Path):
    """Keep test profiles and configuration independent of the repository state."""
    return replace(
        load_config(tmp_path),
        state_dir=tmp_path / "state",
        compact_threshold_tokens=90,
        compact_keep_messages=2,
        live_mode=False,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    assert store.read_text("Reader") == ""
    path = store.write_text("Reader", "cacao, cacao")
    store.write_text("reader", "trà")
    assert path == store.path_for("Reader")
    assert path.name == "User.md"
    assert store.edit_text("Reader", "cacao", "sữa")
    assert not store.edit_text("Reader", "nước", "trà")
    assert UserProfileStore(store.root_dir).read_text("Reader") == "sữa, cacao"
    assert store.read_text("reader") == "trà"


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    memory = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    memory.append("long", "user", "Mình tên là Bảo Trâm.")
    for index in range(8):
        memory.append("long", "user", f"Ghi chú {index}. " * 45)
    tail = [{"role": "user", "content": "Hôm nay mình đọc sách."},
            {"role": "assistant", "content": "Mình đã ghi nhận."}]
    for turn in tail:
        memory.append("long", turn["role"], turn["content"])

    context = memory.context("long")
    assert context["messages"] == tail
    assert "Bảo Trâm" in context["summary"]
    assert context["compactions"] > 1
    assert memory.compaction_count("unseen") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    greeting = "Mình tên là Bảo Trâm. Mình ở Phan Thiết. Mình nuôi một bé mèo tam thể."
    for agent in (baseline, advanced):
        agent.reply("reader", "old", greeting)
    advanced.reply("reader", "old", "Mình làm kỹ sư dữ liệu.")
    advanced.reply("reader", "old", "Mình ở Phan Thiết, giờ mình chuyển sang Quy Nhơn.")
    corrected_profile = advanced.profile_store.read_text("reader")
    for noise in (
        "Hôm nay mình ở Hà Nội để họp.",
        "Tôi ở Đà Lạt để dự họp.",
        "Tôi đang ở Hà Nội hai ngày để gặp đối tác.",
        "Mình đang ở Hà Nội à",
        "Mình đùa thôi, mình làm bác sĩ.",
        "Mình nói vui thôi, mình đang làm bác sĩ.",
        "Bạn mình đang làm bác sĩ.",
        "Mình đang làm bài tập.",
    ):
        advanced.reply("reader", "old", noise)
        assert advanced.profile_store.read_text("reader") == corrected_profile, noise
    advanced.reply("another", "old", "Mình tên là Ngọc Mai. Mình ở Vinh.")
    assert "Bảo Trâm" in baseline.reply("reader", "old", "Mình tên gì?")["response"]
    assert "Bảo Trâm" not in baseline.reply("reader", "new", "Mình tên gì?")["response"]

    reopened = AdvancedAgent(config, force_offline=True)
    before_recall = reopened.profile_store.read_text("reader")
    question = "Nhắc lại giúp mình tên, nghề và nơi ở hiện tại. Cho mình biết mình nuôi con gì."
    result = reopened.reply("reader", "new", question)["response"]
    assert all(value in result for value in ("Bảo Trâm", "Quy Nhơn", "kỹ sư dữ liệu", "mèo tam thể"))
    assert all(value not in result for value in ("Phan Thiết", "Ngọc Mai", "Vinh", "Hà Nội", "bác sĩ"))
    assert reopened.profile_store.read_text("reader") == before_recall


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for index in range(24):
        message = f"Bản ghi {index}. " + "Bối cảnh về cách tổ chức thư viện trường học. " * 14
        for agent in (baseline, advanced):
            agent.reply("reader", "long", message)

    assert advanced.compaction_count("long") > 0
    assert advanced.token_usage("long") == baseline.token_usage("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")
