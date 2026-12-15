import json
import re
from typing import Any

from .schemas import AgentEvent

Record = dict[str, Any]
PHOTO_PREFIX = re.compile(r"(\d+)_")
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
TITLE_LIMIT = 160
VALUE_LIMIT = 40


def parse_lines(text: str) -> list[Record]:
    lines = []
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines


def first_line(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    stripped = text.strip()
    return stripped.splitlines()[0] if stripped else ""


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def photo_index(name: Any) -> int | None:
    if not isinstance(name, str):
        return None
    match = PHOTO_PREFIX.match(name.rsplit("/", 1)[-1])
    return int(match[1]) if match else None


def _photos(names: list[Any], known: set[int] | None) -> list[int]:
    indexes = (photo_index(n) for n in names)
    found = [i for i in dict.fromkeys(indexes) if i is not None]
    return [i for i in found if known is None or i in known]


def _arguments(call: Record) -> Any:
    arguments = call.get("arguments")
    if isinstance(arguments, str):
        try:
            return json.loads(arguments)
        except ValueError:
            return arguments
    return arguments


def _value(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return clip(text, VALUE_LIMIT)


def call_title(call: Record) -> str:
    name = call.get("name") if isinstance(call.get("name"), str) else "?"
    arguments = _arguments(call)
    if isinstance(arguments, dict):
        inner = ", ".join(f"{k}={_value(v)}" for k, v in arguments.items())
    else:
        inner = _value(arguments) if arguments not in (None, "", {}) else ""
    return f"{name}({inner})"


def _call_detail(call: Record) -> str:
    arguments = _arguments(call)
    body = arguments if isinstance(arguments, str) else json.dumps(arguments, indent=1, ensure_ascii=False)
    return f"{call.get('name')}: {body}"


def reply_text(line: Record) -> str | None:
    try:
        content = line["reply"]["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    return content if isinstance(content, str) else None


def reply_json(line: Record) -> Any:
    text = reply_text(line)
    if text is None:
        return None
    try:
        return json.loads(FENCE.sub("", text.strip()))
    except ValueError:
        return None


def _turn(line: Record, turn: int | None) -> AgentEvent:
    calls = [c for c in line.get("tool_calls") or [] if isinstance(c, dict)]
    content = line.get("content") if isinstance(line.get("content"), str) else None
    reasoning = line.get("reasoning") if isinstance(line.get("reasoning"), str) else None
    parts = [p.strip() for p in (reasoning, content) if p and p.strip()]
    parts += [_call_detail(c) for c in calls]
    detail = "\n\n".join(parts) or None
    if calls:
        title, kind = clip(", ".join(call_title(c) for c in calls), TITLE_LIMIT), "turn"
    elif line.get("finish") == "stop":
        title, kind = clip(first_line(content) or "finished", TITLE_LIMIT), "end"
    else:
        title, kind = clip(first_line(content) or f"no tool call ({line.get('finish')})", TITLE_LIMIT), "turn"
    return AgentEvent(at=line.get("at"), kind=kind, turn=turn, title=title, detail=detail, photos=[])


def _result(line: Record, turn: int | None, known: set[int] | None) -> AgentEvent:
    result = line.get("result") if isinstance(line.get("result"), str) else None
    summary = first_line(result)
    title = clip(f"{line['tool']}: {summary}" if summary else str(line["tool"]), TITLE_LIMIT)
    return AgentEvent(at=line.get("at"), kind="turn", turn=turn, title=title, detail=result,
                      photos=_photos(line.get("images") or [], known))


def _error(line: Record, turn: int | None) -> AgentEvent:
    message = str(line.get("error"))
    return AgentEvent(at=line.get("at"), kind="error", turn=turn, title=clip(first_line(message) or "error", TITLE_LIMIT),
                      detail=message, photos=[])


def _confirm(line: Record, turn: int | None, known: set[int] | None) -> AgentEvent:
    photos = _photos([line.get("photo")], known)
    parsed = reply_json(line)
    verdict = ""
    if isinstance(parsed, dict):
        answers = [v for v in parsed.values() if isinstance(v, str)]
        verdict = f": {sum(1 for a in answers if a == 'yes')} of {len(answers)} checks yes" if answers else ""
    where = f" on photo {photos[0]}" if photos else ""
    return AgentEvent(at=line.get("at"), kind="confirm", turn=turn, title=f"confirmer #{line['confirm']}{where}{verdict}",
                      detail=reply_text(line), photos=photos)


def _scan(line: Record, turn: int | None, known: set[int] | None) -> AgentEvent:
    photos = _photos([line.get("piece")], known)
    parsed = reply_json(line)
    signs = parsed.get("signs") if isinstance(parsed, dict) else None
    found = f": {len(signs)} possible sign{'s' if len(signs) != 1 else ''}" if isinstance(signs, list) else ""
    where = f" of photo {photos[0]}" if photos else ""
    return AgentEvent(at=line.get("at"), kind="scan", turn=turn, title=f"scan #{line['scan']}{where}{found}",
                      detail=reply_text(line), photos=photos)


def _other(line: Record, turn: int | None) -> AgentEvent:
    keys = [k for k in line if k != "at"]
    return AgentEvent(at=line.get("at"), kind="other", turn=turn, title=clip(", ".join(keys) or "line", TITLE_LIMIT),
                      detail=json.dumps(line, ensure_ascii=False, indent=1), photos=[])


def event_of(line: Record, known: set[int] | None = None) -> AgentEvent:
    turn = line.get("turn") if isinstance(line.get("turn"), int) else None
    if "tool_calls" in line or "finish" in line:
        return _turn(line, turn)
    if "tool" in line:
        return _result(line, turn, known)
    if "error" in line:
        return _error(line, turn)
    if "confirm" in line:
        return _confirm(line, turn, known)
    if "scan" in line:
        return _scan(line, turn, known)
    return _other(line, turn)


def events_of(lines: list[Record], known: set[int] | None = None) -> list[AgentEvent]:
    return [event_of(line, known) for line in lines]


def turn_count(lines: list[Record]) -> int:
    return max((line["turn"] for line in lines if isinstance(line.get("turn"), int)), default=0)
