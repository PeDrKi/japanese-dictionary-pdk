"""
ui/groups_dialog.py — Nhóm "từ riêng": tạo / sửa / xóa nhóm, chọn màu, đặt các trường riêng (tối đa 6).

4 nhóm có sẵn (Họ, Tên, Địa danh, Tổ chức) đổi được tên / màu / trường riêng; nhóm tự tạo xóa được
(thẻ trong nhóm thành thẻ thường). Khớp màn "Nhóm từ riêng" của bản web (schema 16).
"""
import logging
from tkinter import messagebox, colorchooser
import customtkinter as ctk

from database.models import (list_card_groups, save_card_group, delete_card_group, reset_card_group,
                             restore_card_group, GroupError)
from domain.groups import MAX_GROUP_FIELDS, all_name_groups, BUILTIN_KINDS

logger = logging.getLogger(__name__)


class GroupsDialog(ctk.CTkToplevel):
    def __init__(self, master, on_change=None, on_view=None):
        super().__init__(master)
        self.title("Nhóm từ riêng")
        self.geometry("560x520")
        self.transient(master)
        self._on_change = on_change
        self._on_view = on_view       # callable(key) → lọc thẻ của nhóm ở tab chính
        ctk.CTkLabel(self, text="Mỗi nhóm có màu và các trường riêng (vd. Họ: kanji, nguồn gốc).\nThẻ gắn nhóm được tô màu trong bảng thẻ.",
                     justify="left", text_color=("gray40", "gray60")).pack(anchor="w", padx=16, pady=(12, 4))
        self._list = ctk.CTkScrollableFrame(self)
        self._list.pack(fill="both", expand=True, padx=12, pady=6)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkButton(bar, text="＋ Nhóm mới", command=lambda: self._edit(None)).pack(side="left")
        ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right")
        self._paint()

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        for g in list_card_groups():
            row = ctk.CTkFrame(self._list, corner_radius=8)
            row.pack(fill="x", pady=3)
            ctk.CTkFrame(row, width=10, fg_color=g["color"], corner_radius=4).pack(side="left", fill="y", padx=(6, 8), pady=6)
            info = ctk.CTkFrame(row, fg_color="transparent"); info.pack(side="left", fill="x", expand=True, pady=6)
            ctk.CTkLabel(info, text=g["name"], font=ctk.CTkFont(size=13, weight="bold"), anchor="w").pack(anchor="w")
            fl = ", ".join(f["label"] for f in g["fields"])
            ctk.CTkLabel(info, text=f"{g['card_count']} thẻ" + (f" · {fl}" if fl else ""), anchor="w",
                         font=ctk.CTkFont(size=11), text_color=("gray40", "gray60")).pack(anchor="w")
            if self._on_view:
                ctk.CTkButton(row, text="Xem", width=50, command=lambda k=g["key"]: self._view(k)).pack(side="right", padx=2)
            ctk.CTkButton(row, text="Sửa", width=50, fg_color="gray50", command=lambda k=g["key"]: self._edit(k)).pack(side="right", padx=2)
        hidden = [g for g in all_name_groups(include_hidden=True) if g.get("hidden")]
        if hidden:   # nhóm có sẵn đã xóa → khôi phục
            ctk.CTkLabel(self._list, text="Nhóm có sẵn đã xóa:", anchor="w", font=ctk.CTkFont(size=11),
                         text_color=("gray40", "gray60")).pack(anchor="w", pady=(10, 2))
            fr = ctk.CTkFrame(self._list, fg_color="transparent"); fr.pack(fill="x")
            names = {k: n for k, n, _c in BUILTIN_KINDS}
            for g in hidden:
                ctk.CTkButton(fr, text=f"↺ {names[g['key']]}", width=90, fg_color="gray50",
                              command=lambda k=g["key"]: self._restore(k)).pack(side="left", padx=2)

    def _restore(self, key):
        try:
            restore_card_group(key)
        except GroupError as e:
            messagebox.showwarning("Nhóm từ riêng", str(e), parent=self)
            return
        self._changed()

    def _view(self, key):
        self._on_view(key)
        self.destroy()

    def _changed(self):
        self._paint()
        if self._on_change:
            self._on_change()

    def _edit(self, key):
        _GroupForm(self, key, self._changed)


