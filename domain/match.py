"""
domain/match.py — Ghép thẻ: kiểu cặp, thẻ đủ dữ liệu, chia lượt (thuần logic, không UI / DB).
Giống bản web (js/match.js): mỗi lượt tối đa 5 cặp; trong một lượt không có hai thẻ trùng vế trái hoặc vế phải.
"""
import random

ROUND_SIZE = 5
PAIR_COUNTS = (5, 10, 15, 20, 25)

# khóa → (nhãn, vế trái, vế phải)
PAIR_TYPES = {
    "meaning":   ("Chữ ↔ Nghĩa",         "jp",      "meaning"),
    "hanviet":   ("Chữ ↔ Hán Việt",      "jp",      "hanviet"),
    "kun":       ("Chữ ↔ Âm Kun",        "jp",      "kun"),
    "on":        ("Chữ ↔ Âm On",         "jp",      "on"),
    "romaji":    ("Chữ ↔ Romaji",        "jp",      "romaji"),
    "hv_kun":    ("Hán Việt ↔ Âm Kun",   "hanviet", "kun"),
    "hv_on":     ("Hán Việt ↔ Âm On",    "hanviet", "on"),
    "hv_romaji": ("Hán Việt ↔ Romaji",   "hanviet", "romaji"),
}
_FIELD = {"jp": "character", "meaning": "meaning_vi", "hanviet": "reading_hanviet",
          "kun": "reading_kun", "on": "reading_on", "romaji": "romaji"}


def side_text(card: dict, side: str) -> str:
    return (card.get(_FIELD[side]) or "").strip()


def eligible(cards, key):
    """Thẻ có đủ dữ liệu cả hai vế của kiểu cặp."""
    _, l, r = PAIR_TYPES[key]
    return [c for c in cards if side_text(c, l) and side_text(c, r)]


def build_rounds(cards, key, want_pairs, rng=random):
    """Chia thành các lượt ≤ ROUND_SIZE cặp, tổng ≤ want_pairs. Trả [] nếu không đủ để chơi (cần ≥ 2 cặp)."""
    _, l, r = PAIR_TYPES[key]
    pool = eligible(cards, key)
    rng.shuffle(pool)
    left = pool[: want_pairs * 2]            # dư để thay thẻ bị trùng vế
    rounds, taken = [], 0
    while left and taken < want_pairs:
        rnd, used_l, used_r, rest = [], set(), set(), []
        for c in left:
            a, b = side_text(c, l), side_text(c, r)
            if len(rnd) < ROUND_SIZE and taken + len(rnd) < want_pairs and a not in used_l and b not in used_r:
                rnd.append(c); used_l.add(a); used_r.add(b)
            else:
                rest.append(c)
        if not rnd:
            break
        rounds.append(rnd); taken += len(rnd); left = rest
    if len(rounds) > 1 and len(rounds[-1]) == 1:
        rounds.pop()
    if len(rounds) == 1 and len(rounds[0]) < 2:
        return []
    return rounds
