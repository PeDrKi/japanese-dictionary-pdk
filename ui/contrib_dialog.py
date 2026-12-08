"""
ui/contrib_dialog.py — Đóng góp cho bộ thẻ công khai (schema 18): xem bộ, đề xuất thêm / sửa thẻ, chủ bộ duyệt.
Người khác KHÔNG sửa trực tiếp: mọi thay đổi là "đề xuất" chờ chủ bộ chấp nhận (RPC suggest_starter_card / decide_suggestion).
Mọi thao tác mạng chạy ở luồng nền, kết quả quay về giao diện bằng call_in_ui.
"""
import logging
import threading
from tkinter import messagebox
import customtkinter as ctk

from infrastructure.community import Community
from ui.threadsafe import call_in_ui

logger = logging.getLogger(__name__)
FIELD_LABELS = [("type", "Loại"), ("character", "Chữ / từ"), ("reading_kana", "Cách đọc"), ("reading_on", "Âm On"), ("reading_kun", "Âm Kun"),
                ("reading_hanviet", "Hán Việt"), ("romaji", "Romaji"), ("meaning_vi", "Nghĩa"), ("meaning_en", "Nghĩa (Anh)"),
                ("example_jp", "Ví dụ"), ("example_vi", "Dịch ví dụ"), ("jlpt_level", "JLPT"), ("pos", "Từ loại")]
TYPES = {"vocab": "Từ vựng", "kanji": "Hán tự", "hiragana": "Hiragana", "katakana": "Katakana"}
STATUS = {"pending": "Chờ duyệt", "accepted": "Đã nhận", "rejected": "Bị từ chối", "withdrawn": "Đã rút"}


def bg(win, work, done, status=None, busy=""):
    """Chạy work() ở luồng nền; done(kết quả) chạy ở luồng giao diện; lỗi → hộp thoại."""
    if status is not None:
        status.configure(text=busy)

    def run():
        try:
            res, err = work(), None
        except Exception as e:
            res, err = None, str(e) or e.__class__.__name__
            logger.warning("contrib: %s", err)

        def finish():
            if not win.winfo_exists():
                return
            if status is not None:
                status.configure(text="")
            if err:
                messagebox.showerror("Cộng đồng", err, parent=win)
            else:
                done(res)
        call_in_ui(win, finish)
    threading.Thread(target=run, daemon=True).start()


def diff_lines(sug, orig):
    """Dòng mô tả một đề xuất: THÊM → các trường có giá trị; SỬA → chỉ các trường đổi (cũ → mới)."""
    out = []
    for k, label in FIELD_LABELS:
        new = sug.get(k) or ""
        if sug.get("kind") == "edit":
            old = (orig or {}).get(k) or ""
            if new != old:
                out.append(f"{label}: {old or '—'} → {new or '—'}")
        elif new:
            out.append(f"{label}: {TYPES.get(new, new) if k == 'type' else new}")
    return out


