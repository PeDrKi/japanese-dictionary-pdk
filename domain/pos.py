"""pos.py — từ loại 2 cấp (khớp bản web). Giá trị lưu trong thẻ vẫn là mã phẳng (noun, verb, verb1…, adj_i…);
cây này chỉ dùng để CHỌN và LỌC: Động từ → (chưa rõ nhóm | nhóm 1 | 2 | 3), Tính từ → (đuôi い | đuôi な).
Khi lọc, chọn cha mà chưa chọn con dùng ký hiệu 'verb*' / 'adj*' = mọi con của nhóm đó."""

POS_TREE = [
    ("noun", None), ("verb", ("verb", "verb1", "verb2", "verb3")), ("adj", ("adj_i", "adj_na")),
    ("pronoun", None), ("particle", None), ("adverb", None), ("conjunction", None), ("interjection", None),
]
PARENT_LABEL = {
    "noun": "Danh từ", "verb": "Động từ", "adj": "Tính từ", "pronoun": "Đại từ", "particle": "Trợ từ",
    "adverb": "Trạng từ", "conjunction": "Liên từ", "interjection": "Thán từ",
}
KID_LABEL = {
    "verb": "Chưa rõ nhóm", "verb1": "Nhóm 1", "verb2": "Nhóm 2", "verb3": "Nhóm 3",
    "adj_i": "Đuôi い", "adj_na": "Đuôi な",
}
PARENT_IDS = [p for p, _ in POS_TREE]


def pos_parent(v):
    """'verb2' / 'verb*' → 'verb'; 'adj_i' → 'adj'; còn lại giữ nguyên; rỗng → ''."""
    if not v:
        return ""
    if v.startswith("verb"):
        return "verb"
    if v.startswith("adj"):
        return "adj"
    return v


def pos_kids(parent):
    return dict(POS_TREE).get(parent)


def pos_match(flt, pos):
    """Thẻ có từ loại `pos` có khớp bộ lọc `flt` không ('' = không lọc, 'verb*' = mọi động từ)."""
    if not flt:
        return True
    if flt.endswith("*"):
        return pos_parent(pos) == flt[:-1]
    return pos == flt


def pos_path(v):
    """Chuỗi hiển thị: 'Động từ › Nhóm 1', 'Tính từ › Đuôi い', 'Danh từ'. verb (chưa rõ nhóm) chỉ hiện 'Động từ'."""
    if not v:
        return ""
    par = pos_parent(v)
    if v == "verb" or v == par:
        return PARENT_LABEL.get(par, "")
    return f"{PARENT_LABEL[par]} › {KID_LABEL[v]}"


def pos_sql(token, col="c.pos"):
    """Điều kiện SQL cho bộ lọc từ loại → (câu điều kiện, tham số)."""
    if token.endswith("*"):
        kids = pos_kids(token[:-1]) or ()
        if kids:
            return f"{col} IN ({','.join('?' * len(kids))})", list(kids)
    return f"{col} = ?", [token]
