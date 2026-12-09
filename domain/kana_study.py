"""
domain/kana_study.py — Học bảng chữ cái (hiragana + katakana): dữ liệu, tiến độ và logic phiên học. Thuần logic, không giao diện, không I/O.

Dùng chung cách làm với bản web (js/kana.js): cùng bảng chữ, cùng cách tính trạng thái, cùng cách ra câu hỏi.
Tiến độ chỉ lưu trên thiết bị này (settings.json) — không đồng bộ Supabase, nên bản web và bản desktop không chia sẻ tiến độ chữ cái.

Tiến độ: dict { "あ": [số lần đúng, số lần sai, chuỗi đúng liên tiếp] }.
Thời gian nhận diện: dict { "あ": [số lần, tổng ms, nhanh nhất ms] } — chỉ ghi cho câu trả lời đúng (quá 30 giây coi như bỏ dở, không ghi).
Trạng thái: new (chưa học) · learn (đang học) · hard (hay nhầm: từng sai và chưa đúng liền 2 lần) · known (đúng liền ≥ 3 lần).
"""
import random
from dataclasses import dataclass
from typing import Optional

# "chữ:romaji/cách-gõ-khác", "-" = ô trống trong bảng. Katakana suy ra từ hiragana (+0x60).
SPEC = [
    ("basic", "a", "あ:a い:i う:u え:e お:o"), ("basic", "ka", "か:ka き:ki く:ku け:ke こ:ko"),
    ("basic", "sa", "さ:sa し:shi/si す:su せ:se そ:so"), ("basic", "ta", "た:ta ち:chi/ti つ:tsu/tu て:te と:to"),
    ("basic", "na", "な:na に:ni ぬ:nu ね:ne の:no"), ("basic", "ha", "は:ha ひ:hi ふ:fu/hu へ:he ほ:ho"),
    ("basic", "ma", "ま:ma み:mi む:mu め:me も:mo"), ("basic", "ya", "や:ya - ゆ:yu - よ:yo"),
    ("basic", "ra", "ら:ra り:ri る:ru れ:re ろ:ro"), ("basic", "wa", "わ:wa - - - を:wo/o"), ("basic", "n", "ん:n/nn"),
    ("dak", "ga", "が:ga ぎ:gi ぐ:gu げ:ge ご:go"), ("dak", "za", "ざ:za じ:ji/zi ず:zu ぜ:ze ぞ:zo"),
    ("dak", "da", "だ:da ぢ:ji/di づ:zu/du で:de ど:do"), ("dak", "ba", "ば:ba び:bi ぶ:bu べ:be ぼ:bo"),
    ("dak", "pa", "ぱ:pa ぴ:pi ぷ:pu ぺ:pe ぽ:po"),
    ("yoon", "kya", "きゃ:kya きゅ:kyu きょ:kyo"), ("yoon", "sha", "しゃ:sha/sya しゅ:shu/syu しょ:sho/syo"),
    ("yoon", "cha", "ちゃ:cha/tya/cya ちゅ:chu/tyu/cyu ちょ:cho/tyo/cyo"), ("yoon", "nya", "にゃ:nya にゅ:nyu にょ:nyo"),
    ("yoon", "hya", "ひゃ:hya ひゅ:hyu ひょ:hyo"), ("yoon", "mya", "みゃ:mya みゅ:myu みょ:myo"),
    ("yoon", "rya", "りゃ:rya りゅ:ryu りょ:ryo"), ("yoon", "gya", "ぎゃ:gya ぎゅ:gyu ぎょ:gyo"),
    ("yoon", "ja", "じゃ:ja/zya/jya じゅ:ju/zyu/jyu じょ:jo/zyo/jyo"),
    ("yoon", "bya", "びゃ:bya びゅ:byu びょ:byo"), ("yoon", "pya", "ぴゃ:pya ぴゅ:pyu ぴょ:pyo"),
]
GROUPS = {"basic": "Âm cơ bản", "dak": "Âm đục và bán đục", "yoon": "Âm ghép"}
COLS = {"basic": 5, "dak": 5, "yoon": 3}
STAT_LABEL = {"new": "Chưa học", "learn": "Đang học", "hard": "Hay nhầm", "known": "Đã nhớ"}
SCRIPT_LABEL = {"hira": "Hiragana", "kata": "Katakana"}
# Phạm vi luyện: khóa → (nhãn, các nhóm). "hard" xử lý riêng (chữ đang học + hay nhầm).
SCOPES = {"basic": ("Cơ bản", ("basic",)), "dak": ("Cơ bản + đục", ("basic", "dak")),
          "yoon": ("Âm ghép", ("yoon",)), "all": ("Tất cả", ("basic", "dak", "yoon"))}
