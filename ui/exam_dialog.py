"""
ui/exam_dialog.py — Phòng thi thử (schema 20–23): danh sách đề, soạn đề, mức độ, ngân hàng câu hỏi + nhãn, nhập từ file .xlsx/.csv,
chia sẻ đề bằng link / nhận đề từ link, đăng đề lên cộng đồng (chỉ xem + thi), làm bài có đồng hồ, kết quả + xem lại, lịch sử.
Khớp màn "Phòng thi thử" của bản web (Khác → Phòng thi thử); dùng chung dữ liệu qua Supabase.

Logic chấm / trộn / kiểm tra đề nằm ở infrastructure/exams.py (có test). File này chỉ là giao diện.
Mọi thao tác mạng chạy ở luồng nền (`_bg`); kết quả quay về giao diện bằng call_in_ui.
Khác bản web: bài đang làm dở KHÔNG được giữ khi đóng cửa sổ (bản web có "Tiếp tục").
"""
import logging
import os
import shutil
import threading
import time
from tkinter import messagebox, filedialog
import customtkinter as ctk

from infrastructure import exams as ex
from infrastructure import exam_import as im
from infrastructure import settings
from infrastructure.exams import Exams
from infrastructure.cloud_sync import CloudSyncError
from ui.threadsafe import call_in_ui

logger = logging.getLogger(__name__)
MUTED = ("gray40", "gray60")
OK_FG, BAD_FG = ("#1f7a4d", "#67b58c"), ("#b3392f", "#e0675b")
SEL_FG = ("#f3d9a4", "#4a3a14")
LEVEL_FG = {1: ("#1f7a4d", "#67b58c"), 2: ("#2b6fa8", "#6fb0e6"), 3: ("#b8721a", "#e8a24a"), 4: ("#b3392f", "#e0675b")}
NO_LV, AUTO_LV = "Chưa gán mức", "Tự tính từ các câu"
ALL_TAGS = "Mọi nhãn"
COMMUNITY_NAME_KEY = "community_name"
CX_SORTS = [("new", "Mới nhất"), ("old", "Cũ nhất"), ("name", "Tên A–Z"), ("size", "Nhiều câu nhất")]
from app_paths import resource_path as _resource_path
ASSETS = _resource_path("assets")
LV_NAMES = [n for _, n in ex.LEVELS]


def _lv_label(v):
    """Nhãn mức cho menu chọn ('Chưa gán mức' nếu chưa gán)."""
    return ex.level_name(v) if ex.level(v) else NO_LV


def _label_lv(text):
    for v, n in ex.LEVELS:
        if n == text:
            return v
    return None


def _bg(widget, work, done, fail=None, title="Phòng thi thử"):
    """Chạy work() ở luồng nền; xong gọi done(kết quả) ở luồng giao diện, lỗi thì fail(msg) hoặc hộp thoại lỗi."""
    def run():
        try:
            res, err = work(), None
        except Exception as e:
            res, err = None, str(e) or e.__class__.__name__
            logger.warning("exam: %s", err)

        def back():
            if err:
                if fail:
                    fail(err)
                else:
                    messagebox.showerror(title, err, parent=widget)
            else:
                done(res)
        call_in_ui(widget, back)
    threading.Thread(target=run, daemon=True).start()


def _tags_text(q):
    t = ex.tags_of(q)
    return ("🏷 " + " · ".join(t)) if t else ""


def _label(parent, text, **kw):
    kw.setdefault("anchor", "w")
    kw.setdefault("justify", "left")
    return ctk.CTkLabel(parent, text=text, **kw)


# ═══ KẾT QUẢ + XEM LẠI (dùng cho cả vừa thi xong và mở từ lịch sử) ════════════
class ResultView(ctk.CTkFrame):
    def __init__(self, master, row, saved=True, on_again=None, on_close=None, on_retry_save=None, on_delete=None, head=""):
        super().__init__(master, fg_color="transparent")
        self._row, self._only = row, False
        p = ex.pct(row["score"], row["total"])
        if head:
            _label(self, head, text_color=MUTED).pack(fill="x", padx=14, pady=(8, 0))
        _label(self, "素晴らしい" if p >= 80 else "よくできました" if p >= 50 else "がんばって",
               font=ctk.CTkFont(size=30), anchor="center").pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(self, text=f"{row['score']}/{row['total']}", font=ctk.CTkFont(size=44, weight="bold"),
                     text_color=("#b9770e", "#e2a93b")).pack()
        lim = f" / {row['limit_min']} phút" if row.get("limit_min") else ""
        late = " · hết giờ, bài đã tự nộp" if row.get("timed_out") else ""
        ctk.CTkLabel(self, text=f"{p}% · {ex.fmt_dur(row['duration_sec'])}{lim}{late}", text_color=MUTED).pack()
        stats = ex.level_stats(row["detail"])
        if stats:   # kết quả theo mức độ
            bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(pady=(6, 0))
            for r in stats:
                ctk.CTkLabel(bar, text=f"{ex.level_name(r['v'] or None)} {r['ok']}/{r['total']} ({ex.pct(r['ok'], r['total'])}%)",
                             text_color=LEVEL_FG.get(r["v"], MUTED), font=ctk.CTkFont(weight="bold")).pack(side="left", padx=8)
        self._warn = None
        if not saved:
            self._warn = ctk.CTkFrame(self, fg_color="transparent"); self._warn.pack(fill="x", padx=14, pady=6)
            _label(self._warn, "Chưa lưu được kết quả lên máy chủ (có thể mất mạng).", text_color=BAD_FG).pack(side="left")
            if on_retry_save:
                ctk.CTkButton(self._warn, text="Thử lưu lại", width=100, command=lambda: on_retry_save(self._saved_ok)).pack(side="right")
        wrong = sum(1 for d in row["detail"] if not ex.detail_ok(d))
        self._seg = ctk.CTkSegmentedButton(self, values=[f"Tất cả ({row['total']})", f"Chỉ câu sai ({wrong})"], command=self._on_seg)
        self._seg.set(f"Tất cả ({row['total']})"); self._seg.pack(pady=6)
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=4)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=12, pady=8)
        if on_delete:
            ctk.CTkButton(bar, text="Xóa bài thi này", width=120, fg_color=("#c4443a", "#a13a32"), command=on_delete).pack(side="left")
        if on_close:
            ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=on_close).pack(side="right")
        if on_again:
            ctk.CTkButton(bar, text="Làm lại", width=90, command=on_again).pack(side="right", padx=6)
        self._paint()

    def _saved_ok(self):
        if self._warn is not None:
            self._warn.destroy(); self._warn = None

    def _on_seg(self, v):
        self._only = v.startswith("Chỉ")
        self._paint()

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        shown = 0
        for i, d in enumerate(self._row["detail"]):
            ok = ex.detail_ok(d)
            if self._only and ok:
                continue
            shown += 1
            card = ctk.CTkFrame(self._list, border_width=1, border_color=OK_FG if ok else BAD_FG)
            card.pack(fill="x", pady=5, padx=2)
            _label(card, ("✔ Đúng" if ok else "✘ Sai") + f"   ·   Câu {i + 1}" + (f"   ·   {ex.level_name(d['d'])}" if ex.level(d.get("d")) else ""), text_color=OK_FG if ok else BAD_FG,
                   font=ctk.CTkFont(weight="bold")).pack(fill="x", padx=10, pady=(8, 0))
            _label(card, d["q"], wraplength=640, font=ctk.CTkFont(size=15)).pack(fill="x", padx=10, pady=(2, 4))
            for k, o in enumerate(d["o"]):
                right, pick = k in d["c"], k in d["a"]
                tag = ("✔ đúng" if pick else "đáp án đúng") if right else ("✘ bạn chọn" if pick else "")
                color = OK_FG if right else BAD_FG if pick else None
                _label(card, f"{'●' if pick else '○'}  {o}" + (f"      [{tag}]" if tag else ""), wraplength=640,
                       **({"text_color": color} if color else {})).pack(fill="x", padx=20, pady=1)
            if not d["a"]:
                _label(card, "Bạn chưa trả lời câu này.", text_color=MUTED).pack(fill="x", padx=10)
            if d.get("e"):
                _label(card, "Giải thích: " + d["e"], wraplength=640, text_color=MUTED).pack(fill="x", padx=10, pady=(4, 0))
            ctk.CTkFrame(card, height=6, fg_color="transparent").pack()
        if not shown:
            _label(self._list, "Không có câu sai nào 🎉", anchor="center").pack(fill="x", pady=20)


