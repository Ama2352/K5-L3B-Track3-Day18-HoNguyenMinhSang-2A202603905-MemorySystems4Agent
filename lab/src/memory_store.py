from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile

from vi_text import find_known_locations, normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Approximate tokens using four normalized characters per token."""
    return (len(normalize_text(text)) + 3) // 4


@dataclass
class UserProfileStore:
    """Store profiles as UTF-8 Markdown, one file per user."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        # Lowercase hex preserves distinct IDs on case-insensitive filesystems.
        encoded = user_id.encode("utf-8").hex()
        if not encoded or len(encoded) > 240:
            raise ValueError("User ID must encode to 1–120 bytes")
        root = self.root_dir.resolve()
        path = root / f"user-{encoded}" / "User.md"
        if path.resolve() != path or path.is_symlink() or path.parent.is_symlink():
            raise ValueError("Profile location must not use aliases")
        return path

    def read_text(self, user_id: str) -> str:
        try:
            return self.path_for(user_id).read_bytes().decode("utf-8")
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as output:
            pending = Path(output.name)
            try:
                output.write(content.encode("utf-8"))
                output.close()
                pending.replace(path)
            finally:
                output.close()
                pending.unlink(missing_ok=True)
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        content = self.read_text(user_id)
        if not search_text or search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        try:
            return self.path_for(user_id).stat().st_size
        except FileNotFoundError:
            return 0


_SELF = r"(?:mình|tôi|em|tớ)"
_QUESTION = re.compile(
    r"\?|^(?:nếu|giả sử|có phải|liệu|đâu|tại sao|nhắc lại|tóm tắt|cho mình biết)\b|"
    r"\b(?:là gì|ở đâu|tên gì|làm gì|con gì|phải không|đúng không|như thế nào|muốn hỏi)\b|"
    r"\b(?:à|hả|ư|nhỉ)\s*[.!]?$",
    re.IGNORECASE,
)
_OTHER_OWNER = re.compile(
    r"\b(?:bạn|anh|chị|con|đồng nghiệp|người yêu|sếp|bố|mẹ|chồng|vợ)\s+(?:của\s+)?$",
    re.IGNORECASE,
)
_JOKE = re.compile(
    r"\b(?:đùa thôi|đùa rằng|đùa cho vui|nói đùa|nói vui thôi|giỡn thôi|chỉ là câu đùa)\b",
    re.IGNORECASE,
)
_TEMPORARY_VISIT = re.compile(
    r"\b(?:để\s+(?:(?:đi|dự)\s+)?họp|để\s+(?:đi\s+)?(?:gặp|làm việc với)\s+(?:khách hàng|đối tác)"
    r"|đi họp|công tác|du lịch|dự hội)\b",
    re.IGNORECASE,
)
_CLAUSE_BREAK = re.compile(
    r"\s+(?:chứ|dù|nhưng|để|cho|hơn là)\s+|[,;.!]+|"
    r"\s+và\s+(?=(?:(?:đang|hiện|vẫn)\s+)?(?:làm|ở|sống|muốn|nuôi)\b)",
    re.IGNORECASE,
)

