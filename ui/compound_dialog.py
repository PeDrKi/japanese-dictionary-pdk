"""
ui/compound_dialog.py — "Từ ghép": chọn các kanji đã có theo thứ tự → xem gợi ý Hán Việt / cách đọc → tạo thẻ từ vựng mới.
Logic nằm ở domain/compound.py (dùng chung cách làm với bản web).
"""
import customtkinter as ctk

from domain import compound as C
from ui.card_form import CardForm

_JP = "Noto Sans JP"


class CompoundDialog(ctk.CTkToplevel):
    def __init__(self, master, card_service, on_done=None, first: str = ""):
        super().__init__(master)
        self._svc, self._on_done = card_service, on_done
        self._chars = [first] if first else []
        self.title("Ghép kanji")
        self.geometry("560x640")
        self.minsize(460, 480)
        self.grab_set(); self.lift(); self.focus_force()
        self._cards = self._svc.list_cards()
        self._kanji = list(C.kanji_index(self._cards).values())

        ctk.CTkLabel(self, text="Ghép kanji thành từ", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(16, 2))
        ctk.CTkLabel(self, text="Bấm các kanji theo thứ tự. Hán Việt và cách đọc chỉ là gợi ý từ thẻ kanji đã có — hãy kiểm tra lại.",
                     font=ctk.CTkFont(size=11), text_color=("gray50", "gray55"), wraplength=500).pack(pady=(0, 8))
        self._tray = ctk.CTkFrame(self, fg_color=("gray88", "gray20"), corner_radius=10)
        self._tray.pack(fill="x", padx=16)
        self._out = ctk.CTkFrame(self, fg_color="transparent")
        self._out.pack(fill="x", padx=16, pady=6)
        free = ctk.CTkFrame(self, fg_color="transparent"); free.pack(fill="x", padx=16, pady=(4, 0))
        self._free = ctk.StringVar()
        fe = ctk.CTkEntry(free, textvariable=self._free, placeholder_text="Gõ/dán chữ chưa có trong thư viện (vd 水曜)")
        fe.pack(side="left", fill="x", expand=True)
        fe.bind("<Return>", lambda e: self._add_free())
        ctk.CTkButton(free, text="Thêm", width=60, command=self._add_free).pack(side="left", padx=(6, 0))
        self._q = ctk.StringVar()
        self._q.trace_add("write", lambda *_: self._pick())
        ctk.CTkEntry(self, textvariable=self._q, placeholder_text="Tìm kanji (chữ, Hán Việt, nghĩa)").pack(fill="x", padx=16, pady=(4, 6))
        self._grid = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._grid.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self._refresh(); self._pick()

    # ── vẽ khay + kết quả ──
    def _refresh(self):
        for w in self._tray.winfo_children():
            w.destroy()
        for w in self._out.winfo_children():
            w.destroy()
        if self._chars:
            row = ctk.CTkFrame(self._tray, fg_color="transparent"); row.pack(pady=8)
            for i, ch in enumerate(self._chars):
                ctk.CTkButton(row, text=ch, width=48, height=48, font=ctk.CTkFont(family=_JP, size=24),
                              command=lambda i=i: self._del(i)).pack(side="left", padx=3)
        else:
            ctk.CTkLabel(self._tray, text="Chưa chọn kanji nào", text_color=("gray50", "gray55")).pack(pady=18)
        if len(self._chars) >= 2:
            b = C.build_compound(self._cards, self._chars)
            ctk.CTkLabel(self._out, text=b["word"], font=ctk.CTkFont(family=_JP, size=28, weight="bold")).pack(anchor="w")
            ctk.CTkLabel(self._out, text=f"Hán Việt: {b['hanviet'] or '—'}      Cách đọc (gợi ý): {b['kana'] or '—'}",
                         font=ctk.CTkFont(family=_JP, size=12), anchor="w").pack(fill="x")
            hint = "   ·   ".join(f"{h['ch']} {' · '.join(x for x in (h['hanviet'], h['meaning']) if x) or 'chưa có thẻ kanji'}" for h in b["hints"])
            ctk.CTkLabel(self._out, text=hint, font=ctk.CTkFont(family=_JP, size=11), text_color=("gray50", "gray55"),
                         anchor="w", justify="left", wraplength=500).pack(fill="x", pady=(2, 6))
            miss = [h["ch"] for h in b["hints"] if not h["hanviet"] and not h["on"]]
            if miss:
                ctk.CTkLabel(self._out, text=f"Chữ {', '.join(miss)} chưa có thẻ kanji (hoặc thiếu Hán Việt / âm On) nên chưa tự điền được.",
                             font=ctk.CTkFont(size=11), text_color=("gray50", "gray55"), anchor="w", wraplength=500).pack(fill="x")
            r = ctk.CTkFrame(self._out, fg_color="transparent"); r.pack(fill="x")
            if b["existing"]:
                ctk.CTkLabel(r, text=f"Đã có trong thư viện: {b['existing'].get('meaning_vi') or ''}", text_color="#4ECB85").pack(side="left")
            else:
                ctk.CTkButton(r, text=f"Tạo thẻ từ “{b['word']}”", command=self._make).pack(side="left")
            ctk.CTkButton(r, text="Xóa chữ cuối", width=110, fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                          command=self._undo).pack(side="right")
            words = C.words_from_kanji(self._cards, self._chars)
            title = "Từ đã có, ghép từ các chữ đã chọn"
        elif len(self._chars) == 1:
            ctk.CTkLabel(self._out, text="Chọn thêm ít nhất 1 kanji nữa.", text_color=("gray50", "gray55")).pack(anchor="w")
            words = C.compounds_of(self._cards, self._chars[0])
            title = "Từ đã có chứa chữ này"
        else:
            words = []
        if words:
            ctk.CTkLabel(self._out, text=f"{title} ({len(words)})", font=ctk.CTkFont(size=12, weight="bold"), anchor="w").pack(fill="x", pady=(10, 2))
            ctk.CTkLabel(self._out, text="   ".join(f"{w['character']} {w.get('meaning_vi') or ''}".strip() for w in words[:30]),
                         font=ctk.CTkFont(family=_JP, size=12), anchor="w", justify="left", wraplength=500).pack(fill="x")

    def _pick(self):
        for w in self._grid.winfo_children():
            w.destroy()
        q = self._q.get().strip().lower()
        l = [c for c in self._kanji if not q or q in f"{c['character']} {c.get('reading_hanviet') or ''} {c.get('meaning_vi') or ''}".lower()][:150]
        if not l:
            ctk.CTkLabel(self._grid, text="Không có kanji phù hợp." if self._kanji else "Chưa có thẻ kanji nào — hãy thêm thẻ loại 漢字 trước.",
                         text_color=("gray50", "gray55")).pack(pady=20)
            return
        per = 9
        for i, c in enumerate(l):
            ctk.CTkButton(self._grid, text=c["character"], width=52, height=44, font=ctk.CTkFont(family=_JP, size=20),
                          fg_color=("gray85", "gray25"), text_color=("gray10", "gray95"), hover_color=("gray75", "gray35"),
                          command=lambda ch=c["character"]: self._add(ch)).grid(row=i // per, column=i % per, padx=2, pady=2)

    def _add_free(self):
        self._chars += [c for c in self._free.get() if C.is_kanji_char(c)]
        self._free.set(""); self._refresh()

    def _add(self, ch):
        self._chars.append(ch); self._refresh()

    def _del(self, i):
        del self._chars[i]; self._refresh()

    def _undo(self):
        if self._chars:
            self._chars.pop(); self._refresh()

    def _make(self):
        b = C.build_compound(self._cards, self._chars)
        preset = {"type": "vocab", "character": b["word"], "reading_hanviet": b["hanviet"], "reading_kana": b["kana"]}

        def save(data):
            self._svc.add(data)
            if self._on_done:
                self._on_done()
        self.destroy()
        CardForm(self.master, self._svc, on_save=save, preset=preset)
