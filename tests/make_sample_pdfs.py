"""Mock 'issued ISO' PDFs next to the A sample IDFs (layout imitates the real ISO:
BOM table top-right, cut-length table, support labels, CONT. ON text, title block).
Only text matters: annotation is anchored on text."""
from pathlib import Path

import pymupdf

A = Path(__file__).parent / "samples" / "A"
B = Path(__file__).parent / "samples" / "B"      # run make_b_samples.py first


def make(path, texts, shift=(0, 0)):
    doc = pymupdf.open()
    pg = doc.new_page(width=1191, height=842)          # A3 landscape
    pg.draw_rect(pymupdf.Rect(30, 15, 1170, 825), width=1)
    for (x, y), t in texts:
        pg.insert_text((x + shift[0], y + shift[1]), t, fontsize=6.5)
    pg.draw_polyline([(150 + shift[0], 600), (150 + shift[0], 400), (400, 300), (600, 300 + shift[1])], width=2)
    doc.save(path)


def edit(texts, rep):
    out = []
    for pos, t in texts:
        for a, b in rep:
            t = t.replace(a, b)
        out.append((pos, t))
    return out


IA = A / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014"
IA_T = [
    ((760, 60), "1  PIPE, PE, SMLS, A333-6, XS      25  P   PPSL0040  4.4M"),
    ((760, 70), "2  90 ELBOW (LR), SW, CL3000       25  9E  K92L0020  5"),
    ((760, 80), "3  TEE, SW, CL3000                 25  T   KF2L0020  1"),
    ((760, 90), "4  SW FLANGE, RF, CL150            25  SF  FSAL0020  1"),
    ((760, 100), "5  SPIRAL WOUND GASKET, CL150      25  G   GSY003Y4  1"),
    ((760, 110), "6  STUD BOLT W/2-NUT 75 mm         13  BT  BSA000B0  4"),
    ((760, 120), "7  BLIND FLANGE, RF, CL150         25  BF  FBAL0020  1"),
    ((760, 200), "<1> 614   <2> 155   <3> 2655"),
    ((760, 210), "<4> 155   <5> 200   <6> 1000"),
    ((300, 300), "19900-07-SUP-00146"), ((300, 308), "Z-RS1C"),
    ((300, 330), "19900-07-SUP-00222"), ((300, 338), "Z-GS6C"),
    ((200, 500), "CONT. ON 19900-07-1000/101-IA-0001-SPC1A00XX06-Sht02"),
    ((90, 700), "P&ID  XXX-YYY-ZZZ-19900-TH-PID-30505"),
    ((90, 715), "DESIGN TEMP 70    TEST MEDIUM Air(Воздух)"),
]
make(IA / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014-01.pdf", IA_T)

PA = A / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016"
PA_T = [
    ((760, 60), "1  90 ELBOW (LR), BW            50  9E  K9SL0020  1"),
    ((760, 70), "2  PIPE, BE, SMLS               50  P   PPSL0030  2.4M"),
    ((760, 80), "17 GATE VALVE, FLGD-RF, CL150   25  GAF VAZC1FP0  1"),
    ((300, 300), "19900-07-SUP-00088"), ((300, 308), "Z-S1"),
    ((350, 360), "19900-07-SUP-00089"), ((350, 368), "Z-GS1"),
    ((420, 420), "101-GV-0091"),
    ((90, 715), "DESIGN TEMP 70"),
]
make(PA / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016-02.pdf", PA_T)

# AFTER (current 3D) ISO PDFs in B, with the same edits as make_b_samples.py
if B.exists():
    make(B / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014-01.pdf",
         edit(IA_T, [("GSY003Y4", "GSY003UG"), ("2655", "2555")]), shift=(0, 40))
    make(B / "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016-02.pdf",
         edit(PA_T, [("101-GV-0091", "101-GV-0095"), ("TEMP 70", "TEMP 80")]))
print("sample PDFs written")
