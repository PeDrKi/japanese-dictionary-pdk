"""
infrastructure/exam_import.py — Nhập câu hỏi / đề thi từ file .xlsx hoặc .csv (schema 22). Logic thuần, không cần thư viện ngoài.
Cùng định dạng với bản web (js/eximport.js): Đề thi | Câu hỏi | A | B | C | D | Đáp án đúng | Giải thích | Mức độ | Nhãn.
Cột bắt buộc: Câu hỏi, A, B, Đáp án đúng. Tên cột không phân biệt hoa thường / dấu, thứ tự tùy ý.
.xlsx được đọc bằng zipfile + xml (không cần openpyxl); .xls cũ không hỗ trợ.
"""
import io
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from infrastructure import exams as ex

EXI_MAX = {"bytes": 5 * 1024 * 1024, "rows": 5000, "unzip": 30 * 1024 * 1024}

# file mẫu đi kèm ứng dụng (thư mục assets/ cạnh main.pyw)
TEMPLATE_XLSX = "mau-cau-hoi.xlsx"
TEMPLATE_CSV = "mau-cau-hoi.csv"


class ImportError_(Exception):
    """Lỗi đọc file nhập (thông báo tiếng Việt, hiển thị thẳng cho người dùng)."""


def key(s):
    """Bỏ dấu + chữ thường + chỉ giữ chữ/số: 'Đáp án đúng' → 'dap an dung'."""
    t = unicodedata.normalize("NFD", "" if s is None else str(s))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "d").lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _s(c):
    return "" if c is None else str(c).strip()


# ═══ CSV ═════════════════════════════════════════════════════════════════════
def parse_csv(text):
    """CSV → danh sách dòng (danh sách ô). Tự nhận dấu , ; hoặc Tab; ô có ngoặc kép, ngoặc kép đôi, xuống dòng trong ô, BOM."""
    text = str(text).lstrip("﻿") if str(text).startswith("﻿") else str(text)
    head = re.split(r"\r?\n", text, maxsplit=1)[0]
    cnt, q = {",": 0, ";": 0, "\t": 0}, False
    for ch in head:
        if ch == '"':
            q = not q
        elif not q and ch in cnt:
            cnt[ch] += 1
    d = ";" if cnt[";"] > cnt[","] and cnt[";"] >= cnt["\t"] else ("\t" if cnt["\t"] > cnt[","] else ",")
    rows, row, cur, inq, i, n = [], [], "", False, 0, len(text)
    while i < n:
        c = text[i]
        if inq:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    cur += '"'
                    i += 1
                else:
                    inq = False
            else:
                cur += c
        elif c == '"' and cur == "":
            inq = True
        elif c == d:
            row.append(cur)
            cur = ""
        elif c in "\r\n":
            if c == "\r" and i + 1 < n and text[i + 1] == "\n":
                i += 1
            row.append(cur)
            rows.append(row)
            row, cur = [], ""
        else:
            cur += c
        i += 1
    if cur != "" or row:
        row.append(cur)
        rows.append(row)
    return rows


# ═══ XLSX ════════════════════════════════════════════════════════════════════
def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _xml(data):
    """Phân tích XML; từ chối DOCTYPE/ENTITY (chặn 'bom XML')."""
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data[:65536].lower():
        raise ImportError_("File .xlsx chứa khai báo XML không an toàn nên không được đọc.")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise ImportError_("File .xlsx bị hỏng (XML không đọc được).")


def _si_text(el):
    """Văn bản của <si>/<is>: nối các <t>, bỏ phần phiên âm <rPh>."""
    out = []

    def walk(e):
        for ch in e:
            n = _local(ch.tag)
            if n == "rPh":
                continue
            if n == "t":
                out.append(ch.text or "")
            elif n in ("r",):
                walk(ch)
    walk(el)
    return "".join(out)


def shared_strings(data):
    if not data:
        return []
    return [_si_text(si) for si in _xml(data) if _local(si.tag) == "si"]


