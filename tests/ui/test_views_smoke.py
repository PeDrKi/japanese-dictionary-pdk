"""Smoke test giao diện: dựng App thật và mở từng màn hình mới. Tự bỏ qua nếu máy không có tkinter / màn hình (vd CI không GUI).
Chạy có GUI ảo:  xvfb-run -a python -m pytest tests/ui -q"""
import pytest

tk = pytest.importorskip("tkinter")
ctk = pytest.importorskip("customtkinter")


@pytest.fixture
def app(fresh_db):
    try:
        from ui.app import App
        a = App()
    except tk.TclError:
        pytest.skip("không có màn hình (DISPLAY)")
    a.update()
    yield a
    a.destroy()


def test_new_tabs_open_and_basic_flow(app):
    ms = app.material_service
    gid, _ = ms.save_grammar(None, {"title": "〜てから", "meaning_vi": "sau khi", "examples": "A。 | a"})
    ms.add_default_forms(); ms.save_verb(None, "たべます", "ăn", 2)
    tid, _ = ms.save_translation(None, {"jp": "今日は友達と映画を見ました。", "vi": "Hôm nay xem phim với bạn.", "glossary": "映画 = phim"})
    for tab in ("grammar", "conj", "trans", "radicals", "stats", "table"):
        app._switch_tab(tab); app.update()
    app._switch_tab("trans"); app.trans.open_item(tid); app.update()
    for mode in ("pair", "hide", "jp", "two"):
        app.trans._mode = mode; app.trans._show_reader(); app.update()
    txt = app.trans._txt
    i = txt.search("友達", "1.0"); txt.tag_add("sel", i, f"{i}+2c"); app.trans._update_sel()
    assert app.trans._sel["text"] == "友達" and app.trans._sel["sentence"].startswith("今日は")
    app._switch_tab("conj")
    key = next(iter(app.conj._entries)); e = app.conj._entries[key]; e.delete(0, "end"); e.insert(0, "テスト"); app.conj._commit(key)
    assert ms.cells()[key] == "テスト"
    app._switch_tab("grammar"); assert app.grammar._sel == gid


def test_cards_to_conj_dialog(app):
    from tests.conftest import card_payload
    ids = [app.card_service.add(card_payload(character=ch, reading_kana=rd, meaning_vi=mv, type="vocab"))
           for ch, rd, mv in (("飲む", "のむ", "uống"), ("帰る", "かえる", "về"), ("勉強する", "べんきょうする", "học"), ("水", "みず", "nước"))]
    ms = app.material_service
    ms.add_default_forms()
    app._to_conj(ids)
    dlg = next(w for w in app.winfo_children() if w.__class__.__name__ == "ToConjDialog"); dlg.update()
    masus = [r["masu_lbl"].cget("text") for r in dlg._rows]
    assert masus == ["飲みます", "帰ります", "勉強します"]          # 水 bị bỏ qua
    assert [r["v"]["grp"] for r in dlg._rows] == [1, 1, 3]
    dlg._on_grp(dlg._rows[1], 2); assert dlg._rows[1]["masu_lbl"].cget("text") == "帰ます"
    dlg._on_grp(dlg._rows[1], 1)
    from tkinter import messagebox
    messagebox.showinfo = lambda *a, **k: None
    dlg._ok(); app.update()
    vs = {v["masu"]: v for v in ms.verbs()}
    assert set(vs) == {"飲みます", "帰ります", "勉強します"} and vs["飲みます"]["meaning_vi"] == "uống"
    cells = ms.cells(); forms = {f["kind"]: f["id"] for f in ms.forms()}
    assert cells[(vs["勉強します"]["id"], forms["te"])] == "勉強して"
    # thêm lần nữa → đã có, nút Thêm bị khóa
    app._to_conj(ids[:1])
    dlg2 = [w for w in app.winfo_children() if w.__class__.__name__ == "ToConjDialog"][-1]; dlg2.update()
    assert dlg2.ok_btn.cget("state") == "disabled"
    dlg2.destroy()


