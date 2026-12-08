import json

from domain import senses as S


def test_clean_and_dump_roundtrip():
    raw = [{"pos": "verb1", "reading": " まなぶ ", "meaning": "học"}, {"pos": "bogus", "reading": "", "meaning": ""},
           {"pos": "noun", "reading": "がく", "meaning": "học vấn"}, "xxx"]
    out = S.clean_senses(raw)
    assert out == [{"pos": "verb1", "reading": "まなぶ", "meaning": "học"}, {"pos": "noun", "reading": "がく", "meaning": "học vấn"}]
    text = S.dump_senses(out)
    assert text == '[{"pos":"verb1","reading":"まなぶ","meaning":"học"},{"pos":"noun","reading":"がく","meaning":"học vấn"}]'   # gọn, khớp JSON.stringify
    assert S.parse_senses(text) == out


def test_empty_and_bad_json():
    assert S.dump_senses([]) is None and S.dump_senses(None) is None
    assert S.parse_senses("") == [] and S.parse_senses("{không phải json") == [] and S.parse_senses('{"a":1}') == []


def test_unknown_pos_becomes_empty_and_limit():
    assert S.clean_senses([{"pos": "zzz", "meaning": "x"}])[0]["pos"] == ""
    many = [{"pos": "noun", "meaning": str(i)} for i in range(20)]
    assert len(S.clean_senses(many)) == S.MAX_SENSES


def test_card_pos_match_main_or_extra():
    card = {"pos": "noun", "senses": S.dump_senses([{"pos": "verb1", "meaning": "học"}])}
    assert S.card_pos_match("", card) and S.card_pos_match("noun", card)
    assert S.card_pos_match("verb1", card) and S.card_pos_match("verb*", card)
    assert not S.card_pos_match("adj_i", card) and not S.card_pos_match("adj*", card)


def test_name_kinds():
    assert S.normalize_name_kind("surname") == "surname" and S.normalize_name_kind("x") is None and S.normalize_name_kind(None) is None
    assert S.name_kind_label("place") == "Địa danh" and S.name_kind_label(None) == ""
    assert S.name_kind_color("given") == "#F0A04B"


def test_senses_sql_patterns():
    cond, ps = S.senses_sql("verb*")
    assert cond.count("LIKE") == 4 and '%"pos":"verb1"%' in ps
    assert S.senses_sql("noun")[1] == ['%"pos":"noun"%']