LIMITS = {0: "Không giới hạn", 3: "3 giây", 5: "5 giây", 10: "10 giây"}    # giới hạn thời gian mỗi chữ khi luyện (giây)
TIME_MAX_MS = 30000
MODES = {"pick": "Chữ → chọn romaji", "rpick": "Romaji → chọn chữ", "type": "Chữ → gõ romaji"}


def to_kata(s: str) -> str:
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)


@dataclass(frozen=True)
class Cell:
    ch: str            # hiragana gốc
    ro: str
    alt: tuple


@dataclass(frozen=True)
class Row:
    id: str
    grp: str
    cells: tuple       # Cell | None (ô trống)


@dataclass(frozen=True)
class Item:
    ch: str
    ro: str
    alt: tuple
    row: str
    grp: str
    sc: str            # "hira" | "kata"
    pair: str          # chữ tương ứng ở bảng kia
    dup: bool          # cách đọc trùng chữ đứng trước (ぢ=ji, づ=zu): không dùng cho câu "romaji → chọn chữ"


def _parse(spec: str):
    out = []
    for tok in spec.split(" "):
        if tok == "-":
            out.append(None)
            continue
        ch, r = tok.split(":")
        ro, *alt = r.split("/")
        out.append(Cell(ch, ro, tuple(alt)))
    return tuple(out)


ROWS = [Row(rid, grp, _parse(spec)) for grp, rid, spec in SPEC]
ITEMS: list = []
BY: dict = {}


def _build():
    for sc in ("hira", "kata"):
        seen = set()
        for row in ROWS:
            for c in row.cells:
                if c is None:
                    continue
                ch = c.ch if sc == "hira" else to_kata(c.ch)
                it = Item(ch, c.ro, c.alt, row.id, row.grp, sc, to_kata(c.ch) if sc == "hira" else c.ch, c.ro in seen)
                seen.add(c.ro)
                ITEMS.append(it)
                BY[ch] = it


_build()
ROW_BY = {r.id: r for r in ROWS}


def row_items(row: Row, sc: str) -> list:
    return [BY[c.ch if sc == "hira" else to_kata(c.ch)] for c in row.cells if c]


def cell_item(cell: Cell, sc: str) -> Item:
    return BY[cell.ch if sc == "hira" else to_kata(cell.ch)]