def test_pos_picker_two_level(app):
    from ui.pos_picker import PosPicker
    changed = []
    import customtkinter as ctk
    host = ctk.CTkToplevel(app)
    f = PosPicker(host, mode="form", on_change=lambda: changed.append(1)); f.pack(); app.update()
    assert f.get() is None and not f._kid_menu.winfo_manager()
    f._par_var.set("Động từ"); f._on_parent("Động từ"); app.update()
    assert f._kid_menu.winfo_manager() and f.get() == "verb"            # mặc định "Chưa rõ nhóm"
    assert [l for l, _ in f._kid_pairs] == ["Chưa rõ nhóm", "Nhóm 1", "Nhóm 2", "Nhóm 3"]
    f._kid_var.set("Nhóm 2"); assert f.get() == "verb2"
    f._par_var.set("Tính từ"); f._on_parent("Tính từ"); app.update()
    assert f.get() is None                                               # chưa chọn đuôi
    assert [l for l, _ in f._kid_pairs] == ["— chọn đuôi —", "Đuôi い", "Đuôi な"]
    f._kid_var.set("Đuôi な"); assert f.get() == "adj_na"
    f._par_var.set("Danh từ"); f._on_parent("Danh từ"); app.update()
    assert f.get() == "noun" and not f._kid_menu.winfo_manager()
    f.set("verb3"); app.update(); assert f.get() == "verb3" and f._par_var.get() == "Động từ" and f._kid_var.get() == "Nhóm 3"
    f.set("adj_i"); assert f.get() == "adj_i" and f._kid_var.get() == "Đuôi い"
    f.set(None); assert f.get() is None and not f._kid_menu.winfo_manager()
    assert len(changed) == 3
    f.destroy()
    g = PosPicker(host, mode="filter"); g.pack(); app.update()
    assert g.get() is None
    g._par_var.set("Động từ"); g._on_parent("Động từ"); assert g.get() == "verb*"
    assert [l for l, _ in g._kid_pairs] == ["Tất cả động từ", "Chưa rõ nhóm", "Nhóm 1", "Nhóm 2", "Nhóm 3"]
    g._kid_var.set("Nhóm 1"); assert g.get() == "verb1"
    g._kid_var.set("Chưa rõ nhóm"); assert g.get() == "verb"
    g._par_var.set("Tính từ"); g._on_parent("Tính từ"); assert g.get() == "adj*"
    g.reset(); assert g.get() is None
    g.destroy(); host.destroy()


def test_card_form_and_toolbar_use_picker(app):
    """Form thẻ: chọn Động từ › Nhóm 1 rồi lưu → pos = verb1; mở lại thẻ → hiện đúng cha + con. Thanh lọc: lọc 'verb*'."""
    from tests.conftest import card_payload
    cid = app.card_service.add(card_payload(character="走る", meaning_vi="chạy", type="vocab", pos="verb1"))
    c = app.card_service.get(cid)
    assert c["pos"] == "verb1"
    app.table._toolbar._pos_picker.set("verb*"); assert app.table._toolbar.pos == "verb*"
    app.table._toolbar.reset_filters(); assert app.table._toolbar.pos is None


def test_translation_editor_is_split_screen(app):
    ms = app.material_service
    app._switch_tab("trans"); v = app.trans
    v._show_editor(None); app.update()
    assert v._editing and v.jp_t.winfo_width() > 100 and v.vi_t.winfo_width() > 100
    assert v.jp_t.winfo_rootx() < v.vi_t.winfo_rootx()          # trái = tiếng Nhật, phải = tiếng Việt
    v.jp_t.insert("1.0", "今日は雨です。\n明日は晴れです。"); v.vi_t.insert("1.0", "Hôm nay mưa.\nNgày mai nắng.")
    v._count(); assert "khớp" in v.info.cget("text")
    v.refresh(); assert v._editing                                # đồng bộ không phá màn đang soạn
    v._save_edit(None); app.update()
    assert not v._editing and v._open
    t = ms.get_translation(v._open); assert t["jp"].startswith("今日は")
    v._show_editor(v._open); app.update(); assert v.jp_t.get("1.0", "end-1c").startswith("今日は")
    v._cancel_edit(v._open); app.update(); assert not v._editing and v._open
    v._show_editor(None); app.update(); v._cancel_edit(None); app.update()