# ═══ LÀM BÀI ═════════════════════════════════════════════════════════════════
class ExamRunner(ctk.CTkToplevel):
    def __init__(self, master, api, exam, questions, on_done=None, on_again=None):
        super().__init__(master)
        self.title(exam["title"])
        self.geometry("760x680")
        self.transient(master)
        self._api, self._exam, self._on_done, self._on_again = api, exam, on_done, on_again
        self.items = ex.build_run(exam, questions)
        self.show_count = bool(exam.get("show_count", True))
        self.answers = [[] for _ in self.items]
        self.i = 0
        self.limit = exam.get("time_limit_min") or None
        self.started = time.time()
        self.deadline = self.started + self.limit * 60 if self.limit else None
        self.finished, self._after = False, None
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._body = ctk.CTkFrame(self, fg_color="transparent"); self._body.pack(fill="both", expand=True)
        self._build()
        self._tick()

    # ── khung câu hỏi ──
    def _build(self):
        for w in self._body.winfo_children():
            w.destroy()
        top = ctk.CTkFrame(self._body, fg_color="transparent"); top.pack(fill="x", padx=14, pady=(12, 4))
        self._title_lbl = _label(top, "", text_color=MUTED); self._title_lbl.pack(side="left")
        self._time_lbl = ctk.CTkLabel(top, text="", font=ctk.CTkFont(size=20, weight="bold")); self._time_lbl.pack(side="right")
        self._q_box = ctk.CTkFrame(self._body); self._q_box.pack(fill="x", padx=14, pady=6)
        self._q_hint = _label(self._q_box, "", text_color=MUTED); self._q_hint.pack(fill="x", padx=12, pady=(10, 0))
        self._q_lbl = _label(self._q_box, "", wraplength=680, font=ctk.CTkFont(size=18)); self._q_lbl.pack(fill="x", padx=12, pady=(2, 12))
        self._opts = ctk.CTkFrame(self._body, fg_color="transparent"); self._opts.pack(fill="x", padx=14)
        nav = ctk.CTkFrame(self._body, fg_color="transparent"); nav.pack(fill="x", padx=14, pady=10)
        self._prev = ctk.CTkButton(nav, text="← Câu trước", width=120, command=lambda: self._go(self.i - 1)); self._prev.pack(side="left")
        self._next = ctk.CTkButton(nav, text="Câu sau →", width=120, command=lambda: self._go(self.i + 1)); self._next.pack(side="left", padx=8)
        self._submit_btn = ctk.CTkButton(nav, text="Nộp bài", width=160, command=self._ask_submit); self._submit_btn.pack(side="right")
        self._grid = ctk.CTkFrame(self._body, fg_color="transparent"); self._grid.pack(fill="x", padx=14, pady=4)
        self._paint()

    def _paint(self):
        it, ans = self.items[self.i], self.answers[self.i]
        n = len(self.items)
        self._title_lbl.configure(text=f"{self._exam['title']} · câu {self.i + 1}/{n}")
        mx = ex.max_pick(it, self.show_count)
        hint = ""
        if self.show_count:
            hint = "Chọn 1 đáp án" if len(it["c"]) == 1 else f"Chọn {len(it['c'])} đáp án"
        self._q_hint.configure(text=f"Câu {self.i + 1}" + (f" · {hint}" if hint else "") + (f" · mức {ex.level_name(it['d'])}" if ex.level(it.get("d")) else ""))
        self._q_lbl.configure(text=it["q"])
        for w in self._opts.winfo_children():
            w.destroy()
        for k, o in enumerate(it["o"]):
            sel = k in ans
            mark = ("◉" if sel else "○") if mx == 1 else ("☑" if sel else "☐")
            row = ctk.CTkFrame(self._opts, fg_color=SEL_FG if sel else ("gray88", "gray22"), cursor="hand2")
            row.pack(fill="x", pady=4)
            lbl = _label(row, f"{mark}   {o}", wraplength=680, font=ctk.CTkFont(size=16))
            lbl.pack(fill="x", padx=12, pady=10)
            for w in (row, lbl):
                w.bind("<Button-1>", lambda _e, k=k: self._pick(k))
        if not self.show_count and mx > 1:
            _label(self._opts, "Tối đa 2 lựa chọn — chọn thêm sẽ thay lựa chọn cũ nhất.", text_color=MUTED).pack(fill="x")
        self._prev.configure(state="normal" if self.i > 0 else "disabled")
        self._next.configure(state="normal" if self.i < n - 1 else "disabled")
        done = sum(1 for a in self.answers if a)
        self._submit_btn.configure(text=f"Nộp bài ({done}/{n})")
        for w in self._grid.winfo_children():
            w.destroy()
        for k in range(n):
            b = ctk.CTkButton(self._grid, text=str(k + 1), width=38, height=32,
                              fg_color=("#b9770e", "#e2a93b") if k == self.i else SEL_FG if self.answers[k] else ("gray80", "gray28"),
                              text_color=("white", "#1a1405") if k == self.i else ("black", "white"),
                              hover_color=("gray70", "gray35"), command=lambda k=k: self._go(k))
            b.grid(row=k // 14, column=k % 14, padx=2, pady=2)

    def _pick(self, k):
        if self.finished:
            return
        self.answers[self.i] = ex.toggle(self.answers[self.i], k, ex.max_pick(self.items[self.i], self.show_count))
        self._paint()

    def _go(self, k):
        if self.finished or not (0 <= k < len(self.items)):
            return
        self.i = k
        self._paint()

    # ── đồng hồ ──
    def _tick(self):
        if self.finished or not self.winfo_exists():
            return
        if self.deadline is not None:
            left = max(0, int(self.deadline - time.time() + 0.999))
            self._time_lbl.configure(text=ex.fmt_dur(left), text_color=BAD_FG if left <= 60 else ("black", "white"))
            if left <= 0:
                self._submit(True)
                return
        self._after = self.after(500, self._tick)

    def destroy(self):
        self.finished = True
        if self._after is not None:
            try:
                self.after_cancel(self._after)
            except Exception:
                pass
        super().destroy()

    def _on_close(self):
        if not self.finished and any(self.answers):
            if not messagebox.askyesno("Thoát bài thi", "Thoát ngay? Bài đang làm sẽ KHÔNG được lưu.", parent=self):
                return
        self.destroy()

    # ── nộp bài ──
    def _ask_submit(self):
        blank = sum(1 for a in self.answers if not a)
        msg = f"Còn {blank} câu chưa trả lời. Nộp bài ngay?" if blank else "Nộp bài ngay?"
        if messagebox.askyesno("Nộp bài", msg, parent=self):
            self._submit(False)

    def _submit(self, timed_out):
        if self.finished:
            return
        self.finished = True
        row = Exams.attempt_row(self._exam["id"], self._exam["title"], self.items, self.answers, self.started, time.time(),
                                self.limit, timed_out)
        if self._after is not None:
            try:
                self.after_cancel(self._after)
            except Exception:
                pass
        for w in self._body.winfo_children():
            w.destroy()
        _label(self._body, "Đang lưu kết quả…", anchor="center").pack(expand=True)
        self._row = row
        _bg(self, lambda: self._api().add_attempt(row), lambda _r: self._show(True), fail=lambda _m: self._show(False))

    def _retry_save(self, ok_cb):
        _bg(self, lambda: self._api().add_attempt(self._row), lambda _r: (ok_cb(), self._notify()),
            fail=lambda m: messagebox.showerror("Phòng thi thử", m, parent=self))

    def _notify(self):
        if self._on_done:
            self._on_done()

    def _show(self, saved):
        for w in self._body.winfo_children():
            w.destroy()

        def again():
            cb = self._on_again
            self.destroy()
            if cb:
                cb()
        view = ResultView(self._body, self._row, saved=saved, on_again=again if self._on_again else None,
                          on_close=self.destroy, on_retry_save=self._retry_save)
        view.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        if saved:
            self._notify()


# ═══ HỘP THOẠI PHỤ: chọn câu từ ngân hàng, nhập số câu theo mức, chọn mức khi thi ══════
class BankPicker(ctk.CTkToplevel):
    """Chọn câu từ ngân hàng (lọc theo mức, tìm kiếm) để sao chép vào đề đang soạn."""
    def __init__(self, master, bank, existing_keys, on_add):
        super().__init__(master)
        self.title("Chọn từ ngân hàng")
        self.geometry("720x620")
        self.transient(master)
        self._bank, self._have, self._on_add = bank, existing_keys, on_add
        self._vars = {}
        top = ctk.CTkFrame(self, fg_color="transparent"); top.pack(fill="x", padx=12, pady=(12, 4))
        self._q = ctk.CTkEntry(top, placeholder_text="Tìm trong câu hỏi / lựa chọn"); self._q.pack(side="left", fill="x", expand=True)
        self._q.bind("<KeyRelease>", lambda _e: self._paint())
        self._lv = ctk.CTkOptionMenu(top, values=["Mọi mức"] + LV_NAMES + ["Chưa gán"], command=lambda _v: self._paint(), width=130)
        self._lv.pack(side="left", padx=8)
        tags = [t for t, _n in ex.all_tags(bank)]
        self._tag = ctk.CTkOptionMenu(top, values=[ALL_TAGS] + tags, command=lambda _v: self._paint(), width=130)
        if tags:
            self._tag.pack(side="left")
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=4)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=12, pady=8)
        self._count = _label(bar, "", text_color=MUTED); self._count.pack(side="left")
        ctk.CTkButton(bar, text="Thêm vào đề", command=self._ok).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
        ctk.CTkButton(bar, text="Chọn các câu đang hiện", width=170, fg_color="gray50", command=self._all).pack(side="right")
        self._paint()

    def _shown(self):
        want = self._lv.get()
        tag = self._tag.get()
        text = self._q.get().strip().lower()
        out = []
        for q in self._bank:
            lv = ex.level(q.get("difficulty")) or 0
            if want != "Mọi mức" and ex.level_name(lv or None) != want:
                continue
            if tag != ALL_TAGS and not ex.has_tag(q, tag):
                continue
            if text and text not in (q["question"] + " " + " ".join(q["options"])).lower():
                continue
            out.append(q)
        return out

    def _paint(self):
        for w in self._list.winfo_children():
            w.destroy()
        for q in self._shown():
            var = self._vars.setdefault(q["id"], ctk.BooleanVar(value=False))
            r = ctk.CTkFrame(self._list); r.pack(fill="x", pady=2)
            ctk.CTkCheckBox(r, text="", width=28, variable=var, command=self._upd).pack(side="left", padx=6, pady=8)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True)
            lv = ex.level(q.get("difficulty"))
            _label(box, q["question"][:110] + ("…" if len(q["question"]) > 110 else ""), wraplength=520, font=ctk.CTkFont(weight="bold")).pack(fill="x")
            sub = f"{len(q['options'])} lựa chọn · đáp án đúng: " + " / ".join(q["options"][i] for i in q["correct"])
            if ex.q_key(q) in self._have:
                sub += " · đã có trong đề"
            if ex.tags_of(q):
                sub += " · " + _tags_text(q)
            _label(box, sub, text_color=MUTED, wraplength=520).pack(fill="x")
            if lv:
                ctk.CTkLabel(r, text=ex.level_name(lv), text_color=LEVEL_FG[lv], width=80).pack(side="right", padx=8)
        self._upd()

    def _upd(self):
        self._count.configure(text=f"Đã chọn {sum(1 for v in self._vars.values() if v.get())} câu")

    def _all(self):
        for q in self._shown():
            self._vars.setdefault(q["id"], ctk.BooleanVar(value=False)).set(True)
        self._paint()

    def _ok(self):
        picked = [q for q in self._bank if self._vars.get(q["id"]) is not None and self._vars[q["id"]].get()]
        if not picked:
            return messagebox.showinfo("Chọn từ ngân hàng", "Hãy chọn ít nhất 1 câu.", parent=self)
        self.destroy()
        self._on_add(picked)


class CountsDialog(ctk.CTkToplevel):
    """Nhập số câu cần bốc ở mỗi mức (và tùy chọn thời gian khi thi ngẫu nhiên)."""
    def __init__(self, master, title, avail, max_total, ok_text, on_ok, with_minutes=False, pool=None):
        """on_ok(counts, minutes, tag): tag = nhãn đã chọn để lọc (None = mọi nhãn). pool: các câu để tính số câu có sẵn theo nhãn."""
        super().__init__(master)
        self.title(title)
        self._pool = pool
        tags = [t for t, _n in ex.all_tags(pool)] if pool else []
        self.geometry("420x" + str((440 if with_minutes else 380) + (44 if tags else 0)))
        self.transient(master)
        self._avail, self._max, self._on_ok, self._tagsel = avail, max_total, on_ok, None
        _label(self, title, font=ctk.CTkFont(size=16, weight="bold")).pack(fill="x", padx=16, pady=(14, 4))
        _label(self, "Chọn số câu ở mỗi mức. Câu chưa gán mức không được bốc.", text_color=MUTED, wraplength=380).pack(fill="x", padx=16)
        if tags:
            tr = ctk.CTkFrame(self, fg_color="transparent"); tr.pack(fill="x", padx=16, pady=(8, 2))
            _label(tr, "Chỉ lấy câu có nhãn:").pack(side="left")
            ctk.CTkOptionMenu(tr, values=[ALL_TAGS] + tags, width=160, command=self._on_tag).pack(side="left", padx=8)
        self._ent, self._have = {}, {}
        for v, name in ex.LEVELS:
            r = ctk.CTkFrame(self, fg_color="transparent"); r.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(r, text=name, text_color=LEVEL_FG[v], width=100, anchor="w", font=ctk.CTkFont(weight="bold")).pack(side="left")
            e = ctk.CTkEntry(r, width=70); e.insert(0, "0"); e.pack(side="left")
            if not avail.get(v):
                e.configure(state="disabled")
            self._have[v] = _label(r, f"  có {avail.get(v, 0)} câu", text_color=MUTED); self._have[v].pack(side="left")
            self._ent[v] = e
        self._min = None
        if with_minutes:
            r = ctk.CTkFrame(self, fg_color="transparent"); r.pack(fill="x", padx=16, pady=(8, 0))
            _label(r, "Thời gian (phút, trống = không giới hạn):").pack(side="left")
            self._min = ctk.CTkEntry(r, width=60); self._min.pack(side="left", padx=6)
        self._msg = _label(self, "", text_color=BAD_FG); self._msg.pack(fill="x", padx=16, pady=(8, 0))
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=12)
        ctk.CTkButton(bar, text=ok_text, command=self._ok).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)

    def _on_tag(self, value):
        """Đổi nhãn lọc → cập nhật số câu có sẵn ở từng mức."""
        self._tagsel = None if value == ALL_TAGS else value
        self._avail = ex.level_counts(ex.filter_tag(self._pool, self._tagsel))
        for v, e in self._ent.items():
            n = self._avail.get(v, 0)
            self._have[v].configure(text=f"  có {n} câu")
            e.configure(state="normal")
            if not n:
                e.delete(0, "end"); e.insert(0, "0"); e.configure(state="disabled")

    def _counts(self):
        out = {}
        for v, e in self._ent.items():
            try:
                n = int(float(e.get().strip() or 0))
            except ValueError:
                n = 0
            out[v] = max(0, min(self._avail.get(v, 0), n))
        return out

    def _ok(self):
        counts = self._counts()
        total = sum(counts.values())
        if not total:
            return self._msg.configure(text="Hãy nhập số câu lớn hơn 0 cho ít nhất một mức.")
        if total > self._max:
            return self._msg.configure(text=f"Tối đa {self._max} câu (đang chọn {total}).")
        minutes = None
        if self._min is not None and self._min.get().strip():
            try:
                f = float(self._min.get().strip())
                minutes = int(f)
                ok = f == minutes and 1 <= minutes <= ex.EX_MAX["minutes"]
            except ValueError:
                ok = False
            if not ok:
                return self._msg.configure(text=f"Thời gian là số phút từ 1 đến {ex.EX_MAX['minutes']}.")
        self.destroy()
        self._on_ok(counts, minutes, self._tagsel)


class StartDialog(ctk.CTkToplevel):
    """Xác nhận bắt đầu thi; nếu đề có nhiều mức thì cho chọn chỉ thi một vài mức."""
    def __init__(self, master, exam, questions, on_start):
        super().__init__(master)
        self.title("Bắt đầu thi")
        self.geometry("460x470")
        self.transient(master)
        self._exam, self._qs, self._on_start = exam, questions, on_start
        cnt = ex.level_counts(questions)
        self._present = [v for v in (1, 2, 3, 4, 0) if cnt[v]]
        _label(self, exam["title"], font=ctk.CTkFont(size=16, weight="bold"), wraplength=420).pack(fill="x", padx=16, pady=(14, 2))
        lv = ex.exam_level(exam, [q.get("difficulty") for q in questions])
        if lv:
            ctk.CTkLabel(self, text=f"Mức độ: {ex.level_name(lv)}", text_color=LEVEL_FG[lv], anchor="w").pack(fill="x", padx=16)
        if exam.get("description"):
            _label(self, exam["description"], text_color=MUTED, wraplength=420).pack(fill="x", padx=16, pady=(4, 0))
        self._vars = {}
        if len(self._present) > 1 and any(v for v in self._present):
            _label(self, "Chỉ thi các câu thuộc mức:", text_color=MUTED).pack(fill="x", padx=16, pady=(10, 2))
            for v in self._present:
                var = ctk.BooleanVar(value=True); self._vars[v] = var
                ctk.CTkCheckBox(self, text=f"{ex.level_name(v or None) if v else 'Chưa gán'} ({cnt[v]})", variable=var, command=self._upd).pack(anchor="w", padx=24, pady=2)
        self._info = _label(self, "", wraplength=420); self._info.pack(fill="x", padx=16, pady=(10, 2))
        notes = ["Một câu có thể có 1 hoặc 2 đáp án đúng; phải chọn đủ và đúng mới được điểm.",
                 "Được quay lại sửa đáp án; đúng/sai chỉ hiện sau khi nộp bài."]
        if exam.get("time_limit_min"):
            notes.append("Hết giờ bài sẽ tự nộp.")
        _label(self, "\n".join("• " + n for n in notes), text_color=MUTED, wraplength=420).pack(fill="x", padx=16)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=14, side="bottom")
        self._go = ctk.CTkButton(bar, text="Bắt đầu", command=self._ok); self._go.pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
        self._upd()

    def _chosen(self):
        return {v for v, var in self._vars.items() if var.get()} if self._vars else set(self._present)

    def _upd(self):
        n = len(ex.filter_levels(self._qs, self._chosen()))
        self._info.configure(text=f"{n} câu · {ex.limit_text(self._exam.get('time_limit_min'))}")
        self._go.configure(state="normal" if n else "disabled")

    def _ok(self):
        pick = self._chosen()
        sub = ex.filter_levels(self._qs, pick)
        if not sub:
            return
        exam = dict(self._exam)
        if len(sub) != len(self._qs):
            names = " + ".join(ex.level_name(v) if v else "Chưa gán" for v in sorted(pick, key=lambda x: x or 9))
            exam["title"] = f"{self._exam['title']} · {names}"[:ex.EX_MAX["title"]]
        self.destroy()
        self._on_start(exam, sub)


