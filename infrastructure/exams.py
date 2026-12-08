"""
infrastructure/exams.py — Phòng thi thử (schema Supabase 20–23): đề trắc nghiệm tự soạn, mức độ, ngân hàng câu hỏi + nhãn, chia sẻ bằng link, đăng lên cộng đồng, thi thử, lịch sử.

Phần đầu là LOGIC THUẦN (không mạng, không giao diện — kiểm thử được), khớp từng hàm với js/exam.js của bản web:
mỗi câu 2–4 lựa chọn, 1–2 đáp án đúng, chấm "đủ và chỉ đúng", trộn câu / lựa chọn, tạo chi tiết bài thi để lưu.
Phần sau (`Exams`) gọi bảng exams / exam_questions / exam_attempts và hàm `save_exam` qua CloudSync._request.
Chỉ chạy khi có mạng + đã đăng nhập Sync; quyền (RLS), giới hạn 50 đề / 200 câu / 500 bài do máy chủ kiểm.
"""
import random
import re

from infrastructure.cloud_sync import CloudSyncError

EX_MAX = {"exams": 50, "questions": 200, "attempts": 500, "minutes": 300,
          "title": 120, "desc": 1000, "q": 1000, "opt": 300, "expl": 1000, "bank": 2000}
NEED_V23 = ("Máy chủ chưa có Phòng thi thử / ngân hàng câu hỏi / chia sẻ đề / cộng đồng: hãy chạy lại TOÀN BỘ file schema.sql (bản 23) "
            "trong Supabase → SQL Editor rồi thử lại.")


# ═══ LOGIC THUẦN ═════════════════════════════════════════════════════════════
# Mức độ: 1 Dễ, 2 Trung bình, 3 Khó, 4 Rất khó; None = chưa gán
LEVELS = [(1, "Dễ"), (2, "Trung bình"), (3, "Khó"), (4, "Rất khó")]


def level(v):
    """Chuẩn hoá mức độ: số nguyên 1–4 hoặc None."""
    if isinstance(v, bool) or v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) and 1 <= f <= 4 else None


def level_name(v):
    lv = level(v)
    return LEVELS[lv - 1][1] if lv else "Chưa gán"


def auto_level(levels):
    """Mức tự tính: trung bình các câu đã gán (làm tròn lên .5); không câu nào gán → None."""
    ls = [x for x in (level(v) for v in (levels or [])) if x is not None]
    return min(4, max(1, int(sum(ls) / len(ls) + 0.5))) if ls else None


def exam_level(exam, levels):
    """Mức hiển thị của đề: người ra đề chọn tay thì dùng, không thì tự tính từ các câu."""
    return level((exam or {}).get("difficulty")) or auto_level(levels)


def blank_question():
    return {"question": "", "options": ["", ""], "correct": [], "explanation": "", "difficulty": None}


def normalize(q):
    """Cắt khoảng trắng, bỏ lựa chọn trống (đánh số lại đáp án đúng), bỏ chỉ số đúng thừa / trùng."""
    keep, mp = [], {}
    for i, o in enumerate(q.get("options") or []):
        t = str(o if o is not None else "").strip()
        if t:
            mp[i] = len(keep)
            keep.append(t)
    correct = sorted({mp[i] for i in (q.get("correct") or []) if i in mp})
    return {"question": str(q.get("question") or "").strip(), "options": keep, "correct": correct,
            "explanation": str(q.get("explanation") or "").strip(), "difficulty": level(q.get("difficulty"))}


