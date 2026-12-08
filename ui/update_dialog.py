"""Hộp thoại "Có bản mới": mở trang tải trong trình duyệt (không tự tải / tự cài), hoặc bỏ qua bản này."""
import webbrowser

import customtkinter as ctk

from infrastructure import update_check
from ui.exam_dialog import MUTED, _label


class UpdateDialog(ctk.CTkToplevel):
    def __init__(self, master, info, current, on_skip=None):
        super().__init__(master)
        self.title("Có bản mới")
        self.geometry("520x330")
        self.transient(master)
        self._info, self._on_skip = info, on_skip
        _label(self, f"Phiên bản {info['version']} đã có", font=ctk.CTkFont(size=17, weight="bold")).pack(fill="x", padx=16, pady=(16, 2))
        _label(self, f"Bạn đang dùng phiên bản {current}.", text_color=MUTED).pack(fill="x", padx=16)
        notes = (info.get("notes") or "").strip()
        if notes:
            box = ctk.CTkTextbox(self, height=110, wrap="word")
            box.pack(fill="both", expand=True, padx=16, pady=8)
            box.insert("1.0", notes)
            box.configure(state="disabled")
        _label(self, "Bấm “Tải bộ cài” để mở trang tải trong trình duyệt. Đóng app trước khi chạy bộ cài; dữ liệu của bạn được giữ nguyên.",
               text_color=MUTED, wraplength=480).pack(fill="x", padx=16, pady=(0, 6))
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=(0, 14), side="bottom")
        ctk.CTkButton(bar, text="Tải bộ cài", command=self._download).pack(side="right")
        ctk.CTkButton(bar, text="Bỏ qua bản này", fg_color="gray50", command=self._skip).pack(side="right", padx=6)
        ctk.CTkButton(bar, text="Để sau", width=80, fg_color="gray50", command=self.destroy).pack(side="right")
        if info.get("url"):
            ctk.CTkButton(bar, text="Ghi chú", width=80, fg_color="gray50", command=lambda: webbrowser.open(info["url"])).pack(side="left")

    def _download(self):
        webbrowser.open(self._info.get("installer") or self._info.get("url") or "")
        self.destroy()

    def _skip(self):
        update_check.skip(self._info["version"])
        if self._on_skip:
            self._on_skip()
        self.destroy()