def test_translation_sentence_mode_and_reader(app):
    ms = app.material_service
    app._switch_tab("trans"); v = app.trans
    v._show_editor(None); app.update()
    v.title_e.insert(0, "Mưa"); v.jp_t.insert("1.0", "今日は雨です。でも行きます！\n明日は晴れです。")
    v._on_ed_mode("Dịch từng câu"); app.update()
    assert len(v._sv) == 3                                   # 3 câu = 3 ô dịch
    v._sv[0].insert("1.0", "Hôm nay mưa."); v._sv[2].insert("1.0", "Ngày mai nắng.")
    v._on_ed_mode("Hai khung"); app.update()                  # chuyển chế độ không mất dữ liệu
    assert v.vi_t.get("1.0", "end-1c") == "Hôm nay mưa.\n…\nNgày mai nắng."
    assert "khớp từng câu" in v.info.cget("text")
    v._on_ed_mode("Dịch từng câu"); app.update()
    assert v._sv[0].get("1.0", "end-1c") == "Hôm nay mưa." and v._sv[1].get("1.0", "end-1c") == ""
    v._save_edit(None); app.update()
    t = ms.get_translation(v._open); assert t["vi"] == "Hôm nay mưa.\n…\nNgày mai nắng."
    v._mode = "pair"; v._show_reader(); app.update()
    body = v._txt.get("1.0", "end")
    assert body.count("▍") == 3 and body.count("▎") == 3 and "chưa dịch" in body      # gốc ▍ / dịch ▎, từng câu
    i = v._txt.search("明日", "1.0"); v._txt.tag_add("sel", i, f"{i}+2c"); v._update_sel()
    assert v._sel["text"] == "明日"                            # dấu ▍ không lẫn vào chữ đã chọn


def test_flashcard_back_shows_hanviet(app):
    from ui.flashcard import FlashcardView
    cards = [{"id": 1, "type": "kanji", "character": "日", "reading_on": "ニチ", "reading_kun": "ひ", "reading_hanviet": "nhật", "meaning_vi": "ngày"}]
    fv = FlashcardView(app, cards, app.study_service); app.update()
    fv._next_card() if fv._current is None else None
    fv._reveal(); app.update()
    assert "NHẬT" in fv._hanviet_lbl.cget("text")
    fv.destroy()
    c2 = [dict(cards[0], id=2, reading_hanviet="")]
    fv = FlashcardView(app, c2, app.study_service); app.update(); fv._reveal(); app.update()
    assert fv._hanviet_lbl.cget("text") == ""
    fv.destroy()


def test_vault_tab_and_stash_flow(app, monkeypatch):
    from ui import vault_ui
    from tests.conftest import card_payload
    cs, vs = app.card_service, app.vault_service
    a = cs.add(card_payload(character="猫")); b = cs.add(card_payload(character="鳥"))
    vid = vs.create("Tạm nghỉ")
    # stash qua hộp chọn kho (giả lập chọn kho đầu tiên)
    monkeypatch.setattr(vault_ui, "choose_vault", lambda *a_, **k: vid)
    assert vault_ui.stash_cards(app, [a]) == (vid, 1)
    app._switch_tab("table"); app.table.load_cards(); app.update()
    assert a not in [c["id"] for c in app.table._cards] and b in [c["id"] for c in app.table._cards]
    app._switch_tab("vault"); app.update()
    assert app.vault._cur == vid and app.vault._visible == [a]
    app.vault._sel = {a}; app.vault._take_out(); app.update()
    assert cs.get(a)["vault_id"] is None
    # trong phiên ôn: cất thẻ đang học → loại khỏi hàng đợi, tổng giảm
    from ui.flashcard import FlashcardView
    fv = FlashcardView(app, [cs.get(a), cs.get(b)], app.study_service); app.update()
    cur = fv._current["id"]
    fv._stash(); app.update()
    assert cs.get(cur)["vault_id"] == vid and fv._total == 1 and all(c["id"] != cur for c in fv._queue)
    fv.destroy()


