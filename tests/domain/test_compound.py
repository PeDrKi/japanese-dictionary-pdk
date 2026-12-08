from domain import compound as C


def K(ch, hv, on, mean):
    return {"id": "k" + ch, "type": "kanji", "character": ch, "reading_hanviet": hv, "reading_on": on, "meaning_vi": mean}


def V(ch, mean=""):
    return {"id": "v" + ch, "type": "vocab", "character": ch, "meaning_vi": mean}


CARDS = [K("日", "nhật", "ニチ、ジツ", "ngày"), K("本", "bản", "ホン", "sách"), K("人", "nhân", "ジン、ニン", "người"),
         V("日本"), V("日本人"), V("人"), V("本日")]


def test_compounds_of():
    assert [c["character"] for c in C.compounds_of(CARDS, "日")] == ["日本", "日本人", "本日"]
    assert [c["character"] for c in C.compounds_of(CARDS, "人")] == ["日本人"]


def test_build_compound_suggests_and_detects_existing():
    b = C.build_compound(CARDS, ["人", "日"])
    assert (b["word"], b["hanviet"], b["kana"], b["existing"]) == ("人日", "nhân nhật", "じんにち", None)
    e = C.build_compound(CARDS, ["日", "本"])
    assert (e["hanviet"], e["kana"], e["existing"]["id"]) == ("nhật bản", "にちほん", "v日本")


def test_build_compound_missing_kanji_card():
    b = C.build_compound(CARDS, ["日", "水"])
    assert b["hanviet"] == "" and b["kana"] == "" and b["hints"][1]["meaning"] == ""


def test_words_from_kanji():
    assert [c["character"] for c in C.words_from_kanji(CARDS, ["日", "本"])] == ["日本", "本日"]
    assert [c["character"] for c in C.words_from_kanji(CARDS, ["日", "本", "人"])] == ["日本", "日本人", "本日"]
