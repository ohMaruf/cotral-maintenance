import base64
import io
import json
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from .confirmer import Checklist, ConfirmerError, instructions, parse
from .session import GRID, ScanReply, Session, ToolError

MAX_TURNS = 10
MAX_REPEATS = 4
STALL_NUDGE, STALL_END = 4, 8
REFERENCE_PX = 640


def image_part(path: Path, max_px: int | None = None) -> dict:
    img = Image.open(path).convert("RGB")
    if max_px and max(img.size) > max_px:
        img.thumbnail((max_px, max_px))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=90)
    return {"type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()}}


def fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required}}}


NUM = {"type": "number"}
INT = {"type": "integer"}
POINT = (f"x, y: a point on the photo on a 0-{GRID} grid (0,0 top left, {GRID},{GRID} bottom right), "
         "whatever the photo's size")
TOOLS = [
    fn("begin", "Start the search. Returns the briefing, the reference Cotral sign, the look-alikes, the two opening "
       "photos and the state. Call it once, first.", {}, []),
    fn("sweep", "Uses 1 wide image. One wide photo (fov 110) of the right-hand sidewalk around at_m metres along the "
       "path, from a panorama about 15 m before it, looking at it: away from the start, or back towards it when the "
       "stretch is BLOCKED from that side. Sweeps aim inside the SEARCH RING around the start, which widens every 2 "
       "sweeps.", {"at_m": NUM}, ["at_m"]),
    fn("zoom", f"Does not use a wide image. A sharp close-up centred on a point of a photo, from the same panorama. "
       f"{POINT}. fov 5-20 degrees (10 is a good start). what: the stop-like thing you SEE at that point, in a few "
       f"words (e.g. 'dark panel on a thin pole by the gate', 'shelter roof behind the parked van'). The harness judges "
       f"every zoom at once and, when needed, looks from another panorama too.",
       {"photo": INT, "x": NUM, "y": NUM, "fov": NUM, "what": {"type": "string"}}, ["photo", "x", "y", "fov", "what"]),
    fn("look_from", "Does not use a wide image. A close-up of a candidate from ANOTHER panorama: a new viewpoint.",
       {"candidate": INT}, ["candidate"]),
    fn("mark_candidate", f"Free. Mark something that may be the stop on a photo: point where it meets the ground. "
       f"{POINT}. kind: sign, shelter, pole_with_panel, bench, road_marking, people_waiting. same_as: the candidate "
       f"this is a second view of (from another panorama), else leave it out.",
       {"photo": INT, "x": NUM, "y": NUM,
        "kind": {"type": "string", "enum": ["sign", "shelter", "pole_with_panel", "bench", "road_marking",
                                            "people_waiting"]}, "same_as": INT}, ["photo", "x", "y", "kind"]),
    fn("confirm", "Ask the confirmer about a candidate you marked yourself on a close view it has not "
       "judged yet (the same photo always gets the same answer).",
       {"candidate": INT}, ["candidate"]),
    fn("submit_found", "End the search: the stop is this CONFIRMED candidate.", {"candidate": INT}, ["candidate"]),
    fn("find_other_scans", "Free. Look for panoramas of other drives (other dates, the other carriageway) around "
       "at_m.", {"at_m": NUM}, ["at_m"]),
    fn("show_map", "Free. A drawn map of the search so far and the state.", {}, []),
]
SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}


def check(name: str, args: dict) -> str | None:
    schema = SCHEMAS.get(name)
    if schema is None:
        return f"there is no tool {name}; the tools are: {', '.join(SCHEMAS)}"
    missing = [k for k in schema["required"] if args.get(k) is None]
    if missing:
        return f"missing argument {', '.join(missing)}; {name} needs {', '.join(schema['required'])}"
    for k, v in args.items():
        spec = schema["properties"].get(k)
        if spec is None:
            return f"{name} has no argument {k}; its arguments are {', '.join(schema['properties']) or 'none'}"
        if v is None:
            continue
        if spec.get("type") in ("number", "integer") and (isinstance(v, bool) or not isinstance(v, (int, float))):
            return f"{k} must be a number"
        if "enum" in spec and v not in spec["enum"]:
            return f"{k} must be one of {', '.join(spec['enum'])}"
    return None


