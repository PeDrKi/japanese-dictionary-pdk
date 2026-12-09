"""
ui/kana_dialog.py — Học bảng chữ cái (hiragana + katakana): Bảng · Học theo hàng + thẻ ôn · Luyện (chọn / gõ romaji).

Logic (dữ liệu, trạng thái, hàng đợi, câu hỏi) nằm ở domain/kana_study.py, dùng chung cách làm với bản web.
Tiến độ lưu trong settings.json của máy này (khóa "kana_progress") — không đồng bộ lên Supabase.
Tập viết nét chỉ có ở bản web (desktop không có dữ liệu nét KanjiVG).
"""
import logging
import time
import tkinter.messagebox as mb

import customtkinter as ctk

from domain import kana_study as K
from infrastructure import settings

logger = logging.getLogger(__name__)

_FONT = "Noto Sans JP"
_PROG_KEY, _CFG_KEY, _TM_KEY = "kana_progress", "kana_cfg", "kana_times"
# (sáng, tối) cho từng trạng thái
_ST_COLOR = {"new": ("gray88", "gray22"), "learn": ("#CFE0F7", "#24405F"),
             "hard": ("#F7D4D0", "#5E2A27"), "known": ("#D2EDDC", "#244A34")}
_ST_HOVER = {"new": ("gray80", "gray28"), "learn": ("#BCD3F0", "#2E5380"),
             "hard": ("#F0BDB8", "#76342F"), "known": ("#BFE3CC", "#2F6045")}
_TABS = (("chart", "Bảng"), ("learn", "Học"), ("drill", "Luyện"))
_COUNTS = {"10": 10, "20": 20, "Tất cả": 0}
_DEFAULT_CFG = {"tab": "chart", "sc": "hira", "dsc": "hira", "scope": "basic", "mode": "pick", "n": "10", "lim": 0, "hide": False}


def _jp(size, bold=False):
    return ctk.CTkFont(family=_FONT, size=size, weight="bold" if bold else "normal")


def load_cfg(raw) -> dict:
    """Chỉ nhận giá trị hợp lệ — settings.json sửa tay / hỏng không làm app lỗi."""
    cfg = dict(_DEFAULT_CFG)
    if not isinstance(raw, dict):
        return cfg
    ok = {"tab": [t[0] for t in _TABS], "sc": ["hira", "kata"], "dsc": ["hira", "kata", "both"],
          "scope": list(K.SCOPES) + ["hard"], "mode": list(K.MODES), "n": list(_COUNTS), "lim": list(K.LIMITS)}
    for k, allowed in ok.items():
        if type(raw.get(k)) is not bool and raw.get(k) in allowed:
            cfg[k] = raw[k]
    cfg["hide"] = raw.get("hide") is True
    return cfg


