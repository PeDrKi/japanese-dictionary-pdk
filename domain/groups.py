"""
domain/groups.py — Nhóm "từ riêng" tự tạo (schema bản 16, khớp js/core.js bên web).

- 4 nhóm có sẵn (surname/given/place/org) đổi được tên / màu / trường riêng bằng 1 hàng ghi đè (builtin = khoá nhóm).
- Nhóm tự tạo: hàng card_groups với builtin NULL; cards.name_kind = id của nhóm.
- fields: chuỗi JSON [{"k","label"}] (tối đa 6) — các trường riêng; giá trị lưu ở cards.extra (chuỗi JSON {k: giá trị}).
Registry là danh sách hàng card_groups; nạp lười qua set_loader (database/_groups.py) hoặc set_name_groups (test).
"""
import json
import re

BUILTIN_KINDS = [("surname", "Họ", "#E5738B"), ("given", "Tên", "#F0A04B"),
                 ("place", "Địa danh", "#4EA9A0"), ("org", "Tổ chức / khác", "#8E7CC3")]
MAX_GROUP_FIELDS = 6
MAX_GROUP_NAME = 40
DEFAULT_COLOR = "#8E7CC3"

_ROWS = None          # None = chưa nạp
_LOADER = None


def set_loader(fn):
    global _LOADER, _ROWS
    _LOADER = fn
    _ROWS = None


def set_name_groups(rows):
    global _ROWS
    _ROWS = list(rows or [])


def invalidate():
    global _ROWS
    _ROWS = None


def _rows():
    global _ROWS
    if _ROWS is None:
        try:
            _ROWS = list(_LOADER()) if _LOADER else []
        except Exception:
            _ROWS = []
    return _ROWS


def safe_color(v) -> str:
    v = str(v or "")
    return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else ""


def parse_group_fields(v) -> list:
    data = v
    if isinstance(v, str):
        try:
            data = json.loads(v)
        except ValueError:
            data = []
    out = []
    for x in data if isinstance(data, list) else []:
        if isinstance(x, dict) and x.get("k") and str(x.get("label") or "").strip():
            out.append({"k": str(x["k"])[:24], "label": str(x["label"]).strip()[:30]})
        if len(out) >= MAX_GROUP_FIELDS:
            break
    return out


def dump_group_fields(fields) -> str:
    """Chuỗi JSON gọn; mã trường thiếu thì sinh mới (giữ mã cũ để dữ liệu đã nhập không mất)."""
    import secrets
    out, used = [], set()
    for f in fields or []:
        label = str(f.get("label") or "").strip()[:30]
        if not label:
            continue
        k = f.get("k") if f.get("k") and f.get("k") not in used else "f" + secrets.token_hex(3)
        used.add(k)
        out.append({"k": str(k)[:24], "label": label})
        if len(out) >= MAX_GROUP_FIELDS:
            break
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def all_name_groups(include_hidden: bool = False) -> list:
    """[{key, id, name, color, fields, builtin}] — 4 nhóm có sẵn (đã áp ghi đè) rồi các nhóm tự tạo.
    Nhóm có sẵn đã xóa (hàng ghi đè hidden=1) bị ẩn; include_hidden=True để liệt kê chúng (khôi phục)."""
    rows = _rows()
    gs = []
    for key, name, color in BUILTIN_KINDS:
        r = next((x for x in rows if x.get("builtin") == key), None)
        gs.append({"key": key, "id": r.get("id") if r else None, "name": (r and r.get("name")) or name,
                   "color": (r and safe_color(r.get("color"))) or color,
                   "fields": parse_group_fields(r.get("fields") if r else None), "builtin": True,
                   "hidden": bool(r and r.get("hidden"))})
    custom = sorted((x for x in rows if not x.get("builtin")),
                    key=lambda x: (x.get("sort_order") or 0, str(x.get("name") or "").lower()))
    for r in custom:
        gs.append({"key": r["id"], "id": r["id"], "name": r.get("name") or "", "color": safe_color(r.get("color")) or DEFAULT_COLOR,
                   "fields": parse_group_fields(r.get("fields")), "builtin": False})
    return gs if include_hidden else [g for g in gs if not g.get("hidden")]


def name_group(key):
    if not key:
        return None
    return next((g for g in all_name_groups() if g["key"] == key), None)


def safe_name_kind(v):
    v = str(v or "").strip()
    if not v:
        return None
    g = name_group(v) or name_group(v.lower())
    return g["key"] if g else None


def name_kind_label(v) -> str:
    g = name_group(v)
    return g["name"] if g else ""


def name_kind_color(v) -> str:
    g = name_group(v)
    return g["color"] if g else ""


def parse_extra(v) -> dict:
    data = v
    if isinstance(v, str):
        try:
            data = json.loads(v)
        except ValueError:
            data = None
    return data if isinstance(data, dict) else {}


def dump_extra(o):
    e = {str(k): str(v).strip()[:200] for k, v in (parse_extra(o) if not isinstance(o, dict) else o).items()
         if k and str(v if v is not None else "").strip()}
    return json.dumps(e, ensure_ascii=False, separators=(",", ":")) if e else None