_ASSERTIONS = {
    "name": rf"\b(?:{_SELF}\s+tên(?:\s+là)?|tên\s+{_SELF}\s+là)\s+",
    "location": (
        rf"\b(?:{_SELF}\s+(?:(?:hiện(?: tại)?|đang|vẫn|đã)\s+)*"
        rf"(?:chuyển\s+(?:sang|đến|về)\s+)?(?:sống\s+(?:ở|tại)|ở)|"
        rf"{_SELF}\s+(?:đã\s+)?chuyển\s+(?:đến|về)|"
        rf"hiện(?: tại)?\s+(?:{_SELF}\s+)?ở|"
        rf"nơi ở(?: hiện tại)?(?: của {_SELF})?\s+(?:là|đã cập nhật từ .+? sang))\s+"
    ),
    "profession": (
        rf"\b(?:{_SELF}\s+(?:(?:đang|hiện|vẫn)\s+)*làm(?!\s+việc\b)|"
        rf"đang làm(?!\s+việc\b)|nghề(?: nghiệp)?(?: hiện tại| của {_SELF})?\s+(?:thì\s+)?"
        rf"(?:vẫn\s+)?là|giờ\s+(?:{_SELF}\s+)?chuyển sang)\s+"
    ),
    "response_style": (
        rf"\b(?:{_SELF}\s+(?:vẫn\s+)?muốn\s+(?:bạn\s+)?"
        rf"(?:style trả lời|câu trả lời|trả lời)|hãy trả lời|style trả lời.*?giữ nguyên:)\s*"
    ),
    "interests": rf"\b{_SELF}\s+(?:vẫn\s+)?(?:đang\s+)?(?:quan tâm(?:\s+nhiều)?\s+đến\s+|thích\s+)",
    "favorite_drink": rf"\b(?:đồ uống yêu thích(?: của {_SELF})?\s+là|{_SELF}\s+thích uống)\s+",
    "favorite_food": rf"\b(?:món ăn yêu thích(?: của {_SELF})?\s+là|{_SELF}\s+thích ăn)\s+",
    "pet": rf"\b{_SELF}\s+(?:đang\s+)?nuôi\s+",
}
_ASSERTIONS = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in _ASSERTIONS.items()}


def _asserted_value(key: str, following: str) -> str:
    if key == "location":
        locations = find_known_locations(following)
        if locations and locations[0][1] == 0:
            location = locations[0][0]
            clause = re.split(r"[,;.!]", following[len(location):], maxsplit=1)[0]
            return "" if _TEMPORARY_VISIT.search(clause) else location
        following = re.split(r"\s+(?:trong|từ|được|vài|cùng)\s+", following, maxsplit=1)[0]
        if _TEMPORARY_VISIT.search(following.split(",", maxsplit=1)[0]):
            return ""
    if key in {"response_style", "interests"}:
        return re.split(r"[.!;]|\s+(?:khi|hơn là|nhưng)\s+", following, maxsplit=1)[0]
    return _CLAUSE_BREAK.split(following, maxsplit=1)[0]


def extract_profile_updates(message: str) -> dict[str, str]:
    """Extract positive first-person assertions and explicit corrections."""
    updates = {}
    for sentence in split_sentences(message):
        if _QUESTION.search(sentence):
            continue
        assertions = sorted(
            (match.start(), key, match)
            for key, pattern in _ASSERTIONS.items()
            for match in pattern.finditer(sentence)
        )
        for start, key, match in assertions:
            cue = match.group().casefold()
            preceding = sentence[:start]
            following = sentence[match.end():]
            if _OTHER_OWNER.search(preceding) or _JOKE.search(preceding):
                continue
            if _JOKE.search(following.split(",", maxsplit=1)[0]):
                continue
            if key == "profession" and "chuyển sang" in cue:
                locations = find_known_locations(following)
                if locations and locations[0][1] == 0:
                    key = "location"
            value = _asserted_value(key, following).strip(" \t,.:!?")
            if not value or len(value) > 150:
                continue
            if key == "profession" and re.match(
                r"(?:việc|code|bài|đồ án|dự án|thí nghiệm|chuyện|ở|sống|một (?:bài|dự án))\b",
                value,
                re.I,
            ):
                continue
            if key == "interests" and "quan tâm" not in cue and not re.search(r",|\bvà\b", value, re.I):
                continue
            if key == "response_style":
                value = re.sub(r"^(?:theo dạng|thành|theo|ngắn và)\s+", "", value, flags=re.I)
                if re.search(r"\bngắn\b", value, re.I) and "ngắn gọn" not in value.casefold():
                    value = f"ngắn gọn, {value}"
                if not re.search(r"bullet|ngắn|gọn|chi tiết|ví dụ|cấu trúc", value, re.I):
                    continue
            updates[key] = value
    return updates


def profile_lines(facts: dict[str, str]) -> list[str]:
    return [f"- {label}: {facts[key]}" for key, label in PROFILE_FIELDS.items() if key in facts]


