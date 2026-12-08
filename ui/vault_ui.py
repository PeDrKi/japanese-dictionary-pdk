"""
ui/vault_ui.py — Kho thẻ: hộp chọn kho, cất thẻ, tab "Kho".

Thẻ trong kho bị ẩn khỏi mọi nơi (thư viện, tìm kiếm, bộ thẻ, ôn tập, thống kê), giữ nguyên bộ thẻ + tiến độ;
đưa ra khỏi kho thì trở lại như cũ. Service được App gắn bằng set_service() để các màn ôn tập dùng chung.
"""
import logging
from tkinter import messagebox
import customtkinter as ctk

from database.models import DBError

logger = logging.getLogger(__name__)

_svc = None


def set_service(svc):
    global _svc
    _svc = svc


def service():
    return _svc


def enabled():
    return _svc is not None


def _err(parent, e):
    messagebox.showerror("Kho thẻ", str(e), parent=parent)


# ── Hộp chọn kho ─────────────────────────────────────────────────────────────

class ChooseVaultDialog(ctk.CTkToplevel):
    """Luôn hỏi chọn kho (hoặc tạo kho mới). result = id kho | None."""

    def __init__(self, parent, title="Cất vào kho nào?", except_id=None, subtitle=""):
        super().__init__(parent)
        self.title("Kho thẻ")
        self.geometry("380x470")
        self.resizable(False, False)
        self.result = None
        self._except = except_id
        self.transient(parent.winfo_toplevel())
        ctk.CTkLabel(self, text=title, font=ctk.CTkFont(size=15, weight="bold")).pack(padx=18, pady=(16, 2), anchor="w")
        if subtitle:
            ctk.CTkLabel(self, text=subtitle, font=ctk.CTkFont(size=11), text_color=("gray40", "gray60"),
                         wraplength=340, justify="left").pack(padx=18, anchor="w")
        self._list = ctk.CTkScrollableFrame(self, height=240)
        self._list.pack(fill="both", expand=True, padx=14, pady=10)
        new = ctk.CTkFrame(self, fg_color="transparent")
        new.pack(fill="x", padx=14, pady=(0, 6))
        self._name = ctk.CTkEntry(new, placeholder_text="Tên kho mới…")
        self._name.pack(side="left", fill="x", expand=True)
        self._name.bind("<Return>", lambda _: self._create())
        ctk.CTkButton(new, text="Tạo và chọn", width=96, command=self._create).pack(side="left", padx=(6, 0))
        ctk.CTkButton(self, text="Hủy", fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self.destroy).pack(pady=(2, 14))
        self._fill()
        self.after(60, lambda: (self.lift(), self.focus_force(), self.grab_set()))

    def _fill(self):
        for w in self._list.winfo_children():
            w.destroy()
        try:
            vaults = [v for v in _svc.list() if v["id"] != self._except]
        except DBError as e:
            _err(self, e)
            return
        if not vaults:
            ctk.CTkLabel(self._list, text="Chưa có kho nào — hãy tạo kho đầu tiên bên dưới.",
                         text_color=("gray40", "gray60"), wraplength=300).pack(pady=20)
        for v in vaults:
            ctk.CTkButton(self._list, text=f"{v.get('icon') or '📦'}  {v['name']}   ({v['card_count']})", anchor="w",
                          fg_color=("gray85", "gray25"), text_color=("gray10", "gray90"), hover_color=("gray75", "gray35"),
                          command=lambda i=v["id"]: self._pick(i)).pack(fill="x", pady=2)

    def _pick(self, vid):
        self.result = vid
        self.destroy()

    def _create(self):
        name = self._name.get().strip()
        if not name:
            return
        try:
            vid = _svc.create(name)
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self._pick(vid)


def choose_vault(parent, title="Cất vào kho nào?", except_id=None, subtitle=""):
    dlg = ChooseVaultDialog(parent, title, except_id, subtitle)
    parent.wait_window(dlg)
    return dlg.result


