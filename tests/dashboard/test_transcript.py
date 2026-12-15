import json

from cotral_dashboard.transcript import call_title, event_of, events_of, parse_lines, photo_index, turn_count


def test_parse_lines_skips_partial_and_non_objects():
    text = '{"a": 1}\nnot json\n[1]\n{"b": 2}\n{"c":'
    assert parse_lines(text) == [{"a": 1}, {"b": 2}]


def test_call_title_formats_arguments():
    call = {"name": "sweep", "arguments": json.dumps({"along": 120, "side": "right"})}
    assert call_title(call) == "sweep(along=120, side=right)"


def test_call_title_without_arguments_and_with_bad_json():
    assert call_title({"name": "begin", "arguments": "{}"}) == "begin()"
    assert call_title({"name": "x", "arguments": "{oops"}) == "x({oops)"


def test_turn_event():
    line = {"at": "t", "turn": 1, "finish": "tool_calls", "content": "thinking",
            "tool_calls": [{"name": "sweep", "arguments": '{"along": 1}'}]}
    event = event_of(line)
    assert (event.kind, event.turn, event.title) == ("turn", 1, "sweep(along=1)")
    assert "thinking" in event.detail and "sweep" in event.detail


def test_end_event():
    event = event_of({"turn": 3, "finish": "stop", "content": "Found it.\nmore"})
    assert (event.kind, event.title) == ("end", "Found it.")


def test_tool_result_maps_images_to_photo_indexes():
    line = {"turn": 2, "tool": "sweep", "result": "Sweep taken.\nrest", "images": ["01_a.jpg", "07_b.jpg", "zz.jpg"]}
    event = event_of(line, {1, 2})
    assert event.title == "sweep: Sweep taken."
    assert event.photos == [1]
    assert event_of(line).photos == [1, 7]


def test_error_event():
    event = event_of({"turn": 4, "error": "boom\nline two"})
    assert (event.kind, event.title, event.detail) == ("error", "boom", "boom\nline two")


def reply(content):
    return {"choices": [{"message": {"content": content}}]}


def test_confirm_event_counts_yes():
    line = {"confirm": 2, "photo": "03_t_x_512x512.jpg", "reply": reply('```json\n{"a": "yes", "b": "no", "c": "yes"}\n```')}
    event = event_of(line)
    assert event.kind == "confirm"
    assert event.title == "confirmer #2 on photo 3: 2 of 3 checks yes"
    assert event.photos == [3]


def test_scan_event_counts_signs():
    line = {"scan": 1, "piece": "01_2.jpg", "reply": reply('{"signs": [{"x": 1}], "cover": []}')}
    event = event_of(line)
    assert event.kind == "scan" and event.title == "scan #1 of photo 1: 1 possible sign"


def test_scan_with_unparseable_reply_still_works():
    event = event_of({"scan": 5, "piece": "02_1.jpg", "reply": reply("garbage")})
    assert event.title == "scan #5 of photo 2" and event.detail == "garbage"


def test_unknown_line_is_other():
    event = event_of({"at": "t", "weird": 1})
    assert event.kind == "other" and event.title == "weird"


def test_photo_index_and_turn_count():
    assert photo_index("photos/12_x.jpg") == 12
    assert photo_index("x.jpg") is None
    assert photo_index(None) is None
    assert turn_count([{"turn": 2}, {"scan": 1}, {"turn": 5}]) == 5
    assert turn_count([]) == 0
    assert len(events_of([{"turn": 1, "error": "x"}, {"scan": 1}])) == 2