# ── Tiến độ ──
def clean_progress(raw) -> dict:
    """Chỉ giữ mục hợp lệ (chữ có trong bảng, 3 số nguyên ≥ 0) — file settings hỏng / sửa tay không làm app lỗi."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k in BY and isinstance(v, (list, tuple)) and len(v) == 3 \
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") for x in v):
            out[k] = [max(0, int(x)) for x in v]
    return out


def clean_times(raw) -> dict:
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k in BY and isinstance(v, (list, tuple)) and len(v) == 3 \
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and 0 <= x < float("inf") for x in v) and v[0] >= 1:
            out[k] = [int(round(x)) for x in v]
    return out


def record_time(times: dict, ch: str, ms) -> bool:
    """Ghi thời gian nhận diện một câu đúng. Trả False nếu bị bỏ (không hợp lệ hoặc quá 30 giây)."""
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or not (0 <= ms <= TIME_MAX_MS):
        return False
    t = times.setdefault(ch, [0, 0, 0])
    ms = int(round(ms))
    t[0] += 1
    t[1] += ms
    t[2] = min(t[2], ms) if t[2] else ms
    return True


def avg_ms(times: dict, ch: str):
    t = times.get(ch)
    return t[1] / t[0] if t and t[0] else None


def fmt_sec(ms) -> str:
    return f"{ms / 1000:.1f} giây"


def status(prog: dict, ch: str) -> str:
    p = prog.get(ch)
    if not p:
        return "new"
    if p[2] >= 3:
        return "known"
    return "hard" if p[1] > 0 and p[2] < 2 else "learn"


def record(prog: dict, ch: str, ok: bool) -> None:
    p = prog.setdefault(ch, [0, 0, 0])
    if ok:
        p[0] += 1
        p[2] += 1
    else:
        p[1] += 1
        p[2] = 0


def count(prog: dict, items, st: str) -> int:
    return sum(1 for i in items if status(prog, i.ch) == st)


# ── Chọn chữ để luyện ──
def drill_items(prog: dict, script: str, scope: str) -> list:
    scs = ("hira", "kata") if script == "both" else (script,)
    base = [i for i in ITEMS if i.sc in scs]
    if scope == "hard":
        return [i for i in base if status(prog, i.ch) in ("hard", "learn")]
    groups = SCOPES.get(scope, SCOPES["basic"])[1]
    return [i for i in base if i.grp in groups]


def make_deck(items, mode: str, n: int = 0, rng=random) -> list:
    its = list(items)
    rng.shuffle(its)
    if mode == "rpick":
        its = [i for i in its if not i.dup]
    return its[:n] if n else its


# ── Câu hỏi ──
def options(it: Item, rev: bool, rng=random) -> list:
    """4 phương án (1 đúng + 3 sai khác nhau): ưu tiên cùng nhóm, không trùng cách đọc với đáp án."""
    key = "ch" if rev else "ro"
    pool = [x for x in ITEMS if x.sc == it.sc and x.ch != it.ch and x.ro != it.ro and (not rev or not x.dup)]
    near = [x for x in pool if x.grp == it.grp]
    far = [x for x in pool if x.grp != it.grp]
    rng.shuffle(near)
    rng.shuffle(far)
    vals = []
    for x in near + far:
        v = getattr(x, key)
        if v not in vals:
            vals.append(v)
        if len(vals) == 3:
            break
    opts = [getattr(it, key)] + vals
    rng.shuffle(opts)
    return opts


def norm(s: str) -> str:
    return "".join(ch for ch in (s or "").strip().lower() if not ch.isspace() and ch not in "'’-")


def is_correct(it: Item, typed: str) -> bool:
    t = norm(typed)
    return bool(t) and t in [norm(it.ro)] + [norm(a) for a in it.alt]


# ── Phiên học ──
class Session:
    """Hàng đợi một phiên: trả lời sai thì chữ được xếp lại sau ~3 thẻ (trừ chế độ viết). Mỗi lượt trả lời ghi vào prog."""

    def __init__(self, items, mode: str, prog: dict, ordered: bool = False, rng=random, times: Optional[dict] = None):
        self.mode, self.prog, self.rng = mode, prog, rng
        self.times = times if times is not None else {}
        self.ms: list = []             # (chữ, ms) của các câu đúng có bấm giờ trong phiên này
        its = list(items)
        if not ordered:
            rng.shuffle(its)
        self.q = its
        self.total = len(its)
        self.cur: Optional[Item] = None
        self.ok = self.bad = 0
        self.miss: list = []

    @property
    def done(self) -> int:
        return max(0, self.total - len(self.q) - (1 if self.cur else 0))

    @property
    def accuracy(self) -> int:
        n = self.ok + self.bad
        return round(self.ok / n * 100) if n else 0

    def next(self) -> Optional[Item]:
        self.cur = self.q.pop(0) if self.q else None
        return self.cur

    @property
    def avg_time(self):
        return sum(m for _, m in self.ms) / len(self.ms) if self.ms else None

    def slowest(self, n: int = 3) -> list:
        return sorted(self.ms, key=lambda x: -x[1])[:n]

    def answer(self, ok: bool, ms=None) -> None:
        it = self.cur
        if it is None:
            return
        record(self.prog, it.ch, ok)
        if ok:
            if ms is not None and record_time(self.times, it.ch, ms):
                self.ms.append((it.ch, int(round(ms))))
            self.ok += 1
        else:
            self.bad += 1
            if it.ch not in self.miss:
                self.miss.append(it.ch)
            self.q.insert(min(3, len(self.q)), it)
