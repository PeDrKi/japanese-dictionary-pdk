# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — chạy từ thư mục gốc dự án:  pyinstaller packaging/JapaneseDictionary.spec --noconfirm
# Kiểu "thư mục" (onedir): khởi động nhanh, ít bị diệt virus báo nhầm hơn onefile, và tiến trình đồng bộ ngầm
# (JapaneseDictionary.exe --sync-only) không phải giải nén lại mỗi lần.
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [
    (os.path.join(ROOT, "assets", "mau-cau-hoi.xlsx"), "assets"),
    (os.path.join(ROOT, "assets", "mau-cau-hoi.csv"), "assets"),
    (os.path.join(ROOT, "assets", "app.ico"), "assets"),
    (os.path.join(ROOT, "infrastructure", "data", "kanji_ids.tsv"), os.path.join("infrastructure", "data")),
]
binaries, hiddenimports = [], []
# customtkinter mang theo theme .json + font; genanki có template; certifi cần cho HTTPS (httpx)
for pkg in ("customtkinter", "genanki", "certifi"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h

a = Analysis(
    [os.path.join(ROOT, "main.pyw")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "_pytest", "unittest.mock"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="JapaneseDictionary",
    console=False,                       # không hiện cửa sổ đen
    icon=os.path.join(ROOT, "assets", "app.ico"),
    version=os.path.join(SPECPATH, "version_info.txt"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="JapaneseDictionary", upx=False)