class _GroupForm(ctk.CTkToplevel):
    def __init__(self, master, key, on_saved):
        super().__init__(master)
        from domain.groups import name_group
        g = name_group(key) if key else {"name": "", "color": "#8E7CC3", "fields": [], "builtin": False, "id": None}
        self._key, self._g, self._on_saved = key, g, on_saved
        self._color = g["color"]
        self.title("Sửa nhóm" if key else "Nhóm mới")
        self.geometry("420x480")
        self.transient(master)
        ctk.CTkLabel(self, text="Tên nhóm *", anchor="w").pack(anchor="w", padx=16, pady=(14, 0))
        self._name = ctk.CTkEntry(self, width=300); self._name.pack(anchor="w", padx=16)
        self._name.insert(0, g["name"])
        ctk.CTkLabel(self, text="Màu", anchor="w").pack(anchor="w", padx=16, pady=(10, 0))
        self._swatch = ctk.CTkButton(self, text="Chọn màu…", width=140, fg_color=self._color, command=self._pick)
        self._swatch.pack(anchor="w", padx=16)
        ctk.CTkLabel(self, text=f"Trường riêng (tối đa {MAX_GROUP_FIELDS})", anchor="w").pack(anchor="w", padx=16, pady=(10, 0))
        self._fbox = ctk.CTkFrame(self, fg_color="transparent"); self._fbox.pack(fill="x", padx=16)
        self._rows = []
        for f in g["fields"]:
            self._add_row(f)
        self._add_btn = ctk.CTkButton(self, text="＋ Thêm trường", width=130, command=lambda: self._add_row({}))
        self._add_btn.pack(anchor="w", padx=16, pady=6)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        ctk.CTkButton(bar, text="Lưu", command=self._save).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=70, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
        if key:
            ctk.CTkButton(bar, text="Xóa nhóm", width=90, fg_color="#C0392B", command=self._delete).pack(side="left")
            if g["builtin"] and g.get("id"):
                ctk.CTkButton(bar, text="Về mặc định", width=100, fg_color="gray50", command=self._reset).pack(side="left", padx=6)

    def _pick(self):
        c = colorchooser.askcolor(color=self._color, parent=self, title="Chọn màu nhóm")
        if c and c[1]:
            self._color = c[1]
            self._swatch.configure(fg_color=self._color)

    def _add_row(self, f):
        if len(self._rows) >= MAX_GROUP_FIELDS:
            return
        row = ctk.CTkFrame(self._fbox, fg_color="transparent"); row.pack(fill="x", pady=2)
        e = ctk.CTkEntry(row, width=260, placeholder_text="Tên trường (vd. Hán tự)"); e.pack(side="left")
        if f.get("label"):
            e.insert(0, f["label"])
        item = {"k": f.get("k"), "entry": e, "row": row}
        ctk.CTkButton(row, text="✕", width=30, fg_color="gray50", command=lambda: self._del_row(item)).pack(side="left", padx=4)
        self._rows.append(item)

    def _del_row(self, item):
        item["row"].destroy()
        self._rows.remove(item)

    def _save(self):
        fields = [{"k": r["k"], "label": r["entry"].get()} for r in self._rows]
        try:
            save_card_group(self._key, self._name.get(), self._color, fields)
        except GroupError as e:
            messagebox.showwarning("Nhóm từ riêng", str(e), parent=self)
            return
        except Exception as e:
            logger.exception("save_card_group")
            messagebox.showerror("Lỗi", str(e), parent=self)
            return
        self._on_saved()
        self.destroy()

    def _reset(self):
        g = self._g
        if not messagebox.askyesno("Nhóm từ riêng", f"Đặt nhóm “{g['name']}” về tên, màu mặc định và bỏ các trường riêng?", parent=self):
            return
        reset_card_group(self._key)
        self._on_saved()
        self.destroy()

    def _delete(self):
        g = self._g
        msg = f"Xóa nhóm “{g['name']}”? Thẻ trong nhóm sẽ thành thẻ thường (không mất thẻ)." + (" Có thể khôi phục lại nhóm có sẵn sau." if g["builtin"] else "")
        if not messagebox.askyesno("Nhóm từ riêng", msg, parent=self):
            return
        delete_card_group(self._key)
        self._on_saved()
        self.destroy()