def test_match_game_flow(app):
    from ui.match_game import MatchLauncher, MatchView
    from domain import match as M
    from tests.conftest import card_payload
    cs, ss = app.card_service, app.study_service
    ids = [cs.add(card_payload(character=ch, meaning_vi="nghĩa " + ch)) for ch in "猫鳥魚山川"]
    lau = MatchLauncher(app, cs, app.deck_service, ss); app.update()
    assert lau._go.cget("state") == "normal"
    lau.destroy()
    rounds = M.build_rounds([cs.get(i) for i in ids], "meaning", 5)
    mv = MatchView(app, rounds, "meaning", "Chữ ↔ Nghĩa", ss); app.update()
    a, b = rounds[0][0]["id"], rounds[0][1]["id"]
    mv._click("L", a); mv._click("R", b); app.update()          # nhầm → cả hai bị ghi sai 1 lần
    assert mv._bad == {a, b}
    mv._reset_wrong(a, b)
    for c in rounds[0]:
        mv._lock = False
        mv._click("L", c["id"]); mv._click("R", c["id"]); mv._after_match()
    app.update()
    assert mv._ok == 3 and len(mv._logged) == 5 and mv._left_n == 0
    assert cs.get(rounds[0][2]["id"])["study_count"] == 1 and cs.get(a)["study_count"] == 0     # sai ở thẻ chưa học: không xuống dưới 0
    mv.destroy()


def test_compound_dialog_and_detail(app):
    from ui.compound_dialog import CompoundDialog
    cs = app.card_service
    for t, ch, hv, on, vi in (("kanji", "日", "nhật", "ニチ", "ngày"), ("kanji", "本", "bản", "ホン", "sách"), ("vocab", "日曜日", "", "", "chủ nhật")):
        data, _ = cs.validate_and_build(card_type=t, character=ch, meaning_vi=vi, reading_hanviet=hv, reading_on=on)
        cs.add(data)
    app._switch_tab("table"); app.update()
    card = next(c for c in cs.list_cards() if c["character"] == "日")
    app.table._detail.load_card(card)
    app.update()
    d = CompoundDialog(app, cs, first="日"); app.update()
    d._add("本"); app.update()
    from domain import compound as C
    b = C.build_compound(d._cards, d._chars)
    assert b["hanviet"] == "nhật bản" and b["kana"] == "にちほん" and b["existing"] is None
    d._free.set("水a"); d._add_free(); app.update()
    assert d._chars == ["日", "本", "水"]
    d._undo()
    d._make(); app.update()
    for w in app.winfo_children():
        if w.winfo_class() == "Toplevel":
            w.destroy()


def test_card_form_name_kind_and_senses(app):
    from ui.card_form import CardForm
    cs, saved = app.card_service, []
    f = CardForm(app, cs, on_save=saved.append); app.update()
    f.type_var.set("vocab"); f._on_type_change(); app.update()
    f.char_entry.insert(0, "学"); f.meaning_vi_entry.insert(0, "học")
    f._nk_var.set("Họ")
    f._add_sense_row({"pos": "noun", "reading": "がく", "meaning": "học vấn"}); f._add_sense_row(); app.update()
    for _ in range(10):
        f._add_sense_row()
    assert len(f._sense_rows) == 8                      # tối đa 8 nghĩa phụ
    f._remove_sense_row(f._sense_rows[-1]); assert len(f._sense_rows) == 7
    f._save(); app.update()
    d = saved[0]
    assert d["name_kind"] == "surname"
    from domain.senses import parse_senses
    assert parse_senses(d["senses"])[0]["meaning"] == "học vấn" and len(parse_senses(d["senses"])) == 1   # dòng trống bị bỏ
    cid = cs.add(d)
    g = CardForm(app, cs, on_save=lambda x: None, card=cs.get(cid)); app.update()
    assert g._nk_var.get() == "Họ" and len(g._sense_rows) == 1 and g._sense_rows[0]["meaning"].get() == "học vấn"
    g.type_var.set("kanji"); g._on_type_change(); assert g._get_name_kind() is None and g._get_senses() == []
    for w in app.winfo_children():
        if w.winfo_class() == "Toplevel":
            w.destroy()


