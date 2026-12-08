"""
domain/senses.py — Tên riêng (name_kind) và nhiều nghĩa / từ loại cho một thẻ (schema bản 15). Thuần logic, khớp bản web.

- name_kind: None (thẻ thường) | 'surname' Họ | 'given' Tên | 'place' Địa danh | 'org' Tổ chức / thương hiệu / khác.
- senses: chuỗi JSON các nghĩa PHỤ [{"pos","reading","meaning"}]. Nghĩa chính vẫn ở pos / reading_kana / meaning_vi.
"""
import json

from domain.pos import pos_match
from domain.validators import MAX_MEANING_LEN, MAX_READING_LEN, normalize_pos, truncate

MAX_SENSES = 8

NAME_KINDS = {
    "surname": ("Họ", "#E5738B"),
    "given":   ("Tên", "#F0A04B"),
    "place":   ("Địa danh", "#4EA9A0"),
    "org":     ("Tổ chức / khác", "#8E7CC3"),
}
NAME_KIND_ORDER = ["surname", "given", "place", "org"]   # 4 nhóm CÓ SẴN; nhóm tự tạo xem domain/groups.py


def normalize_name_kind(v):
    """Khoá nhóm hợp lệ (có sẵn hoặc nhóm tự tạo đang tồn tại), ngược lại None."""
    from domain.groups import safe_name_kind
    return safe_name_kind(v)


def name_kind_label(v) -> str:
    from domain.groups import name_kind_label as f
    return f(v)


def name_kind_color(v) -> str:
    from domain.groups import name_kind_color as f
    return f(v)


def clean_senses(items) -> list:
    """Chuẩn hóa danh sách nghĩa phụ: bỏ dòng trống cả cách đọc lẫn nghĩa, cắt độ dài, từ loại không hợp lệ → '', tối đa MAX_SENSES."""
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        reading = truncate(str(it.get("reading") or "").strip(), MAX_READING_LEN)
        meaning = truncate(str(it.get("meaning") or "").strip(), MAX_MEANING_LEN)
        if not reading and not meaning:
            continue
        out.append({"pos": normalize_pos(it.get("pos")) or "", "reading": reading, "meaning": meaning})
        if len(out) >= MAX_SENSES:
            break
    return out


def parse_senses(text) -> list:
    """Chuỗi JSON → danh sách đã chuẩn hóa; lỗi / rỗng → []."""
    if not text:
        return []
    try:
        data = json.loads(text) if isinstance(text, str) else text
    except (ValueError, TypeError):
        return []
    return clean_senses(data) if isinstance(data, list) else []


def dump_senses(items):
    """Danh sách → chuỗi JSON gọn (khớp JSON.stringify bên web: không khoảng trắng, giữ nguyên tiếng Nhật); rỗng → None."""
    items = clean_senses(items)
    return json.dumps(items, ensure_ascii=False, separators=(",", ":")) if items else None


def card_pos_match(flt, card) -> bool:
    """Bộ lọc từ loại khớp nghĩa chính HOẶC bất kỳ nghĩa phụ."""
    if not flt:
        return True
    if pos_match(flt, card.get("pos")):
        return True
    return any(pos_match(flt, s.get("pos")) for s in parse_senses(card.get("senses")))


def sense_line(s) -> str:
    """Một dòng hiển thị: 'Động từ › Nhóm 1 · まなぶ · học'."""
    from domain.pos import pos_path
    return " · ".join(x for x in (pos_path(s.get("pos")), s.get("reading"), s.get("meaning")) if x)


def senses_sql(token, col="c.senses"):
    """Điều kiện SQL: nghĩa phụ (chuỗi JSON compact) có từ loại khớp bộ lọc → (cond, params). Dựa vào dạng "pos":"xxx"."""
    from domain.pos import pos_kids
    if token.endswith("*"):
        kids = pos_kids(token[:-1]) or ()
        if kids:
            return "(" + " OR ".join(f"{col} LIKE ?" for _ in kids) + ")", [f'%"pos":"{k}"%' for k in kids]
    return f"{col} LIKE ?", [f'%"pos":"{token}"%']
