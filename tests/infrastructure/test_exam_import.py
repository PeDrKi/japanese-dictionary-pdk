"""Nhập đề / câu hỏi từ file (.xlsx / .csv): cùng quy tắc với bản web (js/eximport.js)."""
import os
import zipfile

import pytest

from infrastructure import exam_import as im

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
HEAD = ["Đề thi", "Câu hỏi", "A", "B", "C", "D", "Đáp án đúng", "Giải thích", "Mức độ", "Nhãn"]


def test_key_strips_accents_and_case():
    assert im.key("  Đáp án   ĐÚNG! ") == "dap an dung" and im.key("Mức độ") == "muc do" and im.key(None) == ""


def test_parse_csv_quotes_bom_newlines():
    r = im.parse_csv('﻿a,b,c\r\n"x, y","z ""q""","l1\nl2"\r\n1,2,3')
    assert r == [["a", "b", "c"], ["x, y", 'z "q"', "l1\nl2"], ["1", "2", "3"]]


def test_parse_csv_detects_semicolon_and_tab():
    assert im.parse_csv("a;b;c\n1;2,5;3") == [["a", "b", "c"], ["1", "2,5", "3"]]
    assert im.parse_csv("a\tb\n1\t2\n") == [["a", "b"], ["1", "2"]]


def test_parse_correct():
    c = im.parse_correct
    assert c("B") == {"idx": [1]} and c("a, c") == {"idx": [0, 2]} and c("AC") == {"idx": [0, 2]}
    assert c("1;3") == {"idx": [0, 2]} and c("d/a") == {"idx": [0, 3]} and c("2.0") == {"idx": [1]} and c("B,B") == {"idx": [1]}
    assert "chưa ghi" in c("")["err"] and "không hợp lệ" in c("E")["err"] and "không hợp lệ" in c("đúng")["err"]


def test_parse_level():
    lv = im.parse_level
    assert lv("") == {"v": None} and lv("Dễ")["v"] == 1 and lv("trung bình")["v"] == 2 and lv("KHÓ")["v"] == 3 and lv("Rất khó")["v"] == 4
    assert lv("3")["v"] == 3 and lv("2.0")["v"] == 2 and lv("easy")["v"] == 1
    assert "không hợp lệ" in lv("siêu")["err"] and "không hợp lệ" in lv("5")["err"]


def test_import_parse_normalizes_rows():
    r = im.import_parse([HEAD, ["Đề 1", " 猫? ", "chó", "mèo", "", "", "B", " gt ", "Dễ", "từ vựng; N5"],
                         ["", "Q2", "x", "", "z", "", "C", "", "", ""]])
    assert r["error"] == "" and len(r["items"]) == 2
    assert r["items"][0]["q"] == {"question": "猫?", "options": ["chó", "mèo"], "correct": [1], "explanation": "gt", "difficulty": 1, "tags": ["từ vựng", "N5"]}
    assert r["items"][0]["exam"] == "Đề 1" and r["items"][0]["line"] == 2
    assert r["items"][1]["q"] == {"question": "Q2", "options": ["x", "z"], "correct": [1], "explanation": "", "difficulty": None, "tags": []}


def test_import_parse_any_column_order_blank_rows_and_leading_blanks():
    r = im.import_parse([[], ["", ""], ["DAP AN DUNG", "b", "cau hoi", "A", "MUC DO", "Tags"], ["B", "no", "Q?", "yes", "2", "k"],
                         ["", "", "", "", "", ""], ["A", "n", "Q2?", "y", "", ""]])
    assert r["error"] == "" and len(r["items"]) == 2
    q = r["items"][0]["q"]
    assert q["options"] == ["yes", "no"] and q["correct"] == [1] and q["difficulty"] == 2
    assert r["items"][0]["line"] == 4 and r["items"][1]["line"] == 6


def test_import_parse_file_level_errors():
    assert "Đáp án đúng" in im.import_parse([["Câu hỏi", "A", "B"], ["x", "a", "b"]])["error"]
    assert "trống" in im.import_parse([])["error"] and "trống" in im.import_parse([["", ""]])["error"]
    assert "chưa có câu hỏi" in im.import_parse([HEAD])["error"]


def test_import_parse_row_errors_do_not_block_other_rows():
    r = im.import_parse([HEAD,
                         ["", "", "a", "b", "", "", "A", "", "", ""],
                         ["", "q", "a", "b", "", "", "C", "", "", ""],
                         ["", "q", "a", "a", "", "", "A", "", "", ""],
                         ["", "q", "a", "b", "c", "", "A,B,C", "", "", ""],
                         ["", "q", "a", "b", "", "", "A,B", "", "", ""],
                         ["", "q", "a", "b", "", "", "A", "", "siêu", ""],
                         ["", "q", "a", "b", "", "", "A", "", "", "x" * 31],
                         ["", "q", "a", "b", "", "", "A", "", "", ""],
                         ["d" * 121, "q", "a", "b", "", "", "A", "", "", ""],
                         ["", "q", "a", "b", "", "", "?", "", "", ""]])
    assert len(r["items"]) == 10
    assert [i["line"] for i in r["items"] if i["error"]] == [2, 3, 4, 5, 6, 7, 8, 10, 11]
    assert [i["line"] for i in r["items"] if i["q"]] == [9]
    assert "ô lựa chọn C đang trống" in r["items"][1]["error"] and "nội dung" in r["items"][0]["error"] and "mức độ" in r["items"][5]["error"]