# ═══ SOẠN ĐỀ / SOẠN CÂU NGÂN HÀNG ════════════════════════════════════════════
class ExamEditor(ctk.CTkToplevel):
    """Trình soạn dùng cho 2 chế độ: đề thi, và câu trong ngân hàng (ed['bank'] = True; câu sửa có 'bank_id')."""
    def __init__(self, master, api, ed, on_saved=None):
        super().__init__(master)
        self.bank_mode = bool(ed.get("bank"))
        self.fixed_one = self.bank_mode and len(ed["questions"]) == 1 and bool(ed["questions"][0].get("bank_id"))
        self.title(("Sửa câu hỏi" if self.fixed_one else "Thêm câu vào ngân hàng") if self.bank_mode else ("Sửa đề thi" if ed.get("id") else "Đề thi mới"))
        self.geometry("800x780")
        self.transient(master)
        self._api, self.ed, self._on_saved, self._busy = api, ed, on_saved, False
        self._w = []                                           # widget của từng câu
        self._bank = None
        if not self.bank_mode:
            f = ctk.CTkFrame(self, fg_color="transparent"); f.pack(fill="x", padx=14, pady=(12, 4))
            _label(f, "Tên đề").pack(fill="x")
            self._title = ctk.CTkEntry(f); self._title.pack(fill="x"); self._title.insert(0, ed.get("title", ""))
            _label(f, "Mô tả (không bắt buộc)").pack(fill="x", pady=(6, 0))
            self._desc = ctk.CTkTextbox(f, height=52); self._desc.pack(fill="x"); self._desc.insert("1.0", ed.get("description", ""))
            row = ctk.CTkFrame(f, fg_color="transparent"); row.pack(fill="x", pady=(6, 0))
            _label(row, "Thời gian làm bài (phút, để trống = không giới hạn):").pack(side="left")
            self._min = ctk.CTkEntry(row, width=70); self._min.pack(side="left", padx=8)
            if ed.get("time_limit_min") not in (None, ""):
                self._min.insert(0, str(ed["time_limit_min"]))
            row2 = ctk.CTkFrame(f, fg_color="transparent"); row2.pack(fill="x", pady=(6, 0))
            _label(row2, "Mức độ của đề:").pack(side="left")
            self._lv_var = ctk.StringVar(value=ex.level_name(ed.get("difficulty")) if ex.level(ed.get("difficulty")) else AUTO_LV)
            ctk.CTkOptionMenu(row2, values=[AUTO_LV] + LV_NAMES, variable=self._lv_var, width=170, command=lambda _v: self._refresh_auto()).pack(side="left", padx=8)
            self._auto = _label(row2, "", text_color=MUTED); self._auto.pack(side="left")
            sw = ctk.CTkFrame(f, fg_color="transparent"); sw.pack(fill="x", pady=(6, 0))
            self._v_count = ctk.BooleanVar(value=bool(ed.get("show_count", True)))
            self._v_sq = ctk.BooleanVar(value=bool(ed.get("shuffle_questions")))
            self._v_so = ctk.BooleanVar(value=bool(ed.get("shuffle_options")))
            ctk.CTkCheckBox(sw, text="Hiện “Chọn 1 / Chọn 2”", variable=self._v_count).pack(side="left", padx=(0, 14))
            ctk.CTkCheckBox(sw, text="Trộn câu hỏi", variable=self._v_sq).pack(side="left", padx=(0, 14))
            ctk.CTkCheckBox(sw, text="Trộn lựa chọn", variable=self._v_so).pack(side="left")
            row3 = ctk.CTkFrame(f, fg_color="transparent"); row3.pack(fill="x", pady=(8, 0))
            ctk.CTkButton(row3, text="+ Thêm từ ngân hàng", command=self._pick_bank).pack(side="left")
            ctk.CTkButton(row3, text="🎲 Bốc ngẫu nhiên theo mức", command=self._draw).pack(side="left", padx=8)
        self._msg = _label(self, "", text_color=BAD_FG); self._msg.pack(fill="x", padx=14)
        self._qs = ctk.CTkScrollableFrame(self); self._qs.pack(fill="both", expand=True, padx=12, pady=4)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=12, pady=8)
        if not self.fixed_one:
            ctk.CTkButton(bar, text="+ Thêm câu hỏi", command=self._add_q).pack(side="left")
        if not self.bank_mode:
            ctk.CTkButton(bar, text="▤ Lưu cả đề vào ngân hàng", fg_color="gray50", command=lambda: self._to_bank(None)).pack(side="left", padx=8)
        self._save_btn = ctk.CTkButton(bar, text="Lưu" if self.bank_mode else "Lưu đề", width=100, command=self._save); self._save_btn.pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
        self._rebuild()

    # ── đọc widget → dữ liệu (gọi trước mọi thao tác đổi cấu trúc và trước khi lưu) ──
    def _collect(self):
        e = self.ed
        if not self.bank_mode:
            e["title"] = self._title.get()
            e["description"] = self._desc.get("1.0", "end-1c")
            e["time_limit_min"] = self._min.get()
            e["difficulty"] = _label_lv(self._lv_var.get())
            e["show_count"], e["shuffle_questions"], e["shuffle_options"] = self._v_count.get(), self._v_sq.get(), self._v_so.get()
        for q, w in zip(e["questions"], self._w):
            q["question"] = w["q"].get("1.0", "end-1c")
            q["explanation"] = w["ex"].get("1.0", "end-1c")
            q["options"] = [o.get() for o in w["opts"]]
            q["difficulty"] = _label_lv(w["lv"].get())
            if w.get("tags") is not None:
                q["tags"] = ex.parse_tags(w["tags"].get())

    def _refresh_auto(self):
        if self.bank_mode:
            return
        a = ex.auto_level([_label_lv(w["lv"].get()) for w in self._w])
        self._auto.configure(text=f"Đang tự tính: {ex.level_name(a) if a else 'chưa có mức'}")

    def _rebuild(self):
        for c in self._qs.winfo_children():
            c.destroy()
        self._w = []
        qs = self.ed["questions"]
        for qi, q in enumerate(qs):
            card = ctk.CTkFrame(self._qs, border_width=1); card.pack(fill="x", pady=6, padx=2)
            head = ctk.CTkFrame(card, fg_color="transparent"); head.pack(fill="x", padx=10, pady=(8, 0))
            _label(head, ("Câu hỏi" if self.fixed_one else f"Câu {qi + 1}"), font=ctk.CTkFont(weight="bold")).pack(side="left")
            if not self.fixed_one:
                for txt, cmd, on in (("✕", lambda i=qi: self._q_del(i), True), ("⧉", lambda i=qi: self._q_dup(i), len(qs) < ex.EX_MAX["questions"]),
                                     ("↓", lambda i=qi: self._q_move(i, 1), qi < len(qs) - 1), ("↑", lambda i=qi: self._q_move(i, -1), qi > 0)):
                    ctk.CTkButton(head, text=txt, width=32, height=28, fg_color="gray50", state="normal" if on else "disabled",
                                  command=cmd).pack(side="right", padx=2)
            lvrow = ctk.CTkFrame(card, fg_color="transparent"); lvrow.pack(fill="x", padx=10, pady=(6, 0))
            _label(lvrow, "Mức độ:").pack(side="left")
            lvvar = ctk.StringVar(value=_lv_label(q.get("difficulty")))
            ctk.CTkOptionMenu(lvrow, values=[NO_LV] + LV_NAMES, variable=lvvar, width=150, command=lambda _v: self._refresh_auto()).pack(side="left", padx=8)
            tagent = None
            if self.bank_mode:
                trow = ctk.CTkFrame(card, fg_color="transparent"); trow.pack(fill="x", padx=10, pady=(4, 0))
                _label(trow, "Nhãn:").pack(side="left")
                tagent = ctk.CTkEntry(trow, placeholder_text="vd. ngữ pháp; N3  (cách nhau bằng dấu chấm phẩy, tối đa 10 nhãn)")
                tagent.pack(side="left", fill="x", expand=True, padx=8)
                if ex.tags_of(q):
                    tagent.insert(0, "; ".join(ex.tags_of(q)))
            qbox = ctk.CTkTextbox(card, height=56); qbox.pack(fill="x", padx=10, pady=6); qbox.insert("1.0", q["question"])
            _label(card, "Lựa chọn — tick ô vuông cho đáp án đúng (1–2 đáp án)", text_color=MUTED).pack(fill="x", padx=10)
            opts, ticks = [], []
            for oi, o in enumerate(q["options"]):
                r = ctk.CTkFrame(card, fg_color="transparent"); r.pack(fill="x", padx=10, pady=2)
                var = ctk.BooleanVar(value=oi in q["correct"]); ticks.append(var)
                ctk.CTkCheckBox(r, text="", width=28, variable=var, command=lambda a=qi, b=oi: self._tick(a, b)).pack(side="left")
                _label(r, "ABCD"[oi], width=18).pack(side="left")
                ent = ctk.CTkEntry(r); ent.pack(side="left", fill="x", expand=True, padx=4); ent.insert(0, o); opts.append(ent)
                if len(q["options"]) > 2:
                    ctk.CTkButton(r, text="✕", width=30, height=28, fg_color="gray50", command=lambda a=qi, b=oi: self._opt_del(a, b)).pack(side="left")
            if len(q["options"]) < 4:
                ctk.CTkButton(card, text="+ Thêm lựa chọn", width=130, fg_color="gray50", command=lambda a=qi: self._opt_add(a)).pack(anchor="w", padx=10, pady=4)
            _label(card, "Giải thích (không bắt buộc) — hiện sau khi nộp bài", text_color=MUTED).pack(fill="x", padx=10)
            exbox = ctk.CTkTextbox(card, height=44); exbox.pack(fill="x", padx=10, pady=(2, 6)); exbox.insert("1.0", q.get("explanation", ""))
            if not self.bank_mode:
                ctk.CTkButton(card, text="▤ Lưu câu này vào ngân hàng", width=210, fg_color="gray50",
                              command=lambda i=qi: self._to_bank(i)).pack(anchor="w", padx=10, pady=(0, 10))
            else:
                ctk.CTkFrame(card, height=6, fg_color="transparent").pack()
            self._w.append({"q": qbox, "opts": opts, "ticks": ticks, "ex": exbox, "card": card, "lv": lvvar, "tags": tagent})
        self._refresh_auto()

    def _say(self, text):
        self._msg.configure(text=text)

    # ── thao tác cấu trúc ──
    def _tick(self, qi, oi):
        """Giữ đúng luật: 1–2 đáp án đúng và luôn còn ≥ 1 lựa chọn sai."""
        q, var = self.ed["questions"][qi], self._w[qi]["ticks"][oi]
        if var.get():
            if len(q["correct"]) >= 2:
                var.set(False); return self._say("Mỗi câu tối đa 2 đáp án đúng")
            if len(q["correct"]) + 1 >= len(q["options"]):
                var.set(False); return self._say("Phải có ít nhất 1 lựa chọn sai")
            q["correct"] = sorted(q["correct"] + [oi])
        else:
            q["correct"] = [i for i in q["correct"] if i != oi]
        self._say("")

    def _add_q(self):
        self._collect()
        if len(self.ed["questions"]) >= ex.EX_MAX["questions"]:
            return self._say(f"Mỗi đề tối đa {ex.EX_MAX['questions']} câu")
        self.ed["questions"].append(ex.blank_question())
        self._rebuild()
        self.after(50, lambda: self._qs._parent_canvas.yview_moveto(1.0))

    def _q_del(self, i):
        self._collect()
        if len(self.ed["questions"]) == 1:
            return self._say("Cần ít nhất 1 câu")
        del self.ed["questions"][i]
        self._rebuild()

    def _q_dup(self, i):
        self._collect()
        qs = self.ed["questions"]
        if len(qs) >= ex.EX_MAX["questions"]:
            return
        qs.insert(i + 1, ex.copy_q(qs[i]))
        self._rebuild()

    def _q_move(self, i, d):
        self._collect()
        qs = self.ed["questions"]
        if 0 <= i + d < len(qs):
            qs[i], qs[i + d] = qs[i + d], qs[i]
            self._rebuild()

    def _opt_add(self, qi):
        self._collect()
        q = self.ed["questions"][qi]
        if len(q["options"]) < 4:
            q["options"].append("")
            self._rebuild()

    def _opt_del(self, qi, oi):
        self._collect()
        q = self.ed["questions"][qi]
        del q["options"][oi]
        q["correct"] = [i - 1 if i > oi else i for i in q["correct"] if i != oi]
        while len(q["correct"]) >= len(q["options"]):
            q["correct"].pop()
        self._rebuild()

    # ── ngân hàng câu hỏi ──
    @staticmethod
    def _is_blank(q):
        return not str(q["question"]).strip() and all(not str(o).strip() for o in q["options"])

    def _with_bank(self, then):
        if self._bank is not None:
            return then(self._bank)

        def done(rows):
            self._bank = rows
            then(rows)
        _bg(self, lambda: self._api().list_bank(), done)

    def _add_questions(self, picked):
        """Ghép câu (bản sao) vào đề; bỏ câu trống chưa nhập gì."""
        self._collect()
        qs = [q for q in self.ed["questions"] if not self._is_blank(q)]
        room = ex.EX_MAX["questions"] - len(qs)
        if len(picked) > room:
            self._say(f"Đề chỉ nhận thêm {room} câu (tối đa {ex.EX_MAX['questions']})")
            picked = picked[:max(0, room)]
        self.ed["questions"] = qs + [ex.copy_q(q) for q in picked]
        if not self.ed["questions"]:
            self.ed["questions"] = [ex.blank_question()]
        self._rebuild()

    def _existing(self):
        self._collect()
        return [q for q in self.ed["questions"] if not self._is_blank(q)]

    def _pick_bank(self):
        have = {ex.q_key(q) for q in self._existing()}

        def show(bank):
            if not bank:
                return messagebox.showinfo("Ngân hàng", "Ngân hàng còn trống — hãy lưu câu vào ngân hàng trước.", parent=self)
            BankPicker(self, bank, have, self._add_questions)
        self._with_bank(show)

    def _draw(self):
        existing = self._existing()
        room = ex.EX_MAX["questions"] - len(existing)
        if room <= 0:
            return self._say(f"Đề đã đủ {ex.EX_MAX['questions']} câu")
        have = {ex.q_key(q) for q in existing}

        def show(bank):
            pool = [q for q in bank if ex.q_key(q) not in have]
            avail = ex.level_counts(pool)
            if not any(avail[v] for v in (1, 2, 3, 4)):
                return messagebox.showinfo("Bốc ngẫu nhiên", "Ngân hàng chưa có câu nào gán mức (hoặc đã dùng hết trong đề).", parent=self)
            CountsDialog(self, "Bốc ngẫu nhiên theo mức", avail, room, "Bốc",
                         lambda counts, _m, tag: self._add_questions(ex.draw(ex.filter_tag(pool, tag), counts)[0]), pool=pool)
        self._with_bank(show)

    def _to_bank(self, only):
        """Lưu một câu (hoặc cả đề) vào ngân hàng; bỏ qua câu chưa hợp lệ và câu đã có."""
        self._collect()
        src = self.ed["questions"] if only is None else [self.ed["questions"][only]]
        rows, bad = [], 0
        for q in src:
            n = ex.normalize(q)
            if ex.validate_question(n):
                bad += 1
            else:
                row = {k: n[k] for k in ("question", "options", "correct", "explanation", "difficulty")}
                if ex.tags_of(q):
                    row["tags"] = ex.tags_of(q)
                rows.append(row)
        if not rows:
            return self._say("Câu chưa hợp lệ — hãy hoàn chỉnh câu trước khi lưu vào ngân hàng." if bad else "Không có câu nào để lưu.")

        def work():
            api = self._api()
            bank = api.list_bank()
            keys = {ex.q_key(b) for b in bank}
            fresh = []
            for r in rows:
                k = ex.q_key(r)
                if k not in keys:
                    keys.add(k); fresh.append(r)
            if len(bank) + len(fresh) > ex.EX_MAX["bank"]:
                raise CloudSyncError(f"Ngân hàng tối đa {ex.EX_MAX['bank']} câu, hãy xóa bớt.")
            if fresh:
                api.bank_add(fresh)
            return len(fresh), len(rows) - len(fresh)

        def done(res):
            self._bank = None
            nf, dup = res
            msg = f"Đã lưu {nf} câu vào ngân hàng." if nf else "Các câu này đã có trong ngân hàng."
            if dup and nf:
                msg += f" Bỏ qua {dup} câu đã có."
            if bad:
                msg += f" {bad} câu chưa hợp lệ nên bỏ qua."
            messagebox.showinfo("Ngân hàng câu hỏi", msg, parent=self)
        _bg(self, work, done)

    # ── lưu ──
    def _save(self):
        if self._busy:
            return
        self._collect()
        if self.bank_mode:
            return self._save_bank()
        err, at, payload = ex.validate(self.ed)
        if err:
            self._say(err)
            if at >= 0:
                messagebox.showwarning("Đề chưa hợp lệ", err, parent=self)
            return
        self._say("")
        self._busy = True
        self._save_btn.configure(state="disabled", text="Đang lưu…")

        def fail(m):
            self._busy = False
            self._save_btn.configure(state="normal", text="Lưu đề")
            messagebox.showerror("Lưu đề", m, parent=self)

        def done(_id):
            if self._on_saved:
                self._on_saved()
            self.destroy()
        _bg(self, lambda: self._api().save(payload), done, fail=fail)

    def _save_bank(self):
        rows = []
        for i, q in enumerate(self.ed["questions"]):
            n = ex.normalize(q)
            e = ex.validate_question(n)
            if e:
                self._say(f"Câu {i + 1}: {e}")
                return messagebox.showwarning("Câu chưa hợp lệ", f"Câu {i + 1}: {e}", parent=self)
            tg = ex.parse_tags(q.get("tags") or [])
            te = ex.validate_tags(tg)
            if te:
                self._say(f"Câu {i + 1}: nhãn: {te}")
                return messagebox.showwarning("Câu chưa hợp lệ", f"Câu {i + 1}: nhãn: {te}", parent=self)
            row = {k: n[k] for k in ("question", "options", "correct", "explanation", "difficulty")}
            if tg or q.get("tags0"):                       # câu mới không nhãn thì không gửi cột tags (tương thích máy chủ cũ)
                row["tags"] = tg
            rows.append((q.get("bank_id"), row))
        self._say("")
        self._busy = True
        self._save_btn.configure(state="disabled", text="Đang lưu…")

        def work():
            api = self._api()
            for bid, r in rows:
                if bid:
                    api.bank_update(bid, r)
            fresh = [r for bid, r in rows if not bid]
            if fresh:
                api.bank_add(fresh)

        def fail(m):
            self._busy = False
            self._save_btn.configure(state="normal", text="Lưu")
            messagebox.showerror("Ngân hàng câu hỏi", m, parent=self)

        def done(_r):
            if self._on_saved:
                self._on_saved()
            self.destroy()
        _bg(self, work, done, fail=fail)


