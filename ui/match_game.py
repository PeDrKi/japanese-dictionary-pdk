"""
ui/match_game.py — Ghép thẻ: mỗi lượt 5 cặp; nối đúng thì biến mất; tính vào tiến độ ôn như bình thường.

Một thẻ chỉ được ghi MỘT lần: ghép đúng ngay lần đầu → "đúng"; nối nhầm (cả hai thẻ bị nhầm) → "sai" (ghi ngay).
Logic chia lượt nằm ở domain/match.py (dùng chung cách làm với bản web).
"""
import logging
import random
import customtkinter as ctk

from constants import CARD_TYPES, JLPT_LEVELS, CARD_STATUSES
from domain import match as M
from ui import launcher_prefs

logger = logging.getLogger(__name__)

_LABEL_TO_KEY = {v[0]: k for k, v in M.PAIR_TYPES.items()}


class MatchLauncher(ctk.CTkToplevel):
    def __init__(self, master, card_service, deck_service, study_service):
        super().__init__(master)
        self._cards_svc, self._decks, self._study = card_service, deck_service, study_service
        self.title("Cài đặt Ghép thẻ")
        self.geometry("440x560")
        self.minsize(420, 420)
        self.grab_set(); self.lift(); self.focus_force()
        ctk.CTkLabel(self, text="Ghép thẻ", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(22, 2))
        ctk.CTkLabel(self, text="Nối chữ với nghĩa / âm — đúng thì biến mất, mỗi lượt 5 cặp",
                     font=ctk.CTkFont(size=11), text_color=("gray50", "gray55")).pack(pady=(0, 10))

        btn = ctk.CTkFrame(self, fg_color="transparent")
        btn.pack(side="bottom", fill="x", padx=24, pady=(8, 22))
        ctk.CTkButton(btn, text="✕  Hủy", fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self.destroy, height=42).pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._go = ctk.CTkButton(btn, text="▶  Bắt đầu", command=self._launch, height=42)
        self._go.pack(side="right", fill="x", expand=True, padx=(8, 0))
        self._count = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=12))
        self._count.pack(side="bottom", pady=10)

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8)
        f = ctk.CTkFrame(body, fg_color=("gray88", "gray20"), corner_radius=12)
        f.pack(fill="x", padx=16, pady=4)

        def row(label, widget_fn):
            r = ctk.CTkFrame(f, fg_color="transparent")
            r.pack(fill="x", padx=16, pady=6)
            r.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(r, text=label, width=92, font=ctk.CTkFont(size=12), anchor="w").grid(row=0, column=0, sticky="w")
            widget_fn(r).grid(row=0, column=1, sticky="ew", padx=(8, 0))

        self._pair = ctk.StringVar(value=M.PAIR_TYPES["meaning"][0])
        self._pairs = ctk.StringVar(value="10")
        self._type, self._jlpt = ctk.StringVar(value="Tất cả"), ctk.StringVar(value="Tất cả")
        self._status, self._deck = ctk.StringVar(value="Tất cả"), ctk.StringVar(value="Tất cả")
        self._due = ctk.BooleanVar(value=False)
        self._deck_ids = {d["name"]: d["id"] for d in self._decks.list_decks()}
        row("Ghép gì?", lambda p: ctk.CTkOptionMenu(p, values=[v[0] for v in M.PAIR_TYPES.values()], variable=self._pair))
        row("Số cặp", lambda p: ctk.CTkOptionMenu(p, values=[str(n) for n in M.PAIR_COUNTS], variable=self._pairs))
        row("Loại", lambda p: ctk.CTkOptionMenu(p, values=["Tất cả"] + CARD_TYPES, variable=self._type))
        row("JLPT", lambda p: ctk.CTkOptionMenu(p, values=["Tất cả"] + JLPT_LEVELS, variable=self._jlpt))
        row("Trạng thái", lambda p: ctk.CTkOptionMenu(p, values=["Tất cả"] + CARD_STATUSES, variable=self._status))
        row("Bộ thẻ", lambda p: ctk.CTkOptionMenu(p, values=["Tất cả"] + list(self._deck_ids), variable=self._deck))
        ctk.CTkCheckBox(f, text=f"Chỉ ôn thẻ đến hạn ({self._cards_svc.due_count()})", variable=self._due,
                        font=ctk.CTkFont(size=12)).pack(anchor="w", padx=16, pady=(2, 10))

        self._prefs = {"pair": self._pair, "pairs": self._pairs, "type": self._type, "jlpt": self._jlpt,
                       "status": self._status, "deck": self._deck, "due": self._due}
        launcher_prefs.restore("match", self._prefs, allowed={"deck": ["Tất cả"] + list(self._deck_ids),
                                                              "pair": [v[0] for v in M.PAIR_TYPES.values()]})
        for v in self._prefs.values():
            v.trace_add("write", lambda *_: self._update())
        self._update()

    def _key(self):
        return _LABEL_TO_KEY.get(self._pair.get(), "meaning")

    def _pool(self):
        kw = {}
        if self._type.get() != "Tất cả": kw["type_filter"] = self._type.get()
        if self._jlpt.get() != "Tất cả": kw["jlpt_filter"] = self._jlpt.get()
        if self._status.get() != "Tất cả": kw["status_filter"] = self._status.get()
        if self._deck.get() != "Tất cả": kw["deck_id"] = self._deck_ids.get(self._deck.get())
        if self._due.get(): kw["due_only"] = True
        return self._cards_svc.list_cards(**kw)

    def _update(self):
        try:
            n = len(M.eligible(self._pool(), self._key()))
            ok = n >= 2
            self._count.configure(text=f"{n} thẻ đủ dữ liệu → ghép {min(int(self._pairs.get()), n)} cặp" if ok
                                  else f"Chỉ có {n} thẻ đủ dữ liệu cho kiểu này (cần ≥ 2)",
                                  text_color="#4ECB85" if ok else "#E85D5D")
            self._go.configure(state="normal" if ok else "disabled")
        except Exception:
            pass

    def _launch(self):
        rounds = M.build_rounds(self._pool(), self._key(), int(self._pairs.get()))
        if not rounds:
            return
        launcher_prefs.save("match", self._prefs)
        label = self._pair.get()
        self.destroy()
        MatchView(self.master, rounds, self._key(), label, self._study)


