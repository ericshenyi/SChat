import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class Message:
    index: int
    speaker: str
    text: str


DECISION_PATTERNS = [
    re.compile(r"\b(decided|decision|agreed|we will|we'll|let'?s go with)\b", re.IGNORECASE),
    re.compile(r"\b(approve[sd]?|confirmed|final(?:ized)?|settled)\b", re.IGNORECASE),
]

ACTION_PATTERNS = [
    re.compile(r"\b(todo|action item|follow up|follow-up|next step)\b", re.IGNORECASE),
    re.compile(
        r"\b(I will|I'll|we should|please|can you|could you|need to|must|assign(?:ed)?)\b",
        re.IGNORECASE,
    ),
]

DEADLINE_PATTERNS = [
    re.compile(r"\bby\s+(tomorrow|eod|end of day|friday|monday|tuesday|wednesday|thursday|saturday|sunday)\b", re.IGNORECASE),
    re.compile(r"\bby\s+\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b", re.IGNORECASE),
    re.compile(r"\b(?:due|deadline)\s*[:\-]?\s*([^\.;\n]+)", re.IGNORECASE),
]

TOPIC_HINTS = [
    re.compile(r"\b(project|feature|bug|release|client|meeting|design|plan|timeline|launch)\b", re.IGNORECASE),
]


def parse_chat(raw: str) -> List[Message]:
    lines = [ln.rstrip() for ln in raw.splitlines()]
    messages: List[Message] = []
    buffer: List[str] = []
    speaker = "Unknown"
    idx = 1

    speaker_line = re.compile(r"^\s*([A-Za-z0-9 _-]{1,40})\s*:\s*(.*)$")

    def flush() -> None:
        nonlocal idx, buffer, speaker
        text = " ".join(part.strip() for part in buffer if part.strip()).strip()
        if text:
            messages.append(Message(index=idx, speaker=speaker, text=text))
            idx += 1
        buffer = []

    for line in lines:
        if not line.strip():
            flush()
            continue
        match = speaker_line.match(line)
        if match:
            flush()
            speaker = match.group(1).strip()
            remainder = match.group(2).strip()
            if remainder:
                buffer.append(remainder)
        else:
            buffer.append(line.strip())
    flush()

    if not messages and raw.strip():
        return [Message(index=1, speaker="Unknown", text=raw.strip())]
    return messages


