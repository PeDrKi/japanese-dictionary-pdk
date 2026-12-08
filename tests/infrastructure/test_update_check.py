"""Báo "có bản mới": so phiên bản, đọc release GitHub, cache 12 giờ, bỏ qua bản này, không bao giờ raise."""
import pytest

from infrastructure import settings as settings_module
from infrastructure import update_check as uc


@pytest.fixture
def st(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_module, "_SETTINGS_PATH", str(tmp_path / "s.json"))
    monkeypatch.setattr(settings_module, "_cache", {})
    return settings_module


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data

    def json(self):
        return self._d


class Client:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        return self.resp


REL = {"tag_name": "v3.94", "html_url": "https://github.com/PeDrKi/japanese-dictionary-pdk/releases/tag/v3.94", "body": "Có gì mới\n- A",
       "assets": [{"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/x/SHA256SUMS.txt"},
                  {"name": "JapaneseDictionary-portable.zip", "browser_download_url": "https://github.com/x/portable.zip"},
                  {"name": "JapaneseDictionary-Setup-3.94.exe", "browser_download_url": "https://github.com/x/Setup-3.94.exe"},
                  {"name": "evil-Setup.exe", "browser_download_url": "http://evil.test/Setup.exe"}]}


def test_parse_and_compare_versions():
    assert uc.parse_version("v3.93.1") == (3, 93, 1) and uc.parse_version("3.9") == (3, 9) and uc.parse_version("abc") is None and uc.parse_version(None) is None
    assert uc.is_newer("3.94", "3.93") and uc.is_newer("v3.93.1", "3.93") and uc.is_newer("3.100", "3.99") and uc.is_newer("4.0", "3.99.9")
    assert not uc.is_newer("3.93", "3.93") and not uc.is_newer("3.93.0", "3.93") and not uc.is_newer("3.92", "3.93") and not uc.is_newer("x", "3.93") and not uc.is_newer("3.94", "dev")


def test_fetch_latest_parses_release_and_filters_links():
    c = Client(Resp(200, REL))
    info = uc.fetch_latest("PeDrKi/japanese-dictionary-pdk", client=c)
    assert info["version"] == "3.94" and info["tag"] == "v3.94" and info["notes"].startswith("Có gì mới")
    assert info["installer"] == "https://github.com/x/Setup-3.94.exe" and info["portable"] == "https://github.com/x/portable.zip"    # không nhận link http / ngoài github
    assert c.calls[0][0] == "https://api.github.com/repos/PeDrKi/japanese-dictionary-pdk/releases/latest" and c.calls[0][2] == 6.0
    odd = dict(REL, html_url="http://evil.test/x", assets=[])
    i2 = uc.fetch_latest("A/b", client=Client(Resp(200, odd)))
    assert i2["url"] == "https://github.com/A/b/releases/latest" and i2["installer"] == "" and i2["portable"] == ""


def test_fetch_latest_no_release_or_errors():
    assert uc.fetch_latest("A/b", client=Client(Resp(404, {}))) is None
    assert uc.fetch_latest("A/b", client=Client(Resp(200, {"tag_name": "nightly"}))) is None
    with pytest.raises(RuntimeError):
        uc.fetch_latest("A/b", client=Client(Resp(403, {})))


def test_get_update_shows_newer_and_caches_12h(st):
    calls = []
    info = {"version": "3.94", "tag": "v3.94", "url": "https://github.com/a", "installer": "", "portable": "", "notes": ""}

    def fetch(repo):
        calls.append(repo)
        return info
    assert uc.get_update("3.93", "A/b", now=1000.0, fetch=fetch) == info and calls == ["A/b"]
    assert uc.get_update("3.93", "A/b", now=1000.0 + 3600, fetch=fetch) == info and len(calls) == 1          # trong 12 giờ: dùng cache
    assert uc.get_update("3.93", "A/b", now=1000.0 + uc.CHECK_EVERY_S + 1, fetch=fetch) == info and len(calls) == 2
    assert uc.get_update("3.94", "A/b", now=1000.0 + 3600, fetch=fetch) is None                                # đã dùng bản đó rồi


def test_get_update_skip_disable_and_failures(st):
    info = {"version": "3.94", "tag": "v3.94", "url": "https://github.com/a", "installer": "", "portable": "", "notes": ""}
    assert uc.get_update("3.93", "A/b", now=1.0, fetch=lambda r: info)
    uc.skip("3.94")
    assert uc.get_update("3.93", "A/b", now=2.0, fetch=lambda r: info) is None                                  # bỏ qua bản này
    newer = dict(info, version="3.95", tag="v3.95")
    assert uc.get_update("3.93", "A/b", now=2.0 + uc.CHECK_EVERY_S + 1, fetch=lambda r: newer)["version"] == "3.95"   # bản sau nữa vẫn báo
    st.set("update_check", False)
    assert uc.get_update("3.93", "A/b", now=9e9, fetch=lambda r: (_ for _ in ()).throw(AssertionError("không được gọi mạng"))) is None


def test_get_update_network_error_is_silent_and_retried(st):
    def boom(repo):
        raise OSError("mất mạng")
    assert uc.get_update("3.93", "A/b", now=1.0, fetch=boom) is None
    assert st.get("update_checked_at", 0) == 0                                                                  # chưa ghi mốc → lần mở sau thử lại
    assert uc.get_update("3.93", "A/b", now=2.0, fetch=lambda r: None) is None                                 # repo chưa có release: im lặng
    cached = {"version": "3.94", "tag": "v3.94", "url": "https://github.com/a", "installer": "", "portable": "", "notes": ""}
    st.update({"update_latest": cached, "update_checked_at": 1.0})
    assert uc.get_update("3.93", "A/b", now=1.0 + uc.CHECK_EVERY_S + 5, fetch=boom) == cached                   # lỗi mạng: vẫn dùng kết quả cũ
