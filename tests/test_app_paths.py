"""app_paths: chạy từ mã nguồn giữ nguyên vị trí cũ; bản đóng gói ghi dữ liệu ra thư mục người dùng."""
import os
import sys

import app_paths as ap


def _frozen(monkeypatch, exe_dir, meipass):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "JapaneseDictionary.exe"))
    monkeypatch.delenv("JPDIC_DATA_DIR", raising=False)


def test_source_mode_keeps_old_locations(monkeypatch):
    monkeypatch.delenv("JPDIC_DATA_DIR", raising=False)
    root = os.path.dirname(os.path.abspath(ap.__file__))
    assert not ap.is_frozen()
    assert ap.db_path() == os.path.join(root, "database", "japanese.db")
    assert ap.settings_path() == os.path.join(root, "settings.json")
    assert ap.log_path() == os.path.join(root, "app.log")
    assert ap.resource_path("assets") == os.path.join(root, "assets")


def test_frozen_uses_user_data_dir_and_bundle_resources(monkeypatch, tmp_path):
    exe, bundle, local = tmp_path / "exe", tmp_path / "bundle", tmp_path / "local"
    exe.mkdir(); bundle.mkdir()
    _frozen(monkeypatch, exe, bundle)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    d = ap.data_dir()
    assert d == str(local / ap.APP_DIR_NAME) and os.path.isdir(d)
    assert ap.db_path() == os.path.join(d, "japanese.db") and ap.settings_path() == os.path.join(d, "settings.json")
    assert ap.resource_path("assets", "x") == os.path.join(str(bundle), "assets", "x")


def test_portable_flag_keeps_data_next_to_exe(monkeypatch, tmp_path):
    exe, bundle = tmp_path / "exe", tmp_path / "bundle"
    exe.mkdir(); bundle.mkdir()
    _frozen(monkeypatch, exe, bundle)
    assert not ap.is_portable()
    (exe / "portable.txt").write_text("")
    assert ap.is_portable() and ap.data_dir() == str(exe / "data") and os.path.isdir(exe / "data")


def test_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("JPDIC_DATA_DIR", str(tmp_path / "d"))
    assert ap.data_dir() == str(tmp_path / "d")
    assert ap.db_path() == str(tmp_path / "d" / "japanese.db")


def test_bundled_resources_exist_in_source_tree():
    assert os.path.isfile(ap.resource_path("infrastructure", "data", "kanji_ids.tsv"))
    assert os.path.isfile(ap.resource_path("assets", "mau-cau-hoi.xlsx"))