def call(session: Session, name: str, args: dict, references: list[Path], draw_map: Callable):
    def num(k, default=None):
        v = args.get(k, default)
        return None if v is None else float(v)

    def whole(k):
        return None if args.get(k) is None else int(args[k])

    if name == "begin":
        result = session.begin()
        return type(result)("REFERENCE (the first image): the Cotral bus stop sign. LOOK-ALIKES (the next images): "
                            "blue road signs that are NOT bus stops. Then " + ("the map and " if session.aerial
                                                                              else "") +
                            "the two opening photos.\n\n" + result.text,
                            references + result.images)
    if name == "sweep":
        return session.coverage(session.sweep(num("at_m")), draw_map)
    if name == "zoom":
        return session.zoom(whole("photo"), num("x"), num("y"), num("fov", 10.0), what=str(args.get("what") or ""))
    if name == "look_from":
        return session.look_from(whole("candidate"))
    if name == "mark_candidate":
        return session.mark_candidate(whole("photo"), num("x"), num("y"), args["kind"], whole("same_as"))
    if name == "confirm":
        return session.confirm(whole("candidate"))
    if name == "submit_found":
        return session.submit_found(whole("candidate"))
    if name == "find_other_scans":
        return session.find_other_scans(num("at_m"))
    if name == "show_map":
        return session.show_map(draw_map)
    raise ToolError(f"unknown tool {name}")


def progress(session: Session) -> tuple:
    return (len(session.photos), tuple((c.status, len(c.views)) for c in session.candidates),
            tuple(session.state), session.outcome is not None)


class LlmConfirmer:
    SYSTEM = ("You check photos of possible bus stops in Lazio, Italy, taken from Google Street View. You are strict "
              "and honest: you report only what you can actually see in the candidate photo.")

    def __init__(self, client, reference: Path, lookalikes: list[Path], log: Callable[[dict], None],
                 attempts: int = 3) -> None:
        self.client = client
        self.log = log
        self.attempts = attempts
        self.frozen = [
            {"type": "text", "text": "REFERENCE: the Cotral bus stop sign (navy panel, 'FERMATA', white Cotral logo, "
                                     "plate with the stop id)."},
            image_part(reference, REFERENCE_PX),
            {"type": "text", "text": "LOOK-ALIKES: blue road signs that are NOT bus stops (pedestrian crossing, "
                                     "lanes, bus-lane signs with a bus pictogram, parking, directions)."},
            *(image_part(p, REFERENCE_PX) for p in lookalikes),
        ]
        self.calls = 0

    def __call__(self, photo: Path) -> Checklist:
        self.calls += 1
        messages = [{"role": "system", "content": self.SYSTEM},
                    {"role": "user", "content": [*self.frozen, {"type": "text", "text": instructions()},
                                                 {"type": "text", "text": "CANDIDATE photo:"}, image_part(photo)]}]
        problems = []
        for attempt in range(1, self.attempts + 1):
            status, data, seconds = self.client.complete(messages)
            self.log({"confirm": self.calls, "attempt": attempt, "photo": photo.name, "status": status,
                      "seconds": round(seconds, 1), "reply": data if status == 200 else str(data)[:1000]})
            if status != 200:
                problems.append(f"HTTP {status}")
                continue
            message = data["choices"][0]["message"]
            try:
                return parse(message.get("content") or "")
            except ConfirmerError as error:
                problems.append(str(error))
        raise ConfirmerError("; ".join(problems))


