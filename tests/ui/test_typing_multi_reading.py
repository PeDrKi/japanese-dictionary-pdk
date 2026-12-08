"""Luyện gõ: kanji nhiều âm → 1 câu hỏi, gõ âm bất kỳ đều đúng, hiện âm còn lại."""
import pytest
pytest.importorskip("tkinter")
from ui.typing_practice import expand_kana_items, expand_reading_items, TypingView

K = {"id": 1, "type": "kanji", "character": "日", "reading_on": "ニチ、ジツ", "reading_kun": "ひ、か"}


def test_one_item_per_kanji():
    items = expand_kana_items([K])
    assert len(items) == 1 and [v for _, v in items[0]["_readings"]] == ["ニチ", "ジツ", "ひ", "か"]
    on = expand_reading_items([K], "on")
    assert len(on) == 1 and [v for _, v in on[0]["_readings"]] == ["ニチ", "ジツ"]


def _check(mode, ans):
    v = TypingView.__new__(TypingView)
    v._ask_mode = mode
    v._current = (expand_kana_items([K]) if mode == "kana" else expand_reading_items([K], mode))[0]
    return TypingView._is_correct(v, ans)


def test_any_reading_accepted():
    for a in ["か", "ひ", "ニチ", "にち", "ジツ"]:
        assert _check("kana", a)[0], a
    assert not _check("kana", "つき")[0]
    assert _check("on", "にち")[0] and not _check("on", "ひ")[0]
    assert _check("kun", "ヒ")[0]