# ═══ HỘP THOẠI: gắn nhãn hàng loạt, chia sẻ, nhận đề, nhập file ═══════════════
class TagDialog(ctk.CTkToplevel):
    """Gắn / gỡ nhãn hàng loạt cho các câu đã chọn: nhập nhãn cần thêm + tick nhãn đang có để gỡ."""
    def __init__(self, master, qs, on_apply):
        super().__init__(master)
        self.title("Gắn nhãn")
        self.geometry("460x460")
        self.transient(master)
        self._on_apply = on_apply
        _label(self, f"Gắn nhãn cho {len(qs)} câu", font=ctk.CTkFont(size=16, weight="bold")).pack(fill="x", padx=16, pady=(14, 4))
        _label(self, "Thêm nhãn (cách nhau bằng dấu phẩy hoặc chấm phẩy)").pack(fill="x", padx=16)
        self._add = ctk.CTkEntry(self, placeholder_text="vd. ngữ pháp, N3"); self._add.pack(fill="x", padx=16, pady=4)
        present = ex.all_tags(qs)
        self._drop = {}
        if present:
            _label(self, "Gỡ nhãn đang có (tick để gỡ):", text_color=MUTED).pack(fill="x", padx=16, pady=(10, 2))
            box = ctk.CTkScrollableFrame(self, height=170); box.pack(fill="both", expand=True, padx=16)
            for t, n in present:
                var = ctk.BooleanVar(value=False); self._drop[t] = var
                ctk.CTkCheckBox(box, text=f"{t} ({n})", variable=var).pack(anchor="w", pady=2)
        self._msg = _label(self, "", text_color=BAD_FG); self._msg.pack(fill="x", padx=16, pady=(6, 0))
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=12, side="bottom")
        ctk.CTkButton(bar, text="Áp dụng", command=self._ok).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)

    def _ok(self):
        add = ex.parse_tags(self._add.get())
        err = ex.validate_tags(add)
        if err:
            return self._msg.configure(text="Nhãn: " + err)
        drop = [t for t, v in self._drop.items() if v.get()]
        if not add and not drop:
            return self._msg.configure(text="Hãy nhập nhãn cần thêm hoặc tick nhãn cần gỡ.")
        self.destroy()
        self._on_apply(add, drop)


class ShareDialog(ctk.CTkToplevel):
    """Link công khai của một đề: tạo / sao chép / thu hồi. Link = địa chỉ web của ứng dụng + ?thi=<mã>."""
    def __init__(self, master, api, exam, token, on_change):
        super().__init__(master)
        self.title("Chia sẻ đề")
        self.geometry("560x400")
        self.transient(master)
        self._api, self._exam, self._tok, self._on_change, self._busy = api, exam, token, on_change, False
        self._body = ctk.CTkFrame(self, fg_color="transparent"); self._body.pack(fill="both", expand=True, padx=16, pady=12)
        self._paint()

    def _link(self):
        return ex.share_link(settings.get("web_url", ""), self._tok)

    def _paint(self):
        for w in self._body.winfo_children():
            w.destroy()
        b = self._body
        if not self._tok:
            _label(b, f"Chia sẻ “{self._exam['title']}”", font=ctk.CTkFont(size=16, weight="bold"), wraplength=520).pack(fill="x")
            _label(b, "Tạo một link công khai: AI CÓ LINK đều làm được đề này mà không cần tài khoản. Nội dung luôn là bản mới nhất của đề. "
                      "Kết quả của người làm không gửi về cho bạn. Bạn có thể thu hồi link bất cứ lúc nào.", text_color=MUTED, wraplength=520).pack(fill="x", pady=8)
            self._msg = _label(b, "", text_color=BAD_FG, wraplength=520); self._msg.pack(fill="x")
            bar = ctk.CTkFrame(b, fg_color="transparent"); bar.pack(fill="x", side="bottom")
            self._make = ctk.CTkButton(bar, text="Tạo link", command=self._create); self._make.pack(side="right")
            ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
            return
        _label(b, f"Link chia sẻ “{self._exam['title']}”", font=ctk.CTkFont(size=16, weight="bold"), wraplength=520).pack(fill="x")
        _label(b, "Địa chỉ web của ứng dụng (để ghép thành link đầy đủ; nhập một lần, được ghi nhớ):", text_color=MUTED, wraplength=520).pack(fill="x", pady=(10, 2))
        self._web = ctk.CTkEntry(b, placeholder_text="vd. https://tên.github.io/japanese-dictionary-pdk-web/")
        self._web.pack(fill="x")
        self._web.insert(0, settings.get("web_url", "") or "")
        self._web.bind("<KeyRelease>", lambda _e: self._show_link())
        _label(b, "Link / mã chia sẻ:", text_color=MUTED).pack(fill="x", pady=(10, 2))
        self._out = ctk.CTkEntry(b); self._out.pack(fill="x")
        self._note = _label(b, "", text_color=MUTED, wraplength=520); self._note.pack(fill="x", pady=(8, 0))
        _label(b, "Ai có link đều làm được đề này (không cần tài khoản). Sửa đề thì link tự hiển thị nội dung mới. "
                  "Thu hồi rồi tạo lại sẽ ra link khác, link cũ ngừng hoạt động.", text_color=MUTED, wraplength=520).pack(fill="x", pady=(8, 0))
        self._msg = _label(b, "", text_color=BAD_FG, wraplength=520); self._msg.pack(fill="x")
        bar = ctk.CTkFrame(b, fg_color="transparent"); bar.pack(fill="x", side="bottom")
        ctk.CTkButton(bar, text="Sao chép", command=self._copy).pack(side="right")
        ctk.CTkButton(bar, text="Thu hồi link", fg_color=("#c4443a", "#a13a32"), command=self._revoke).pack(side="right", padx=6)
        ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right")
        self._show_link()

    def _show_link(self):
        web = self._web.get().strip()
        if web != (settings.get("web_url", "") or ""):
            settings.set("web_url", web)
        self._out.configure(state="normal")
        self._out.delete(0, "end")
        self._out.insert(0, self._link())
        self._out.configure(state="readonly")
        self._note.configure(text="" if web else "Chưa nhập địa chỉ web nên chỉ hiện MÃ chia sẻ — người nhận dán mã vào ô “Nhận đề từ link / mã”, "
                                                  "hoặc bạn tự ghép: <địa chỉ web>?thi=<mã>.")

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self._link())
        self._msg.configure(text="Đã sao chép.", text_color=OK_FG)

    def _create(self):
        if self._busy:
            return
        self._busy = True
        self._make.configure(state="disabled", text="Đang tạo…")

        def fail(m):
            self._busy = False
            self._make.configure(state="normal", text="Tạo link")
            self._msg.configure(text=m, text_color=BAD_FG)

        def done(tok):
            self._busy = False
            self._tok = tok
            self._on_change(self._exam["id"], tok)
            self._paint()
        _bg(self, lambda: self._api().share(self._exam["id"]), done, fail=fail)

    def _revoke(self):
        if not messagebox.askyesno("Thu hồi link", "Thu hồi link? Những người đang giữ link sẽ không mở được đề nữa.", parent=self):
            return

        def done(_r):
            self._tok = None
            self._on_change(self._exam["id"], None)
            self._paint()
        _bg(self, lambda: self._api().unshare(self._exam["id"]), done,
            fail=lambda m: self._msg.configure(text=m, text_color=BAD_FG))


