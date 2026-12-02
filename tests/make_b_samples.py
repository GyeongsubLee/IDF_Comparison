"""Build the 'current 3D' (B) sample set from the issued (A) samples with known edits.

Edits, so the report can be checked against them:
  IA-0001 : gasket GSY003Y44J00 -> GSY003UG4J00 (BM)
            elbow symbol at first bend ELSW -> ELBW (Symbol)
            bottom horizontal run raised 100 mm (Routing)
  PA-0002 : valve tag 101-GV-0091 -> 101-GV-0095 (Tag)
            support SUP-00088 moved 500 mm (Support)
            support SUP-00089 type Z-GS1 -> Z-S1 (Support)
            design temperature -611 70 -> 80, new Rev 03 (Attribute)
  FC-0003 : exists only in B (new line)
"""
from pathlib import Path

HERE = Path(__file__).parent / "samples"
A = HERE / "A"
IA = "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00014"
PA = "XXX-YYY-ZZZ-19900-07-1000-ABC-ISO-00016"
B = HERE / "B"
B.mkdir(exist_ok=True)

ia = (A / IA / "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF").read_text(encoding="utf-8")
ia = ia.replace("-1005 GSY003Y44J00", "-1005 GSY003UG4J00")
ia = ia.replace("1056669      25         2,      ,       0 ,ELSW", "1056669      25         2,      ,       0 ,ELBW", 1)
ia = ia.replace("788910", "798910").replace("786670", "796670")   # bottom run raised 100 mm
(B / "IDF_19900-07-1000-101-IA-0001-SPC1A00XX06-01.IDF").write_text(ia, encoding="utf-8")

pa = (A / PA / "IDF_19900-07-1000-101-PA-0002-SPC1A00XX09-02.IDF").read_text(encoding="utf-8")
pa = pa.replace("-22 101-GV-0091", "-22 101-GV-0095").replace("-37 101-GV-0091", "-37 101-GV-0095")
pa = pa.replace("-134065000  90830000    988015           0", "-134065000  90880000    988015           0")
pa = pa.replace("90530000    988015  -134065000  90830000", "90530000    988015  -134065000  90880000")
pa = pa.replace("-134065000  90830000    988015  -134065000  91080000", "-134065000  90880000    988015  -134065000  91080000")
pa = pa.replace("   -1 00089\n  -37 Z-GS1", "   -1 00089\n  -37 Z-S1")
pa = pa.replace(" -611 70", " -611 80")
pa = pa.replace(" -641 OCT.31.2025", " -641 OCT.31.2025\n -646 03")
(B / "IDF_19900-07-1000-101-PA-0002-SPC1A00XX09-02.IDF").write_text(pa, encoding="utf-8")

fc = """   -6 19900-07-1000
   -1 /102-FC-0003-
   -1 SPC1A00XX06-0
   -1 1
  -11 SPC1A00XX06
  -12 150
 -605 102-FC-0003
 -628 00
  300          0         0        24           0         0         0       0         0,      ,       0 ,    ,      0     0
  120 -134240000  93152379    788014  -134240000  93152379    788014      50         0,      ,       0 ,BW  ,      0     1
  100 -134240000  93152379    788014  -134240000  92930000    788014      50         1,      ,       0 ,    ,      0  3001
-1004 P
-1005 PPSL00301M00
  150 -134240000  92880000    788014           0         0         0      50         2,      ,       0 ,    ,      0  3002
  -37 19900-07-SUP-
   -1 00054
  -37 Z-GS1
  -20 PPSL0030
  -21 PIPE, BE, SMLS, A333-6, STD
  -20 19900-07-SUP-00054
  -21 19900-07-SUP-00054, Z-GS1-50-b-B
  999          0         0         0           0         0         0       0         0,      ,       0 ,    ,      0     0
"""
(B / "IDF_19900-07-1000-102-FC-0003-SPC1A00XX06-01.IDF").write_text(fc, encoding="utf-8")
print("B samples written to", B)
