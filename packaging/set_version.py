"""Ghi số phiên bản vào version_info.txt (thông tin chi tiết của file .exe).  python packaging/set_version.py 3.92[.1]"""
import os
import re
import sys

if len(sys.argv) != 2 or not re.fullmatch(r"\d+(\.\d+){1,2}", sys.argv[1]):
    sys.exit("Dùng: python packaging/set_version.py 3.92   (dạng số.số hoặc số.số.số)")
parts = (sys.argv[1].split(".") + ["0", "0", "0"])[:4]
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "version_info.txt")
s = open(p, encoding="utf-8").read()
s = re.sub(r"(filevers|prodvers)=\([^)]*\)", lambda m: f"{m.group(1)}=({', '.join(parts)})", s)
s = re.sub(r"(StringStruct\('(?:File|Product)Version', ')[^']*(')", lambda m: m.group(1) + ".".join(parts) + m.group(2), s)
open(p, "w", encoding="utf-8").write(s)
av = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app_version.py")
t = open(av, encoding="utf-8").read()
t2 = re.sub(r'^APP_VERSION = ".*"$', 'APP_VERSION = "' + ".".join(sys.argv[1].split(".")[:3]) + '"', t, count=1, flags=re.M)
assert t2 != t or sys.argv[1] in t, "không tìm thấy dòng APP_VERSION trong app_version.py"
open(av, "w", encoding="utf-8").write(t2)
print("version_info.txt + app_version.py ->", ".".join(parts))
