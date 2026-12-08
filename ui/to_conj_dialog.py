"""to_conj_dialog.py — "Thêm vào Chia động từ": các thẻ đang chọn ở tab Thẻ → bảng Chia động từ.

Hiện từng động từ tìm thấy kèm nhóm (1/2/3) để kiểm tra / đổi nếu app đoán sai (thể ます đổi theo),
bỏ tích từ không muốn thêm. Thẻ không giống động từ bị bỏ qua; từ đã có trong bảng bị khóa."""
import customtkinter as ctk

from constants import KB_ESCAPE
from domain.conjugation import verb_from_card

JP_FONT = "Noto Sans JP"


class ToConjDialog(ctk.CTkToplevel):
    def __init__(self, master, service, cards, on_done):
        super().__init__(master)
        self._svc, self._on_done = service, on_done
        self._rows = []         # [{'card','v','var','masu_lbl','menu','check'}]
        self.title("Thêm vào Chia động từ"); self.geometry("500x540")
        self.lift(); self.focus_force(); self.grab_set()
        self.bind(KB_ESCAPE, lambda _: self.destroy())
        picks = service.picks_from_cards(cards)
        n_new = sum(1 for p in picks if p["v"] and not p["exists"])
        ctk.CTkLabel(self, wraplength=460, justify="left",
                     text=("Kiểm tra nhóm của từng động từ (đổi nếu app đoán sai), rồi bấm Thêm." if n_new
                           else "Không có động từ mới trong các thẻ đã chọn.")
                     ).pack(padx=16, pady=(12, 4), anchor="w")
        body = ctk.CTkScrollableFrame(self); body.pack(fill="both", expand=True, padx=10)
        for p in picks:
            self._add_row(body, p)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=10)
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color=("gray75", "gray35"),
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.ok_btn = ctk.CTkButton(bar, text="Thêm vào bảng", command=self._ok,
                                    state="normal" if n_new else "disabled")
        self.ok_btn.pack(side="right")

    def _add_row(self, body, p):
        card, v = p["card"], p["v"]
        row = ctk.CTkFrame(body, fg_color="transparent"); row.pack(fill="x", pady=3, padx=4)
        font = ctk.CTkFont(family=JP_FONT, size=14)
        if not v:
            ctk.CTkLabel(row, text=f"{card['character']}  —  không giống động từ, bỏ qua", font=font,
                         text_color=("gray45", "gray60")).pack(anchor="w")
            return
        var = ctk.BooleanVar(value=not p["exists"])
        check = ctk.CTkCheckBox(row, text="", variable=var, width=26, state="disabled" if p["exists"] else "normal",
                                command=self._refresh_ok)
        check.pack(side="left")
        lbl = ctk.CTkLabel(row, text=v["masu"], font=font, width=130, anchor="w"); lbl.pack(side="left")
        info = "đã có trong bảng" if p["exists"] else (card.get("meaning_vi") or "")
        ctk.CTkLabel(row, text=info, text_color=("gray40", "gray60"), anchor="w").pack(side="left", padx=6)
        r = {"card": card, "v": v, "var": var, "masu_lbl": lbl, "check": check}
        if not p["exists"]:
            menu = ctk.CTkOptionMenu(row, values=["Nhóm 1", "Nhóm 2", "Nhóm 3"], width=96,
                                     command=lambda val, rr=r: self._on_grp(rr, int(val[-1])))
            menu.set(f"Nhóm {v['grp']}"); menu.pack(side="right"); r["menu"] = menu
        self._rows.append(r)

    def _on_grp(self, r, grp):
        v = verb_from_card(r["card"], grp)
        r["masu_lbl"].configure(text=v["masu"] if v else "—")
        if v:
            r["v"] = v
            r["check"].configure(state="normal")
        else:
            r["var"].set(False); r["check"].configure(state="disabled")
        self._refresh_ok()

    def _chosen(self):
        seen, out = set(), []
        for r in self._rows:
            if "menu" in r and r["var"].get() and r["check"].cget("state") != "disabled" and r["v"]["masu"] not in seen:
                seen.add(r["v"]["masu"]); out.append({"card": r["card"], "masu": r["v"]["masu"], "grp": r["v"]["grp"]})
        return out

    def _refresh_ok(self):
        self.ok_btn.configure(state="normal" if self._chosen() else "disabled")

    def _ok(self):
        pick = self._chosen()
        if pick:
            self._svc.import_candidates(pick)
            self._on_done(len(pick))
        self.destroy()