SCAN_PROMPT = ("PHOTO: a street-level photo of a roadside. 1) Where is a Cotral bus stop sign like the REFERENCE in "
               "it? It can be small, far away, blurry, partly hidden or seen at an angle; the panel is the same on "
               "both sides. There may be more than one, for example one on each side of the road: give every one. "
               "Give every sign that could be one, and score how much it looks like a bus stop sign of ANY operator, "
               "from 0 (clearly something else: a road, direction, crossing, parking or shop sign) to 1 (clearly a bus "
               "stop sign). "
               "2) Where does something stand in front of the roadside, between the camera and where a "
               "sign pole would stand, big enough to hide a sign: a tree or its foliage, a hedge or bush, a parked "
               "van, truck or bus, a kiosk, another sign or its pole? A car hides nothing: a sign panel stands above "
               "its roof. Only what stands between the camera and the kerb: a "
               "wall, fence, hedge or building BEHIND the sidewalk hides nothing. "
               "3) Where is a bus shelter: a roofed waiting structure at the roadside, often glass or a curved "
               "canopy, with or without a bench? Reply with JSON only: "
               '{"signs": [{"x": X, "y": Y, "score": S}, ...], "cover": [[X_FROM, X_TO], ...], '
               '"shelters": [{"x": X, "y": Y}, ...]} with X, Y the centre of each sign or shelter, S its score, and '
               "X_FROM, X_TO the left and right edges of each thing in front, on a 0-1000 grid of the photo (0,0 "
               'top left, 1000,1000 bottom right); "signs": [] when there is no sign; "cover": [] when nothing could '
               'hide one; "shelters": [] when there is no shelter.')


class LlmScanner:
    def __init__(self, client, reference: Path, log: Callable[[dict], None], attempts: int = 2) -> None:
        self.client = client
        self.log = log
        self.attempts = attempts
        self.reference = image_part(reference)
        self.calls = 0

    def __call__(self, piece: Path) -> ScanReply | None:
        self.calls += 1
        messages = [{"role": "user", "content": [
            {"type": "text", "text": "REFERENCE: the Cotral bus stop sign."}, self.reference,
            {"type": "text", "text": SCAN_PROMPT}, image_part(piece)]}]
        for attempt in range(1, self.attempts + 1):
            status, data, seconds = self.client.complete(messages)
            self.log({"scan": self.calls, "attempt": attempt, "piece": piece.name, "status": status,
                      "seconds": round(seconds, 1), "reply": data if status == 200 else str(data)[:1000]})
            if status != 200:
                continue
            answer = parse_scan(data["choices"][0]["message"].get("content") or "")
            if answer is not None:
                return answer
        return None


def parse_scan(text: str) -> ScanReply | None:
    decoder = json.JSONDecoder()
    for start in (i for i, ch in enumerate(text) if ch == "{"):
        try:
            j, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(j, dict) and (isinstance(j.get("signs"), list) or isinstance(j.get("sign"), bool)):
            break
    else:
        return None
    cover = _cover(j.get("cover"))
    listed = j.get("signs") if isinstance(j.get("signs"), list) else []
    if j.get("sign") is True:
        listed = [*listed, j]
    signs = []
    for s in listed:
        if isinstance(s, dict):
            x, y, score = _number(s.get("x")), _number(s.get("y")), _number(s.get("score"))
        elif isinstance(s, (list, tuple)) and len(s) >= 2:
            x, y, score = _number(s[0]), _number(s[1]), _number(s[2]) if len(s) > 2 else None
        else:
            continue
        if x is None or y is None:
            continue
        sign = (_on_grid(x), _on_grid(y), 1.0 if score is None else min(max(score, 0.0), 1.0))
        if all(o[:2] != sign[:2] for o in signs):
            signs.append(sign)
    if listed and not signs:
        return None
    shelters = []
    for h in j.get("shelters") if isinstance(j.get("shelters"), list) else []:
        x, y = ((_number(h.get("x")), _number(h.get("y"))) if isinstance(h, dict)
                else (_number(h[0]), _number(h[1])) if isinstance(h, (list, tuple)) and len(h) >= 2 else (None, None))
        if x is not None and y is not None:
            shelters.append((_on_grid(x), _on_grid(y)))
    return ScanReply(signs, cover, shelters)


def _cover(value) -> list[tuple[float, float]]:
    if not isinstance(value, list):
        return []
    if len(value) == 2 and all(_number(v) is not None for v in value):
        value = [value]
    out = []
    for c in value:
        if isinstance(c, dict):
            c = [c.get("x_from", c.get("from")), c.get("x_to", c.get("to"))]
        if isinstance(c, (list, tuple)) and len(c) >= 2:
            a, b = _number(c[0]), _number(c[1])
            if a is not None and b is not None:
                out.append((_on_grid(min(a, b)), _on_grid(max(a, b))))
    return out


def _number(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def _on_grid(v: float) -> float:
    return float(min(max(v, 0), GRID))
