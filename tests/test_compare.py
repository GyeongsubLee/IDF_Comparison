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
    sh = parse_idf(S / "A" / "2025-10_IFC" / "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF")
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