def stash_cards(parent, ids):
    """Hỏi chọn kho rồi cất. Trả (vault_id, số thẻ) hoặc None nếu hủy."""
    ids = list(ids or [])
    if not ids or not enabled():
        return None
    vid = choose_vault(parent, f"Cất {len(ids)} thẻ vào kho nào?",
                       subtitle="Thẻ trong kho bị ẩn khỏi mọi nơi cho đến khi bạn đưa ra.")
    if not vid:
        return None
    try:
        n = _svc.stash(ids, vid)
    except (ValueError, DBError) as e:
        _err(parent, e)
        return None
    return vid, n


def stash_deck(parent, deck):
    """Cất cả bộ thẻ vào một kho (hỏi chọn kho). Trả (vault_id, số thẻ) hoặc None."""
    if not enabled():
        return None
    n = len(_svc._cards.list_cards(deck_id=deck["id"])) if _svc._cards else 0
    if not n:
        messagebox.showinfo("Kho thẻ", "Bộ thẻ này không có thẻ nào để cất.", parent=parent)
        return None
    vid = choose_vault(parent, f"Chuyển bộ “{deck['name']}” ({n} thẻ) vào kho nào?",
                       subtitle="Bộ thẻ sẽ biến khỏi danh sách bộ thẻ, cùng các thẻ của nó, cho đến khi bạn đưa ra khỏi kho.")
    if not vid:
        return None
    try:
        return vid, _svc.stash_deck(deck["id"], vid)
    except (ValueError, DBError) as e:
        _err(parent, e)
        return None


def stash_in_session(win, card_id, *lists):
    """Dùng trong màn ôn tập: cất thẻ đang học (luôn hỏi kho, không cần biết đã thuộc hay chưa) và loại thẻ khỏi
    các danh sách của phiên (hàng đợi…). Trả True nếu đã cất."""
    res = stash_cards(win, [card_id])
    if not res:
        return False
    for lst in lists:
        lst[:] = [c for c in lst if c.get("id") != card_id]
    return True


# ── Tab Kho ──────────────────────────────────────────────────────────────────

