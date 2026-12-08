"""
domain/compound.py — Ghép kanji thành từ (thuần logic, không UI / DB). Giống bản web (js/compound.js).
Cách đọc / Hán Việt tự ghép chỉ là GỢI Ý từ các thẻ kanji đã có (âm On có thể biến âm) — người dùng kiểm tra lại.
"""
import re

_SPLIT = re.compile(r"[,、;／/・]")


def is_kanji_char(ch: str) -> bool:
    return bool(ch) and "一" <= ch <= "鿿"


def kata_to_hira(s: str) -> str:
    return "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in (s or ""))


def first_of(v) -> str:
    return _SPLIT.split(v or "")[0].strip()


def clean_reading(v) -> str:
    return re.sub(r"[.\-]", "", kata_to_hira(first_of(v)))


def compounds_of(cards, kanji: str) -> list:
    """Từ (không phải thẻ kanji) ≥ 2 chữ có chứa kanji này."""
    return [c for c in cards if c.get("type") != "kanji" and len(c.get("character") or "") >= 2 and kanji in (c.get("character") or "")]


def kanji_index(cards) -> dict:
    m = {}
    for c in cards:
        if c.get("type") != "kanji":
            continue
        cur = m.get(c.get("character"))
        if cur is None or (not cur.get("reading_hanviet") and c.get("reading_hanviet")):   # trùng chữ → ưu tiên thẻ có Hán Việt
            m[c["character"]] = c
    return m


def build_compound(cards, chars) -> dict:
    idx = kanji_index(cards)
    word = "".join(chars)
    parts = [idx.get(ch) for ch in chars]
    hv = [first_of((p or {}).get("reading_hanviet")).lower() for p in parts]
    on = [clean_reading((p or {}).get("reading_on")) for p in parts]
    existing = next((c for c in cards if c.get("type") != "kanji" and c.get("character") == word), None)
    return {
        "word": word,
        "hanviet": " ".join(hv) if chars and all(hv) else "",
        "kana": "".join(on) if chars and all(on) else "",
        "hints": [{"ch": ch, "meaning": first_of((parts[i] or {}).get("meaning_vi")), "hanviet": hv[i], "on": on[i]} for i, ch in enumerate(chars)],
        "existing": existing,
    }


def words_from_kanji(cards, chars) -> list:
    """Từ đã có mà MỌI chữ kanji của nó nằm trong tập đã chọn (≥ 2 chữ kanji)."""
    s = set(chars)
    out = []
    for c in cards:
        if c.get("type") == "kanji":
            continue
        ks = [ch for ch in (c.get("character") or "") if is_kanji_char(ch)]
        if len(ks) >= 2 and all(k in s for k in ks):
            out.append(c)
    return out