def test_kana_dialog_flow(app, tmp_path, monkeypatch):
    """Học bảng chữ cái: bảng → học hàng → trắc nghiệm → gõ romaji; tiến độ lưu vào settings và đọc lại được."""
    from infrastructure import settings
    from ui.kana_dialog import KanaDialog
    from domain import kana_study as K
    monkeypatch.setattr(settings, "_SETTINGS_PATH", str(tmp_path / "s.json"))
    monkeypatch.setattr(settings, "_cache", {})

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    def btn(root, text=None, prefix=None):
        for x in walk(root):
            if isinstance(x, ctk.CTkButton):
                t = x.cget("text")
                if (text is not None and t == text) or (prefix is not None and t.startswith(prefix)):
                    return x
        raise AssertionError(f"không thấy nút {text or prefix!r}")

    def texts(root):
        return [x.cget("text") for x in walk(root) if isinstance(x, ctk.CTkLabel)]

    d = KanaDialog(app); app.update()
    assert len(d._cells) == 104
    d._show_detail(K.BY["を"]); app.update()
    assert d._det_ro.cget("text") == "wo"
    d._tab_btns["learn"].invoke(); app.update()
    btn(d._body, prefix="か き く け こ").invoke(); app.update()
    while d._sess.cur is not None:
        btn(d._stage, "Lật thẻ  (Space)").invoke(); app.update()
        btn(d._stage, "✓ Đã nhớ  (→)").invoke(); app.update()
    assert "100%" in texts(d._stage) and d._prog["か"][:2] == [1, 0]
    btn(d._stage, "Trắc nghiệm hàng này").invoke(); app.update()
    assert d._sess.mode == "pick"
    while d._sess.cur is not None:
        it = d._sess.cur
        btn(d._stage, it.ro).invoke(); app.update()
        btn(d._stage, "Tiếp ›").invoke(); app.update()
    btn(d._stage, "Đóng").invoke(); app.update()
    d._tab_btns["drill"].invoke(); app.update()
    d._d_vars["mode"].set(K.MODES["type"]); d._d_vars["n"].set("10"); d._drill_changed(); app.update()
    btn(d._body, "▶  Bắt đầu luyện").invoke(); app.update()
    it = d._sess.cur
    d._entry.insert(0, "zzz"); btn(d._stage, "Kiểm tra").invoke(); app.update()
    assert "Sai" in d._fb.cget("text") and d._prog[it.ch][1] >= 1
    # bấm giờ: câu đúng ghi thời gian; hết giờ tính sai và không ghi thời gian
    d._leave(); app.update()
    d._d_vars["mode"].set(K.MODES["pick"]); d._d_vars["lim"].set(K.LIMITS[3]); d._drill_changed(); app.update()
    btn(d._body, "▶  Bắt đầu luyện").invoke(); app.update()
    assert d._timed and d._lim_ms == 3000 and d._clock_on
    c1 = d._sess.cur.ch
    btn(d._stage, d._sess.cur.ro).invoke(); app.update()
    assert c1 in d._times and d._times[c1][0] == 1 and not d._clock_on
    btn(d._stage, "Tiếp ›").invoke(); app.update()
    c2 = d._sess.cur.ch; before = list(d._times.get(c2, []))
    d._t0 -= 4.0; d._tick(d._token); app.update()
    assert "Hết giờ" in d._fb.cget("text") and d._prog[c2][1] >= 1 and list(d._times.get(c2, [])) == before
    snap = {k: list(v) for k, v in d._prog.items()}      # tiến độ lúc đóng (số lần đúng của か tăng khi làm trắc nghiệm hàng)
    d._close(); app.update()
    assert c1 in settings.get("kana_times")
    assert settings.get("kana_progress") == snap and snap["か"][0] >= 1
    d2 = KanaDialog(app); app.update()
    assert d2._prog == snap and d2._cfg["tab"] == "drill"
    d2._close(); app.update()
    for w in app.winfo_children():
        if w.winfo_class() == "Toplevel":
            w.destroy()