def validate_question(q):
    """'' nếu hợp lệ, ngược lại là câu báo lỗi tiếng Việt (q đã qua normalize). Khớp ràng buộc exam_q_ok của schema."""
    if not q["question"]:
        return "chưa có nội dung câu hỏi"
    if len(q["question"]) > EX_MAX["q"]:
        return f"câu hỏi quá dài (tối đa {EX_MAX['q']} ký tự)"
    n = len(q["options"])
    if n < 2 or n > 4:
        return "cần 2–4 lựa chọn (không để trống)"
    if len(set(q["options"])) != n:
        return "các lựa chọn không được trùng nhau"
    if any(len(o) > EX_MAX["opt"] for o in q["options"]):
        return f"mỗi lựa chọn tối đa {EX_MAX['opt']} ký tự"
    if len(q["correct"]) < 1:
        return "chưa chọn đáp án đúng"
    if len(q["correct"]) > 2:
        return "tối đa 2 đáp án đúng"
    if len(q["correct"]) >= n:
        return "phải có ít nhất 1 lựa chọn sai"
    if len(q["explanation"]) > EX_MAX["expl"]:
        return f"giải thích tối đa {EX_MAX['expl']} ký tự"
    return ""


def validate(ed):
    """Kiểm tra cả đề. → (lỗi, vị trí câu lỗi hoặc -1, payload cho save_exam). Lỗi '' thì payload dùng được."""
    title = str(ed.get("title") or "").strip()
    if not title:
        return "Chưa đặt tên đề thi", -1, None
    if len(title) > EX_MAX["title"]:
        return f"Tên đề tối đa {EX_MAX['title']} ký tự", -1, None
    if len(str(ed.get("description") or "")) > EX_MAX["desc"]:
        return f"Mô tả tối đa {EX_MAX['desc']} ký tự", -1, None
    lim = None
    raw = str(ed.get("time_limit_min") if ed.get("time_limit_min") is not None else "").strip()
    if raw != "":
        try:
            f = float(raw)
            ok = f == int(f)
            lim = int(f)
        except (ValueError, OverflowError):
            ok = False
        if not ok or lim < 1 or lim > EX_MAX["minutes"]:
            return f"Thời gian làm bài là số phút từ 1 đến {EX_MAX['minutes']} (để trống = không giới hạn)", -1, None
    qs_in = ed.get("questions") or []
    if not qs_in:
        return "Đề cần ít nhất 1 câu hỏi", -1, None
    if len(qs_in) > EX_MAX["questions"]:
        return f"Mỗi đề tối đa {EX_MAX['questions']} câu", -1, None
    qs = []
    for i, q0 in enumerate(qs_in):
        q = normalize(q0)
        e = validate_question(q)
        if e:
            return f"Câu {i + 1}: {e}", i, None
        qs.append(q)
    payload = {"title": title, "description": str(ed.get("description") or "").strip(), "time_limit_min": lim,
               "show_count": bool(ed.get("show_count")), "shuffle_questions": bool(ed.get("shuffle_questions")),
               "shuffle_options": bool(ed.get("shuffle_options")), "difficulty": level(ed.get("difficulty")), "questions": qs}
    if ed.get("id"):
        payload["id"] = ed["id"]
    return "", -1, payload


def shuffle(seq, rnd=random.random):
    a = list(seq)
    for i in range(len(a) - 1, 0, -1):
        j = int(rnd() * (i + 1))
        a[i], a[j] = a[j], a[i]
    return a


def build_run(exam, questions, rnd=random.random):
    """Dựng bài làm: trộn câu / lựa chọn nếu đề bật. Mỗi mục {q, o (theo thứ tự hiển thị), c (chỉ số đúng, đã sắp), e}."""
    qs = shuffle(questions, rnd) if exam.get("shuffle_questions") else list(questions)
    out = []
    for src in qs:
        idx = list(range(len(src["options"])))
        order = shuffle(idx, rnd) if exam.get("shuffle_options") else idx
        right = set(src["correct"])
        out.append({"q": src["question"], "o": [src["options"][i] for i in order],
                    "c": sorted(k for k, i in enumerate(order) if i in right), "e": src.get("explanation") or "",
                    "d": level(src.get("difficulty"))})
    return out


def max_pick(item, show_count):
    """Số lựa chọn tối đa được tick: hiện "Chọn N" → đúng N; ẩn → tối đa 2 (không lộ số đáp án đúng)."""
    return min(len(item["c"]) if show_count else 2, len(item["o"]))


