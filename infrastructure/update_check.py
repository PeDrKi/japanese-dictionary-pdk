"""
Báo "có bản mới": hỏi GitHub Releases của repo phát hành, so với phiên bản đang chạy.
• Chỉ chạy ở luồng nền, tối đa 1 lần / 12 giờ (kết quả nhớ trong settings.json) → mở app không chậm, không vượt giới hạn của API GitHub.
• Mất mạng / GitHub lỗi / repo chưa có bản phát hành → im lặng, không làm phiền.
• Chỉ nhận đường dẫn https://github.com/…; không tự tải hay tự cài gì — người dùng bấm nút để mở trang tải.
• Tắt hẳn: đặt "update_check": false trong settings.json. "Bỏ qua bản này" nhớ trong "update_skip".
"""
import logging
import re
import time

from infrastructure import settings

logger = logging.getLogger(__name__)

API_URL = "https://api.github.com/repos/{repo}/releases/latest"
CHECK_EVERY_S = 12 * 3600
_GH = "https://github.com/"


def parse_version(text):
    """'v3.93.1' → (3, 93, 1); không phải số phiên bản → None."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(text or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _pad(v):
    return tuple(v) + (0,) * (4 - len(v))


def is_newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and _pad(a) > _pad(b))


def _asset(assets, rx):
    for a in assets or []:
        url = str((a or {}).get("browser_download_url") or "")
        if re.search(rx, str(a.get("name") or ""), re.I) and url.startswith(_GH):
            return url
    return ""


def fetch_latest(repo, timeout=6.0, client=None):
    """→ {"version", "tag", "url", "installer", "portable", "notes"} hoặc None nếu repo chưa có bản phát hành. Lỗi mạng / HTTP → raise."""
    if client is None:
        import httpx
        client = httpx
    r = client.get(API_URL.format(repo=repo), headers={"Accept": "application/vnd.github+json", "User-Agent": "japanese-dictionary-pdk"}, timeout=timeout)
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise RuntimeError(f"GitHub trả về {r.status_code}")
    j = r.json()
    tag = str(j.get("tag_name") or "")
    v = parse_version(tag)
    if not v:
        return None
    page = str(j.get("html_url") or "")
    assets = j.get("assets") or []
    return {"version": ".".join(map(str, v)), "tag": tag, "url": page if page.startswith(_GH) else f"{_GH}{repo}/releases/latest",
            "installer": _asset(assets, r"setup.*\.exe$"), "portable": _asset(assets, r"portable.*\.zip$"),
            "notes": str(j.get("body") or "").strip()[:600]}


def get_update(current, repo, now=None, fetch=fetch_latest):
    """→ thông tin bản mới (dict của fetch_latest) nếu có bản mới hơn `current` và người dùng chưa bấm "Bỏ qua bản này"; ngược lại None.
    Không bao giờ raise."""
    try:
        if not settings.get("update_check", True):
            return None
        now = time.time() if now is None else now
        cached = settings.get("update_latest") or None
        last = float(settings.get("update_checked_at", 0) or 0)
        if not cached or now - last >= CHECK_EVERY_S or last > now:
            try:
                info = fetch(repo)
            except Exception as e:                       # mất mạng / giới hạn truy cập: dùng kết quả cũ, lần mở sau thử lại
                logger.info("update check: %s", e)
                info = cached
            else:
                settings.update({"update_latest": info or {}, "update_checked_at": now})
        else:
            info = cached
        if not info or not is_newer(info.get("version"), current):
            return None
        if settings.get("update_skip") == info.get("version"):
            return None
        return info
    except Exception as e:
        logger.warning("update check failed: %s", e)
        return None


def skip(version):
    settings.set("update_skip", str(version))
