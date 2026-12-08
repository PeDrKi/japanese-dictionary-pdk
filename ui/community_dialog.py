"""
ui/community_dialog.py — Chế độ cộng đồng: xem bộ thẻ mẫu + bộ do người dùng khác đăng, thêm bản sao,
đăng bộ của mình, gỡ, báo cáo. Khớp màn "Bộ thẻ mẫu & cộng đồng" của bản web (schema 17).

Mọi thao tác mạng chạy ở luồng nền; kết quả quay về giao diện bằng call_in_ui.
"""
import logging
import threading
from tkinter import messagebox, simpledialog
import customtkinter as ctk

from infrastructure.community import Community
from ui.threadsafe import call_in_ui

logger = logging.getLogger(__name__)
LEVELS = ["", "N5", "N4", "N3", "N2", "N1"]
REASONS = ["Nội dung sai nhiều", "Vi phạm bản quyền", "Nội dung không phù hợp / spam", "Khác"]


class CommunityDialog(ctk.CTkToplevel):
    def __init__(self, master, make_syncer, deck_service, on_imported=None, sync_fn=None):
        super().__init__(master)
        self.title("Bộ thẻ cộng đồng")
        self.geometry("720x600")
        self.transient(master)
        self._make = make_syncer          # callable() → CloudSync (hoặc None nếu chưa cấu hình)
        self._decks = deck_service
        self._on_imported = on_imported   # gọi sau khi đã kéo bản sao về máy
        self._sync_fn = sync_fn           # callable() → (ok, err): đồng bộ đồng bộ (chạy trong luồng nền)
        self._rows, self._me, self._tab = [], None, "community"
        self._sugs, self._sug_ok = [], False
        top = ctk.CTkFrame(self, fg_color="transparent"); top.pack(fill="x", padx=12, pady=(12, 4))
        self._seg = ctk.CTkSegmentedButton(top, values=["Cộng đồng", "Bộ mẫu"], command=self._on_tab)
        self._seg.set("Cộng đồng"); self._seg.pack(side="left")
        ctk.CTkButton(top, text="🌐 Đăng bộ của tôi", command=self._publish).pack(side="right")
        ctk.CTkButton(top, text="🌐 Đăng danh mục", command=self._publish_cat).pack(side="right", padx=6)
        self._q = ctk.StringVar(); self._q.trace_add("write", lambda *_: self._paint())
        ctk.CTkEntry(self, textvariable=self._q, placeholder_text="Tìm theo tên, mô tả, người đăng…").pack(fill="x", padx=12, pady=4)
        self._status = ctk.CTkLabel(self, text="", anchor="w", text_color=("gray40", "gray60"))
        self._status.pack(fill="x", padx=14)
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=6)
        ctk.CTkLabel(self, text="Chỉ đăng chữ, cách đọc, nghĩa, ví dụ — không đăng ghi chú, nguồn, tiến độ ôn hay thẻ trong kho riêng.",
                     text_color=("gray40", "gray60"), wraplength=680, justify="left").pack(anchor="w", padx=14)
        ctk.CTkButton(self, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(anchor="e", padx=12, pady=8)
        self._reload()

    # ── nền ──
    def _bg(self, work, done, busy="Đang xử lý…"):
        self._status.configure(text=busy)

        def run():
            try:
                res, err = work(), None
            except Exception as e:
                res, err = None, str(e) or e.__class__.__name__
                logger.warning("community: %s", err)
            call_in_ui(self, lambda: self._finish(done, res, err))
        threading.Thread(target=run, daemon=True).start()

    def _finish(self, done, res, err):
        if not self.winfo_exists():
            return
        self._status.configure(text="")
        if err:
            messagebox.showerror("Cộng đồng", err, parent=self)
            return
        done(res)

    def _com(self):
        s = self._make()
        if s is None:
            raise RuntimeError("Chưa cấu hình đồng bộ Supabase — mở hộp thoại Sync để đăng nhập trước.")
        return Community(s)

    # ── danh sách ──
    def _reload(self):
        def work():
            c = self._com()
            try:
                sugs, ok = c.list_suggestions(), True
            except Exception:                       # chưa chạy schema 18 → vẫn dùng được phần còn lại
                sugs, ok = [], False
            return c.my_id(), c.list_decks(), sugs, ok
        self._bg(work, self._loaded, "Đang tải danh sách…")

    def _loaded(self, res):
        self._me, self._rows, self._sugs, self._sug_ok = res
        self._paint()

    def _on_tab(self, v):
        self._tab = "community" if v == "Cộng đồng" else "official"
        self._paint()

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        q = self._q.get().strip().lower()
        comm = self._tab == "community"
        shown = 0
        for d in self._rows:
            own = bool(self._me) and d.get("created_by") == self._me
            if (d.get("kind") == "community") != comm:
                continue
            if not (d.get("published") or (comm and own)):
                continue
            if q and q not in f"{d.get('name', '')} {d.get('description') or ''} {d.get('owner_name') or ''}".lower():
                continue
            shown += 1
            row = ctk.CTkFrame(self._list, corner_radius=8); row.pack(fill="x", pady=3)
            head = f"{d.get('icon') or '📘'} {d.get('name', '')}"
            tags = [f"{d.get('n', 0)} thẻ"] + ([d["level"]] if d.get("level") else [])
            if comm and d.get("owner_name"):
                tags.append(f"bởi {d['owner_name']}")
            if d.get("category_name"):
                tags.append(f"{d.get('category_icon') or '🗂️'} {d['category_name']}")
            if own:
                tags.append("Của bạn")
            if not d.get("published"):
                tags.append("Đang ẩn (nhiều báo cáo)")
            box = ctk.CTkFrame(row, fg_color="transparent"); box.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            ctk.CTkLabel(box, text=head, anchor="w", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
            ctk.CTkLabel(box, text=" · ".join(tags), anchor="w", text_color=("gray40", "gray60")).pack(anchor="w")
            if d.get("description"):
                ctk.CTkLabel(box, text=d["description"], anchor="w", wraplength=380, justify="left").pack(anchor="w")
            pend = sum(1 for x in self._sugs if x.get("starter_id") == d["id"] and x.get("status") == "pending") if own else 0
            ctk.CTkButton(row, text="Xem", width=50, fg_color="gray50", command=lambda x=d: self._view(x)).pack(side="right", padx=4)
            if pend:
                ctk.CTkButton(row, text=f"Duyệt ({pend})", width=90, command=lambda x=d: self._review(x)).pack(side="right", padx=4)
            if own:
                ctk.CTkButton(row, text="Gỡ", width=50, fg_color="#b3261e", command=lambda x=d: self._unpublish(x)).pack(side="right", padx=4)
            elif comm:
                ctk.CTkButton(row, text="⚑", width=34, fg_color="gray50", command=lambda x=d: self._report(x)).pack(side="right", padx=4)
            if d.get("published"):
                ctk.CTkButton(row, text="Thêm", width=60, command=lambda x=d: self._add(x)).pack(side="right", padx=4)
                if comm and d.get("category_name") and sum(
                        1 for x in self._rows if x.get("kind") == "community" and x.get("published")
                        and x.get("created_by") == d.get("created_by") and x.get("category_name") == d["category_name"]) > 1:
                    ctk.CTkButton(row, text="Cả danh mục", width=90, fg_color="gray50",
                                  command=lambda x=d: self._add_cat(x)).pack(side="right", padx=4)
        if not shown:
            ctk.CTkLabel(self._list, text="Chưa có bộ thẻ nào." if not q else "Không có bộ nào khớp.",
                         text_color=("gray40", "gray60")).pack(pady=20)

    # ── thao tác ──
    def _add(self, d):
        if not messagebox.askyesno("Thêm bộ thẻ", f"Thêm bản sao “{d.get('name')}” vào tài khoản của bạn?\n"
                                   "Thẻ đã có (cùng loại + chữ) sẽ được dùng lại, không tạo trùng.", parent=self):
            return

        def work():
            res = self._com().add(d["id"])
            if self._sync_fn:
                ok, err = self._sync_fn()
                if not ok:
                    raise RuntimeError(f"Đã thêm trên máy chủ nhưng chưa kéo về máy được: {err}\nHãy bấm Sync để kéo về.")
            return res

        def done(res):
            if self._on_imported:
                self._on_imported()
            messagebox.showinfo("Đã thêm", f"“{res.get('name', d.get('name'))}”: thêm {res.get('added', 0)} thẻ mới, "
                                f"dùng lại {res.get('linked', 0)} thẻ có sẵn.", parent=self)
        self._bg(work, done, "Đang thêm bộ thẻ…")

    def _add_cat(self, d):
        if not messagebox.askyesno("Thêm cả danh mục", f"Thêm tất cả bộ thẻ trong danh mục “{d['category_name']}” của người này?\n"
                                   "Danh mục cùng tên sẽ được tạo (hoặc dùng lại) trong tài khoản của bạn.", parent=self):
            return

        def work():
            res = self._com().add_category(d.get("created_by"), d["category_name"])
            if self._sync_fn:
                ok, err = self._sync_fn()
                if not ok:
                    raise RuntimeError(f"Đã thêm trên máy chủ nhưng chưa kéo về máy được: {err}\nHãy bấm Sync để kéo về.")
            return res

        def done(res):
            if self._on_imported:
                self._on_imported()
            messagebox.showinfo("Đã thêm", f"Đã thêm {res.get('decks', 0)} bộ thẻ: {res.get('added', 0)} thẻ mới, "
                                f"dùng lại {res.get('linked', 0)} thẻ có sẵn.", parent=self)
        self._bg(work, done, "Đang thêm danh mục…")

    def _publish_cat(self):
        cats = [c for c in self._decks.list_categories()
                if any(d.get("category_id") == c["id"] and d.get("card_count") for d in self._decks.list_decks())]
        if not cats:
            messagebox.showinfo("Đăng danh mục", "Chưa có danh mục nào chứa bộ thẻ có thẻ để đăng.", parent=self)
            return
        PublishCategoryDialog(self, cats, self._do_publish_cat)

    def _do_publish_cat(self, cat, who, level):
        def work():
            if self._sync_fn:
                ok, err = self._sync_fn()
                if not ok:
                    raise RuntimeError(f"Cần đồng bộ trước khi đăng: {err}")
            return self._com().publish_category(cat["id"], who, level)
        self._bg(work, lambda n: (messagebox.showinfo("Đã đăng", f"Đã đăng {n} bộ thẻ trong danh mục “{cat['name']}”.", parent=self), self._reload()),
                 "Đang đăng danh mục…")

    def _view(self, d):
        from ui.contrib_dialog import DeckViewDialog
        can = d.get("kind") == "community" and bool(d.get("published")) and not (self._me and d.get("created_by") == self._me) and self._sug_ok
        DeckViewDialog(self, self._com, d, self._me, can, self._sugs, self._reload)

    def _review(self, d):
        from ui.contrib_dialog import ReviewDialog

        def changed(local):
            if local and self._on_imported:
                self._on_imported()
            self._reload()
        ReviewDialog(self, self._com, d, self._sync_fn, changed)

    def _unpublish(self, d):
        if not messagebox.askyesno("Gỡ khỏi cộng đồng", "Gỡ bộ thẻ này khỏi cộng đồng?\nNgười đã thêm bản sao vẫn giữ bản sao của họ.", parent=self):
            return
        self._bg(lambda: self._com().unpublish(d["id"]), lambda _: self._reload(), "Đang gỡ…")

    def _report(self, d):
        dlg = ctk.CTkInputDialog(text="Lý do báo cáo (gõ 1–4):\n" + "\n".join(f"{i + 1}. {r}" for i, r in enumerate(REASONS)),
                                 title="Báo cáo bộ thẻ")
        v = (dlg.get_input() or "").strip()
        if not v:
            return
        reason = REASONS[int(v) - 1] if v.isdigit() and 1 <= int(v) <= len(REASONS) else v[:200]
        self._bg(lambda: self._com().report(d["id"], reason),
                 lambda _: messagebox.showinfo("Cảm ơn", "Đã gửi báo cáo. Bộ thẻ bị báo cáo nhiều sẽ tự ẩn.", parent=self), "Đang gửi…")

    def _publish(self):
        decks = [d for d in self._decks.list_decks() if d.get("card_count")]
        if not decks:
            messagebox.showinfo("Đăng bộ thẻ", "Chưa có bộ thẻ nào có thẻ để đăng.", parent=self)
            return
        PublishDialog(self, decks, self._do_publish)

    def _do_publish(self, deck, title, desc, who, level):
        def work():
            if self._sync_fn:                       # máy chủ phải có bản mới nhất của bộ trước khi chụp
                ok, err = self._sync_fn()
                if not ok:
                    raise RuntimeError(f"Cần đồng bộ trước khi đăng: {err}")
            return self._com().publish(deck["id"], title, desc, who, level)
        self._bg(work, lambda _: (messagebox.showinfo("Đã đăng", "Bộ thẻ đã lên cộng đồng. Đăng lại để cập nhật nội dung.", parent=self),
                                  self._reload()), "Đang đăng…")


class PublishDialog(ctk.CTkToplevel):
    def __init__(self, master, decks, on_ok):
        super().__init__(master)
        self.title("Đăng bộ thẻ lên cộng đồng"); self.geometry("460x470"); self.transient(master)
        self._decks, self._on_ok = decks, on_ok
        names = [f"{d.get('icon') or ''} {d['name']} ({d.get('card_count', 0)})" for d in decks]
        ctk.CTkLabel(self, text="Bộ thẻ").pack(anchor="w", padx=16, pady=(12, 0))
        self._deck = ctk.CTkOptionMenu(self, values=names, command=self._pick); self._deck.pack(fill="x", padx=16)
        self._title = ctk.CTkEntry(self, placeholder_text="Tiêu đề"); self._title.pack(fill="x", padx=16, pady=6)
        self._desc = ctk.CTkEntry(self, placeholder_text="Mô tả (tối đa 300 ký tự)"); self._desc.pack(fill="x", padx=16, pady=6)
        self._who = ctk.CTkEntry(self, placeholder_text="Tên hiển thị (để trống = phần đầu email)"); self._who.pack(fill="x", padx=16, pady=6)
        try:
            from infrastructure import settings
            self._who.insert(0, settings.get("pub_display_name", "") or "")
        except Exception:
            pass
        self._level = ctk.CTkOptionMenu(self, values=["Trình độ: —", "N5", "N4", "N3", "N2", "N1"]); self._level.pack(fill="x", padx=16, pady=6)
        self._ok = ctk.CTkCheckBox(self, text="Tôi có quyền chia sẻ nội dung này và đồng ý cho người dùng khác\nxem, sao chép bộ thẻ này.")
        self._ok.pack(anchor="w", padx=16, pady=10)
        ctk.CTkButton(self, text="Đăng", command=self._submit).pack(side="right", padx=16, pady=8)
        ctk.CTkButton(self, text="Hủy", width=70, fg_color="gray50", command=self.destroy).pack(side="right")
        self._pick(names[0]); self._names = names

    def _pick(self, label):
        i = self._names.index(label) if hasattr(self, "_names") and label in self._names else 0
        self._title.delete(0, "end"); self._title.insert(0, self._decks[i]["name"])

    def _submit(self):
        if not self._ok.get():
            messagebox.showwarning("Đăng bộ thẻ", "Hãy tích ô xác nhận quyền chia sẻ trước khi đăng.", parent=self)
            return
        i = self._names.index(self._deck.get())
        lv = self._level.get(); lv = lv if lv in LEVELS else ""
        who = self._who.get().strip()
        try:
            from infrastructure import settings
            settings.set("pub_display_name", who)
        except Exception:
            pass
        self.destroy()
        self._on_ok(self._decks[i], self._title.get().strip() or self._decks[i]["name"], self._desc.get().strip()[:300], who, lv)


class PublishCardsDialog(ctk.CTkToplevel):
    """Đăng các thẻ đang chọn trong bảng thẻ thành một bộ cộng đồng mới (đồng bộ trước để máy chủ có thẻ)."""
    def __init__(self, master, card_ids, make_syncer, sync_fn):
        super().__init__(master)
        self.title(f"Đăng {len(card_ids)} thẻ lên cộng đồng"); self.geometry("460x400"); self.transient(master)
        self._ids, self._make, self._sync = card_ids, make_syncer, sync_fn
        ctk.CTkLabel(self, text="Các thẻ đã chọn sẽ thành một bộ mới trên cộng đồng (bộ thẻ của bạn không đổi).\nMuốn sửa sau thì gỡ rồi đăng lại.",
                     justify="left", text_color=("gray40", "gray60")).pack(anchor="w", padx=16, pady=(12, 4))
        self._title = ctk.CTkEntry(self, placeholder_text="Tiêu đề (bắt buộc)"); self._title.pack(fill="x", padx=16, pady=6)
        self._desc = ctk.CTkEntry(self, placeholder_text="Mô tả (tối đa 300 ký tự)"); self._desc.pack(fill="x", padx=16, pady=6)
        self._who = ctk.CTkEntry(self, placeholder_text="Tên hiển thị (để trống = phần đầu email)"); self._who.pack(fill="x", padx=16, pady=6)
        try:
            from infrastructure import settings
            self._who.insert(0, settings.get("pub_display_name", "") or "")
        except Exception:
            pass
        self._level = ctk.CTkOptionMenu(self, values=["Trình độ: —", "N5", "N4", "N3", "N2", "N1"]); self._level.pack(fill="x", padx=16, pady=6)
        self._ok = ctk.CTkCheckBox(self, text="Tôi có quyền chia sẻ nội dung này và đồng ý cho người dùng khác\nxem, sao chép.")
        self._ok.pack(anchor="w", padx=16, pady=10)
        self._st = ctk.CTkLabel(self, text=""); self._st.pack()
        ctk.CTkButton(self, text="Đăng", command=self._submit).pack(side="right", padx=16, pady=8)
        ctk.CTkButton(self, text="Hủy", width=70, fg_color="gray50", command=self.destroy).pack(side="right")

    def _submit(self):
        title = self._title.get().strip()
        if not title:
            messagebox.showwarning("Đăng thẻ", "Hãy đặt tiêu đề.", parent=self); return
        if not self._ok.get():
            messagebox.showwarning("Đăng thẻ", "Hãy tích ô xác nhận quyền chia sẻ trước khi đăng.", parent=self); return
        lv = self._level.get(); lv = lv if lv in LEVELS else ""
        who, desc = self._who.get().strip(), self._desc.get().strip()[:300]
        try:
            from infrastructure import settings
            settings.set("pub_display_name", who)
        except Exception:
            pass
        self._st.configure(text="Đang đồng bộ và đăng…")

        def run():
            try:
                ok, err = self._sync()
                if not ok:
                    raise RuntimeError(f"Cần đồng bộ trước khi đăng: {err}")
                s = self._make()
                if s is None:
                    raise RuntimeError("Chưa cấu hình đồng bộ Supabase.")
                Community(s).publish_cards(self._ids, title, desc, who, lv)
                res = None
            except Exception as e:
                res = str(e) or e.__class__.__name__
            call_in_ui(self, lambda: self._done(res))
        threading.Thread(target=run, daemon=True).start()

    def _done(self, err):
        if not self.winfo_exists():
            return
        if err:
            self._st.configure(text="")
            messagebox.showerror("Đăng thẻ", err, parent=self); return
        messagebox.showinfo("Đã đăng", "Đã đăng lên cộng đồng (xem ở nút Cộng đồng).", parent=self.master)
        self.destroy()


class PublishCategoryDialog(ctk.CTkToplevel):
    """Đăng cả một danh mục bộ thẻ (mọi bộ có thẻ bên trong) lên cộng đồng."""
    def __init__(self, master, cats, on_ok):
        super().__init__(master)
        self.title("Đăng danh mục lên cộng đồng"); self.geometry("460x360"); self.transient(master)
        self._cats, self._on_ok = cats, on_ok
        self._names = [f"{c.get('icon') or ''} {c['name']}" for c in cats]
        ctk.CTkLabel(self, text="Mọi bộ thẻ có thẻ trong danh mục sẽ được đăng (bộ đã đăng trước đó được cập nhật).\nNgười khác thêm được từng bộ hoặc cả danh mục.",
                     justify="left", text_color=("gray40", "gray60")).pack(anchor="w", padx=16, pady=(12, 4))
        self._cat = ctk.CTkOptionMenu(self, values=self._names); self._cat.pack(fill="x", padx=16, pady=6)
        self._who = ctk.CTkEntry(self, placeholder_text="Tên hiển thị (để trống = phần đầu email)"); self._who.pack(fill="x", padx=16, pady=6)
        try:
            from infrastructure import settings
            self._who.insert(0, settings.get("pub_display_name", "") or "")
        except Exception:
            pass
        self._level = ctk.CTkOptionMenu(self, values=["Trình độ: —", "N5", "N4", "N3", "N2", "N1"]); self._level.pack(fill="x", padx=16, pady=6)
        self._ok = ctk.CTkCheckBox(self, text="Tôi có quyền chia sẻ nội dung này và đồng ý cho người dùng khác\nxem, sao chép.")
        self._ok.pack(anchor="w", padx=16, pady=10)
        ctk.CTkButton(self, text="Đăng", command=self._submit).pack(side="right", padx=16, pady=8)
        ctk.CTkButton(self, text="Hủy", width=70, fg_color="gray50", command=self.destroy).pack(side="right")

    def _submit(self):
        if not self._ok.get():
            messagebox.showwarning("Đăng danh mục", "Hãy tích ô xác nhận quyền chia sẻ trước khi đăng.", parent=self)
            return
        cat = self._cats[self._names.index(self._cat.get())]
        lv = self._level.get(); lv = lv if lv in LEVELS else ""
        who = self._who.get().strip()
        try:
            from infrastructure import settings
            settings.set("pub_display_name", who)
        except Exception:
            pass
        self.destroy()
        self._on_ok(cat, who, lv)