def toggle(chosen, i, mx):
    """Bật/tắt một lựa chọn. chosen giữ theo thứ tự bấm; vượt mx thì bỏ lựa chọn bấm sớm nhất."""
    if i in chosen:
        return [x for x in chosen if x != i]
    nxt = list(chosen) + [i]
    while len(nxt) > mx:
        nxt.pop(0)
    return nxt


def grade(item, chosen):
    """Đúng khi chọn ĐỦ và CHỈ các đáp án đúng."""
    return sorted(chosen) == sorted(item["c"])


def score(items, answers):
    return sum(1 for i, it in enumerate(items) if grade(it, answers[i] if i < len(answers) else []))


def detail(items, answers):
    """Chi tiết lưu vào exam_attempts.detail: [{q, o, c, a, e}] theo thứ tự hiển thị (giống bản web)."""
    return [{"q": it["q"], "o": it["o"], "c": it["c"], "a": sorted(answers[i] if i < len(answers) else []), "e": it["e"], "d": level(it.get("d"))}
            for i, it in enumerate(items)]


def detail_ok(d):
    return sorted(d["a"]) == sorted(d["c"])


def fmt_dur(sec):
    sec = max(0, int(sec + 0.5))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def pct(sc, total):
    return int(sc / total * 100 + 0.5) if total else 0


def limit_text(m):
    return f"{m} phút" if m else "không giới hạn giờ"


def level_stats(detail_rows):
    """Thống kê theo mức từ chi tiết bài thi: [{v (1–4, 0 = chưa gán), total, ok}] — rỗng nếu không câu nào được gán mức."""
    if not any(level(d.get("d")) for d in detail_rows):
        return []
    m = {}
    for d in detail_rows:
        v = level(d.get("d")) or 0
        r = m.setdefault(v, {"v": v, "total": 0, "ok": 0})
        r["total"] += 1
        r["ok"] += 1 if detail_ok(d) else 0
    return sorted(m.values(), key=lambda r: r["v"] or 9)


def filter_levels(questions, levels):
    """Lọc câu theo tập mức (gồm 1–4 và/hoặc 0 = chưa gán)."""
    return [q for q in questions if (level(q.get("difficulty")) or 0) in levels]


def level_counts(questions):
    c = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
    for q in questions:
        c[level(q.get("difficulty")) or 0] += 1
    return c


def draw(bank, counts, rnd=random.random):
    """Bốc ngẫu nhiên từ ngân hàng: counts = {1: n, 2: n, 3: n, 4: n} → (danh sách câu, {mức: số câu thiếu})."""
    picked, short = [], {}
    for v in (1, 2, 3, 4):
        try:
            want = max(0, int(float(counts.get(v) or 0)))
        except (TypeError, ValueError):
            want = 0
        pool = [q for q in bank if level(q.get("difficulty")) == v]
        picked.extend(shuffle(pool, rnd)[:want])
        if want > len(pool):
            short[v] = want - len(pool)
    return picked, short


def q_key(q):
    """Khoá nhận biết câu trùng (nội dung + tập lựa chọn, không phân biệt thứ tự lựa chọn)."""
    return str(q.get("question") or "").strip() + "\x01" + "\x01".join(sorted(str(o).strip() for o in (q.get("options") or [])))


def copy_q(q):
    """Bản sao một câu (từ đề hoặc ngân hàng) — chỉ giữ trường nội dung (và nhãn nếu câu có trường 'tags')."""
    out = {"question": q["question"], "options": list(q["options"]), "correct": list(q["correct"]),
           "explanation": q.get("explanation") or "", "difficulty": level(q.get("difficulty"))}
    if q.get("tags") is not None:
        out["tags"] = tags_of(q)
    return out


# ── Nhãn (tag) của câu trong ngân hàng ──
EX_TAG = {"count": 10, "len": 30}