class VaultView(ctk.CTkFrame):
    MAX_ROWS = 300

    def __init__(self, master, vault_service, on_cards_changed=None):
        super().__init__(master, corner_radius=0)
        self._svc = vault_service
        self._changed = on_cards_changed or (lambda: None)
        self._cur = None
        self._sel = set()
        self._rows = {}
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color=("gray92", "gray16"))
        left.grid(row=0, column=0, sticky="nsew")
        left.grid_propagate(False)
        left.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(left, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(14, 6))
        ctk.CTkLabel(head, text="Kho thẻ", font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="＋", width=30, height=28, command=self._new).pack(side="right")
        self._vlist = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._vlist.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        ctk.CTkLabel(left, text="Thẻ trong kho bị ẩn khỏi mọi nơi.\nGiữ nguyên bộ thẻ và tiến độ.",
                     font=ctk.CTkFont(size=11), text_color=("gray40", "gray60"), justify="left"
                     ).grid(row=2, column=0, padx=12, pady=10, sticky="w")

        self._right = ctk.CTkFrame(self, fg_color="transparent")
        self._right.grid(row=0, column=1, sticky="nsew")
        self._right.grid_columnconfigure(0, weight=1)
        self.refresh()

    # -- danh sách kho --
    def refresh(self):
        try:
            vaults = self._svc.list()
        except DBError as e:
            _err(self, e)
            return
        ids = {v["id"] for v in vaults}
        if self._cur not in ids:
            self._cur = vaults[0]["id"] if vaults else None
            self._sel.clear()
        for w in self._vlist.winfo_children():
            w.destroy()
        if not vaults:
            ctk.CTkLabel(self._vlist, text="Chưa có kho nào.\nBấm ＋ để tạo kho, hoặc dùng nút 📦\nở chi tiết thẻ / khi ôn tập.",
                         text_color=("gray40", "gray60"), justify="left").pack(padx=8, pady=14, anchor="w")
        for v in vaults:
            on = v["id"] == self._cur
            ctk.CTkButton(self._vlist, text=f"{v.get('icon') or '📦'}  {v['name']}   ({v['card_count']})", anchor="w",
                          fg_color=("#3B8ED0", "#1F6AA5") if on else "transparent",
                          text_color="white" if on else ("gray10", "gray90"), hover_color=("gray80", "gray30"),
                          command=lambda i=v["id"]: self._open(i)).pack(fill="x", pady=1)
        self._render_right()

    def _open(self, vid):
        self._cur = vid
        self._sel.clear()
        self.refresh()

    def _new(self):
        dlg = ctk.CTkInputDialog(text="Tên kho mới:", title="Tạo kho")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        try:
            self._cur = self._svc.create(name)
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self.refresh()

    def _rename(self):
        v = self._svc.get(self._cur)
        if not v:
            return
        dlg = ctk.CTkInputDialog(text="Tên mới của kho:", title="Đổi tên kho")
        name = (dlg.get_input() or "").strip()
        if not name or name == v["name"]:
            return
        try:
            self._svc.rename(v["id"], name)
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self.refresh()

    def _delete(self):
        v = self._svc.get(self._cur)
        if not v:
            return
        n = next((x["card_count"] for x in self._svc.list() if x["id"] == v["id"]), 0)
        if not messagebox.askyesno("Xóa kho", f"Xóa kho “{v['name']}”?\n"
                                   + (f"{n} thẻ trong kho sẽ được đưa ra ngoài (không mất thẻ nào)." if n else "Kho đang trống."),
                                   parent=self):
            return
        try:
            self._svc.delete(v["id"])
        except DBError as e:
            _err(self, e)
            return
        self._cur = None
        self.refresh()
        self._changed()

    # -- thẻ trong kho --
    def _render_right(self):
        for w in self._right.winfo_children():
            w.destroy()
        self._rows = {}
        self._dk = None
        v = self._svc.get(self._cur) if self._cur else None
        if not v:
            ctk.CTkLabel(self._right, text="Chọn hoặc tạo một kho ở bên trái.",
                         text_color=("gray40", "gray60")).grid(row=0, column=0, pady=60)
            return
        top = ctk.CTkFrame(self._right, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 4))
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text=f"{v.get('icon') or '📦'}  {v['name']}", font=ctk.CTkFont(size=18, weight="bold"),
                     anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkButton(top, text="Đổi tên", width=90, fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self._rename).grid(row=0, column=1, padx=4)
        ctk.CTkButton(top, text="Xóa kho", width=90, fg_color="#c0392b", hover_color="#922b21",
                      command=self._delete).grid(row=0, column=2)

        bar = ctk.CTkFrame(self._right, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=16, pady=4)
        self._q = ctk.CTkEntry(bar, placeholder_text="Tìm trong kho…", width=240)
        self._q.pack(side="left")
        self._q.bind("<KeyRelease>", lambda _: self._fill_cards())
        self._cnt = ctk.CTkLabel(bar, text="", text_color=("gray40", "gray60"))
        self._cnt.pack(side="left", padx=10)
        ctk.CTkButton(bar, text="Chuyển sang kho khác", width=150, command=self._move).pack(side="right", padx=(4, 0))
        ctk.CTkButton(bar, text="↩ Đưa ra khỏi kho", width=140, fg_color="#27ae60", hover_color="#1e8449",
                      command=self._take_out).pack(side="right", padx=4)
        ctk.CTkButton(bar, text="Chọn tất cả", width=90, fg_color=("gray75", "gray35"), text_color=("gray10", "gray90"),
                      command=self._select_all).pack(side="right", padx=4)

        self._decks_box = ctk.CTkFrame(self._right, fg_color="transparent")
        self._decks_box.grid(row=2, column=0, sticky="ew", padx=16)
        self._cards_box = ctk.CTkScrollableFrame(self._right)
        self._cards_box.grid(row=3, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self._right.grid_rowconfigure(2, weight=0)
        self._right.grid_rowconfigure(3, weight=1)
        self._fill_decks()
        self._fill_cards()

    def _fill_decks(self):
        for w in self._decks_box.winfo_children():
            w.destroy()
        try:
            decks = self._svc.decks(self._cur)
        except DBError as e:
            _err(self, e)
            return
        for d in decks:
            row = ctk.CTkFrame(self._decks_box, corner_radius=8, fg_color=("gray88", "gray22"))
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"{(d.get('icon') + '  ') if d.get('icon') else ''}{d['name']}", font=ctk.CTkFont(size=14, weight="bold"),
                         anchor="w").pack(side="left", padx=10, pady=6)
            ctk.CTkLabel(row, text=f"Bộ thẻ · {d['card_count']} thẻ", text_color=("gray40", "gray60")).pack(side="left")
            ctk.CTkButton(row, text="↩ Đưa ra", width=80, height=28, fg_color="#27ae60", hover_color="#1e8449",
                          command=lambda x=d: self._deck_out(x)).pack(side="right", padx=(4, 8))
            ctk.CTkButton(row, text="Chuyển kho", width=90, height=28,
                          command=lambda x=d: self._deck_move(x)).pack(side="right", padx=4)

    def _deck_out(self, d):
        try:
            self._svc.take_out_deck(d["id"])
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self.refresh()
        self._changed()

    def _deck_move(self, d):
        vid = choose_vault(self, f"Chuyển bộ “{d['name']}” sang kho nào?", except_id=self._cur)
        if not vid:
            return
        try:
            self._svc.stash_deck(d["id"], vid)
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self.refresh()

    def _fill_cards(self):
        for w in self._cards_box.winfo_children():
            w.destroy()
        self._rows = {}
        q = self._q.get().strip() if hasattr(self, "_q") else ""
        try:
            cards = self._svc.loose_cards(self._cur, search=q or None)
        except DBError as e:
            _err(self, e)
            return
        self._visible = [c["id"] for c in cards]
        self._sel &= set(self._visible)
        if not cards:
            ctk.CTkLabel(self._cards_box, text="Kho này đang trống." if not q else "Không có thẻ nào khớp.",
                         text_color=("gray40", "gray60")).pack(pady=30)
        for c in cards[: self.MAX_ROWS]:
            row = ctk.CTkFrame(self._cards_box, fg_color="transparent")
            row.pack(fill="x", pady=1)
            var = ctk.BooleanVar(value=c["id"] in self._sel)
            ctk.CTkCheckBox(row, text="", width=24, variable=var,
                            command=lambda i=c["id"], v=var: self._toggle(i, v.get())).pack(side="left")
            self._rows[c["id"]] = var
            rd = c.get("reading_kana") or c.get("reading_kun") or c.get("reading_on") or ""
            ctk.CTkLabel(row, text=c["character"], width=110, anchor="w",
                         font=ctk.CTkFont(family="Noto Sans JP", size=16, weight="bold")).pack(side="left")
            ctk.CTkLabel(row, text=rd, width=130, anchor="w", text_color=("#1a8f8f", "#3ECFCF")).pack(side="left")
            ctk.CTkLabel(row, text=c.get("meaning_vi") or "", anchor="w").pack(side="left", fill="x", expand=True)
        if len(cards) > self.MAX_ROWS:
            ctk.CTkLabel(self._cards_box, text=f"…còn {len(cards) - self.MAX_ROWS} thẻ nữa — hãy dùng ô tìm kiếm.",
                         text_color=("gray40", "gray60")).pack(pady=8)
        self._update_count()

    def _update_count(self):
        if hasattr(self, "_cnt"):
            self._cnt.configure(text=f"{len(self._visible)} thẻ" + (f" · đã chọn {len(self._sel)}" if self._sel else ""))

    def _toggle(self, cid, on):
        (self._sel.add if on else self._sel.discard)(cid)
        self._update_count()

    def _select_all(self):
        all_on = set(self._visible) <= self._sel
        self._sel = set() if all_on else set(self._visible)
        for cid, var in self._rows.items():
            var.set(cid in self._sel)
        self._update_count()

    def _need_sel(self):
        if not self._sel:
            messagebox.showinfo("Kho thẻ", "Hãy tick chọn ít nhất 1 thẻ.", parent=self)
            return None
        return list(self._sel)

    def _take_out(self):
        ids = self._need_sel()
        if not ids:
            return
        try:
            self._svc.take_out(ids)
        except DBError as e:
            _err(self, e)
            return
        self._sel.clear()
        self.refresh()
        self._changed()

    def _move(self):
        ids = self._need_sel()
        if not ids:
            return
        vid = choose_vault(self, f"Chuyển {len(ids)} thẻ sang kho nào?", except_id=self._cur)
        if not vid:
            return
        try:
            self._svc.stash(ids, vid)
        except (ValueError, DBError) as e:
            _err(self, e)
            return
        self._sel.clear()
        self.refresh()
