import csv
import re

STOP_ID = re.compile(r"[\w][\w.-]*")
LOOKS_LIKE_ID = re.compile(r"[^\W\d_]*\d[\w.-]*")
DELIMITERS = ("\t", ";", ",")
TOKEN_SPLIT = re.compile(r"[\s,;]+")


def _clean(cell: str) -> str:
    return cell.strip().strip("\"'").strip()


def _lines(text: str) -> list[str]:
    cleaned = (line.strip() for line in text.splitlines())
    return [line for line in cleaned if line and not line.startswith("#")]


def _delimiter(line: str) -> str | None:
    return next((d for d in DELIMITERS if d in line), None)


def _rows(lines: list[str], delimiter: str) -> list[list[str]]:
    return [[_clean(cell) for cell in row] for row in csv.reader(lines, delimiter=delimiter)]


def _tokens(lines: list[str]) -> list[str]:
    found = [t for line in lines for t in (_clean(x) for x in TOKEN_SPLIT.split(line)) if STOP_ID.fullmatch(t)]
    return found[1:] if found and found[0].lower() == "stop_id" else found


def _column(lines: list[str], delimiter: str) -> list[str]:
    rows = _rows(lines, delimiter)
    header = [cell.lower() for cell in rows[0]]
    if "stop_id" in header:
        index, body = header.index("stop_id"), rows[1:]
    else:
        index, body = 0, rows
        if body and not LOOKS_LIKE_ID.fullmatch(body[0][0]):
            body = body[1:]
    return [row[index] for row in body if len(row) > index and STOP_ID.fullmatch(row[index])]


def parse_stop_ids(text: str) -> list[str]:
    lines = _lines(text)
    if not lines:
        return []
    delimiter = _delimiter(lines[0])
    header_named = delimiter is not None and "stop_id" in [c.lower() for c in _rows(lines[:1], delimiter)[0]]
    table = delimiter is not None and (header_named or (len(lines) > 1 and all(_delimiter(x) for x in lines)))
    ids = _column(lines, delimiter) if table and delimiter else _tokens(lines)
    return list(dict.fromkeys(ids))