class ReceiveDialog(ctk.CTkToplevel):
    """Nhận đề từ link / mã chia sẻ: xem trước → thi ngay hoặc lưu bản sao vào tài khoản của mình."""
    def __init__(self, master, api, on_saved, on_take):
        super().__init__(master)
        self.title("Nhận đề từ link")
        self.geometry("540x420")
        self.transient(master)
        self._api, self._on_saved, self._on_take, self._tok, self._exam, self._qs = api, on_saved, on_take, "", None, []
        _label(self, "Nhận đề từ link / mã", font=ctk.CTkFont(size=16, weight="bold")).pack(fill="x", padx=16, pady=(14, 2))
        _label(self, "Dán link (có “?thi=…”) hoặc mã 24 ký tự của đề được chia sẻ.", text_color=MUTED, wraplength=500).pack(fill="x", padx=16)
        row = ctk.CTkFrame(self, fg_color="transparent"); row.pack(fill="x", padx=16, pady=8)
        self._ent = ctk.CTkEntry(row, placeholder_text="https://…/?thi=0123456789abcdef01234567"); self._ent.pack(side="left", fill="x", expand=True)
        self._ent.bind("<Return>", lambda _e: self._open())
        self._open_btn = ctk.CTkButton(row, text="Mở đề", width=80, command=self._open); self._open_btn.pack(side="left", padx=(8, 0))
        self._msg = _label(self, "", text_color=BAD_FG, wraplength=500); self._msg.pack(fill="x", padx=16)
        self._info = ctk.CTkFrame(self, fg_color="transparent"); self._info.pack(fill="both", expand=True, padx=16)
        self._bar = ctk.CTkFrame(self, fg_color="transparent"); self._bar.pack(fill="x", padx=16, pady=12, side="bottom")
        ctk.CTkButton(self._bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right")

    def _open(self):
        tok = ex.extract_token(self._ent.get())
        if not tok:
            return self._msg.configure(text="Link hoặc mã không đúng. Mã gồm 24 ký tự (0–9, a–f), nằm sau “?thi=” trong link.", text_color=BAD_FG)
        self._msg.configure(text="Đang tải đề…", text_color=MUTED)
        self._open_btn.configure(state="disabled")

        def fail(m):
            self._open_btn.configure(state="normal")
            self._msg.configure(text=m, text_color=BAD_FG)

        def done(data):
            self._open_btn.configure(state="normal")
            if not data:
                return self._msg.configure(text="Link không còn hiệu lực: đề không tồn tại hoặc người chia sẻ đã thu hồi link.", text_color=BAD_FG)
            exam, qs = ex.shared_to_exam(data)
            if not exam:
                return self._msg.configure(text="Đề này hiện chưa có câu hỏi nào.", text_color=BAD_FG)
            self._tok, self._qs, self._exam = tok, qs, exam
            self._msg.configure(text="")
            self._show()
        _bg(self, lambda: self._api().get_shared(tok), done, fail=fail)

    def _show(self):
        for w in self._info.winfo_children():
            w.destroy()
        e = self._exam
        _label(self._info, e["title"], font=ctk.CTkFont(size=15, weight="bold"), wraplength=500).pack(fill="x", pady=(6, 2))
        lv = ex.exam_level(e, [q.get("difficulty") for q in self._qs])
        _label(self._info, f"{len(self._qs)} câu · {ex.limit_text(e['time_limit_min'])}" + (f" · mức {ex.level_name(lv)}" if lv else ""), text_color=MUTED).pack(fill="x")
        if e["description"]:
            _label(self._info, e["description"][:300], text_color=MUTED, wraplength=500).pack(fill="x", pady=(6, 0))
        for w in self._bar.winfo_children():
            w.destroy()
        ctk.CTkButton(self._bar, text="Thi ngay", command=self._take).pack(side="right")
        ctk.CTkButton(self._bar, text="Lưu bản sao vào tài khoản", fg_color="gray50", command=self._save).pack(side="right", padx=6)
        ctk.CTkButton(self._bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right")

    def _take(self):
        exam, qs = self._exam, self._qs
        self.destroy()
        self._on_take(exam, qs)

    def _save(self):
        def done(_id):
            self._on_saved()
            messagebox.showinfo("Phòng thi thử", "Đã lưu bản sao đề vào tài khoản của bạn.", parent=self.master)
            self.destroy()
        _bg(self, lambda: self._api().import_shared(self._tok), done)


class ImportDialog(ctk.CTkToplevel):
    """Nhập câu hỏi / đề từ file .xlsx hoặc .csv (cùng định dạng bản web; có file mẫu để tải)."""
    def __init__(self, master, api, mode, n_exams, on_done):
        super().__init__(master)
        self.title("Nhập từ file")
        self.geometry("720x680")
        self.transient(master)
        self._api, self._mode, self._n_exams, self._on_done = api, mode, n_exams, on_done
        self._parsed, self._file, self._sheet, self._bank, self._bank_err, self._busy = None, "", "", None, "", False
        top = ctk.CTkFrame(self, fg_color="transparent"); top.pack(fill="x", padx=14, pady=(12, 4))
        self._seg = ctk.CTkSegmentedButton(top, values=["Thêm vào ngân hàng", "Tạo đề thi"], command=self._on_mode)
        self._seg.set("Thêm vào ngân hàng" if mode == "bank" else "Tạo đề thi"); self._seg.pack(side="left")
        self._hint = _label(self, "", text_color=MUTED, wraplength=680); self._hint.pack(fill="x", padx=16, pady=(4, 0))
        row = ctk.CTkFrame(self, fg_color="transparent"); row.pack(fill="x", padx=14, pady=(8, 0))
        ctk.CTkButton(row, text="Chọn file .xlsx / .csv…", command=self._choose).pack(side="left")
        ctk.CTkButton(row, text="⬇ Mẫu .xlsx", width=100, fg_color="gray50", command=lambda: self._template(im.TEMPLATE_XLSX, ".xlsx")).pack(side="left", padx=(12, 4))
        ctk.CTkButton(row, text="⬇ Mẫu .csv", width=100, fg_color="gray50", command=lambda: self._template(im.TEMPLATE_CSV, ".csv")).pack(side="left")
        _label(self, "Cột bắt buộc: Câu hỏi, A, B, Đáp án đúng. Tùy chọn: Đề thi, C, D, Giải thích, Mức độ, Nhãn. Đáp án đúng ghi chữ cái, vd. B hoặc A,C "
                     "(tối đa 2). Mức độ: Dễ, Trung bình, Khó, Rất khó. Nhãn cách nhau bằng dấu chấm phẩy.", text_color=MUTED, wraplength=680).pack(fill="x", padx=16, pady=(8, 0))
        self._msg = _label(self, "", text_color=BAD_FG, wraplength=680); self._msg.pack(fill="x", padx=16, pady=(6, 0))
        self._body = ctk.CTkScrollableFrame(self); self._body.pack(fill="both", expand=True, padx=14, pady=6)
        self._bank_too = ctk.BooleanVar(value=False)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=14, pady=8)
        self._go = ctk.CTkButton(bar, text="Nhập", state="disabled", command=self._import); self._go.pack(side="right")
        ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)
        self._set_hint()

    def _set_hint(self):
        self._hint.configure(text="Mỗi dòng của file là một câu, được thêm vào ngân hàng (câu trùng được bỏ qua)." if self._mode == "bank" else
                             "Các dòng cùng tên ở cột “Đề thi” được gom thành một đề; dòng để trống tên đề vào đề đặt theo tên file.")

    def _on_mode(self, v):
        self._mode = "bank" if v.startswith("Thêm") else "exams"
        self._set_hint()
        self._paint()

    def _template(self, name, ext):
        dest = filedialog.asksaveasfilename(parent=self, title="Lưu file mẫu", defaultextension=ext, initialfile=name,
                                            filetypes=[("File mẫu", "*" + ext)])
        if not dest:
            return
        try:
            shutil.copyfile(os.path.join(ASSETS, name), dest)
            self._msg.configure(text=f"Đã lưu file mẫu: {dest}", text_color=OK_FG)
        except OSError as e:
            self._msg.configure(text=f"Không lưu được file mẫu: {e.strerror or e}", text_color=BAD_FG)

    def _choose(self):
        path = filedialog.askopenfilename(parent=self, title="Chọn file câu hỏi",
                                          filetypes=[("Excel / CSV", "*.xlsx *.xlsm *.csv *.txt"), ("Tất cả", "*.*")])
        if not path:
            return
        self._msg.configure(text="Đang đọc file…", text_color=MUTED)

        def work():
            rows, sheet = im.read_file(path)
            parsed = im.import_parse(rows)
            bank, berr = None, ""
            if not parsed["error"]:
                try:
                    bank = self._api().list_bank()
                except Exception as e:                       # chỉ chặn chế độ "ngân hàng"; tạo đề vẫn dùng được
                    berr = str(e)
            return parsed, sheet, bank, berr

        def done(res):
            parsed, sheet, bank, berr = res
            if parsed["error"]:
                self._parsed = None
                self._paint()
                return self._msg.configure(text=parsed["error"], text_color=BAD_FG)
            self._parsed, self._sheet, self._bank, self._bank_err = parsed, sheet, bank, berr
            self._file = os.path.splitext(os.path.basename(path))[0]
            self._msg.configure(text="")
            self._paint()
        _bg(self, work, done, fail=lambda m: (self._msg.configure(text=m, text_color=BAD_FG)))

    def _stats(self):
        items = self._parsed["items"]
        good, bad = [i for i in items if i["q"]], [i for i in items if i["error"]]
        groups = im.import_groups(items, self._file) if self._mode == "exams" else []
        qs = [i["q"] for i in good]
        fresh, dup = im.import_dedupe(qs, self._bank) if self._bank is not None else (qs, 0)
        return items, good, bad, groups, fresh, dup

    def _paint(self):
        for w in self._body.winfo_children():
            w.destroy()
        self._go.configure(state="disabled", text="Nhập")
        if not self._parsed:
            return _label(self._body, "Chọn một file để xem trước.", text_color=MUTED).pack(fill="x", pady=20)
        items, good, bad, groups, fresh, dup = self._stats()
        _label(self._body, f"{self._file}" + (f" · sheet “{self._sheet}”" if self._sheet else "") + f" · {len(items)} dòng dữ liệu", text_color=MUTED).pack(fill="x")
        can, label = False, "Nhập"
        if self._mode == "bank":
            if self._bank is None:
                _label(self._body, "Không tải được ngân hàng hiện có: " + (self._bank_err or "lỗi không rõ"), text_color=BAD_FG, wraplength=640).pack(fill="x", pady=6)
            else:
                room = ex.EX_MAX["bank"] - len(self._bank)
                over = len(fresh) > room
                _label(self._body, f"{len(fresh)} câu sẽ được thêm" + (f" · bỏ qua {dup} câu trùng" if dup else "") + (f" · {len(bad)} dòng lỗi (bị bỏ qua)" if bad else ""),
                       font=ctk.CTkFont(weight="bold"), wraplength=640).pack(fill="x", pady=6)
                if over:
                    _label(self._body, f"Ngân hàng chỉ còn chỗ cho {max(0, room)} câu (tối đa {ex.EX_MAX['bank']}).", text_color=BAD_FG).pack(fill="x")
                can, label = bool(fresh) and not over, f"Nhập {len(fresh)} câu"
        else:
            ok_g, room = [g for g in groups if not g["error"]], ex.EX_MAX["exams"] - self._n_exams
            over = len(ok_g) > room
            _label(self._body, f"Sẽ tạo {len(ok_g)} đề · {len(good)} câu hợp lệ" + (f" · {len(bad)} dòng lỗi (bị bỏ qua)" if bad else ""),
                   font=ctk.CTkFont(weight="bold"), wraplength=640).pack(fill="x", pady=6)
            for g in groups:
                _label(self._body, f"• {g['title']} — {len(g['questions'])} câu" + (f" ({g['error']} — bỏ qua)" if g["error"] else ""),
                       text_color=BAD_FG if g["error"] else None, wraplength=640).pack(fill="x")
            if over:
                _label(self._body, f"Chỉ tạo thêm được {max(0, room)} đề (tối đa {ex.EX_MAX['exams']} đề / tài khoản).", text_color=BAD_FG).pack(fill="x")
            ctk.CTkCheckBox(self._body, text="Đồng thời lưu các câu vào ngân hàng (kèm mức độ và nhãn)", variable=self._bank_too).pack(anchor="w", pady=8)
            can, label = bool(ok_g) and not over, f"Tạo {len(ok_g)} đề"
        if bad:
            _label(self._body, "Các dòng lỗi (sửa trong file rồi nhập lại, hoặc bỏ qua):", text_color=MUTED).pack(fill="x", pady=(10, 2))
            for it in bad[:100]:
                _label(self._body, f"Dòng {it['line']}: {it['error']}", text_color=BAD_FG, wraplength=640).pack(fill="x")
            if len(bad) > 100:
                _label(self._body, f"… và {len(bad) - 100} dòng lỗi khác", text_color=MUTED).pack(fill="x")
        if good:
            _label(self._body, "Một vài câu hợp lệ:", text_color=MUTED).pack(fill="x", pady=(10, 2))
            for it in good[:5]:
                q = it["q"]
                t = q["question"][:70] + ("…" if len(q["question"]) > 70 else "")
                extra = " ".join(x for x in (f"[{ex.level_name(q['difficulty'])}]" if q["difficulty"] else "", _tags_text(q)) if x)
                _label(self._body, "• " + t + ("   " + extra if extra else ""), wraplength=640).pack(fill="x")
        self._go.configure(state="normal" if can and not self._busy else "disabled", text=label)

    def _import(self):
        if self._busy or not self._parsed:
            return
        items, good, bad, groups, fresh, dup = self._stats()
        mode, also, bank0 = self._mode, self._bank_too.get(), self._bank
        ok_g = [g for g in groups if not g["error"]]
        self._busy = True
        self._go.configure(state="disabled", text="Đang nhập…")

        def row(q):
            return {"question": q["question"], "options": q["options"], "correct": q["correct"], "explanation": q["explanation"],
                    "difficulty": q["difficulty"], "tags": q["tags"]}

        def work():
            api = self._api()

            def ins(qs):
                for i in range(0, len(qs), 200):
                    api.bank_add([row(q) for q in qs[i:i + 200]])
            if mode == "bank":
                ins(fresh)
                return f"Đã nhập {len(fresh)} câu vào ngân hàng" + (f" (bỏ qua {dup} câu trùng)." if dup else ".")
            made, failed = 0, []
            for g in ok_g:
                try:
                    api.save({"title": g["title"], "description": "", "time_limit_min": None, "show_count": True, "shuffle_questions": False,
                              "shuffle_options": False, "difficulty": None,
                              "questions": [{k: v for k, v in q.items() if k != "tags"} for q in g["questions"]]})
                    made += 1
                except Exception as e:
                    failed.append(f"{g['title']}: {e}")
            extra = ""
            if also and made:
                try:
                    bank = bank0 if bank0 is not None else api.list_bank()
                    f2, _d = im.import_dedupe([i["q"] for i in good], bank)
                    if len(bank) + len(f2) > ex.EX_MAX["bank"]:
                        raise CloudSyncError(f"ngân hàng tối đa {ex.EX_MAX['bank']} câu")
                    ins(f2)
                    extra = f" · {len(f2)} câu vào ngân hàng"
                except Exception as e:
                    extra = f" · chưa lưu được vào ngân hàng ({e})"
            msg = f"Đã tạo {made} đề{extra}."
            if failed:
                msg += "\nLỗi: " + "; ".join(failed[:3])
            return msg

        def fail(m):
            self._busy = False
            self._msg.configure(text=m, text_color=BAD_FG)
            self._paint()

        def done(msg):
            self._busy = False
            self._on_done(msg)
            self.destroy()
        _bg(self, work, done, fail=fail)


