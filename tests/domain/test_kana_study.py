"""Học bảng chữ cái (domain/kana_study.py): dữ liệu, trạng thái, câu hỏi, hàng đợi phiên học. Cùng quy tắc với bản web (js/kana.js)."""
import random

from domain import kana_study as K
from domain.kana import kana_to_romaji


def test_dataset_shape():
    assert len(K.ITEMS) == 208 and len(K.BY) == 208
    for sc in ("hira", "kata"):
        n = {g: sum(1 for i in K.ITEMS if i.sc == sc and i.grp == g) for g in K.GROUPS}
        assert n == {"basic": 46, "dak": 25, "yoon": 33}
    assert len(K.ROWS) == 27
    assert sorted(i.ch for i in K.ITEMS if i.dup) == sorted("ぢづヂヅ")
    assert K.BY["キャ"].ro == "kya" and K.BY["ア"].pair == "あ" and K.BY["あ"].pair == "ア"


def test_romaji_agrees_with_the_app_converter():
    """Cách đọc trong bảng phải khớp bộ chuyển kana → romaji đang dùng ở phần còn lại của app."""
    for it in K.ITEMS:
        assert kana_to_romaji(it.ch) == it.ro, it.ch


def test_chart_layout_has_gaps_only_where_expected():
    rows = {r.id: r for r in K.ROWS}
    assert [c is None for c in rows["ya"].cells] == [False, True, False, True, False]
    assert [c is None for c in rows["wa"].cells] == [False, True, True, True, False]
    assert len(rows["n"].cells) == 1
    assert all(len(r.cells) == K.COLS[r.grp] for r in K.ROWS if r.id not in ("n",))


def test_status_rules():
    p = {}
    assert K.status(p, "あ") == "new"
    K.record(p, "あ", True)
    assert p["あ"] == [1, 0, 1] and K.status(p, "あ") == "learn"
    K.record(p, "あ", True); K.record(p, "あ", True)
    assert K.status(p, "あ") == "known"
    K.record(p, "あ", False)
    assert p["あ"] == [3, 1, 0] and K.status(p, "あ") == "hard"
    K.record(p, "あ", True)
    assert K.status(p, "あ") == "hard"          # mới đúng 1 lần liền
    K.record(p, "あ", True)
    assert K.status(p, "あ") == "learn"         # đúng liền 2 lần, từng sai
    K.record(p, "あ", True)
    assert K.status(p, "あ") == "known"


def test_clean_progress_drops_garbage():
    raw = {"あ": [1, 2, 3], "い": [1, "x", 3], "ZZ": [1, 1, 1], "う": [1, 2], "え": [-4, 0, 2.7], "お": [True, 0, 0], "か": [float("nan"), 0, 0]}
    assert K.clean_progress(raw) == {"あ": [1, 2, 3], "え": [0, 0, 2]}
    assert K.clean_progress(None) == {} and K.clean_progress([1]) == {} and K.clean_progress("x") == {}


def test_options_are_four_distinct_and_unambiguous():
    rng = random.Random(1)
    for it in K.ITEMS:
        for rev in (False, True):
            if rev and it.dup:
                continue
            o = K.options(it, rev, rng)
            assert len(o) == 4 and len(set(o)) == 4
            assert (it.ch if rev else it.ro) in o
            if rev:    # không có hai chữ cùng cách đọc với đề → không mơ hồ
                assert [x for x in o if K.BY[x].ro == it.ro] == [it.ch]
                assert all(K.BY[x].sc == it.sc for x in o)


def test_typing_accepts_alternatives_and_ignores_case_space():
    assert K.is_correct(K.BY["し"], " SI ") and K.is_correct(K.BY["し"], "shi")
    assert K.is_correct(K.BY["を"], "o") and K.is_correct(K.BY["を"], "wo")
    assert K.is_correct(K.BY["ん"], "n'") and K.is_correct(K.BY["ん"], "nn")
    assert K.is_correct(K.BY["ちゃ"], "tya") and K.is_correct(K.BY["チャ"], "cha")
    assert not K.is_correct(K.BY["し"], "") and not K.is_correct(K.BY["し"], "sa")