def parse_tags(value):
    """'ngữ pháp, N3; kanji' → ['ngữ pháp', 'N3', 'kanji']: tách theo , ; 、 và xuống dòng, gọn khoảng trắng,
    bỏ rỗng, bỏ trùng (không phân biệt hoa thường, giữ cách viết đầu tiên). Nhận chuỗi hoặc danh sách."""
    import re
    parts = list(value) if isinstance(value, (list, tuple)) else re.split(r"[,;，、；\n]+", str(value or ""))
    seen, out = set(), []
    for t in parts:
        t = " ".join(str(t if t is not None else "").split())
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def validate_tags(tags):
    """'' nếu hợp lệ. Khớp ràng buộc exam_tags_ok của schema (tối đa 10 nhãn, mỗi nhãn 1–30 ký tự)."""
    if len(tags) > EX_TAG["count"]:
        return f"mỗi câu tối đa {EX_TAG['count']} nhãn"
    for t in tags:
        if len(t) > EX_TAG["len"]:
            return f"nhãn “{t[:12]}…” dài quá {EX_TAG['len']} ký tự"
    return ""


def tags_of(q):
    return parse_tags(q.get("tags") or [])


def has_tag(q, tag):
    return not tag or any(t.lower() == str(tag).lower() for t in tags_of(q))


def filter_tag(questions, tag):
    return [q for q in questions if has_tag(q, tag)]


def all_tags(bank):
    """Các nhãn đang dùng: [(nhãn, số câu)] — nhiều câu nhất trước, bằng nhau thì theo tên."""
    m = {}
    for q in bank:
        for t in tags_of(q):
            k = t.lower()
            m.setdefault(k, [t, 0])[1] += 1
    return sorted(((v[0], v[1]) for v in m.values()), key=lambda x: (-x[1], x[0].lower()))


def plan_tag_changes(qs, add, drop):
    """Gắn / gỡ nhãn hàng loạt: → ([(nhãn mới, [id câu])...], lỗi). Gom các câu có cùng kết quả để cập nhật một lượt;
    câu không đổi thì bỏ qua; có câu vượt giới hạn nhãn thì trả lỗi và không đổi gì."""
    drop = {str(t).lower() for t in drop}
    groups = {}
    for q in qs:
        cur = tags_of(q)
        nxt = parse_tags([t for t in cur if t.lower() not in drop] + list(add))
        err = validate_tags(nxt)
        if err:
            return [], err
        if nxt != cur:
            groups.setdefault(tuple(nxt), []).append(q["id"])
    return [(list(k), ids) for k, ids in groups.items()], ""


def community_term(text):
    """Làm sạch từ khóa tìm: bỏ ký tự có nghĩa đặc biệt trong bộ lọc PostgREST / ilike để gõ gì cũng không làm hỏng truy vấn."""
    return re.sub(r"\s+", " ", re.sub(r"[,()%_\\*\"'`;:&|<>]", " ", str(text or ""))).strip()[:60]


def shared_to_exam(data):
    """Dữ liệu một đề nhận từ link chia sẻ / cộng đồng (dict có title, description, time_limit_min, show_count, shuffle_*, difficulty,
    questions) → (exam, câu hỏi hợp lệ). Không có câu hợp lệ nào → (None, [])."""
    if not isinstance(data, dict):
        return None, []
    qs = [q for q in (normalize(x) for x in (data.get("questions") or []) if isinstance(x, dict)) if not validate_question(q)]
    if not qs:
        return None, []
    try:
        mins = int(data.get("time_limit_min") or 0) or None
    except (TypeError, ValueError):
        mins = None
    exam = {"id": None, "title": str(data.get("title") or "Đề thi")[:EX_MAX["title"]], "description": str(data.get("description") or ""),
            "time_limit_min": mins, "show_count": data.get("show_count") is not False,
            "shuffle_questions": bool(data.get("shuffle_questions")), "shuffle_options": bool(data.get("shuffle_options")),
            "difficulty": level(data.get("difficulty"))}
    return exam, qs