class KanaDialog(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Học bảng chữ cái")
        self.geometry("800x740")
        self.minsize(640, 560)
        self.lift()
        self.focus_force()
        self._prog = K.clean_progress(settings.get(_PROG_KEY, {}))
        self._cfg = load_cfg(settings.get(_CFG_KEY, {}))
        self._times = K.clean_times(settings.get(_TM_KEY, {}))
        self._clock_on = False
        self._t0 = 0.0
        self._on_timeout = None
        self._lim_ms = 0
        self._sess = None
        self._token = 0                 # tăng mỗi lần sang câu mới: bỏ các hẹn giờ tự chuyển câu đã cũ
        self._key_fn = None
        self._tab_btns = {}
        self._build_shell()
        self.bind("<Key>", self._on_key)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._show_tab(self._cfg["tab"])

    # ── khung chung ──
    def _build_shell(self):
        top = ctk.CTkFrame(self, fg_color=("gray90", "gray18"), corner_radius=0, height=52)
        top.pack(fill="x")
        top.pack_propagate(False)
        self._tabs_bar = ctk.CTkFrame(top, fg_color="transparent")
        self._tabs_bar.pack(side="left", padx=10)
        for key, label in _TABS:
            b = ctk.CTkButton(self._tabs_bar, text=label, width=84, height=32, command=lambda k=key: self._show_tab(k))
            b.pack(side="left", padx=3, pady=10)
            self._tab_btns[key] = b
        self._summary = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=12), text_color=("gray40", "gray60"))
        self._summary.pack(side="right", padx=14)
        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True)

    def _clear(self):
        self._token += 1
        self._key_fn = None
        for w in self._body.winfo_children():
            w.destroy()

    def _refresh_summary(self):
        known = K.count(self._prog, K.ITEMS, "known")
        self._summary.configure(text=f"Đã nhớ {known}/{len(K.ITEMS)}")

    def _flush(self):
        try:
            settings.update({_PROG_KEY: self._prog, _CFG_KEY: self._cfg, _TM_KEY: self._times})
        except Exception as e:     # không lưu được vẫn học bình thường
            logger.warning("Không lưu được tiến độ chữ cái: %s", e)

    def _close(self):
        self._token += 1            # hủy hẹn giờ tự chuyển câu còn treo
        self._flush()
        self.destroy()

    def _show_tab(self, key):
        self._cfg["tab"] = key
        self._sess = None
        for k, b in self._tab_btns.items():
            b.configure(fg_color=("#3B8ED0", "#1F6AA5") if k == key else ("gray75", "gray35"),
                        text_color="white" if k == key else ("gray10", "gray90"))
        self._clear()
        self._refresh_summary()
        {"chart": self._show_chart, "learn": self._show_learn, "drill": self._show_drill}[key]()

    def _script_toggle(self, parent, cfg_key, options, on_change):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        btns = {}

        def paint():
            for k, b in btns.items():
                on = self._cfg[cfg_key] == k
                b.configure(fg_color=("#3B8ED0", "#1F6AA5") if on else ("gray78", "gray32"),
                            text_color="white" if on else ("gray10", "gray90"))

        def pick(k):
            self._cfg[cfg_key] = k
            self._flush()
            on_change()

        for k, label in options:
            b = ctk.CTkButton(row, text=label, width=110, height=30, command=lambda k=k: pick(k))
            b.pack(side="left", padx=(0, 6))
            btns[k] = b
        paint()
        return row

    # ── tab Bảng ──
    def _show_chart(self):
        body, sc = self._body, self._cfg["sc"]
        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 4))
        self._script_toggle(top, "sc", (("hira", "あ  Hiragana"), ("kata", "ア  Katakana")), self._show_chart_again).pack(side="left")
        self._hide_var = ctk.BooleanVar(value=self._cfg["hide"])
        ctk.CTkCheckBox(top, text="Ẩn romaji", variable=self._hide_var, font=ctk.CTkFont(size=12),
                        command=self._toggle_hide).pack(side="right")

        det = ctk.CTkFrame(body, fg_color=("gray88", "gray20"), corner_radius=12)
        det.pack(fill="x", padx=16, pady=6)
        self._det_big = ctk.CTkLabel(det, text="", font=_jp(56, True), width=110)
        self._det_big.pack(side="left", padx=(10, 4), pady=8)
        col = ctk.CTkFrame(det, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True, padx=8)
        self._det_ro = ctk.CTkLabel(col, text="Chạm một chữ để xem cách đọc", font=ctk.CTkFont(size=18, weight="bold"), anchor="w")
        self._det_ro.pack(fill="x")
        self._det_info = ctk.CTkLabel(col, text="", font=_jp(12), anchor="w", justify="left", text_color=("gray40", "gray60"))
        self._det_info.pack(fill="x")

        leg = ctk.CTkFrame(body, fg_color="transparent")
        leg.pack(fill="x", padx=16)
        for st, label in K.STAT_LABEL.items():
            ctk.CTkLabel(leg, text=f"  {label}  ", font=ctk.CTkFont(size=11), fg_color=_ST_COLOR[st], corner_radius=6).pack(side="left", padx=(0, 6), pady=2)

        scroll = ctk.CTkScrollableFrame(body, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=(4, 0))
        self._cells = {}
        for g, glabel in K.GROUPS.items():
            ctk.CTkLabel(scroll, text=glabel, font=ctk.CTkFont(size=13, weight="bold"), anchor="w",
                         text_color=("gray35", "gray65")).pack(fill="x", padx=10, pady=(10, 2))
            grid = ctk.CTkFrame(scroll, fg_color="transparent")
            grid.pack(anchor="w", padx=8)
            r = 0
            for row in (x for x in K.ROWS if x.grp == g):
                for c, cell in enumerate(row.cells):
                    if cell is None:
                        continue
                    it = K.cell_item(cell, sc)
                    b = ctk.CTkButton(grid, text=self._cell_text(it), width=84, height=62, font=_jp(20),
                                      command=lambda i=it: self._show_detail(i))
                    self._paint_cell(b, it)
                    b.grid(row=r, column=c, padx=3, pady=3)
                    self._cells[it.ch] = b
                r += 1
        foot = ctk.CTkFrame(body, fg_color="transparent")
        foot.pack(fill="x", padx=16, pady=8)
        ctk.CTkLabel(foot, text="っ nhỏ: gấp đôi phụ âm sau nó (きって = kitte) · ー trong katakana: kéo dài nguyên âm (コーヒー = kōhī)",
                     font=_jp(11), text_color=("gray40", "gray60"), anchor="w").pack(side="left")
        ctk.CTkButton(foot, text="Xóa tiến độ", width=100, height=28, fg_color=("gray75", "gray35"),
                      text_color=("gray10", "gray90"), command=self._reset_progress).pack(side="right")

    def _cell_text(self, it):
        return it.ch if self._cfg["hide"] else f"{it.ch}\n{it.ro}"

    def _paint_cell(self, b, it):
        st = K.status(self._prog, it.ch)
        b.configure(fg_color=_ST_COLOR[st], hover_color=_ST_HOVER[st], text_color=("gray10", "gray92"))

    def _show_chart_again(self):
        self._clear()
        self._show_chart()

    def _toggle_hide(self):
        self._cfg["hide"] = bool(self._hide_var.get())
        self._flush()
        for ch, b in self._cells.items():
            b.configure(text=self._cell_text(K.BY[ch]))

    def _show_detail(self, it):
        p = self._prog.get(it.ch, [0, 0, 0])
        self._det_big.configure(text=it.ch)
        self._det_ro.configure(text=it.ro)
        alt = f" · gõ được: {', '.join(it.alt)}" if it.alt else ""
        other = "katakana" if it.sc == "hira" else "hiragana"
        t = self._times.get(it.ch)
        speed = f"\nTốc độ nhận diện: trung bình {K.fmt_sec(K.avg_ms(self._times, it.ch))} · nhanh nhất {K.fmt_sec(t[2])} ({t[0]} lần)" if t else ""
        self._det_info.configure(text=f"{K.SCRIPT_LABEL[it.sc]} · {other} tương ứng: {it.pair}{alt}\n"
                                      f"{K.STAT_LABEL[K.status(self._prog, it.ch)]} · đúng {p[0]} · sai {p[1]}{speed}")

    def _reset_progress(self):
        if not mb.askyesno("Xóa tiến độ", "Xóa toàn bộ tiến độ học chữ cái trên máy này?", parent=self):
            return
        self._prog.clear()
        self._times.clear()
        self._flush()
        self._show_tab("chart")

    # ── tab Học ──
    def _show_learn(self):
        body, sc = self._body, self._cfg["sc"]
        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 6))
        self._script_toggle(top, "sc", (("hira", "あ  Hiragana"), ("kata", "ア  Katakana")), lambda: self._show_tab("learn")).pack(side="left")
        pool = [i for i in K.ITEMS if i.sc == sc and K.status(self._prog, i.ch) in ("hard", "learn")]
        if pool:
            ctk.CTkButton(body, text=f"Ôn thẻ chữ đang học và hay nhầm ({len(pool)})", height=40,
                          command=lambda: self._start(pool, "cards", "Ôn chữ khó")).pack(fill="x", padx=16, pady=(0, 6))
        else:
            ctk.CTkLabel(body, text="Chọn một hàng bên dưới để học. Chữ nào chưa thuộc sẽ xuất hiện ở đây để ôn lại.",
                         font=ctk.CTkFont(size=12), text_color=("gray40", "gray60"), anchor="w").pack(fill="x", padx=18, pady=(0, 6))
        scroll = ctk.CTkScrollableFrame(body, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        for g, glabel in K.GROUPS.items():
            ctk.CTkLabel(scroll, text=glabel, font=ctk.CTkFont(size=13, weight="bold"), anchor="w",
                         text_color=("gray35", "gray65")).pack(fill="x", padx=10, pady=(10, 2))
            for row in (x for x in K.ROWS if x.grp == g):
                its = K.row_items(row, sc)
                known = K.count(self._prog, its, "known")
                text = f"{' '.join(i.ch for i in its)}      {' '.join(i.ro for i in its)}      ·  Đã nhớ {known}/{len(its)}"
                ctk.CTkButton(scroll, text=text, anchor="w", height=40, font=_jp(15), fg_color=("gray88", "gray22"),
                              hover_color=("gray80", "gray28"), text_color=("gray10", "gray92"),
                              command=lambda its=its: self._learn_row(its)).pack(fill="x", padx=8, pady=2)

    def _learn_row(self, its):
        nxt = ("Trắc nghiệm hàng này", lambda: self._start(its, "pick", f"Luyện hàng {its[0].ch}"))
        self._start(its, "cards", f"Học hàng {its[0].ch}", nxt=nxt)

    # ── tab Luyện ──
    def _show_drill(self):
        body, c = self._body, self._cfg
        f = ctk.CTkFrame(body, fg_color=("gray88", "gray20"), corner_radius=12)
        f.pack(fill="x", padx=24, pady=(18, 6))
        self._d_vars = {"dsc": ctk.StringVar(value=c["dsc"]), "scope": ctk.StringVar(value=c["scope"]),
                        "mode": ctk.StringVar(value=c["mode"]), "n": ctk.StringVar(value=c["n"]), "lim": ctk.StringVar(value=K.LIMITS[c["lim"]])}
        dsc_lbl = {"hira": "Hiragana", "kata": "Katakana", "both": "Cả hai"}
        scope_lbl = {**{k: v[0] for k, v in K.SCOPES.items()}, "hard": "Chữ khó (đang học + hay nhầm)"}
        self._d_maps = {"dsc": dsc_lbl, "scope": scope_lbl, "mode": dict(K.MODES), "n": {k: k for k in _COUNTS}, "lim": dict(K.LIMITS)}
        self._d_menus = {}

        def row(key, label):
            r = ctk.CTkFrame(f, fg_color="transparent")
            r.pack(fill="x", padx=16, pady=6)
            r.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(r, text=label, width=92, font=ctk.CTkFont(size=12), anchor="w").grid(row=0, column=0, sticky="w")
            labels = list(self._d_maps[key].values())
            var = ctk.StringVar(value=self._d_maps[key][c[key]])
            self._d_vars[key] = var
            m = ctk.CTkOptionMenu(r, values=labels, variable=var, command=lambda *_: self._drill_changed())
            m.grid(row=0, column=1, sticky="ew", padx=(8, 0))
            self._d_menus[key] = m

        row("dsc", "Loại chữ")
        row("scope", "Phạm vi")
        row("mode", "Kiểu luyện")
        row("n", "Số câu")
        row("lim", "Giới hạn / chữ")
        self._d_count = ctk.CTkLabel(body, text="", font=ctk.CTkFont(size=12))
        self._d_count.pack(pady=(10, 4))
        self._d_go = ctk.CTkButton(body, text="▶  Bắt đầu luyện", height=44, command=self._drill_go)
        self._d_go.pack(fill="x", padx=24, pady=6)
        ctk.CTkLabel(body, text="Luôn bấm giờ từng chữ; hết giờ tính là sai. Tốc độ trung bình được lưu theo từng chữ.\nKiểu \"Romaji → chọn chữ\" bỏ qua ぢ づ (cùng cách đọc với じ ず). Tập viết nét có ở bản web.",
                     font=ctk.CTkFont(size=11), text_color=("gray40", "gray60"), justify="center").pack(pady=(14, 0))
        self._drill_changed()

    def _drill_sel(self):
        out = {}
        for k, var in self._d_vars.items():
            inv = {v: key for key, v in self._d_maps[k].items()}
            out[k] = inv.get(var.get(), self._cfg[k])
        return out

    def _drill_changed(self):
        sel = self._drill_sel()
        self._cfg.update(sel)
        self._flush()
        n = len(K.drill_items(self._prog, sel["dsc"], sel["scope"]))
        ok = n > 0
        self._d_count.configure(text=f"{n} chữ trong phạm vi này" if ok else "Chưa có chữ nào trong phạm vi này — học một hàng ở tab Học hoặc chọn phạm vi khác",
                                text_color="#4ECB85" if ok else "#E85D5D")
        self._d_go.configure(state="normal" if ok else "disabled")

    def _drill_go(self):
        sel = self._drill_sel()
        deck = K.make_deck(K.drill_items(self._prog, sel["dsc"], sel["scope"]), sel["mode"], _COUNTS[sel["n"]])
        if deck:
            self._start(deck, sel["mode"], K.MODES[sel["mode"]], ordered=True, lim=sel["lim"])

    # ── phiên học ──
    def _start(self, items, mode, title, ordered=False, nxt=None, lim=0):
        self._run = {"items": items, "mode": mode, "title": title, "ordered": ordered, "nxt": nxt, "lim": lim}
        self._sess = K.Session(items, mode, self._prog, ordered=ordered, times=self._times)
        self._timed = mode in ("pick", "rpick", "type")
        self._lim_ms = lim * 1000 if self._timed else 0
        self._clear()
        top = ctk.CTkFrame(self._body, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(10, 2))
        ctk.CTkButton(top, text="✕ Kết thúc", width=96, height=30, fg_color=("gray75", "gray35"),
                      text_color=("gray10", "gray90"), command=self._leave).pack(side="left")
        ctk.CTkLabel(top, text=title, font=ctk.CTkFont(size=12), text_color=("gray40", "gray60")).pack(side="left", padx=12)
        self._score = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=12))
        self._score.pack(side="right")
        self._clock = ctk.CTkLabel(top, text="", width=60, anchor="e", font=ctk.CTkFont(size=12))
        if self._timed:
            self._clock.pack(side="right", padx=(0, 12))
        self._lbar = None
        if self._lim_ms:
            self._lbar = ctk.CTkProgressBar(self._body, height=4, progress_color="#E8A33D")
            self._lbar.set(1)
            self._lbar.pack(fill="x", padx=16, pady=(4, 0))
        self._bar = ctk.CTkProgressBar(self._body, height=6)
        self._bar.pack(fill="x", padx=16, pady=(4, 6))
        self._stage = ctk.CTkFrame(self._body, fg_color="transparent")
        self._stage.pack(fill="both", expand=True, padx=16)
        self._advance()

    def _leave(self):
        self._flush()
        self._show_tab(self._cfg["tab"])

    def _paint_top(self):
        s = self._sess
        self._score.configure(text=f"✓ {s.ok} · ✗ {s.bad}")
        self._bar.set(s.done / s.total if s.total else 1)

    # ── bấm giờ từng câu (chọn đáp án / gõ): hiện số giây, tùy chọn giới hạn; chỉ câu đúng mới ghi tốc độ ──
    def _start_clock(self):
        self._t0 = time.monotonic()
        self._clock_on = True
        self._tick(self._token)

    def _stop_clock(self):
        if not self._clock_on:
            return None
        self._clock_on = False
        return (time.monotonic() - self._t0) * 1000

    def _tick(self, tok):
        if tok != self._token or not self._clock_on:
            return
        ms = (time.monotonic() - self._t0) * 1000
        self._clock.configure(text=f"{ms / 1000:.1f}s")
        if self._lim_ms:
            left = max(0.0, 1 - ms / self._lim_ms)
            self._lbar.set(left)
            self._lbar.configure(progress_color="#E85D5D" if left < 0.3 else "#E8A33D")
            if ms >= self._lim_ms and self._on_timeout:
                self._stop_clock()
                return self._on_timeout()
        self.after(100, lambda: self._tick(tok))

    def _stage_clear(self):
        self._token += 1
        self._clock_on = False
        self._on_timeout = None
        self._key_fn = None
        for w in self._stage.winfo_children():
            w.destroy()

    def _advance(self):
        self._stage_clear()
        it = self._sess.next()
        self._paint_top()
        if it is None:
            return self._finish()
        {"cards": self._paint_cards, "pick": lambda i: self._paint_pick(i, False),
         "rpick": lambda i: self._paint_pick(i, True), "type": self._paint_type}[self._sess.mode](it)
        if self._timed:
            self._clock.configure(text="0.0s")
            if self._lbar:
                self._lbar.set(1)
            self._start_clock()

    def _card(self, it, text=None, size=96):
        card = ctk.CTkFrame(self._stage, fg_color=("white", "gray17"), corner_radius=16, border_width=2, border_color=("gray75", "gray35"))
        card.pack(pady=(10, 8))
        ctk.CTkLabel(card, text=K.SCRIPT_LABEL[it.sc], font=ctk.CTkFont(size=11), text_color=("gray45", "gray60")).pack(anchor="w", padx=12, pady=(6, 0))
        lbl = ctk.CTkLabel(card, text=text or it.ch, font=_jp(size if not text else 72, True))
        lbl.pack(padx=70, pady=(4, 14))
        return card, lbl

    def _answer(self, ok):
        ms = self._stop_clock()
        if ms is not None:
            self._clock.configure(text=f"{ms / 1000:.1f}s")
        self._sess.answer(ok, ms if ok else None)
        self._paint_top()

    def _feedback(self, ok, msg):
        self._fb.configure(text=msg, text_color="#4ECB85" if ok else "#E85D5D")

    def _next_btn(self, delay=None):
        tok = self._token
        ctk.CTkButton(self._stage, text="Tiếp ›", height=40, command=self._advance).pack(fill="x", pady=(8, 0))
        self._key_fn = lambda k: self._advance() if k in ("Return", "space") else None
        if delay:
            self.after(delay, lambda: self._advance() if tok == self._token else None)

    # cards
    def _paint_cards(self, it, revealed=False):
        card, lbl = self._card(it)
        if not revealed:
            ctk.CTkButton(self._stage, text="Lật thẻ  (Space)", height=44, command=lambda: self._paint_cards_flip(it)).pack(fill="x", pady=(10, 0))
            self._key_fn = lambda k: self._paint_cards_flip(it) if k in ("space", "Return") else None
            return
        other = "katakana" if it.sc == "hira" else "hiragana"
        ctk.CTkLabel(self._stage, text=it.ro, font=ctk.CTkFont(size=34, weight="bold"), text_color="#5B9BD5").pack()
        alt = f" · gõ được: {', '.join(it.alt)}" if it.alt else ""
        ctk.CTkLabel(self._stage, text=f"{other}: {it.pair}{alt}", font=_jp(12), text_color=("gray40", "gray60")).pack(pady=(0, 10))
        row = ctk.CTkFrame(self._stage, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkButton(row, text="✗ Chưa nhớ  (←)", height=48, fg_color="#C0504D", hover_color="#A03F3C",
                      command=lambda: self._card_done(False)).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(row, text="✓ Đã nhớ  (→)", height=48, fg_color="#2F8A5C", hover_color="#276F4A",
                      command=lambda: self._card_done(True)).pack(side="right", fill="x", expand=True, padx=(6, 0))
        self._key_fn = lambda k: self._card_done(False) if k in ("Left", "1") else self._card_done(True) if k in ("Right", "2") else None

    def _paint_cards_flip(self, it):
        self._stage_clear()
        self._paint_cards(it, revealed=True)

    def _card_done(self, ok):
        self._answer(ok)
        self._advance()

    # chọn đáp án
    def _paint_pick(self, it, rev):
        self._card(it, text=it.ro) if rev else self._card(it)
        ctk.CTkLabel(self._stage, text="Chọn chữ có cách đọc này" if rev else "Chữ này đọc là gì?", font=ctk.CTkFont(size=12),
                     text_color=("gray40", "gray60")).pack()
        opts = K.options(it, rev)
        correct = it.ch if rev else it.ro
        grid = ctk.CTkFrame(self._stage, fg_color="transparent")
        grid.pack(fill="x", pady=8)
        grid.grid_columnconfigure((0, 1), weight=1)
        btns = []
        done = {"v": False}

        def choose(i):
            if done["v"]:
                return
            done["v"] = True
            ok = opts[i] == correct
            for j, b in enumerate(btns):
                b.configure(state="disabled")
                if opts[j] == correct:
                    b.configure(fg_color="#2F8A5C", text_color_disabled="white")
                elif j == i:
                    b.configure(fg_color="#C0504D", text_color_disabled="white")
            self._answer(ok)
            self._feedback(ok, "✓ Chính xác!" if ok else f"✗ Sai. Đáp án: {correct}")
            self._next_btn(800 if ok else 2200)

        def timeout():
            if done["v"]:
                return
            done["v"] = True
            for j, b in enumerate(btns):
                b.configure(state="disabled")
                if opts[j] == correct:
                    b.configure(fg_color="#2F8A5C", text_color_disabled="white")
            self._answer(False)
            self._feedback(False, f"⏱ Hết giờ. Đáp án: {correct}")
            self._next_btn(2200)

        self._on_timeout = timeout
        for i, o in enumerate(opts):
            b = ctk.CTkButton(grid, text=o, height=56, font=_jp(26 if rev else 18, True), fg_color=("gray85", "gray25"),
                              hover_color=("gray78", "gray32"), text_color=("gray10", "gray92"), command=lambda i=i: choose(i))
            b.grid(row=i // 2, column=i % 2, padx=5, pady=5, sticky="ew")
            btns.append(b)
        self._fb = ctk.CTkLabel(self._stage, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self._fb.pack()
        self._key_fn = lambda k: choose(int(k) - 1) if k in ("1", "2", "3", "4") else None

    # gõ romaji
    def _paint_type(self, it):
        self._card(it)
        ctk.CTkLabel(self._stage, text="Gõ cách đọc (romaji):", font=ctk.CTkFont(size=13, weight="bold")).pack(pady=(4, 4))
        entry = ctk.CTkEntry(self._stage, width=240, height=40, justify="center", font=ctk.CTkFont(size=18))
        entry.pack()
        self._entry = entry
        entry.focus_set()
        self._fb = ctk.CTkLabel(self._stage, text="", font=ctk.CTkFont(size=14, weight="bold"))
        row = ctk.CTkFrame(self._stage, fg_color="transparent")
        row.pack(pady=8)
        state = {"done": False}

        def finish_q(ok, msg):
            state["done"] = True
            entry.configure(state="disabled")
            self._answer(ok)
            self._feedback(ok, msg)
            self._next_btn(800 if ok else None)

        def check(_e=None):
            if state["done"]:
                return self._advance()
            if not K.norm(entry.get()):
                return
            ok = K.is_correct(it, entry.get())
            alt = f" (hoặc {', '.join(it.alt)})" if it.alt else ""
            finish_q(ok, "✓ Chính xác!" if ok else f"✗ Sai. Đáp án: {it.ro}{alt}")

        def skip():
            if not state["done"]:
                finish_q(False, f"⏭ Đã bỏ qua. Đáp án: {it.ro}")

        def timeout():
            if not state["done"]:
                alt = f" (hoặc {', '.join(it.alt)})" if it.alt else ""
                finish_q(False, f"⏱ Hết giờ. Đáp án: {it.ro}{alt}")

        self._on_timeout = timeout
        ctk.CTkButton(row, text="Bỏ qua", width=110, height=36, fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"), command=skip).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Kiểm tra", width=110, height=36, command=check).pack(side="left", padx=4)
        self._fb.pack()
        entry.bind("<Return>", check)

    # kết thúc
    def _finish(self):
        s, run = self._sess, self._run
        self._flush()
        self._refresh_summary()
        acc = s.accuracy
        ctk.CTkLabel(self._stage, text="素晴らしい" if acc >= 80 else "よくできました" if acc >= 50 else "がんばって", font=_jp(34, True)).pack(pady=(30, 4))
        ctk.CTkLabel(self._stage, text=f"{acc}%", font=ctk.CTkFont(size=48, weight="bold"), text_color="#E8A33D").pack()
        ctk.CTkLabel(self._stage, text=f"Đúng {s.ok} · Sai {s.bad} · {s.total} chữ", font=ctk.CTkFont(size=13), text_color=("gray40", "gray60")).pack(pady=(0, 6))
        if s.ms:
            slow = " · ".join(f"{c} {K.fmt_sec(m)}" for c, m in s.slowest(3))
            ctk.CTkLabel(self._stage, text=f"Tốc độ trung bình {K.fmt_sec(s.avg_time)} mỗi chữ · chậm nhất {slow}", font=_jp(12),
                         text_color=("gray40", "gray60")).pack(pady=(0, 6))
        if s.miss:
            ctk.CTkLabel(self._stage, text="  ".join(s.miss), font=_jp(24)).pack()
            ctk.CTkLabel(self._stage, text="Chữ cần ôn thêm", font=ctk.CTkFont(size=11), text_color=("gray40", "gray60")).pack(pady=(0, 6))
        row = ctk.CTkFrame(self._stage, fg_color="transparent")
        row.pack(fill="x", pady=(16, 0))
        ctk.CTkButton(row, text="Đóng", height=42, fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self._leave).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(row, text="Làm lại", height=42,
                      command=lambda: self._start(run["items"], run["mode"], run["title"], run["ordered"], run["nxt"], run["lim"])).pack(side="right", fill="x", expand=True, padx=(6, 0))
        if run["nxt"]:
            label, fn = run["nxt"]
            ctk.CTkButton(self._stage, text=label, height=40, command=fn).pack(fill="x", pady=(8, 0))

    # phím tắt
    def _on_key(self, event):
        fn = self._key_fn
        if fn is None:
            return
        if getattr(event.widget, "winfo_class", lambda: "")() in ("Entry", "Text"):    # đang gõ trong ô nhập: không nhận phím tắt
            return
        fn(event.keysym)