def sentence_candidates(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def summarize(messages: List[Message]) -> str:
    if not messages:
        return "No summary available because the chat log is empty."

    all_text = " ".join(m.text for m in messages)
    all_sentences = sentence_candidates(all_text)

    if not all_sentences:
        return "No summary available because the chat content is unclear."

    scored = []
    for sent in all_sentences:
        score = 0
        for pattern in TOPIC_HINTS + DECISION_PATTERNS + ACTION_PATTERNS:
            if pattern.search(sent):
                score += 2
        score += min(len(sent.split()), 20) / 20
        scored.append((score, sent))

    best = max(scored, key=lambda x: x[0])[1]
    best = re.sub(r"\s+", " ", best).strip()
    if not best.endswith("."):
        best += "."
    return best


def extract_key_decisions(messages: List[Message]) -> List[str]:
    decisions: List[str] = []
    for msg in messages:
        for sent in sentence_candidates(msg.text):
            if any(p.search(sent) for p in DECISION_PATTERNS):
                decisions.append(sent)
                break
    return dedupe(decisions)


def extract_deadline(text: str) -> Optional[str]:
    for patt in DEADLINE_PATTERNS:
        m = patt.search(text)
        if not m:
            continue
        if m.lastindex:
            return m.group(1).strip()
        return m.group(0).strip()
    return None


def infer_owner(msg: Message, sentence: str) -> str:
    if re.search(r"\b(I will|I'll|I can|I need to)\b", sentence, re.IGNORECASE):
        return msg.speaker
    addressed = re.search(r"^([A-Za-z][A-Za-z0-9_-]{1,20}),\s*", sentence)
    if addressed:
        return addressed.group(1)
    return msg.speaker


def clean_task(sentence: str) -> str:
    task = sentence.strip().rstrip(".")
    task = re.sub(r"^(please|can you|could you)\s+", "", task, flags=re.IGNORECASE)
    return task


def extract_action_items(messages: List[Message]) -> List[Dict[str, Optional[str]]]:
    items: List[Dict[str, Optional[str]]] = []
    for msg in messages:
        for sent in sentence_candidates(msg.text):
            if not any(p.search(sent) for p in ACTION_PATTERNS):
                continue
            owner = infer_owner(msg, sent)
            deadline = extract_deadline(sent)
            items.append(
                {
                    "person": owner,
                    "task": clean_task(sent),
                    "deadline": deadline,
                }
            )
    unique = []
    seen = set()
    for item in items:
        key = (item["person"], item["task"], item["deadline"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def extract_timeline(messages: List[Message]) -> List[str]:
    timeline: List[str] = []
    for msg in messages:
        text = msg.text
        shortened = text if len(text) <= 120 else text[:117] + "..."
        timeline.append(f"{msg.index}. {msg.speaker}: {shortened}")
    return timeline


def infer_main_topic(messages: List[Message]) -> str:
    if not messages:
        return "Unknown"
    words = re.findall(r"\b[a-zA-Z]{4,}\b", " ".join(m.text for m in messages).lower())
    stop = {"this", "that", "with", "from", "have", "will", "they", "your", "about", "there", "need"}
    freq: Dict[str, int] = {}
    for w in words:
        if w in stop:
            continue
        freq[w] = freq.get(w, 0) + 1
    if not freq:
        return "Conversation"
    top = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:3]
    return " / ".join(w for w, _ in top)


def build_mind_map(messages: List[Message], decisions: List[str], actions: List[Dict[str, Optional[str]]]) -> Dict[str, List[str]]:
    main = infer_main_topic(messages)
    subtopics: Dict[str, List[str]] = {
        "Discussion": [],
        "Decisions": decisions[:5],
        "Actions": [],
    }

    for msg in messages[:8]:
        subtopics["Discussion"].append(f"{msg.speaker}: {truncate(msg.text, 80)}")

    for a in actions[:8]:
        deadline = f" (deadline: {a['deadline']})" if a["deadline"] else ""
        subtopics["Actions"].append(f"{a['person']}: {truncate(a['task'], 90)}{deadline}")

    return {"main_topic": main, "subtopics": subtopics}


def truncate(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def dedupe(values: List[str]) -> List[str]:
    seen = set()
    out = []
    for v in values:
        k = v.strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(v.strip())
    return out


def format_output(raw: str) -> Dict[str, object]:
    messages = parse_chat(raw)
    decisions = extract_key_decisions(messages)
    actions = extract_action_items(messages)
    timeline = extract_timeline(messages)
    mind_map = build_mind_map(messages, decisions, actions)

    return {
        "one_sentence_summary": summarize(messages),
        "key_decisions": decisions,
        "action_items": actions,
        "timeline": timeline,
        "mind_map": mind_map,
    }


def as_markdown(data: Dict[str, object]) -> str:
    lines: List[str] = []
    lines.append("1. One-sentence summary")
    lines.append(data["one_sentence_summary"])
    lines.append("")

    lines.append("2. Key Decisions")
    key_decisions: List[str] = data["key_decisions"]  # type: ignore[assignment]
    if key_decisions:
        lines.extend([f"- {d}" for d in key_decisions])
    else:
        lines.append("- None mentioned.")
    lines.append("")

    lines.append("3. Action Items")
    action_items: List[Dict[str, Optional[str]]] = data["action_items"]  # type: ignore[assignment]
    if action_items:
        for it in action_items:
            deadline = it["deadline"] if it["deadline"] else "Not mentioned"
            lines.append(f"- {it['person']} | {it['task']} | Deadline: {deadline}")
    else:
        lines.append("- None mentioned.")
    lines.append("")

    lines.append("4. Timeline")
    timeline: List[str] = data["timeline"]  # type: ignore[assignment]
    lines.extend([f"- {t}" for t in timeline] if timeline else ["- None available."])
    lines.append("")

    lines.append("5. Mind Map Structure")
    mind_map: Dict[str, object] = data["mind_map"]  # type: ignore[assignment]
    lines.append(f"- Main Topic: {mind_map['main_topic']}")
    subtopics: Dict[str, List[str]] = mind_map["subtopics"]  # type: ignore[assignment]
    for subtopic, points in subtopics.items():
        lines.append(f"  - {subtopic}")
        if points:
            for p in points:
                lines.append(f"    - {p}")
        else:
            lines.append("    - None mentioned.")

    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Organize a messy chat log into a concise structured summary."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to a UTF-8 text file containing raw chat logs.",
    )
    parser.add_argument(
        "--format",
        choices=["json", "markdown"],
        default="markdown",
        help="Output format.",
    )
    parser.add_argument(
        "--save",
        default="",
        help="Optional path to save the result.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input)
    raw = input_path.read_text(encoding="utf-8")
    structured = format_output(raw)

    if args.format == "json":
        out = json.dumps(structured, indent=2, ensure_ascii=True)
    else:
        out = as_markdown(structured)

    if args.save:
        Path(args.save).write_text(out, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