class DeckViewDialog(ctk.CTkToplevel):
    """Xem thẻ trong một bộ công khai; người khác có thể đề xuất thêm / sửa."""
    def __init__(self, master, make_com, deck, me, can_suggest, sugs, on_changed):
        super().__init__(master)
        self.title(deck.get("name", "Bộ thẻ")); self.geometry("640x600"); self.transient(master)
        self._make, self._deck, self._me, self._can, self._sugs, self._changed = make_com, deck, me, can_suggest, sugs, on_changed
        self._cards = []
        top = ctk.CTkFrame(self, fg_color="transparent"); top.pack(fill="x", padx=12, pady=(12, 4))
        ctk.CTkLabel(top, text=f"{deck.get('icon') or ''} {deck.get('name', '')}", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
        if can_suggest:
            ctk.CTkButton(top, text="+ Đề xuất thêm thẻ", command=lambda: self._suggest(None)).pack(side="right")
        self._q = ctk.StringVar(); self._q.trace_add("write", lambda *_: self._paint())
        ctk.CTkEntry(self, textvariable=self._q, placeholder_text="Tìm trong bộ…").pack(fill="x", padx=12, pady=4)
        self._status = ctk.CTkLabel(self, text="", anchor="w"); self._status.pack(fill="x", padx=14)
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=6)
        self._mine = ctk.CTkLabel(self, text="", anchor="w", justify="left", wraplength=600, text_color=("gray40", "gray60"))
        self._mine.pack(fill="x", padx=14)
        ctk.CTkButton(self, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(anchor="e", padx=12, pady=8)
        self._load()

    def _load(self):
        bg(self, lambda: self._make().list_cards(self._deck["id"]), self._loaded, self._status, "Đang tải thẻ…")

    def _loaded(self, cards):
        self._cards = cards
        self._paint()

    def _my_sugs(self):
        return [x for x in self._sugs if x.get("starter_id") == self._deck["id"] and x.get("author") == self._me]

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        k = self._q.get().strip().lower()
        shown = [c for c in self._cards if not k or k in f"{c.get('character')} {c.get('meaning_vi')} {c.get('reading_kana') or ''} {c.get('reading_on') or ''} {c.get('reading_kun') or ''}".lower()]
        for c in shown[:200]:
            row = ctk.CTkFrame(self._list, corner_radius=6); row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=c.get("character", ""), width=70, font=ctk.CTkFont(size=18)).pack(side="left", padx=6)
            reads = " · ".join(x for x in (c.get("reading_kana"), c.get("reading_on"), c.get("reading_kun")) if x)
            ctk.CTkLabel(row, text=f"{c.get('meaning_vi', '')}\\n{reads}".strip(), anchor="w", justify="left").pack(side="left", fill="x", expand=True)
            if self._can:
                ctk.CTkButton(row, text="✎", width=34, command=lambda x=c: self._suggest(x)).pack(side="right", padx=4)
        if len(shown) > 200:
            ctk.CTkLabel(self._list, text=f"Hiện 200/{len(shown)} thẻ — dùng ô tìm để lọc", text_color=("gray40", "gray60")).pack(pady=6)
        if not shown:
            ctk.CTkLabel(self._list, text="Không có thẻ nào.", text_color=("gray40", "gray60")).pack(pady=20)
        mine = self._my_sugs()
        self._mine.configure(text=("Đề xuất của bạn: " + "; ".join(f"{x.get('character')} ({'sửa' if x.get('kind') == 'edit' else 'thêm'} — {STATUS.get(x.get('status'), x.get('status'))})" for x in mine[:10])) if mine else "")

    def _suggest(self, card):
        SuggestDialog(self, self._make, self._deck, card, self._sent)

    def _sent(self):
        self._changed()                       # nạp lại danh sách đề xuất ở cửa sổ cha
        messagebox.showinfo("Đã gửi", "Đã gửi đề xuất cho chủ bộ.", parent=self)


class SuggestDialog(ctk.CTkToplevel):
    def __init__(self, master, make_com, deck, card, on_sent):
        super().__init__(master)
        self.title("Đề xuất sửa thẻ" if card else "Đề xuất thêm thẻ"); self.geometry("480x640"); self.transient(master)
        self._make, self._deck, self._orig, self._on_sent = make_com, deck, card, on_sent
        c = card or {"type": "vocab"}
        body = ctk.CTkScrollableFrame(self); body.pack(fill="both", expand=True, padx=10, pady=8)
        ctk.CTkLabel(body, text="Chủ bộ sẽ xem và chấp nhận hoặc từ chối. Nội dung được chấp nhận sẽ hiển thị công khai.",
                     wraplength=420, justify="left", text_color=("gray40", "gray60")).pack(anchor="w", pady=(0, 6))
        self._w = {}
        for k, label in FIELD_LABELS:
            ctk.CTkLabel(body, text=label + (" *" if k in ("character", "meaning_vi") else ""), anchor="w").pack(anchor="w")
            if k == "type":
                w = ctk.CTkOptionMenu(body, values=list(TYPES.values())); w.set(TYPES.get(c.get("type") or "vocab", "Từ vựng"))
            elif k == "jlpt_level":
                w = ctk.CTkOptionMenu(body, values=["—", "N5", "N4", "N3", "N2", "N1"]); w.set(c.get("jlpt_level") or "—")
            else:
                w = ctk.CTkEntry(body); w.insert(0, c.get(k) or "")
            w.pack(fill="x", pady=(0, 4)); self._w[k] = w
        ctk.CTkLabel(body, text="Ghi chú cho chủ bộ (không bắt buộc)", anchor="w").pack(anchor="w")
        self._note = ctk.CTkEntry(body); self._note.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(body, text="Tên hiển thị (để trống = phần đầu email)", anchor="w").pack(anchor="w")
        self._who = ctk.CTkEntry(body); self._who.pack(fill="x", pady=(0, 4))
        try:
            from infrastructure import settings
            self._who.insert(0, settings.get("pub_display_name", "") or "")
        except Exception:
            pass
        self._ok = ctk.CTkCheckBox(body, text="Tôi có quyền chia sẻ nội dung này và đồng ý cho chủ bộ dùng,\\ncông khai nếu được chấp nhận.")
        self._ok.pack(anchor="w", pady=8)
        self._st = ctk.CTkLabel(self, text=""); self._st.pack()
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=12, pady=8)
        ctk.CTkButton(bar, text="Gửi đề xuất", command=self._submit).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=70, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)

    def _values(self):
        inv = {v: k for k, v in TYPES.items()}
        out = {}
        for k, _ in FIELD_LABELS:
            v = self._w[k].get().strip()
            out[k] = inv.get(v, "vocab") if k == "type" else ("" if v == "—" else v)
        return out

    def _submit(self):
        card = self._values()
        if not card["character"] or not card["meaning_vi"]:
            messagebox.showwarning("Đề xuất", "Cần nhập chữ/từ và nghĩa tiếng Việt.", parent=self); return
        if not self._ok.get():
            messagebox.showwarning("Đề xuất", "Hãy tích ô xác nhận quyền chia sẻ.", parent=self); return
        if self._orig and all((card[k] or "") == (self._orig.get(k) or "") for k, _ in FIELD_LABELS):
            messagebox.showinfo("Đề xuất", "Bạn chưa thay đổi gì so với thẻ gốc.", parent=self); return
        who = self._who.get().strip()
        try:
            from infrastructure import settings
            settings.set("pub_display_name", who)
        except Exception:
            pass
        target = (self._orig["type"], self._orig["character"]) if self._orig else None
        bg(self, lambda: self._make().suggest(self._deck["id"], card, target, self._note.get().strip(), who),
           lambda _: (self.destroy(), self._on_sent()), self._st, "Đang gửi…")


