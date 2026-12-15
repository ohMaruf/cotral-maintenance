import pytest

from cotral_dashboard.textparse import parse_stop_ids


@pytest.mark.parametrize("text, expected", [
    ("", []),
    ("   \n\n  ", []),
    ("f1", ["f1"]),
    ("f1\nf2\nf3", ["f1", "f2", "f3"]),
    ("f1 f2   f3", ["f1", "f2", "f3"]),
    ("f1, f2, f3", ["f1", "f2", "f3"]),
    ("f1,f2;f3\tf4", ["f1", "f2", "f3", "f4"]),
    ("f1\n\n\nf2\n", ["f1", "f2"]),
    ("# a comment\nf1\n  # indented comment\nf2", ["f1", "f2"]),
    ("f1\nf2\nf1\nf3\nf2", ["f1", "f2", "f3"]),
    ("f2763.1 a-b_c", ["f2763.1", "a-b_c"]),
    ('"f1", \'f2\'', ["f1", "f2"]),
    ("stop_id\nf1\nf2", ["f1", "f2"]),
    ("f1 !!! f2", ["f1", "f2"]),
])
def test_free_text(text, expected):
    assert parse_stop_ids(text) == expected


def test_csv_with_stop_id_header_takes_that_column():
    text = "name,stop_id,lat\nVia Roma,f2,41.9\nVia Appia,f1,41.8\n"
    assert parse_stop_ids(text) == ["f2", "f1"]


def test_header_match_is_case_insensitive_and_trims():
    assert parse_stop_ids("Name; Stop_ID ;lat\nA;f9;1\nB;f8;2") == ["f9", "f8"]


def test_header_only_on_a_single_line_gives_nothing():
    assert parse_stop_ids("name,stop_id,lat") == []


def test_tab_separated_with_header():
    assert parse_stop_ids("stop_id\tname\nf1\tA\nf2\tB") == ["f1", "f2"]


def test_csv_without_header_takes_first_column():
    assert parse_stop_ids("f1,Via Roma\nf2,Via Appia") == ["f1", "f2"]


def test_csv_skips_header_row_whose_first_cell_is_not_a_stop_id():
    assert parse_stop_ids("name,lat\nf1,41.9\nf2,41.8") == ["f1", "f2"]


def test_csv_header_not_found_in_a_later_column_is_not_a_stop_id_column():
    assert parse_stop_ids("id,code\nf1,x\nf2,y") == ["f1", "f2"]


def test_csv_comments_blank_lines_and_duplicates():
    text = "stop_id,name\n# skip me\n\nf1,A\nf1,A again\nf2,B"
    assert parse_stop_ids(text) == ["f1", "f2"]


def test_csv_short_rows_are_ignored():
    assert parse_stop_ids("name,stop_id\nA,f1\nB\nC,f3") == ["f1", "f3"]


def test_csv_quoted_cells():
    assert parse_stop_ids('"stop_id","name"\n"f1","A, B"\n"f2","C"') == ["f1", "f2"]


def test_csv_invalid_ids_are_dropped():
    assert parse_stop_ids("stop_id,name\n!!,A\nf2,B") == ["f2"]


def test_order_is_kept():
    assert parse_stop_ids("f9\nf1\nf5") == ["f9", "f1", "f5"]


def test_windows_line_endings():
    assert parse_stop_ids("f1\r\nf2\r\n") == ["f1", "f2"]
