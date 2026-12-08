"""pos_picker.py — chọn từ loại 2 cấp: ô loại (cha) → ô con hiện thêm khi chọn Động từ / Tính từ.
mode="form": dùng khi nhập / sửa thẻ → get() trả mã từ loại thật hoặc None (Tính từ chưa chọn đuôi → None).
mode="filter": dùng ở thanh lọc → get() trả mã, hoặc 'verb*' / 'adj*' (mọi con của nhóm đó), hoặc None (tất cả)."""
import customtkinter as ctk

from domain.pos import PARENT_IDS, PARENT_LABEL, KID_LABEL, pos_kids, pos_parent

_NONE = {"form": "— chưa chọn —", "filter": "Tất cả từ loại"}
_ADJ_PLACEHOLDER = "— chọn đuôi —"


class PosPicker(ctk.CTkFrame):

    def __init__(self, master, mode="form", on_change=None, parent_width=140, kid_width=130, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self._mode, self._on_change = mode, on_change
        self._none = _NONE[mode]
        self._by_parent_label = {PARENT_LABEL[p]: p for p in PARENT_IDS}
        self._kid_pairs = []            # [(nhãn, giá trị)] của ô con hiện tại
        self._par_var = ctk.StringVar(value=self._none)
        self._kid_var = ctk.StringVar(value="")
        self._par_menu = ctk.CTkOptionMenu(self, values=[self._none] + [PARENT_LABEL[p] for p in PARENT_IDS],
                                           variable=self._par_var, width=parent_width, height=32,
                                           command=self._on_parent)
        self._par_menu.pack(side="left")
        self._kid_menu = ctk.CTkOptionMenu(self, values=[""], variable=self._kid_var, width=kid_width, height=32,
                                           command=self._on_kid)

    # ── nội bộ ──
    def _pairs_for(self, parent):
        kids = pos_kids(parent)
        if self._mode == "filter":
            first = ("Tất cả " + PARENT_LABEL[parent].lower(), parent + "*")
            return [first] + [(KID_LABEL[k], k) for k in kids]
        pairs = [(KID_LABEL[k], k) for k in kids]
        return ([(_ADJ_PLACEHOLDER, None)] + pairs) if parent == "adj" else pairs

    def _show_kids(self, parent, select=None):
        if not pos_kids(parent):
            self._kid_pairs = []
            self._kid_menu.pack_forget()
            return
        self._kid_pairs = self._pairs_for(parent)
        self._kid_menu.configure(values=[l for l, _ in self._kid_pairs])
        label = next((l for l, v in self._kid_pairs if v == select), self._kid_pairs[0][0])
        self._kid_var.set(label)
        if not self._kid_menu.winfo_ismapped():
            self._kid_menu.pack(side="left", padx=(6, 0))

    def _fire(self):
        if self._on_change:
            self._on_change()

    def _on_parent(self, _label):
        self._show_kids(self._by_parent_label.get(self._par_var.get(), ""))
        self._fire()

    def _on_kid(self, _label):
        self._fire()

    # ── giao diện công khai ──
    def get(self):
        parent = self._by_parent_label.get(self._par_var.get())
        if not parent:
            return None
        if not self._kid_pairs:
            return parent
        return dict(self._kid_pairs).get(self._kid_var.get())

    def set(self, value):
        """Đặt theo mã từ loại ('verb2', 'adj_i', 'noun', 'verb*', None…) — dùng khi mở thẻ để sửa."""
        parent = pos_parent(value or "")
        if parent not in PARENT_IDS:
            self.reset()
            return
        self._par_var.set(PARENT_LABEL[parent])
        self._show_kids(parent, select=value)

    def reset(self):
        self._par_var.set(self._none)
        self._show_kids("")