def test_import_groups():
    items = [{"exam": "A", "q": {"question": "1"}}, {"exam": "", "q": {"question": "2"}}, {"exam": "A", "q": {"question": "3"}}, {"exam": "B", "q": None}]
    g = im.import_groups(items, "tên file")
    assert [(x["title"], len(x["questions"]), x["error"]) for x in g] == [("A", 2, ""), ("tên file", 1, "")]
    big = [{"exam": "X", "q": {"question": "q"}}] * 201
    assert "200" in im.import_groups(big, "t")[0]["error"]


def test_import_dedupe():
    def Q(q, o):
        return {"question": q, "options": o}
    fresh, dup = im.import_dedupe([Q("a", ["1", "2"]), Q("a", ["2", "1"]), Q("b", ["1", "2"]), Q("c", ["1", "2"])], [Q("b", ["2", "1"])])
    assert [q["question"] for q in fresh] == ["a", "c"] and dup == 2


# ── file thật ──
def test_template_xlsx_reads_four_valid_questions():
    rows, sheet = im.read_file(os.path.join(ROOT, "assets", im.TEMPLATE_XLSX))
    assert sheet == "Câu hỏi"
    r = im.import_parse(rows)
    assert r["error"] == "" and len(r["items"]) == 4
    assert all(i["q"] and i["exam"] == "Đề mẫu N5" for i in r["items"]), [i for i in r["items"] if i["error"]]
    assert [i["q"]["difficulty"] for i in r["items"]] == [1, 2, 1, 3]
    assert r["items"][1]["q"]["correct"] == [0, 2] and r["items"][0]["q"]["tags"] == ["từ vựng", "N5"]


def test_template_csv_reads_same_content():
    rows, sheet = im.read_file(os.path.join(ROOT, "assets", im.TEMPLATE_CSV))
    r = im.import_parse(rows)
    x, _ = im.read_file(os.path.join(ROOT, "assets", im.TEMPLATE_XLSX))
    rx = im.import_parse(x)
    assert sheet == "" and r["error"] == "" and [i["q"] for i in r["items"]] == [i["q"] for i in rx["items"]]


def test_excel_like_xlsx_matches_web():
    rows, sheet = im.read_file(os.path.join(ROOT, "tests", "fixtures", "excel-like.xlsx"))
    assert sheet == "Câu hỏi"
    assert rows[1][0] == "Từ 猫 nghĩa là gì?"        # chữ nhiều đoạn được nối
    assert rows[2][0] == "日本"                       # phiên âm rPh không lẫn vào
    assert rows[2][6] == "2"                          # ô số
    assert rows[5][0] == "A & B <đúng>?"              # giải mã &amp; &lt; &gt;; dòng trống giữ đúng số dòng
    r = im.import_parse(rows)
    assert r["error"] == "" and [(i["line"], bool(i["q"]), i["q"] and i["q"]["difficulty"]) for i in r["items"]] == [(2, True, None), (3, True, 2), (6, True, 3)]
    assert r["items"][2]["q"]["correct"] == [0, 2]


def test_bad_files_give_vietnamese_errors(tmp_path):
    p = tmp_path / "x.xlsx"
    p.write_bytes(b"12345")
    with pytest.raises(im.ImportError_, match="zip"):
        im.read_file(str(p))
    p.write_bytes(open(os.path.join(ROOT, "tests", "fixtures", "excel-like.xlsx"), "rb").read()[:40])
    with pytest.raises(im.ImportError_):
        im.read_file(str(p))
    (tmp_path / "a.xls").write_bytes(b"x")
    with pytest.raises(im.ImportError_, match=r"\.xls"):
        im.read_file(str(tmp_path / "a.xls"))
    (tmp_path / "b.csv").write_bytes("Câu hỏi;A".encode("cp1258", "replace") + b"\xff\xfe")
    with pytest.raises(im.ImportError_, match="UTF-8"):
        im.read_file(str(tmp_path / "b.csv"))
    with pytest.raises(im.ImportError_, match="Không mở được"):
        im.read_file(str(tmp_path / "none.csv"))


def test_file_size_limit(tmp_path, monkeypatch):
    p = tmp_path / "big.csv"
    p.write_text("a")
    monkeypatch.setitem(im.EXI_MAX, "bytes", 0)
    with pytest.raises(im.ImportError_, match="quá lớn"):
        im.read_file(str(p))


def test_xlsx_with_doctype_is_rejected(tmp_path):
    p = tmp_path / "evil.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><workbook><sheets/></workbook>')
    with pytest.raises(im.ImportError_, match="không an toàn"):
        im.read_file(str(p))


def test_xlsx_unzip_limit(tmp_path, monkeypatch):
    monkeypatch.setitem(im.EXI_MAX, "unzip", 100)
    with pytest.raises(im.ImportError_, match="quá lớn"):
        im.read_file(os.path.join(ROOT, "tests", "fixtures", "excel-like.xlsx"))


def test_csv_utf8_file_roundtrip(tmp_path):
    p = tmp_path / "q.csv"
    p.write_bytes("﻿Câu hỏi;A;B;Đáp án đúng\r\n猫?;chó;mèo;B\r\n".encode("utf-8"))
    rows, _ = im.read_file(str(p))
    r = im.import_parse(rows)
    assert r["error"] == "" and r["items"][0]["q"]["options"] == ["chó", "mèo"] and r["items"][0]["q"]["correct"] == [1]