class PublishDialog(ctk.CTkToplevel):
    """Đăng đề lên cộng đồng / cập nhật bản đã đăng / gỡ. Bản đăng là bản chụp lúc đăng; người khác chỉ xem và thi, không sao chép được."""
    def __init__(self, master, api, exam, pub, on_change):
        super().__init__(master)
        self.title("Đăng lên cộng đồng")
        self.geometry("580x420")
        self.transient(master)
        self._api, self._exam, self._pub, self._on_change, self._busy = api, exam, pub, on_change, False
        self._body = ctk.CTkFrame(self, fg_color="transparent"); self._body.pack(fill="both", expand=True, padx=16, pady=12)
        self._paint()

    def _paint(self):
        for w in self._body.winfo_children():
            w.destroy()
        b, p = self._body, self._pub
        if not p:
            _label(b, f"Đăng “{self._exam['title']}” lên cộng đồng", font=ctk.CTkFont(size=16, weight="bold"), wraplength=540).pack(fill="x")
            _label(b, "Mọi người dùng đã đăng nhập xem và thi được đề này, kèm ĐÁP ÁN ĐÚNG và GIẢI THÍCH sau khi nộp bài; họ không có nút sao chép đề. "
                      "Bản đăng là BẢN CHỤP lúc này — sửa đề sau đó thì đăng lại để cập nhật. Gỡ bất cứ lúc nào. Tối đa 30 đề / người.",
                   text_color=MUTED, wraplength=540).pack(fill="x", pady=8)
        else:
            _label(b, f"“{self._exam['title']}” đã đăng lên cộng đồng", font=ctk.CTkFont(size=16, weight="bold"), wraplength=540).pack(fill="x")
            if not p.get("published", True):
                _label(b, "Đề đang bị ẩn vì bị báo cáo — chờ quản trị viên xem xét.", text_color=BAD_FG, wraplength=540).pack(fill="x", pady=(6, 0))
            _label(b, "Người khác đang thấy bản chụp lúc đăng. Đã sửa đề? Bấm “Cập nhật bản đã đăng”.", text_color=MUTED, wraplength=540).pack(fill="x", pady=8)
        _label(b, "Tên hiển thị (để trống = phần đầu email của bạn):", text_color=MUTED).pack(fill="x")
        self._name = ctk.CTkEntry(b, placeholder_text="vd. Cô Lan"); self._name.pack(fill="x", pady=(2, 6))
        saved = settings.get(COMMUNITY_NAME_KEY, "") or ""
        if saved:
            self._name.insert(0, saved)
        self._msg = _label(b, "", text_color=BAD_FG, wraplength=540); self._msg.pack(fill="x")
        bar = ctk.CTkFrame(b, fg_color="transparent"); bar.pack(fill="x", side="bottom")
        self._go = ctk.CTkButton(bar, text="Cập nhật bản đã đăng" if p else "Đăng lên cộng đồng", command=self._publish); self._go.pack(side="right")
        if p:
            ctk.CTkButton(bar, text="Gỡ khỏi cộng đồng", fg_color=("#c4443a", "#a13a32"), command=self._stop).pack(side="right", padx=6)
        ctk.CTkButton(bar, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(side="right")

    def _publish(self):
        if self._busy:
            return
        self._busy = True
        name = self._name.get().strip()
        self._go.configure(state="disabled")

        def fail(m):
            self._busy = False
            self._go.configure(state="normal")
            self._msg.configure(text=m, text_color=BAD_FG)

        def done(cid):
            self._busy = False
            settings.set(COMMUNITY_NAME_KEY, name)
            self._pub = {"id": cid, "published": (self._pub or {}).get("published", True)}
            self._on_change(self._exam["id"], self._pub)
            self._paint()
            self._msg.configure(text="Đã đăng / cập nhật.", text_color=OK_FG)
        _bg(self, lambda: self._api().publish(self._exam["id"], name), done, fail=fail)

    def _stop(self):
        if not messagebox.askyesno("Gỡ khỏi cộng đồng", "Gỡ đề khỏi cộng đồng? Đề gốc của bạn vẫn còn.", parent=self):
            return

        def done(_r):
            self._pub = None
            self._on_change(self._exam["id"], None)
            self._paint()
        _bg(self, lambda: self._api().unpublish(self._pub["id"]), done, fail=lambda m: self._msg.configure(text=m, text_color=BAD_FG))


class ReportDialog(ctk.CTkToplevel):
    """Báo cáo một đề cộng đồng (đủ 3 người báo thì đề tự ẩn chờ quản trị viên)."""
    def __init__(self, master, api, item, on_done):
        super().__init__(master)
        self.title("Báo cáo đề")
        self.geometry("480x300")
        self.transient(master)
        self._api, self._item, self._on_done = api, item, on_done
        _label(self, f"Báo cáo đề “{item['title']}”", font=ctk.CTkFont(size=16, weight="bold"), wraplength=440).pack(fill="x", padx=16, pady=(14, 4))
        _label(self, "Lý do (tối đa 300 ký tự):").pack(fill="x", padx=16)
        self._why = ctk.CTkTextbox(self, height=90); self._why.pack(fill="x", padx=16, pady=4)
        _label(self, "Đề bị 3 người báo cáo sẽ tự ẩn cho tới khi quản trị viên xem xét.", text_color=MUTED, wraplength=440).pack(fill="x", padx=16)
        self._msg = _label(self, "", text_color=BAD_FG, wraplength=440); self._msg.pack(fill="x", padx=16)
        bar = ctk.CTkFrame(self, fg_color="transparent"); bar.pack(fill="x", padx=16, pady=10, side="bottom")
        ctk.CTkButton(bar, text="Gửi báo cáo", command=self._send).pack(side="right")
        ctk.CTkButton(bar, text="Hủy", width=80, fg_color="gray50", command=self.destroy).pack(side="right", padx=6)

    def _send(self):
        why = self._why.get("1.0", "end").strip()[:300]
        if not why:
            return self._msg.configure(text="Hãy nhập lý do báo cáo.")

        def done(_r):
            self.destroy()
            self._on_done()
        _bg(self, lambda: self._api().report(self._item["id"], why), done, fail=lambda m: self._msg.configure(text=m))


# ═══ DANH SÁCH ĐỀ + NGÂN HÀNG + CỘNG ĐỒNG + LỊCH SỬ ══════════════════════════
class ExamDialog(ctk.CTkToplevel):
    def __init__(self, master, make_syncer):
        super().__init__(master)
        self.title("Phòng thi thử")
        self.geometry("780x640")
        self.transient(master)
        self._make = make_syncer
        self._exams, self._attempts, self._bank, self._tab = [], [], None, "exams"
        self._shares, self._btag, self._tag_map = {}, "", {}            # id đề → mã chia sẻ; nhãn đang lọc ở tab Ngân hàng
        self._pub, self._cx, self._uid = {}, None, None                 # id đề gốc → bản đăng của mình; danh sách cộng đồng; id tài khoản
        self._cxq, self._cx_sort, self._cx_more, self._cx_gen = "", "new", False, 0   # từ khóa tìm, cách sắp xếp, còn trang sau?, số thứ tự lần tải (bỏ kết quả cũ)
        self._cx_entry, self._cx_draft, self._cx_error = None, "", ""   # ô tìm đang hiện, chữ đang gõ dở, lỗi tải gần nhất
        self._sel = {}                                                  # id câu ngân hàng → BooleanVar
        top = ctk.CTkFrame(self, fg_color="transparent"); top.pack(fill="x", padx=12, pady=(12, 4))
        self._seg = ctk.CTkSegmentedButton(top, values=["Đề thi", "Ngân hàng", "Cộng đồng", "Lịch sử"], command=self._on_tab)
        self._seg.set("Đề thi"); self._seg.pack(side="left")
        self._add_btn = ctk.CTkButton(top, text="+ Đề mới", command=self._new); self._add_btn.pack(side="right")
        self._lv_menu = ctk.CTkOptionMenu(top, values=["Mọi mức"], command=self._on_lv, width=130); self._lv_menu.pack(side="right", padx=8)
        self._tag_menu = ctk.CTkOptionMenu(top, values=[ALL_TAGS], command=self._on_tag_menu, width=150)
        self._tools = ctk.CTkFrame(self, fg_color="transparent"); self._tools.pack(fill="x", padx=12)
        self._status = _label(self, "", text_color=MUTED); self._status.pack(fill="x", padx=14)
        self._list = ctk.CTkScrollableFrame(self); self._list.pack(fill="both", expand=True, padx=12, pady=6)
        _label(self, "Mỗi câu 2–4 lựa chọn, 1–2 đáp án đúng; phải chọn đủ và đúng mới được điểm. Đúng/sai chỉ hiện sau khi nộp bài.",
               text_color=MUTED, wraplength=740).pack(fill="x", padx=14)
        ctk.CTkButton(self, text="Đóng", width=80, fg_color="gray50", command=self.destroy).pack(anchor="e", padx=12, pady=8)
        self.reload()

    def _api(self):
        s = self._make()
        if s is None:
            raise CloudSyncError("Hãy cấu hình và đăng nhập Sync (Supabase) trước.")
        return Exams(s)

    def _on_tab(self, v):
        self._tab = {"Đề thi": "exams", "Ngân hàng": "bank", "Cộng đồng": "cx", "Lịch sử": "hist"}[v]
        if self._tab == "bank" and self._bank is None:
            self._reload_bank()
        if self._tab == "cx" and self._cx is None:
            self._reload_cx()
        self._paint()

    def reload(self):
        self._status.configure(text="Đang tải…")

        def work():
            api = self._api()
            exams, attempts, shares = api.list_exams(), api.list_attempts(), api.list_shares()
            uid = api.uid()
            return exams, attempts, shares, uid, (api.my_published(uid) if uid else {})

        def done(res):
            self._status.configure(text="")
            self._exams, self._attempts, self._shares, self._uid, self._pub = res
            self._paint()

        def fail(m):
            self._status.configure(text="")
            messagebox.showerror("Phòng thi thử", m, parent=self)
        _bg(self, work, done, fail=fail)

    def _on_lv(self, _v):
        if self._tab == "cx":                                           # mức độ được lọc ở máy chủ → tải lại từ trang đầu
            self._cx = None
            self._reload_cx()
        self._paint()

    def _cx_level(self):
        want = self._lv_filter(None)
        return "" if want is None else str(want)

    def _reload_cx(self, more=False):
        """Tải một trang đề cộng đồng. more=False: từ đầu (đổi từ khóa / mức / cách sắp xếp); more=True: nối thêm trang sau."""
        if not more:
            self._cx_gen += 1
        gen = self._cx_gen
        q, lv, sort = self._cxq, self._cx_level(), self._cx_sort
        offset = len(self._cx) if (more and self._cx) else 0
        self._status.configure(text="Đang tải đề cộng đồng…")

        def done(res):
            if gen != self._cx_gen:
                return
            rows, more_flag = res
            self._status.configure(text="")
            self._cx_error = ""
            have = {x["id"] for x in (self._cx or [])} if more else set()
            self._cx = ((self._cx or []) + [r for r in rows if r["id"] not in have]) if more else rows
            self._cx_more = more_flag
            self._paint()

        def fail(m):
            if gen == self._cx_gen:
                self._fail_status(m)
                if not more:
                    self._cx, self._cx_more, self._cx_error = [], False, m
                self._paint()
        _bg(self, lambda: self._api().list_community(q, lv, sort, offset), done, fail=fail)

    def _cx_search(self):
        self._cxq = ex.community_term(self._cx_entry.get()) if self._cx_entry is not None else self._cxq
        self._cx_draft = self._cxq
        self._cx = None
        self._reload_cx()

    def _on_cx_sort(self, label):
        self._cx_sort = next((k for k, l in CX_SORTS if l == label), "new")
        self._cx = None
        self._reload_cx()

    def _reload_bank(self):
        self._status.configure(text="Đang tải ngân hàng…")

        def done(rows):
            self._status.configure(text="")
            self._bank = rows
            self._sel = {r["id"]: self._sel.get(r["id"]) or ctk.BooleanVar(value=False) for r in rows}
            self._paint()
        _bg(self, lambda: self._api().list_bank(), done, fail=self._fail_status)

    def _on_tag_menu(self, v):
        self._btag = self._tag_map.get(v, "")
        self._paint()

    def _last(self, exam_id):
        return next((a for a in self._attempts if a.get("exam_id") == exam_id), None)

    def _lv_filter(self, bank):
        """Chuyển lựa chọn trong menu thành điều kiện lọc: None = tất cả; số 0–4 = mức (0 = chưa có / chưa gán)."""
        t = self._lv_menu.get()
        if t.startswith("Mọi") or t == "Tất cả":
            return None
        if t.startswith("Chưa"):
            return 0
        return _label_lv(t)

    def _paint(self):
        if self._cx_entry is not None:                                  # giữ chữ đang gõ dở trong ô tìm khi vẽ lại
            try:
                self._cx_draft = self._cx_entry.get()
            except Exception:
                pass
            self._cx_entry = None
        for w in self._list.winfo_children():
            w.destroy()
        for w in self._tools.winfo_children():
            w.destroy()
        self._add_btn.configure(text="+ Câu mới" if self._tab == "bank" else "+ Đề mới", state="disabled" if self._tab in ("hist", "cx") else "normal",
                                command=self._bank_new if self._tab == "bank" else self._new)
        vals = {"exams": ["Mọi mức"] + LV_NAMES + ["Chưa có mức"], "cx": ["Mọi mức"] + LV_NAMES + ["Chưa có mức"],
                "bank": ["Tất cả"] + LV_NAMES + ["Chưa gán"]}.get(self._tab)
        if vals:
            if self._lv_menu.get() not in vals:
                self._lv_menu.set(vals[0])
            self._lv_menu.configure(values=vals)
            self._lv_menu.pack(side="right", padx=8)
        else:
            self._lv_menu.pack_forget()
        if self._tab == "bank" and self._bank:
            tags = ex.all_tags(self._bank)
            if self._btag and not any(t.lower() == self._btag.lower() for t, _n in tags):
                self._btag = ""
            self._tag_map = {ALL_TAGS: ""}
            self._tag_map.update({f"{t} ({n})": t for t, n in tags})
            cur = next((k for k, t in self._tag_map.items() if t.lower() == self._btag.lower()), ALL_TAGS)
            self._tag_menu.configure(values=list(self._tag_map))
            self._tag_menu.set(cur)
            if tags:
                self._tag_menu.pack(side="right")
            else:
                self._tag_menu.pack_forget()
        else:
            self._tag_menu.pack_forget()
        if self._tab == "hist":
            return self._paint_hist()
        if self._tab == "bank":
            return self._paint_bank()
        if self._tab == "cx":
            return self._paint_cx()
        ctk.CTkButton(self._tools, text="⬆ Nhập từ file", width=120, fg_color="gray50", command=lambda: self._import("exams")).pack(side="left", pady=4)
        ctk.CTkButton(self._tools, text="🔗 Nhận đề từ link / mã", width=170, fg_color="gray50", command=self._receive).pack(side="left", padx=8)
        want = self._lv_filter(None)
        shown = []
        for e in self._exams:
            lv = ex.exam_level(e, e.get("levels"))
            if want is None or (lv or 0) == want:
                shown.append((e, lv))
        if not shown:
            _label(self._list, ("Chưa có đề thi nào. Bấm “+ Đề mới” để soạn câu hỏi." if not self._exams else "Không có đề nào ở mức này."),
                   anchor="center", text_color=MUTED).pack(fill="x", pady=30)
        for e, lv in shown:
            r = ctk.CTkFrame(self._list); r.pack(fill="x", pady=3)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True, padx=8, pady=6)
            head = ctk.CTkFrame(box, fg_color="transparent"); head.pack(fill="x")
            _label(head, e["title"], font=ctk.CTkFont(weight="bold"), wraplength=380).pack(side="left")
            if lv:
                ctk.CTkLabel(head, text=f"  [{ex.level_name(lv)}]", text_color=LEVEL_FG[lv]).pack(side="left")
            last = self._last(e["id"])
            sub = f"{e.get('n', 0)} câu · {ex.limit_text(e.get('time_limit_min'))}" + (" · đang chia sẻ" if e["id"] in self._shares else "") + (" · đã đăng cộng đồng" if e["id"] in self._pub else "")
            if last:
                sub += f" · gần nhất {last['score']}/{last['total']} ({ex.pct(last['score'], last['total'])}%)"
            _label(box, sub, text_color=MUTED, wraplength=380).pack(fill="x")
            ctk.CTkButton(r, text="✕", width=34, fg_color=("#c4443a", "#a13a32"), command=lambda e=e: self._delete(e)).pack(side="right", padx=(2, 8))
            ctk.CTkButton(r, text="Sửa", width=56, fg_color="gray50", command=lambda e=e: self._edit(e)).pack(side="right", padx=2)
            ctk.CTkButton(r, text="Thi", width=56, state="normal" if e.get("n") else "disabled",
                          command=lambda e=e: self._start(e)).pack(side="right", padx=2)
            ctk.CTkButton(r, text="🔗", width=34, fg_color=("#2b6fa8", "#2b6fa8") if e["id"] in self._shares else "gray50",
                          command=lambda e=e: self._share(e)).pack(side="right", padx=2)
            ctk.CTkButton(r, text="🌐", width=34, fg_color=("#2b6fa8", "#2b6fa8") if e["id"] in self._pub else "gray50",
                          command=lambda e=e: self._publish(e)).pack(side="right", padx=2)

    def _paint_hist(self):
        if not self._attempts:
            _label(self._list, "Chưa có bài thi nào. Làm một đề để thấy kết quả ở đây.", anchor="center", text_color=MUTED).pack(fill="x", pady=30)
        for a in self._attempts:
            r = ctk.CTkFrame(self._list); r.pack(fill="x", pady=3)
            ctk.CTkLabel(r, text=f"{a['score']}/{a['total']}", width=70, font=ctk.CTkFont(size=18, weight="bold")).pack(side="left", padx=6, pady=8)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True)
            _label(box, a["exam_title"], font=ctk.CTkFont(weight="bold")).pack(fill="x")
            when = str(a.get("created_at", ""))[:16].replace("T", " ")
            _label(box, f"{ex.pct(a['score'], a['total'])}% · {ex.fmt_dur(a['duration_sec'])} · {when}" + (" · hết giờ" if a.get("timed_out") else ""),
                   text_color=MUTED).pack(fill="x")
            ctk.CTkButton(r, text="Xem", width=60, command=lambda a=a: self._open_attempt(a)).pack(side="right", padx=8)

    def _paint_bank(self):
        if self._bank is None:
            return _label(self._list, "Đang tải…", anchor="center", text_color=MUTED).pack(fill="x", pady=30)
        bar = ctk.CTkFrame(self._tools, fg_color="transparent"); bar.pack(fill="x")
        bar2 = ctk.CTkFrame(self._tools, fg_color="transparent"); bar2.pack(fill="x")
        n = sum(1 for v in self._sel.values() if v.get())
        ctk.CTkButton(bar, text="🎲 Thi ngẫu nhiên từ ngân hàng", command=self._random_exam, state="normal" if self._bank else "disabled").pack(side="left", pady=4)
        ctk.CTkButton(bar, text="⬆ Nhập từ file", width=120, fg_color="gray50", command=lambda: self._import("bank")).pack(side="left", padx=8)
        ctk.CTkButton(bar2, text="Tạo đề từ các câu đã chọn" + (f" ({n})" if n else ""), command=self._make_exam, state="normal" if n else "disabled").pack(side="left", pady=4)
        ctk.CTkButton(bar2, text="🏷 Gắn nhãn", width=110, command=self._bank_tag_sel, state="normal" if n else "disabled").pack(side="left", padx=8)
        ctk.CTkButton(bar2, text="Xóa các câu đã chọn", fg_color=("#c4443a", "#a13a32"), command=self._bank_delete_sel, state="normal" if n else "disabled").pack(side="left")
        want = self._lv_filter(None)
        shown = [q for q in self._bank if (want is None or (ex.level(q.get("difficulty")) or 0) == want) and ex.has_tag(q, self._btag)]
        if not shown:
            _label(self._list, "Không có câu nào khớp bộ lọc." if self._bank else "Ngân hàng còn trống. Bấm “+ Câu mới”, hoặc lưu câu từ một đề bằng nút “Lưu vào ngân hàng”.",
                   anchor="center", text_color=MUTED, wraplength=600).pack(fill="x", pady=30)
        for q in shown:
            r = ctk.CTkFrame(self._list); r.pack(fill="x", pady=3)
            ctk.CTkCheckBox(r, text="", width=28, variable=self._sel[q["id"]], command=self._paint).pack(side="left", padx=6, pady=8)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True)
            lv = ex.level(q.get("difficulty"))
            head = ctk.CTkFrame(box, fg_color="transparent"); head.pack(fill="x")
            _label(head, q["question"][:100] + ("…" if len(q["question"]) > 100 else ""), font=ctk.CTkFont(weight="bold"), wraplength=420).pack(side="left")
            if lv:
                ctk.CTkLabel(head, text=f"  [{ex.level_name(lv)}]", text_color=LEVEL_FG[lv]).pack(side="left")
            _label(box, f"{len(q['options'])} lựa chọn · đáp án đúng: " + " / ".join(q["options"][i] for i in q["correct"]), text_color=MUTED, wraplength=420).pack(fill="x")
            if ex.tags_of(q):
                _label(box, _tags_text(q), text_color=LEVEL_FG[2], wraplength=420).pack(fill="x")
            ctk.CTkButton(r, text="✕", width=34, fg_color=("#c4443a", "#a13a32"), command=lambda q=q: self._bank_delete([q])).pack(side="right", padx=(2, 8))
            ctk.CTkButton(r, text="Sửa", width=56, fg_color="gray50", command=lambda q=q: self._bank_edit(q)).pack(side="right", padx=2)

    # ── hành động: đề ──
    def _new(self):
        if len(self._exams) >= ex.EX_MAX["exams"]:
            return messagebox.showinfo("Phòng thi thử", f"Mỗi tài khoản tối đa {ex.EX_MAX['exams']} đề.", parent=self)
        ExamEditor(self, self._api, {"id": None, "title": "", "description": "", "time_limit_min": "", "show_count": True,
                                     "shuffle_questions": False, "shuffle_options": False, "difficulty": None,
                                     "questions": [ex.blank_question()]}, on_saved=self.reload)

    def _edit(self, e):
        self._status.configure(text="Đang tải câu hỏi…")

        def done(qs):
            self._status.configure(text="")
            ed = {"id": e["id"], "title": e["title"], "description": e.get("description") or "", "time_limit_min": e.get("time_limit_min") or "",
                  "show_count": e.get("show_count", True), "shuffle_questions": e.get("shuffle_questions", False),
                  "shuffle_options": e.get("shuffle_options", False), "difficulty": ex.level(e.get("difficulty")),
                  "questions": [ex.copy_q(q) for q in qs]}
            ExamEditor(self, self._api, ed, on_saved=self.reload)
        _bg(self, lambda: self._api().questions(e["id"]), done, fail=self._fail_status)

    def _fail_status(self, m):
        self._status.configure(text="")
        messagebox.showerror("Phòng thi thử", m, parent=self)

    def _start(self, e):
        self._status.configure(text="Đang tải câu hỏi…")

        def done(qs):
            self._status.configure(text="")
            if not qs:
                return messagebox.showinfo("Phòng thi thử", "Đề này chưa có câu hỏi.", parent=self)
            StartDialog(self, e, qs, lambda exam, sub: ExamRunner(self, self._api, exam, sub, on_done=self.reload,
                                                                  on_again=lambda: self._start(e)))
        _bg(self, lambda: self._api().questions(e["id"]), done, fail=self._fail_status)

    def _delete(self, e):
        link = " Link chia sẻ của đề cũng sẽ ngừng hoạt động." if e["id"] in self._shares else ""
        link += " Bản đã đăng lên cộng đồng vẫn giữ nguyên (gỡ ở tab Cộng đồng)." if e["id"] in self._pub else ""
        if not messagebox.askyesno("Xóa đề", f"Xóa đề “{e['title']}”? Lịch sử các lần thi vẫn được giữ.{link}", parent=self):
            return
        _bg(self, lambda: self._api().delete_exam(e["id"]), lambda _r: self.reload())

    def _open_attempt(self, a):
        def done(row):
            if not row:
                messagebox.showinfo("Phòng thi thử", "Không tìm thấy bài thi này (có thể đã bị xóa).", parent=self)
                return self.reload()
            win = ctk.CTkToplevel(self)
            win.title(row["exam_title"]); win.geometry("760x680"); win.transient(self)

            def delete():
                if messagebox.askyesno("Xóa bài thi", "Xóa bài thi này khỏi lịch sử?", parent=win):
                    _bg(win, lambda: self._api().delete_attempt(a["id"]), lambda _r: (win.destroy(), self.reload()))
            when = str(row.get("created_at", ""))[:16].replace("T", " ")
            ResultView(win, row, on_close=win.destroy, on_delete=delete, head=f"{row['exam_title']} · {when}").pack(fill="both", expand=True)
        _bg(self, lambda: self._api().attempt(a["id"]), done, fail=self._fail_status)

    # ── hành động: ngân hàng ──
    def _bank_new(self):
        if self._bank is not None and len(self._bank) >= ex.EX_MAX["bank"]:
            return messagebox.showinfo("Ngân hàng", f"Ngân hàng tối đa {ex.EX_MAX['bank']} câu.", parent=self)
        ExamEditor(self, self._api, {"bank": True, "questions": [ex.blank_question()]}, on_saved=self._reload_bank)

    def _bank_edit(self, q):
        ExamEditor(self, self._api, {"bank": True, "questions": [{**ex.copy_q(q), "bank_id": q["id"], "tags0": ex.tags_of(q)}]}, on_saved=self._reload_bank)

    def _bank_delete(self, rows):
        if not rows:
            return
        what = "câu này" if len(rows) == 1 else f"{len(rows)} câu"
        if not messagebox.askyesno("Xóa khỏi ngân hàng", f"Xóa {what} khỏi ngân hàng? Các đề đã ghép không bị ảnh hưởng.", parent=self):
            return
        ids = [r["id"] for r in rows]
        _bg(self, lambda: self._api().bank_delete(ids), lambda _r: self._reload_bank())

    def _bank_delete_sel(self):
        self._bank_delete([q for q in (self._bank or []) if self._sel.get(q["id"]) is not None and self._sel[q["id"]].get()])

    def _make_exam(self):
        if len(self._exams) >= ex.EX_MAX["exams"]:
            return messagebox.showinfo("Phòng thi thử", f"Mỗi tài khoản tối đa {ex.EX_MAX['exams']} đề.", parent=self)
        qs = [q for q in (self._bank or []) if self._sel.get(q["id"]) is not None and self._sel[q["id"]].get()][:ex.EX_MAX["questions"]]
        if not qs:
            return
        for v in self._sel.values():
            v.set(False)
        ExamEditor(self, self._api, {"id": None, "title": "", "description": "", "time_limit_min": "", "show_count": True,
                                     "shuffle_questions": False, "shuffle_options": False, "difficulty": None,
                                     "questions": [ex.copy_q(q) for q in qs]}, on_saved=self.reload)
        self._paint()

    def _random_exam(self):
        bank = self._bank or []
        avail = ex.level_counts(bank)
        if not any(avail[v] for v in (1, 2, 3, 4)):
            return messagebox.showinfo("Thi ngẫu nhiên", "Hãy gán mức độ cho các câu trong ngân hàng trước.", parent=self)

        def go(counts, minutes, tag):
            picked, _short = ex.draw(ex.filter_tag(bank, tag), counts)
            exam = {"id": None, "title": "Ngẫu nhiên từ ngân hàng", "time_limit_min": minutes, "show_count": True,
                    "shuffle_questions": True, "shuffle_options": True}
            ExamRunner(self, self._api, exam, picked, on_done=self.reload, on_again=self._random_exam)
        CountsDialog(self, "Thi ngẫu nhiên từ ngân hàng", avail, ex.EX_MAX["questions"], "Bắt đầu", go, with_minutes=True, pool=bank)

    # ── hành động: nhãn, nhập file, chia sẻ ──
    def _bank_tag_sel(self):
        qs = [q for q in (self._bank or []) if self._sel.get(q["id"]) is not None and self._sel[q["id"]].get()]
        if not qs:
            return

        def apply(add, drop):
            groups, err = ex.plan_tag_changes(qs, add, drop)
            if err:
                return messagebox.showerror("Gắn nhãn", "Có câu sẽ vượt giới hạn: " + err, parent=self)
            if not groups:
                return messagebox.showinfo("Gắn nhãn", "Không có câu nào thay đổi.", parent=self)

            def work():
                api = self._api()
                for tags, ids in groups:
                    api.bank_update_ids(ids, {"tags": tags})

            def done(_r):
                for v in self._sel.values():
                    v.set(False)
                self._reload_bank()
            _bg(self, work, done)
        TagDialog(self, qs, apply)

    def _import(self, mode):
        def done(msg):
            self._bank = None
            self.reload()
            if self._tab == "bank":
                self._reload_bank()
            messagebox.showinfo("Nhập từ file", msg, parent=self)
        ImportDialog(self, self._api, mode, len(self._exams), done)

    def _share(self, e):
        if not e.get("n"):
            return messagebox.showinfo("Chia sẻ đề", "Đề chưa có câu hỏi nên chưa chia sẻ được.", parent=self)

        def changed(exam_id, tok):
            if tok:
                self._shares[exam_id] = tok
            else:
                self._shares.pop(exam_id, None)
            self._paint()
        ShareDialog(self, self._api, e, self._shares.get(e["id"]), changed)

    def _receive(self):
        ReceiveDialog(self, self._api, self.reload, self._take_shared)

    def _take_shared(self, exam, qs):
        StartDialog(self, exam, qs, lambda ex_, sub: ExamRunner(self, self._api, ex_, sub, on_done=self.reload,
                                                                on_again=lambda: self._take_shared(exam, qs)))

    # ── cộng đồng ──
    def _paint_cx(self):
        _label(self._tools, "Đề do người dùng khác đăng. Bấm Thi để làm bài (kết quả lưu vào Lịch sử của bạn). Gặp đề sai hoặc không phù hợp, bấm ⚑ để báo cáo.",
               text_color=MUTED, wraplength=740).pack(fill="x", pady=4)
        bar = ctk.CTkFrame(self._tools, fg_color="transparent"); bar.pack(fill="x", pady=(0, 4))
        self._cx_entry = ctk.CTkEntry(bar, placeholder_text="Tìm theo tên đề, người đăng, mô tả…")
        self._cx_entry.pack(side="left", fill="x", expand=True)
        if self._cx_draft:
            self._cx_entry.insert(0, self._cx_draft)
        self._cx_entry.bind("<Return>", lambda _e: self._cx_search())
        ctk.CTkButton(bar, text="Tìm", width=60, command=self._cx_search).pack(side="left", padx=6)
        sort_menu = ctk.CTkOptionMenu(bar, values=[l for _k, l in CX_SORTS], command=self._on_cx_sort, width=140)
        sort_menu.set(next(l for k, l in CX_SORTS if k == self._cx_sort)); sort_menu.pack(side="left")
        if self._cx is None:
            return _label(self._list, "Đang tải…", anchor="center", text_color=MUTED).pack(fill="x", pady=30)
        shown = self._cx
        if not shown:
            if self._cx_error:
                msg = f"Không tải được danh sách: {self._cx_error}"
            elif self._cxq:
                msg = f"Không tìm thấy đề nào cho “{self._cxq}”. Thử từ khóa khác hoặc chọn “Mọi mức”."
            elif self._lv_filter(None) is not None:
                msg = "Không có đề nào ở mức này."
            else:
                msg = "Chưa có đề nào trên cộng đồng. Bấm 🌐 ở một đề trong tab Đề thi để đăng đề đầu tiên."
            _label(self._list, msg, anchor="center", text_color=MUTED, wraplength=600).pack(fill="x", pady=30)
        for x in shown:
            mine = x.get("created_by") == self._uid
            r = ctk.CTkFrame(self._list); r.pack(fill="x", pady=3)
            box = ctk.CTkFrame(r, fg_color="transparent"); box.pack(side="left", fill="x", expand=True, padx=8, pady=6)
            head = ctk.CTkFrame(box, fg_color="transparent"); head.pack(fill="x")
            _label(head, x["title"], font=ctk.CTkFont(weight="bold"), wraplength=360).pack(side="left")
            lv = ex.level(x.get("difficulty"))
            if lv:
                ctk.CTkLabel(head, text=f"  [{ex.level_name(lv)}]", text_color=LEVEL_FG[lv]).pack(side="left")
            when = str(x.get("updated_at", ""))[:10]
            sub = f"{x['n_questions']} câu · {ex.limit_text(x.get('time_limit_min'))} · bởi {x['owner_name']}{' (bạn)' if mine else ''} · {when}"
            _label(box, sub + ("" if x.get("published", True) else " · đang bị ẩn (có báo cáo)"), text_color=MUTED, wraplength=380).pack(fill="x")
            if x.get("description"):
                _label(box, x["description"][:90] + ("…" if len(x["description"]) > 90 else ""), text_color=MUTED, wraplength=380).pack(fill="x")
            if mine:
                ctk.CTkButton(r, text="Gỡ", width=50, fg_color=("#c4443a", "#a13a32"), command=lambda x=x: self._unpublish_item(x)).pack(side="right", padx=(2, 8))
            else:
                ctk.CTkButton(r, text="⚑", width=34, fg_color="gray50", command=lambda x=x: self._report(x)).pack(side="right", padx=(2, 8))
            ctk.CTkButton(r, text="Thi", width=56, state="normal" if x.get("published", True) or mine else "disabled",
                          command=lambda x=x: self._take_cx(x)).pack(side="right", padx=2)
        if self._cx_more:
            more_btn = ctk.CTkButton(self._list, text="Tải thêm", fg_color="gray50")
            more_btn.configure(command=lambda b=more_btn: (b.configure(text="Đang tải…", state="disabled"), self._reload_cx(more=True)))
            more_btn.pack(fill="x", pady=8)

    def _take_cx(self, x):
        def done(row):
            exam, qs = ex.shared_to_exam(row)
            if not exam:
                messagebox.showinfo("Cộng đồng", "Đề này không còn nữa (đã được gỡ hoặc bị ẩn) hoặc chưa có câu hỏi hợp lệ.", parent=self)
                self._cx = None
                return self._on_tab("Cộng đồng")
            self._take_shared(exam, qs)
        _bg(self, lambda: self._api().get_community(x["id"]), done)

    def _report(self, x):
        ReportDialog(self, self._api, x, lambda: (messagebox.showinfo("Cộng đồng", "Đã gửi báo cáo.", parent=self), setattr(self, "_cx", None), self._on_tab("Cộng đồng")))

    def _unpublish_item(self, x):
        if not messagebox.askyesno("Gỡ khỏi cộng đồng", f"Gỡ đề “{x['title']}” khỏi cộng đồng? Đề gốc của bạn vẫn còn.", parent=self):
            return

        def done(_r):
            self._cx = [c for c in (self._cx or []) if c["id"] != x["id"]]
            self._pub = {k: v for k, v in self._pub.items() if v["id"] != x["id"]}
            self._paint()
        _bg(self, lambda: self._api().unpublish(x["id"]), done)

    def _publish(self, e):
        if not e.get("n"):
            return messagebox.showinfo("Đăng lên cộng đồng", "Đề chưa có câu hỏi nên chưa đăng được.", parent=self)

        def changed(exam_id, pub):
            if pub:
                self._pub[exam_id] = pub
            else:
                self._pub.pop(exam_id, None)
            self._cx = None
            self._paint()
        PublishDialog(self, self._api, e, self._pub.get(e["id"]), changed)