class MatchView(ctk.CTkToplevel):
    GREY = ("gray85", "gray25")

    def __init__(self, master, rounds, key, label, study_service, on_close=None):
        super().__init__(master)
        self.title(f"Ghép thẻ — {label}")
        self.geometry("760x640")
        self.minsize(560, 480)
        self.lift(); self.focus_force()
        self._rounds, self._key, self._label, self._study = rounds, key, label, study_service
        _, self._lk, self._rk = M.PAIR_TYPES[key]
        self._total = sum(len(r) for r in rounds)
        self._ri = 0
        self._ok = 0
        self._bad, self._logged = set(), set()
        self._sel = {"L": None, "R": None}
        self._lock = False
        self._btns = {"L": {}, "R": {}}
        self._build()
        self._paint_round()

    def _build(self):
        top = ctk.CTkFrame(self, fg_color=("gray90", "gray18"), corner_radius=0, height=44)
        top.pack(fill="x")
        top.pack_propagate(False)
        self._lbl = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=12), text_color=("gray40", "gray60"))
        self._lbl.pack(side="left", padx=14)
        ctk.CTkButton(top, text="✕ Kết thúc", width=90, height=28, fg_color=("gray75", "gray35"),
                      text_color=("gray10", "gray90"), command=self._finish).pack(side="right", padx=14)
        self._bar = ctk.CTkProgressBar(self, height=6)
        self._bar.pack(fill="x")
        ctk.CTkLabel(self, text="Chọn một mục bên trái rồi chọn mục tương ứng bên phải",
                     font=ctk.CTkFont(size=11), text_color=("gray50", "gray55")).pack(pady=(10, 2))
        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=24, pady=10)
        self._body.grid_columnconfigure((0, 1), weight=1, uniform="c")
        self._body.grid_rowconfigure(tuple(range(M.ROUND_SIZE)), weight=1, uniform="r")   # bảng 2 cột × 5 hàng

    def _paint_round(self):
        for w in self._body.winfo_children():
            w.destroy()
        rnd = self._rounds[self._ri]
        self._left_n = len(rnd)
        self._sel = {"L": None, "R": None}
        self._btns = {"L": {}, "R": {}}
        self._lock = False
        L, R = rnd[:], rnd[:]
        random.shuffle(L); random.shuffle(R)
        for col, (side, arr, k) in enumerate((("L", L, self._lk), ("R", R, self._rk))):
            for i, c in enumerate(arr):
                big = k == "jp"
                b = ctk.CTkButton(
                    self._body, text=M.side_text(c, k), height=70, corner_radius=12,
                    fg_color=self.GREY, hover_color=("gray75", "gray32"), text_color=("gray10", "gray90"),
                    font=ctk.CTkFont(family="Noto Sans JP" if big else None, size=26 if big else 15, weight="bold" if big else "normal"),
                    command=lambda s=side, cid=c["id"]: self._click(s, cid))
                b.grid(row=i, column=col, sticky="nsew", padx=8, pady=6)
                self._btns[side][c["id"]] = b
        self._refresh_header()

    def _refresh_header(self):
        done = sum(len(r) for r in self._rounds[: self._ri]) + (len(self._rounds[self._ri]) - self._left_n if self._ri < len(self._rounds) else 0)
        self._lbl.configure(text=f"Lượt {min(self._ri + 1, len(self._rounds))}/{len(self._rounds)} · {self._label} · ✓ {self._ok} · ✗ {len(self._bad)}")
        self._bar.set(done / self._total if self._total else 1)

    def _log_once(self, cid, result):
        if cid in self._logged:
            return
        self._logged.add(cid)
        try:
            self._study.log_study(cid, result)
        except Exception as e:
            logger.warning("Failed to log study result for card %s: %s", cid, e)

    def _click(self, side, cid):
        if self._lock or cid not in self._btns[side]:
            return
        prev = self._sel[side]
        if prev is not None and prev in self._btns[side]:
            self._btns[side][prev].configure(fg_color=self.GREY)
        self._sel[side] = cid
        self._btns[side][cid].configure(fg_color="#E2A93B", text_color="#1a1405")
        if not (self._sel["L"] and self._sel["R"]):
            return
        a, b = self._sel["L"], self._sel["R"]
        self._lock = True
        if a == b:
            if a not in self._bad:
                self._ok += 1
                self._log_once(a, "correct")
            for s in ("L", "R"):
                w = self._btns[s].pop(a)
                w.configure(text="", fg_color="transparent", hover=False, state="disabled")
            self._sel = {"L": None, "R": None}
            self._left_n -= 1
            self._refresh_header()
            self.after(300, self._after_match)
        else:
            for cid2 in (a, b):
                if cid2 not in self._logged:
                    self._bad.add(cid2)
                    self._log_once(cid2, "incorrect")
            self._btns["L"][a].configure(fg_color="#E0675B", text_color="white")
            self._btns["R"][b].configure(fg_color="#E0675B", text_color="white")
            self._refresh_header()
            self.after(450, lambda: self._reset_wrong(a, b))

    def _reset_wrong(self, a, b):
        for s, cid in (("L", a), ("R", b)):
            if cid in self._btns[s]:
                self._btns[s][cid].configure(fg_color=self.GREY, text_color=("gray10", "gray90"))
        self._sel = {"L": None, "R": None}
        self._lock = False

    def _after_match(self):
        self._lock = False
        if self._left_n:
            return
        self._ri += 1
        if self._ri < len(self._rounds):
            self._paint_round()
        else:
            self._finish()

    def _finish(self):
        for w in self._body.winfo_children():
            w.destroy()
        self._bar.set(1)
        acc = round(self._ok / self._total * 100) if self._total else 0
        ctk.CTkLabel(self._body, text=("素晴らしい" if acc >= 80 else "よくできました" if acc >= 50 else "がんばって"),
                     font=ctk.CTkFont(family="Noto Sans JP", size=36, weight="bold")).grid(row=0, column=0, columnspan=2, pady=(40, 6))
        ctk.CTkLabel(self._body, text=f"{acc}%", font=ctk.CTkFont(size=48, weight="bold"),
                     text_color="#E2A93B").grid(row=1, column=0, columnspan=2)
        ctk.CTkLabel(self._body, text=f"Ghép đúng ngay lần đầu {self._ok} · Có nhầm {len(self._bad)} · {self._total} cặp",
                     text_color=("gray40", "gray60")).grid(row=2, column=0, columnspan=2, pady=10)
        ctk.CTkButton(self._body, text="Đóng", fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self.destroy).grid(row=3, column=0, padx=10, pady=20, sticky="e")
        ctk.CTkButton(self._body, text="Chơi lại", command=self._again).grid(row=3, column=1, padx=10, pady=20, sticky="w")
        self._lbl.configure(text="Hoàn thành")

    def _again(self):
        rounds = [r for r in self._rounds]
        cards = [c for r in rounds for c in r]
        new = M.build_rounds(cards, self._key, self._total)
        master = self.master
        self.destroy()
        if new:
            MatchView(master, new, self._key, self._label, self._study)
