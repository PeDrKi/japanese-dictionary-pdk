"""Từ loại 2 cấp — phải khớp bản web (tests/unit/core.test.mjs: 'từ loại 2 cấp')."""
from constants import CARD_POS
from domain.pos import PARENT_IDS, pos_kids, pos_match, pos_parent, pos_path, pos_sql


def test_parent_and_kids():
    assert [pos_parent(v) for v in ("verb2", "verb*", "verb", "adj_i", "adj*", "noun", "")] == \
        ["verb", "verb", "verb", "adj", "adj", "noun", ""]
    assert pos_kids("verb") == ("verb", "verb1", "verb2", "verb3")
    assert pos_kids("adj") == ("adj_i", "adj_na")
    assert pos_kids("noun") is None


def test_match_filter():
    assert pos_match("", "noun") and pos_match("verb*", "verb3") and pos_match("verb*", "verb")
    assert not pos_match("verb*", "adj_i") and pos_match("adj*", "adj_na") and not pos_match("adj*", None)
    assert pos_match("verb2", "verb2") and not pos_match("verb2", "verb1") and not pos_match("verb", "verb1")


def test_path_label():
    assert [pos_path(v) for v in ("verb", "verb1", "adj_i", "adj_na", "noun", None)] == \
        ["Động từ", "Động từ › Nhóm 1", "Tính từ › Đuôi い", "Tính từ › Đuôi な", "Danh từ", ""]


def test_tree_covers_every_pos_exactly_once():
    flat = [k for p in PARENT_IDS for k in (pos_kids(p) or (p,))]
    assert sorted(flat) == sorted(CARD_POS)


def test_sql_condition():
    assert pos_sql("verb*") == ("c.pos IN (?,?,?,?)", ["verb", "verb1", "verb2", "verb3"])
    assert pos_sql("adj*") == ("c.pos IN (?,?)", ["adj_i", "adj_na"])
    assert pos_sql("verb1") == ("c.pos = ?", ["verb1"])
    assert pos_sql("noun") == ("c.pos = ?", ["noun"])