class ReviewDialog(ctk.CTkToplevel):
    """Chủ bộ duyệt các đề xuất đang chờ."""
    def __init__(self, master, make_com, deck, sync_fn, on_changed):
        super().__init__(master)
        self.title(f"Đề xuất cho “{deck.get('name', '')}”"); self.geometry("620x600"); self.transient(master)
        self._make, self._deck, self._sync, self._changed = make_com, deck, sync_fn, on_changed
        self._cards, self._pending = [], []
        ctk.CTkLabel(self, text="Chấp nhận sẽ cập nhật bộ công khai" + (" và cả bộ thẻ gốc của bạn (đồng bộ về máy)." if deck.get("source_deck") else "."),
                     anchor="w", text_color=("gray40", "gray60")).pack(fill="x", padx=14, pady=(12, 4))
        self._status = ctk.CTkLabel(self, text="", anchor="w"); self._status.pack(fill="x", padx=14)
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=6)
        ctk.CTkButton(self, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(anchor="e", padx=12, pady=8)
        self._reload()

    def _reload(self):
        def work():
            c = self._make()
            sugs = c.list_suggestions()
            return c.list_cards(self._deck["id"]), [x for x in sugs if x.get("starter_id") == self._deck["id"] and x.get("status") == "pending"]
        bg(self, work, self._loaded, self._status, "Đang tải…")

    def _loaded(self, res):
        self._cards, self._pending = res
        self._paint()

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        for x in self._pending:
            orig = next((c for c in self._cards if c.get("type") == x.get("target_type") and c.get("character") == x.get("target_character")), None) if x.get("kind") == "edit" else None
            box = ctk.CTkFrame(self._list, corner_radius=8); box.pack(fill="x", pady=4)
            head = f"{'Sửa' if x.get('kind') == 'edit' else 'Thêm'} · {x.get('target_character') if x.get('kind') == 'edit' else x.get('character')} · {x.get('author_name') or 'Ẩn danh'}"
            ctk.CTkLabel(box, text=head, anchor="w", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10, pady=(6, 0))
            if x.get("note"):
                ctk.CTkLabel(box, text=f"“{x['note']}”", anchor="w", wraplength=560, justify="left").pack(anchor="w", padx=10)
            lines = diff_lines(x, orig) if (x.get("kind") != "edit" or orig) else ["Thẻ gốc không còn trong bộ"]
            ctk.CTkLabel(box, text="\\n".join(lines) or "Không thay đổi gì", anchor="w", justify="left", wraplength=560).pack(anchor="w", padx=10, pady=2)
            bar = ctk.CTkFrame(box, fg_color="transparent"); bar.pack(fill="x", padx=10, pady=(0, 8))
            can_ok = not (x.get("kind") == "edit" and not orig)
            ctk.CTkButton(bar, text="Chấp nhận", width=90, state="normal" if can_ok else "disabled", command=lambda s=x: self._decide(s, True)).pack(side="right")
            ctk.CTkButton(bar, text="Từ chối", width=80, fg_color="gray50", command=lambda s=x: self._decide(s, False)).pack(side="right", padx=6)
        if not self._pending:
            ctk.CTkLabel(self._list, text="Không còn đề xuất nào chờ duyệt.", text_color=("gray40", "gray60")).pack(pady=20)

    def _decide(self, sug, accept):
        def work():
            res = self._make().decide(sug["id"], accept)
            if accept and res.get("local") and self._sync:
                ok, err = self._sync()
                if not ok:
                    raise RuntimeError(f"Đã chấp nhận trên máy chủ nhưng chưa kéo về máy được: {err}\\nHãy bấm Sync để kéo về.")
            return res

        def done(res):
            self._changed(bool(accept and res.get("local")))
            self._reload()
        bg(self, work, done, self._status, "Đang xử lý…")
