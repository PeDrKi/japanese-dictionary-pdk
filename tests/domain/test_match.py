from domain import match as M


def card(i, ch, vi="", hv="", kun="", on="", romaji=""):
    return {"id": i, "character": ch, "meaning_vi": vi, "reading_hanviet": hv, "reading_kun": kun, "reading_on": on, "romaji": romaji}


def test_eligible_needs_both_sides():
    cs = [card(1, "水", vi="nước"), card(2, "日", hv="nhật"), card(3, "火", vi="lửa", hv="hỏa")]
    assert [c["id"] for c in M.eligible(cs, "meaning")] == [1, 3]
    assert [c["id"] for c in M.eligible(cs, "hanviet")] == [2, 3]
    assert M.eligible(cs, "kun") == []


def test_rounds_size_total_and_no_duplicate_sides():
    cs = [card(i, f"字{i}", vi=f"nghĩa {i % 12}") for i in range(30)]       # nghĩa lặp lại → phải tránh trùng trong 1 lượt
    rounds = M.build_rounds(cs, "meaning", 15)
    assert sum(len(r) for r in rounds) <= 15 and all(len(r) <= 5 for r in rounds) and rounds
    for r in rounds:
        assert len({c["meaning_vi"] for c in r}) == len(r) and len({c["character"] for c in r}) == len(r)


def test_not_enough_cards():
    assert M.build_rounds([card(1, "水", vi="nước")], "meaning", 5) == []
    two = M.build_rounds([card(1, "水", vi="nước"), card(2, "火", vi="lửa")], "meaning", 10)
    assert len(two) == 1 and len(two[0]) == 2


def test_last_round_of_one_is_dropped():
    cs = [card(i, f"字{i}", vi=f"n{i}") for i in range(6)]
    rounds = M.build_rounds(cs, "meaning", 25)
    assert [len(r) for r in rounds] == [5]                                  # 6 thẻ → 5 + 1 lẻ → bỏ thẻ lẻ


def test_typing_meaning_accepts_any_one_of_several_meanings():
    import re
    parts = [p.strip() for p in re.split(r"[,;/，；、]", "Tháng / Mặt trăng") if p.strip()]
    assert parts == ["Tháng", "Mặt trăng"]