def parse_profile(text: str) -> dict[str, str]:
    keys = {label: key for key, label in PROFILE_FIELDS.items()}
    facts = {}
    for line in text.splitlines():
        label, separator, value = line.removeprefix("- ").partition(": ")
        if separator and label in keys and value.strip():
            facts[keys[label]] = value.strip()
    return facts


_TENTATIVE = re.compile(
    r"\b(?:có lẽ|có thể|hình như|chắc là|chưa chắc|mình đoán)\b",
    re.IGNORECASE,
)
_LAST_SEEN = re.compile(r"<!-- last-seen ([a-z_]+) (-?\d+) -->")


def confident_profile_updates(message: str, threshold: float) -> dict[str, str]:
    """Treat direct statements as stronger evidence than hedged statements."""
    updates = {}
    for sentence in split_sentences(message):
        score = 0.45 if _TENTATIVE.search(sentence) else 0.95
        if score >= threshold:
            updates.update(extract_profile_updates(sentence))
    return updates


def update_profile_text(
    text: str, updates: dict[str, str], *, now: int, ttl_seconds: int,
) -> str:
    """Expire only timestamped facts and refresh dates only on confirmation."""
    facts = parse_profile(text)
    seen = {}
    for line in text.splitlines():
        marker = _LAST_SEEN.fullmatch(line)
        if marker and marker[1] in facts:
            seen[marker[1]] = int(marker[2])

    updated = {
        key: value for key, value in facts.items()
        if not ttl_seconds or key not in seen or now - seen[key] < ttl_seconds
    }
    updated.update(updates)
    timestamps = {key: stamp for key, stamp in seen.items() if key in updated}
    if ttl_seconds:
        timestamps.update(dict.fromkeys(updates, now))
    else:
        for key in updates:
            timestamps.pop(key, None)
    if updated == facts and timestamps == seen:
        return text

    notes = [
        line for line in text.splitlines()
        if line.strip() and line != "# User" and not parse_profile(line)
        and not _LAST_SEEN.fullmatch(line)
    ]
    if not updated and not notes:
        return ""
    lines = ["# User", "", *profile_lines(updated)]
    if notes:
        lines.extend(["", *notes])
    if timestamps:
        lines.append("")
        lines.extend(f"<!-- last-seen {key} {timestamps[key]} -->" for key in updated if key in timestamps)
    return "\n".join(lines) + "\n"


def profile_context_text(text: str) -> str:
    """Keep decay bookkeeping out of prompts."""
    return "".join(line for line in text.splitlines(keepends=True) if not _LAST_SEEN.fullmatch(line.rstrip()))


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Keep stable user facts and short excerpts from recent older turns."""
    facts = {}
    excerpts = []
    for message in messages:
        content = message["content"]
        if message["role"] == "summary":
            facts.update(parse_profile(content))
            excerpts.extend(line for line in content.splitlines() if line.startswith("> "))
            continue
        if message["role"] == "user":
            facts.update(extract_profile_updates(content))
        text = normalize_text(content)
        if text:
            excerpt = f"> {text[:72].rstrip()}" + ("…" if len(text) > 72 else "")
            if excerpt in excerpts:
                excerpts.remove(excerpt)
            excerpts.append(excerpt)
    return "\n".join(profile_lines(facts) + (excerpts[-max_items:] if max_items > 0 else []))


@dataclass
class CompactMemoryManager:
    """Maintain recent messages and a rolling summary independently per thread."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = thread["messages"]
        messages.append({"role": role, "content": content})
        tokens = estimate_tokens(thread["summary"]) + sum(
            estimate_tokens(message["content"]) for message in messages
        )
        cutoff = len(messages) - max(0, self.keep_messages)
        if tokens > self.threshold_tokens and cutoff > 0:
            previous = {"role": "summary", "content": thread["summary"]}
            thread["summary"] = summarize_messages([previous, *messages[:cutoff]])
            del messages[:cutoff]
            thread["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        return self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})

    def compaction_count(self, thread_id: str) -> int:
        return self.context(thread_id)["compactions"]
