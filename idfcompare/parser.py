"""AVEVA E3D / PDMS Isodraft IDF parser.

Format summary (from studying real project files):

* Line 1-10 : 14 integers each -> plotting/config header (ignored).
* Text record : "%5d %s"  -> negative code + max 13 chars of text.
  A text longer than 13 chars continues on lines with code -1.
* "3"/"4"/"1000"/"501"/"502" records : text positions, user symbols (ignored).
* "300" : start of the component section, "999" : end of it.
* Component record (always contains commas):
      code x1 y1 z1 x2 y2 z2 bore pos, <txt>, qty , SKEY, angle flag
  coordinates are in 1/100 mm, `pos` is the 1-based index into the
  material list (-20 item code / -21 description) printed at the end.
* Text records that follow a component belong to it:
      -1004 symbol key (P, 9E, T, SF, G, BT, GAF ...)
      -1005 full item code (incl. size)       -39 database reference
      -22   component tag (valve/instrument)  -37 label (support name/type)
      -40   orientation text                  -30/-31 continuation/connection
      -33   end of branch
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

TEXT_RE = re.compile(r"^\s*(-\d+)(?: (.*))?$")

# code -> category used by the comparison
CATEGORY = {
    100: "PIPE", 35: "ELBOW", 45: "TEE", 41: "OLET", 55: "REDUCER",
    105: "FLANGE", 107: "BLIND", 110: "GASKET", 115: "BOLT", 126: "COUPLING",
    130: "VALVE", 90: "INSTRUMENT", 95: "SPECTACLE", 102: "PLUG",
    150: "SUPPORT", 120: "END", 149: "NOTE", 30: "MISC", 160: "MISC",
}
# second/third leg of a fitting or pure markers -> merged into previous primary
SECONDARY = {0, 36, 46, 47, 31, 93, 96, 250, 40, 42}

# title block field labels (project Isodraft setting)
ATTR_LABELS = {
    -10: "Zone/Pipe", -11: "Spec(Pipe class)", -12: "Rating", -15: "Insulation/Tracing",
    -16: "기타(-16)", -601: "도면번호", -603: "총 Sheet수", -604: "Construction zone",
    -605: "LINE NO", -606: "Line Seq", -607: "PID", -608: "Line List",
    -609: "Fluid service", -610: "DP (설계압력)", -611: "DT (설계온도)",
    -612: "OP (운전압력)", -613: "OT (운전온도)", -614: "TEST PRESSURE",
    -615: "TEST MEDIUM", -616: "WELD (용접검사)", -617: "PWHT", -618: "CRITICAL",
    -619: "PAINT", -620: "TRACING", -621: "INSUL", -622: "TRCU", -623: "GOST",
    -624: "DN", -626: "STRESS", -627: "DIA (Weld inch)", -600: "ISO",
    -628: "REV1", -629: "REV1 date", -634: "REV2", -635: "REV2 date",
    -640: "REV3", -641: "REV3 date",
}
LINE_ATTRS = [-10, -11, -12, -15, -16, -605, -607, -609, -610, -611, -612, -613, -614,
              -615, -616, -617, -618, -619, -620, -621, -622, -623, -624, -626]
SHEET_ATTRS = [-627]          # REV/ISO are not compared (latest issue vs 3D)
# per-sheet / volatile fields that are not compared
VOLATILE = {-5, -101, -102, -103, -105, -108, -119, -14, -602, -625, -8, -13}
REV_BLOCKS = [(-628, -629, -630), (-634, -635, -636), (-640, -641, -642)]


@dataclass
class Comp:
    code: int
    p1: tuple
    p2: tuple
    bore: int
    pos: int
    qty: int
    skey: str
    angle: int
    sheet: str = ""
    texts: list = field(default_factory=list)   # [(code, text)]
    legs: list = field(default_factory=list)    # secondary records

    @property
    def category(self):
        if self.code == 41 and self.bore == 0:
            return "LUG"
        return CATEGORY.get(self.code, f"CODE{self.code}")

    def t(self, code):
        return [t for c, t in self.texts if c == code]

    def first(self, code, default=""):
        v = self.t(code)
        return v[0] if v else default

    @property
    def symbol(self):
        return self.first(-1004)

    @property
    def tag(self):
        if self.code == 150:
            return self.first(-37)
        return self.first(-22)

    @property
    def support_type(self):
        v = self.t(-37)
        return v[1] if len(v) > 1 else ""

    @property
    def location(self):
        if self.code in (150, 149) or self.p2 == (0, 0, 0):
            return self.p1
        return tuple((a + b) / 2 for a, b in zip(self.p1, self.p2))

    @property
    def ends(self):
        return (self.p1, self.p2)


@dataclass
class IdfSheet:
    path: Path
    attrs: dict
    comps: list
    materials: list          # [(code20, desc21)] in pos order
    connections: list        # [(kind, text)]
    pipeline: str = ""
    sheet: str = ""

    def material(self, pos):
        if 1 <= pos <= len(self.materials):
            return self.materials[pos - 1]
        return ("", "")

    @property
    def latest_rev(self):
        rev = -1
        for r, _d, _t in REV_BLOCKS:
            v = self.attrs.get(r, "").strip()
            if v.isdigit():
                rev = max(rev, int(v))
        return rev

    @property
    def latest_rev_text(self):
        best = ""
        for r, d, t in REV_BLOCKS:
            if self.attrs.get(r, "").strip():
                best = f"Rev {self.attrs.get(r)} ({self.attrs.get(d, '')})"
        return best


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _pt(a, b, c):
    return (a / 100.0, b / 100.0, c / 100.0)   # 1/100 mm -> mm


def _parse_record(line: str):
    parts = line.split(",")
    nums = [int(x) for x in parts[0].split()]
    nums += [0] * (9 - len(nums))
    qty = 0
    if len(parts) > 2 and parts[2].strip().lstrip("-").isdigit():
        qty = int(parts[2])
    skey = parts[3].strip() if len(parts) > 3 else ""
    tail = parts[4].split() if len(parts) > 4 else []
    angle = int(tail[0]) if tail and tail[0].lstrip("-").isdigit() else 0
    return Comp(code=nums[0], p1=_pt(*nums[1:4]), p2=_pt(*nums[4:7]),
                bore=nums[7], pos=nums[8], qty=qty, skey=skey, angle=angle)


def parse_idf(path) -> IdfSheet:
    path = Path(path)
    lines = _decode(path.read_bytes()).splitlines()

    tokens = []                      # ("T", code, text) | ("R", Comp)
    started = ended = False
    for line in lines:
        if ended:
            break
        if not line.strip():
            continue
        m = TEXT_RE.match(line)
        if m and line.split()[0].startswith("-"):
            code, text = int(m.group(1)), m.group(2) or ""
            if code == -1 and tokens and tokens[-1][0] == "T":
                c, prev = tokens[-1][1], tokens[-1][2]
                tokens[-1] = ("T", c, prev + text)
            else:
                tokens.append(("T", code, text))
            continue
        if "," in line and started:
            try:
                rec = _parse_record(line)
            except ValueError:
                continue
            if rec.code == 999:
                ended = True
                continue
            tokens.append(("R", rec))
            continue
        first = line.split()[0]
        if first == "300" and "," in line:
            started = True
            tokens.append(("START",))

    attrs, comps, materials, connections = {}, [], [], []
    in_body = False
    last_primary = None
    pending_mat = None
    for tok in tokens:
        if tok[0] == "START":
            in_body = True
            continue
        if tok[0] == "R":
            rec = tok[1]
            if rec.code in SECONDARY:
                if last_primary is not None:
                    last_primary.legs.append(rec)
                continue
            comps.append(rec)
            if rec.code != 120 or last_primary is None:
                last_primary = rec
            continue
        _, code, text = tok
        text = text.rstrip()
        if code == -20:
            pending_mat = text
            continue
        if code == -21:
            materials.append((pending_mat or "", text.strip()))
            pending_mat = None
            continue
        if code in (-30, -31):
            kind = "CONN" if code == -31 else "CONT"
            connections.append((kind, text.strip()))
            continue
        if code == -33:
            continue
        if not in_body:
            attrs.setdefault(code, text.strip())
            continue
        if last_primary is not None:
            last_primary.texts.append((code, text.strip()))

    sh = IdfSheet(path=path, attrs=attrs, comps=comps,
                  materials=materials, connections=connections)
    full = attrs.get(-6, "").strip() or path.stem
    m = re.match(r"^(.*)-(\d{1,3})$", full)
    sh.pipeline, sh.sheet = (m.group(1), m.group(2)) if m else (full, "01")
    for c in comps:
        c.sheet = sh.sheet
    return sh


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
