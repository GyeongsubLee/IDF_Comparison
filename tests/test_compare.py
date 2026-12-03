import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from idfcompare.compare import compare_sets  # noqa: E402
from idfcompare.parser import parse_idf  # noqa: E402

S = ROOT / "tests" / "samples"


def setup_module(_m):
    subprocess.run([sys.executable, str(ROOT / "tests" / "make_b_samples.py")], check=True)


def test_parser_reads_components_and_bm():
    sh = parse_idf(S / "A" / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014" / "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF")
    assert sh.pipeline == "19900-07-1000/101-IA-0001-SPC1A00XX06"
    assert sh.sheet == "01"
    assert sh.attrs[-11] == "SPC1A00XX06"
    assert sh.materials[1][1].startswith("90 ELBOW (LR), SW, CL3000")
    sups = [c for c in sh.comps if c.code == 150]
    assert [c.tag for c in sups] == ["19900-07-SUP-00146", "19900-07-SUP-00039",
                                     "19900-07-SUP-00222", "19900-07-SUP-00196"]
    assert sups[0].support_type == "Z-RS1C"


def test_compare_finds_expected_changes():
    res = {r.name: r for r in compare_sets(S / "A", S / "B", log=lambda *_: None)}
    ia = res["19900-07-1000/101-IA-0001-SPC1A00XX06"]
    pa = res["19900-07-1000/101-PA-0002-SPC1A00XX09"]
    fc = res["19900-07-1000/102-FC-0003-SPC1A00XX06"]

    assert fc.status == "신규(B만)"
    assert any(c.cat == "BM" and "GSY003UG4J00" in c.what and c.kind == "추가" for c in ia.changes)
    assert any(c.cat == "Symbol" and "ELSW" in c.old and "ELBW" in c.new for c in ia.changes)
    assert ia.count("Routing") > 0
    assert any(c.cat == "Tag" and c.old == "101-GV-0091" and c.new == "101-GV-0095" for c in pa.changes)
    assert any(c.cat == "Support" and c.kind == "이동" and "00088" in c.what for c in pa.changes)
    assert any(c.cat == "Support" and c.old == "Z-GS1" and c.new == "Z-S1" for c in pa.changes)
    assert any(c.cat == "속성" and c.old == "70" and c.new == "80" for c in pa.changes)
    # unchanged support must not be reported
    assert not any("00087" in (c.what + c.where) for c in pa.changes)


def test_pdf_and_excel(tmp_path):
    import pytest
    from idfcompare import pdf_annotate
    from idfcompare.report import write_html, write_xlsx
    if not pdf_annotate.available():
        pytest.skip("pymupdf not installed")
    subprocess.run([sys.executable, str(ROOT / "tests" / "make_sample_pdfs.py")], check=True)
    results = compare_sets(S / "A", S / "B", log=lambda *_: None)
    out = pdf_annotate.annotate_results(results, tmp_path, log=lambda *_: None)
    assert len(out) == 2
    import pymupdf
    e = out[("19900-07-1000/101-PA-0002-SPC1A00XX09", "02")]
    assert e["markedup"].name.endswith("-02_Markedup.pdf")
    assert e["comparison"].name.endswith("-02_Comparison.pdf")
    doc = pymupdf.open(e["markedup"])
    assert doc.page_count == 1
    titles = {a.info["title"] for a in doc[0].annots() if a.info.get("title")}
    assert any(t.startswith("#2 Tag") for t in titles)          # valve tag marked
    assert any("Support" in t for t in titles)                    # support marked
    cmp = pymupdf.open(e["comparison"])
    assert cmp.page_count == 1 and cmp[0].get_images()            # red/blue overlay

    openpyxl = pytest.importorskip("openpyxl")
    xl = tmp_path / "IDF_Report.xlsx"
    write_xlsx(results, xl, out)
    write_html(results, tmp_path / "IDF_Summary.html", "A", "B", out)
    wb = openpyxl.load_workbook(xl)
    ws = wb["Summary"]
    head = [c.value for c in ws[1]]
    assert head == ["ISO", "Line", "비교결과", "Markedup", "Comparison", "Data"]
    rows = {r[1].value: dict(zip(head, r)) for r in ws.iter_rows(min_row=2)}
    pa = rows["19900-07-1000/101-PA-0002-SPC1A00XX09"]
    assert pa["ISO"].value == "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016-02"
    assert pa["비교결과"].value == "Condition, Support, Tag 불일치"
    assert rows["19900-07-1000/101-IA-0001-SPC1A00XX06"]["비교결과"].value == "Routing, BM, Symbol 불일치"
    assert rows["19900-07-1000/102-FC-0003-SPC1A00XX06"]["비교결과"].value == "신규 (B에만 있음)"
    assert pa["Markedup"].hyperlink.target.endswith("_Markedup.pdf")
    # Data link -> ISO 선택칸, Data shows FILTER of the hidden _raw sheet (no per-ISO tabs)
    assert wb.sheetnames == ["Summary", "_raw", "Data"]
    assert wb["_raw"].sheet_state == "hidden"
    assert pa["Data"].hyperlink.location == "'Data'!A2"
    wd = wb["Data"]
    f = wd["A5"].value
    f = getattr(f, "text", f)
    assert "FILTER(" in f and "$A$2" in f
    assert str(wd.data_validations.dataValidation[0].sqref) == "A2"
    raw = wb["_raw"]
    assert "Sheet" not in [c.value for c in raw[1]]
    assert all(r[0].value for r in raw.iter_rows(min_row=2, max_col=1))
    isos = [r[0].value for r in raw.iter_rows(min_row=2, min_col=13, max_col=13) if r[0].value]
    assert "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016-02" in isos


def test_report_without_pdf(tmp_path):
    """ISO gen without PDF is normal: report is written, PDF links stay empty."""
    import pytest
    openpyxl = pytest.importorskip("openpyxl")
    from idfcompare.report import write_xlsx
    results = compare_sets(S / "A", S / "B", log=lambda *_: None)
    xl = tmp_path / "IDF_Report.xlsx"
    write_xlsx(results, xl, {})
    ws = openpyxl.load_workbook(xl)["Summary"]
    assert all(r[3].value is None and r[4].value is None for r in ws.iter_rows(min_row=2))
    assert any(r[5].value == "보기" for r in ws.iter_rows(min_row=2))
    assert all(r[3].hyperlink is None for r in ws.iter_rows(min_row=2))


def test_dia_is_bm():
    from idfcompare.compare import Pipeline, compare_pipeline
    a = parse_idf(S / "A" / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014" /
                  "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF")
    b = parse_idf(S / "A" / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014" /
                  "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF")
    b.attrs[-627] = "9.9"
    ch, _o, _n = compare_pipeline(Pipeline("x", {"01": a}), Pipeline("x", {"01": b}))
    assert [(c.cat, c.what) for c in ch] == [("BM", "DIA (Weld inch)")]
