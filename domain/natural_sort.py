"""domain/natural_sort.py — sắp xếp tên theo số: "Lession_2" đứng trước "Lession_10" (giống localeCompare numeric bên web)."""
import re


def natural_key(s) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s or ""))]