def col_index(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def sheet_rows(data, shared):
    """XML một sheet → danh sách dòng (ô dạng chuỗi); dòng/ô trống để '' (vị trí khớp số dòng/cột trong Excel)."""
    rows = []
    root = _xml(data)
    for rm in root.iter():
        if _local(rm.tag) != "row":
            continue
        try:
            ri = int(rm.get("r") or 0) or len(rows) + 1
        except ValueError:
            ri = len(rows) + 1
        ri -= 1
        if ri < 0 or ri > 1_048_576:
            continue
        cells, nxt = [], 0
        for cm in rm:
            if _local(cm.tag) != "c":
                continue
            ref = re.fullmatch(r"([A-Za-z]+)\d+", cm.get("r") or "")
            ci = col_index(ref.group(1)) if ref else nxt
            if ci < 0 or ci > 16384:
                continue
            t, v, isv = cm.get("t") or "", "", None
            for ch in cm:
                n = _local(ch.tag)
                if n == "v":
                    v = ch.text or ""
                elif n == "is":
                    isv = ch
            if t == "s":
                try:
                    k = int(v)
                    val = shared[k] if 0 <= k < len(shared) else ""
                except ValueError:
                    val = ""
            elif t == "inlineStr":
                val = _si_text(isv) if isv is not None else ""
            elif t == "b":
                val = "TRUE" if v == "1" else "FALSE"
            elif t == "e":
                val = ""
            else:
                val = v
            while len(cells) < ci:
                cells.append("")
            if len(cells) == ci:
                cells.append(val)
            else:
                cells[ci] = val
            nxt = ci + 1
        while len(rows) < ri:
            rows.append([])
        if len(rows) == ri:
            rows.append(cells)
        else:
            rows[ri] = cells
    return rows


def read_xlsx(data):
    """Đọc .xlsx (bytes) → (rows, tên sheet). Ưu tiên sheet tên 'Câu hỏi', không có thì sheet đầu tiên."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportError_("Không phải file .xlsx hợp lệ (không đọc được cấu trúc zip).")
    names = set(z.namelist())

    def text(name):
        if name not in names:
            return None
        if z.getinfo(name).file_size > EXI_MAX["unzip"]:
            raise ImportError_("File .xlsx giải nén ra quá lớn.")
        try:
            with z.open(name) as f:
                b = f.read(EXI_MAX["unzip"] + 1)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
            raise ImportError_("File .xlsx bị hỏng hoặc dùng kiểu nén chưa hỗ trợ — hãy lưu lại bằng Excel.")
        if len(b) > EXI_MAX["unzip"]:
            raise ImportError_("File .xlsx giải nén ra quá lớn.")
        return b

    wb, rels = text("xl/workbook.xml"), text("xl/_rels/workbook.xml.rels")
    if wb is None:
        raise ImportError_("Không phải file Excel (.xlsx) hợp lệ.")
    target = {}
    if rels:
        for r in _xml(rels):
            if _local(r.tag) != "Relationship":
                continue
            t = r.get("Target") or ""
            t = t[1:] if t.startswith("/") else posixpath.normpath("xl/" + t)
            target[r.get("Id")] = t
    sheets = []
    for s in _xml(wb).iter():
        if _local(s.tag) != "sheet":
            continue
        rid = next((v for k, v in s.attrib.items() if k == "r:id" or k.endswith("}id")), None)
        path = target.get(rid)
        if path and path in names:
            sheets.append((s.get("name") or "", path))
    if not sheets:
        if "xl/worksheets/sheet1.xml" in names:
            sheets.append(("Sheet1", "xl/worksheets/sheet1.xml"))
        else:
            raise ImportError_("File Excel không có sheet nào.")
    name, path = next((s for s in sheets if key(s[0]) == "cau hoi"), sheets[0])
    shared = shared_strings(text("xl/sharedStrings.xml"))
    return sheet_rows(text(path), shared), name


# ═══ NHẬN DẠNG CỘT + KIỂM TRA TỪNG DÒNG ══════════════════════════════════════
COLS = {
    "exam": ["de thi", "ten de", "ten de thi", "bo de", "exam", "exam title"],
    "question": ["cau hoi", "noi dung", "noi dung cau hoi", "question"],
    "a": ["a", "lua chon a", "dap an a", "option a"], "b": ["b", "lua chon b", "dap an b", "option b"],
    "c": ["c", "lua chon c", "dap an c", "option c"], "d": ["d", "lua chon d", "dap an d", "option d"],
    "correct": ["dap an dung", "dap an", "correct", "answer", "correct answer", "dung"],
    "explanation": ["giai thich", "explanation", "ghi chu"],
    "level": ["muc do", "muc", "level", "difficulty", "do kho"],
    "tags": ["nhan", "tag", "tags", "chu de", "nhan cau hoi"],
}
NAMES = {"question": "Câu hỏi", "a": "A", "b": "B", "correct": "Đáp án đúng"}
_LEVELS = {"1": 1, "de": 1, "easy": 1, "2": 2, "trung binh": 2, "tb": 2, "medium": 2, "3": 3, "kho": 3, "hard": 3,
           "4": 4, "rat kho": 4, "very hard": 4, "cuc kho": 4}


def parse_level(s):
    t = re.sub(r"^(\d+)\.0+$", r"\1", _s(s))
    k = key(t)
    if not k:
        return {"v": None}
    if k in _LEVELS:
        return {"v": _LEVELS[k]}
    return {"err": f"mức độ “{t[:20]}” không hợp lệ (dùng Dễ, Trung bình, Khó, Rất khó hoặc 1–4)"}


def parse_correct(s):
    """'B' → [1]; 'A,C' / 'AC' / 'A;C' / '1,3' → [0, 2]."""
    t = re.sub(r"^(\d+)\.0+$", r"\1", _s(s))
    if not t:
        return {"err": "chưa ghi đáp án đúng"}
    if not re.fullmatch(r"[A-Da-d1-4\s,;/|&+、，]+", t):
        return {"err": f"đáp án đúng “{t[:20]}” không hợp lệ — dùng A, B, C, D (vd. B hoặc A,C)"}
    return {"idx": sorted({"abcd1234".index(m.lower()) % 4 for m in re.findall(r"[A-Da-d1-4]", t)})}


def import_parse(rows):
    """rows → {error, items: [{line, exam, q, error}]}. q = {question, options, correct, explanation, difficulty, tags} đã chuẩn hoá. Dòng trống bị bỏ qua."""
    hi = next((i for i, r in enumerate(rows) if r and any(_s(c) for c in r)), -1)
    if hi < 0:
        return {"error": "File trống — không có dòng nào.", "items": []}
    keys = [key(c) for c in rows[hi]]
    col = {}
    for f, names in COLS.items():
        i = next((i for i, k in enumerate(keys) if k in names), -1)
        if i >= 0:
            col[f] = i
    miss = [f for f in NAMES if f not in col]
    if miss:
        return {"error": "Không thấy cột " + ", ".join(f"“{NAMES[f]}”" for f in miss) +
                " ở dòng tiêu đề (dòng đầu tiên có chữ). Hãy dùng file mẫu để có đúng tên cột.", "items": []}

    def get(r, f):
        return _s(r[col[f]]) if f in col and col[f] < len(r) else ""

    items = []
    for i in range(hi + 1, len(rows)):
        r = rows[i] or []
        if not any(_s(c) for c in r):
            continue
        it = {"line": i + 1, "exam": re.sub(r"\s+", " ", get(r, "exam")), "q": None, "error": ""}
        items.append(it)
        cor, lv = parse_correct(get(r, "correct")), parse_level(get(r, "level"))
        raw = [get(r, f) for f in "abcd"]
        if not get(r, "question"):
            it["error"] = "chưa có nội dung câu hỏi"
            continue
        if "err" in cor:
            it["error"] = cor["err"]
            continue
        empty = next((k for k in cor["idx"] if not raw[k]), None)
        if empty is not None:
            it["error"] = f"đáp án đúng là {'ABCD'[empty]} nhưng ô lựa chọn {'ABCD'[empty]} đang trống"
            continue
        if "err" in lv:
            it["error"] = lv["err"]
            continue
        q = ex.normalize({"question": get(r, "question"), "options": raw, "correct": cor["idx"],
                          "explanation": get(r, "explanation"), "difficulty": lv["v"]})
        q["tags"] = ex.parse_tags(get(r, "tags"))
        e = ex.validate_question(q) or (("nhãn: " + ex.validate_tags(q["tags"])) if ex.validate_tags(q["tags"]) else "")
        if e:
            it["error"] = e
            continue
        if len(it["exam"]) > ex.EX_MAX["title"]:
            it["error"] = f"tên đề quá dài (tối đa {ex.EX_MAX['title']} ký tự)"
            continue
        it["q"] = q
    if not items:
        return {"error": "File chỉ có dòng tiêu đề, chưa có câu hỏi nào.", "items": items}
    if len(items) > EXI_MAX["rows"]:
        return {"error": f"File có {len(items)} dòng — mỗi lần nhập tối đa {EXI_MAX['rows']} dòng.", "items": []}
    return {"error": "", "items": items}


def import_groups(items, default_title=""):
    """Gom các dòng hợp lệ thành đề theo cột 'Đề thi' (để trống → default_title). → [{title, questions, error}]"""
    dt = (default_title or "Đề nhập từ file")[:ex.EX_MAX["title"]]
    m = {}
    for it in items:
        if it["q"]:
            m.setdefault(it["exam"] or dt, []).append(it["q"])
    return [{"title": t, "questions": qs,
             "error": f"có {len(qs)} câu (mỗi đề tối đa {ex.EX_MAX['questions']})" if len(qs) > ex.EX_MAX["questions"] else ""}
            for t, qs in m.items()]


def import_dedupe(qs, bank):
    """Bỏ câu trùng (với ngân hàng đang có và trùng ngay trong file). → (fresh, số câu trùng)."""
    keys = {ex.q_key(q) for q in bank}
    fresh = []
    for q in qs:
        k = ex.q_key(q)
        if k not in keys:
            keys.add(k)
            fresh.append(q)
    return fresh, len(qs) - len(fresh)


def read_file(path):
    """Đọc file .xlsx / .csv / .txt → (rows, tên sheet). Lỗi → ImportError_ (thông báo tiếng Việt)."""
    import os
    try:
        size = os.path.getsize(path)
        if size > EXI_MAX["bytes"]:
            raise ImportError_(f"File quá lớn (tối đa {EXI_MAX['bytes'] // 1048576} MB).")
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise ImportError_(f"Không mở được file: {e.strerror or e}")
    name = str(path).lower()
    if name.endswith((".xlsx", ".xlsm")):
        return read_xlsx(data)
    if name.endswith(".xls"):
        raise ImportError_("Chưa đọc được file .xls (Excel cũ) — hãy mở bằng Excel rồi “Lưu thành” .xlsx hoặc .csv.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ImportError_("File .csv không phải mã hoá UTF-8 nên bị lỗi chữ. Hãy lưu lại bằng “CSV UTF-8 (được phân tách bằng dấu phẩy)”.")
    return parse_csv(text), ""