# ── Link chia sẻ (schema 22) ──
def extract_token(text):
    """Lấy mã chia sẻ (24 ký tự hex) từ link dạng …?thi=<mã> hoặc từ chính mã; không có thì ''."""
    import re
    t = str(text or "").strip()
    m = re.search(r"[?&#]thi=([0-9a-fA-F]{24})(?![0-9a-zA-Z])", t) or re.fullmatch(r"([0-9a-fA-F]{24})", t)
    return m.group(1).lower() if m else ""


def share_link(base_url, token):
    """Ghép link đầy đủ từ địa chỉ web của ứng dụng + mã; không biết địa chỉ web thì trả về chính mã."""
    base = str(base_url or "").strip()
    if not base:
        return token
    if not base.lower().startswith(("http://", "https://")):
        base = "https://" + base
    base = base.split("?")[0].split("#")[0]
    return f"{base}?thi={token}"


# ═══ MẠNG ════════════════════════════════════════════════════════════════════
class Exams:
    def __init__(self, syncer):
        self.s = syncer

    def _fail(self, r, what):
        code, msg = self.s._err(r)
        if code in ("42883", "PGRST202", "42P01", "PGRST205") or "does not exist" in msg or "Could not find the" in msg:
            raise CloudSyncError(NEED_V23)
        if r.status_code == 401:
            raise CloudSyncError("Phiên đăng nhập không hợp lệ — hãy đăng nhập lại trong hộp thoại Sync.")
        raise CloudSyncError(f"{what}: {msg}")

    def _get(self, table, params, what):
        r = self.s._request("GET", table, params)
        if r.status_code >= 400:
            self._fail(r, what)
        return r.json()

    def _get_all(self, table, params, what, page=1000):
        out, off = [], 0
        while True:
            rows = self._get(table, {**params, "limit": page, "offset": off}, what)
            out.extend(rows)
            if len(rows) < page:
                return out
            off += page

    # ── đọc ──
    def list_exams(self):
        """→ list đề (mới sửa trước), mỗi đề thêm khóa 'n' = số câu."""
        rows = self._get_all("exams", {"select": "*", "order": "updated_at.desc,id"}, "Tải danh sách đề")
        lv = {}
        for q in self._get_all("exam_questions", {"select": "exam_id,difficulty", "order": "id"}, "Đếm câu hỏi"):
            lv.setdefault(q["exam_id"], []).append(q.get("difficulty"))
        for e in rows:
            e["levels"] = lv.get(e["id"], [])
            e["n"] = len(e["levels"])
        return rows

    def list_attempts(self):
        """→ lịch sử bài thi (mới trước), KHÔNG kèm chi tiết từng câu (tải khi mở)."""
        return self._get_all("exam_attempts", {
            "select": "id,exam_id,exam_title,total,score,duration_sec,timed_out,created_at",
            "order": "created_at.desc,id"}, "Tải lịch sử")

    def questions(self, exam_id):
        return self._get_all("exam_questions", {"select": "*", "exam_id": f"eq.{exam_id}", "order": "position"}, "Tải câu hỏi")

    def attempt(self, attempt_id):
        rows = self._get("exam_attempts", {"select": "*", "id": f"eq.{attempt_id}"}, "Tải bài thi")
        return rows[0] if rows else None

    # ── ngân hàng câu hỏi (schema 21) ──
    def list_bank(self):
        rows = self._get_all("exam_bank", {"select": "*", "order": "created_at.desc,id"}, "Tải ngân hàng câu hỏi")
        return rows

    def bank_add(self, rows):
        """Thêm nhiều câu một lượt (mỗi hàng: question, options, correct, explanation, difficulty, tags)."""
        r = self.s._request("POST", "exam_bank", json_body=list(rows), prefer="return=minimal")
        if r.status_code >= 400:
            self._fail(r, "Lưu vào ngân hàng")

    def bank_update(self, bank_id, row):
        r = self.s._request("PATCH", "exam_bank", {"id": f"eq.{bank_id}"}, json_body=row, prefer="return=minimal")
        if r.status_code >= 400:
            self._fail(r, "Sửa câu hỏi")

    def bank_update_ids(self, ids, row):
        """Cập nhật cùng một giá trị (vd. {"tags": [...]}) cho nhiều câu một lượt."""
        ids = list(ids)
        if not ids:
            return
        r = self.s._request("PATCH", "exam_bank", {"id": "in.(" + ",".join(ids) + ")"}, json_body=row, prefer="return=minimal")
        if r.status_code >= 400:
            self._fail(r, "Cập nhật câu hỏi")

    def bank_delete(self, ids):
        ids = list(ids)
        if not ids:
            return
        r = self.s._request("DELETE", "exam_bank", {"id": "in.(" + ",".join(ids) + ")"})
        if r.status_code >= 400:
            self._fail(r, "Xóa câu hỏi")

    # ── chia sẻ bằng link (schema 22) ──
    def list_shares(self):
        """→ {exam_id: token}. Máy chủ chưa lên bản 22 thì trả {} (chỉ mất tính năng chia sẻ)."""
        r = self.s._request("GET", "exam_shares", {"select": "exam_id,token"})
        if r.status_code >= 400:
            return {}
        return {x["exam_id"]: x["token"] for x in r.json()}

    def share(self, exam_id):
        """Tạo (hoặc lấy lại) link của một đề của mình → token."""
        r = self.s._request("POST", "rpc/share_exam", json_body={"p_exam": exam_id})
        if r.status_code >= 400:
            self._fail(r, "Tạo link chia sẻ")
        return r.json()

    def unshare(self, exam_id):
        r = self.s._request("DELETE", "exam_shares", {"exam_id": f"eq.{exam_id}"})
        if r.status_code >= 400:
            self._fail(r, "Thu hồi link")

    def get_shared(self, token):
        """Nội dung đề theo link (dict: title, description, …, questions) hoặc None nếu link sai / đã thu hồi."""
        r = self.s._request("POST", "rpc/get_shared_exam", json_body={"p_token": token})
        if r.status_code >= 400:
            self._fail(r, "Mở link chia sẻ")
        return r.json()

    def import_shared(self, token):
        """Sao chép đề từ link về tài khoản của mình → id đề mới."""
        r = self.s._request("POST", "rpc/import_shared_exam", json_body={"p_token": token})
        if r.status_code >= 400:
            self._fail(r, "Lưu bản sao đề")
        return r.json()

    # ── cộng đồng (schema 23): chỉ xem + thi; đăng / gỡ / báo cáo qua hàm máy chủ ──
    COMMUNITY_COLS = ("id,created_by,source_exam,title,description,time_limit_min,show_count,difficulty,owner_name,"
                      "n_questions,published,created_at,updated_at")

    COMMUNITY_PAGE = 20
    COMMUNITY_SORTS = {"new": "updated_at.desc,id", "old": "updated_at.asc,id", "name": "title.asc,id", "size": "n_questions.desc,updated_at.desc,id"}

    def list_community(self, q="", level="", sort="new", offset=0, limit=COMMUNITY_PAGE):
        """→ (các đề của một trang, còn trang sau không). Tìm / lọc mức / sắp xếp chạy ở máy chủ; không kèm nội dung câu hỏi.
        level: "" = mọi mức, "0" = chưa có mức, "1".."4". Đề bị ẩn chỉ hiện với chủ đề (và quản trị)."""
        params = {"select": self.COMMUNITY_COLS, "order": self.COMMUNITY_SORTS.get(sort, self.COMMUNITY_SORTS["new"]),
                  "limit": limit + 1, "offset": max(0, int(offset or 0))}          # lấy thêm 1 hàng để biết còn nữa không
        lv = str(level or "")
        if lv == "0":
            params["difficulty"] = "is.null"
        elif lv in ("1", "2", "3", "4"):
            params["difficulty"] = f"eq.{lv}"
        t = community_term(q)
        if t:
            params["or"] = f"(title.ilike.*{t}*,owner_name.ilike.*{t}*,description.ilike.*{t}*)"
        rows = self._get("community_exams", params, "Tải đề cộng đồng")
        return rows[:limit], len(rows) > limit

    def get_community(self, cid):
        """Một đề cộng đồng đầy đủ (kèm questions) hoặc None nếu không còn / bị ẩn."""
        rows = self._get("community_exams", {"select": "*", "id": f"eq.{cid}"}, "Mở đề cộng đồng")
        return rows[0] if rows else None

    def uid(self):
        """id tài khoản đang đăng nhập (có sau lần gọi API đầu tiên), hoặc None."""
        return getattr(getattr(self.s, "auth", None), "user_id", None)

    def my_published(self, user_id):
        """→ {id đề gốc: {"id": id bản đăng, "published": bool}}. Chưa có schema 23 thì {} (chỉ mất tính năng đăng)."""
        r = self.s._request("GET", "community_exams", {"select": "id,source_exam,published", "created_by": f"eq.{user_id}"})
        if r.status_code >= 400:
            return {}
        return {x["source_exam"]: {"id": x["id"], "published": x["published"]} for x in r.json() if x.get("source_exam")}

    def publish(self, exam_id, name=""):
        """Đăng (hoặc cập nhật bản đã đăng của) đề của mình → id bản đăng."""
        r = self.s._request("POST", "rpc/publish_community_exam", json_body={"p_exam": exam_id, "p_display_name": (name or "").strip() or None})
        if r.status_code >= 400:
            self._fail(r, "Đăng đề lên cộng đồng")
        return r.json()

    def unpublish(self, cid):
        r = self.s._request("POST", "rpc/unpublish_community_exam", json_body={"p_id": cid})
        if r.status_code >= 400:
            self._fail(r, "Gỡ đề khỏi cộng đồng")

    def report(self, cid, reason):
        r = self.s._request("POST", "rpc/report_community_exam", json_body={"p_id": cid, "p_reason": (reason or "").strip()})
        if r.status_code >= 400:
            self._fail(r, "Báo cáo đề")

    # ── ghi ──
    def save(self, payload):
        """Lưu đề + câu hỏi nguyên khối (hàm save_exam) → id đề."""
        r = self.s._request("POST", "rpc/save_exam", json_body={"p": payload})
        if r.status_code >= 400:
            self._fail(r, "Lưu đề")
        try:
            return r.json()
        except Exception:
            return None

    def delete_exam(self, exam_id):
        r = self.s._request("DELETE", "exams", {"id": f"eq.{exam_id}"})
        if r.status_code >= 400:
            self._fail(r, "Xóa đề")

    def delete_attempt(self, attempt_id):
        r = self.s._request("DELETE", "exam_attempts", {"id": f"eq.{attempt_id}"})
        if r.status_code >= 400:
            self._fail(r, "Xóa bài thi")

    def add_attempt(self, row):
        r = self.s._request("POST", "exam_attempts", json_body=row, prefer="return=minimal")
        if r.status_code >= 400:
            self._fail(r, "Lưu kết quả")

    @staticmethod
    def attempt_row(exam_id, title, items, answers, started_at, now, limit_min, timed_out):
        """Dựng hàng exam_attempts từ bài làm (thời gian không vượt giới hạn khi hết giờ, tối đa 24h như ràng buộc)."""
        dur = min(86400, max(0, int(now - started_at + 0.5)))
        if timed_out and limit_min:
            dur = min(dur, limit_min * 60)
        return {"exam_id": exam_id, "exam_title": title, "total": len(items), "score": score(items, answers),
                "duration_sec": dur, "limit_min": limit_min or None, "timed_out": bool(timed_out),
                "detail": detail(items, answers)}