def test_drill_items_and_deck():
    p = {}
    assert len(K.drill_items(p, "hira", "basic")) == 46
    assert len(K.drill_items(p, "hira", "dak")) == 71
    assert len(K.drill_items(p, "kata", "yoon")) == 33
    assert len(K.drill_items(p, "both", "all")) == 208
    assert K.drill_items(p, "both", "hard") == []
    K.record(p, "か", False); K.record(p, "キ", True)
    assert {i.ch for i in K.drill_items(p, "both", "hard")} == {"か", "キ"}
    assert {i.ch for i in K.drill_items(p, "hira", "hard")} == {"か"}
    deck = K.make_deck(K.drill_items(p, "both", "all"), "rpick", 0, random.Random(0))
    assert len(deck) == 204 and not any(i.dup for i in deck)
    assert len(K.make_deck(K.ITEMS, "pick", 10, random.Random(0))) == 10


def test_session_requeues_wrong_answers_and_records_progress():
    p = {}
    items = K.row_items(K.ROW_BY["ka"], "hira")
    s = K.Session(items, "cards", p, ordered=True)
    assert s.total == 5 and s.next().ch == "か"
    s.answer(False)
    assert s.bad == 1 and s.miss == ["か"] and len(s.q) == 5 and s.q[3].ch == "か"   # xếp lại sau 3 thẻ
    seen = ["か"]
    while (it := s.next()):
        seen.append(it.ch)
        s.answer(True)
    assert seen == ["か", "き", "く", "け", "か", "こ"] and s.ok == 5 and s.bad == 1 and s.accuracy == 83
    assert p["か"] == [1, 1, 1] and p["き"] == [1, 0, 1]
    assert s.cur is None and s.done == s.total


def test_session_empty_and_short_queue():
    s = K.Session([], "pick", {})
    assert s.total == 0 and s.next() is None and s.accuracy == 0
    one = K.Session([K.BY["あ"]], "pick", {})
    one.next(); one.answer(False)
    assert len(one.q) == 1                       # hàng đợi ngắn: xếp lại ở cuối, không lỗi


def test_times_recording_and_cleaning():
    t = {}
    assert K.record_time(t, "あ", 1200) and K.record_time(t, "あ", 800)
    assert t["あ"] == [2, 2000, 800] and K.avg_ms(t, "あ") == 1000 and K.fmt_sec(1500) == "1.5 giây"
    assert not K.record_time(t, "い", 30001) and not K.record_time(t, "い", -1) and not K.record_time(t, "い", "x") and not K.record_time(t, "い", True)
    assert "い" not in t and K.avg_ms(t, "い") is None
    assert K.record_time(t, "い", 0) and t["い"] == [1, 0, 0]
    raw = {"あ": [2, 2000, 800], "い": [1, "x", 1], "ZZ": [1, 1, 1], "う": [0, 0, 0], "え": [1, -5, 1], "お": [1.6, 2000.4, 5]}
    assert K.clean_times(raw) == {"あ": [2, 2000, 800], "お": [2, 2000, 5]}
    assert K.clean_times(None) == {} and K.clean_times([1]) == {}


def test_session_records_time_only_for_correct_answers():
    times, prog = {}, {}
    s = K.Session([K.BY["あ"], K.BY["い"], K.BY["う"]], "pick", prog, ordered=True, times=times)
    s.next(); s.answer(True, 1500)
    s.next(); s.answer(False, 900)              # sai: không ghi thời gian
    s.next(); s.answer(True)                    # không bấm giờ (ms=None): không ghi
    assert times == {"あ": [1, 1500, 1500]} and s.ms == [("あ", 1500)] and s.avg_time == 1500
    s.next(); s.answer(True, 40000)             # quá 30 giây: coi như bỏ dở
    assert "い" not in times and s.slowest(3) == [("あ", 1500)]
    assert K.LIMITS == {0: "Không giới hạn", 3: "3 giây", 5: "5 giây", 10: "10 giây"}
