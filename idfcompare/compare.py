"""Compare issued IDF set (A) against current 3D IDF set (B) per pipeline."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .parser import ATTR_LABELS, LINE_ATTRS, SHEET_ATTRS, IdfSheet, dist, parse_idf

TOL = 2.0          # mm, position tolerance
CATS = ["속성", "BM", "Routing", "Symbol", "Tag", "Support", "연결", "Note"]
# components compared one-by-one (gasket/bolt/pipe are covered by BM / routing)
POINT_CATS = {"ELBOW", "TEE", "OLET", "LUG", "REDUCER", "FLANGE", "BLIND", "VALVE",
              "INSTRUMENT", "SPECTACLE", "COUPLING", "PLUG", "END", "MISC"}
ROUTING_CATS = {"ELBOW", "TEE", "OLET", "REDUCER", "END"}


@dataclass
class Change:
    cat: str
    kind: str          # 추가 / 삭제 / 변경 / 이동
    what: str
    old: str = ""
    new: str = ""
    where: str = ""
    sheet: str = ""    # sheet in A where the item was ("" = whole pipeline)
    anchors: list = field(default_factory=list)   # texts to find in the issued PDF
    number_anchor: bool = False                   # anchors are numbers (match ±1)
    no: int = 0                                   # running number per pipeline (#n)
    sheets: list = field(default_factory=list)    # sheets concerned (A or B numbering)


@dataclass
class Pipeline:
    name: str
    sheets: dict = field(default_factory=dict)   # sheet -> IdfSheet

    @property
    def comps(self):
        out = []
        for s in sorted(self.sheets):
            out += [(self.sheets[s], c) for c in self.sheets[s].comps]
        return out

    @property
    def first(self) -> IdfSheet:
        return self.sheets[sorted(self.sheets)[0]]

    def folders(self):
        return sorted({str(s.path.parent) for s in self.sheets.values()})


@dataclass
class PipelineResult:
    name: str
    status: str                     # 변경없음 / 변경 / 신규(B만) / 미생성(A만)
    old: Pipeline | None
    new: Pipeline | None
    changes: list = field(default_factory=list)
    orev: str = ""
    nrev: str = ""

    def count(self, cat):
        return sum(1 for c in self.changes if c.cat == cat)

    def a_folder(self, sheet=""):
        if not self.old:
            return ""
        if sheet and sheet in self.old.sheets:
            return str(self.old.sheets[sheet].path.parent)
        return " | ".join(self.old.folders())

    def b_folder(self):
        return " | ".join(self.new.folders()) if self.new else ""


# ---------------------------------------------------------------- loading
def find_idfs(folder):
    return sorted(p for p in Path(folder).rglob("*") if p.is_file() and p.suffix.lower() == ".idf")


def load_set(folder, log=print):
    """Load every IDF below folder; when a sheet exists several times (e.g. in
    different issue sub-folders) keep the latest revision / newest file."""
    best = {}
    for p in find_idfs(folder):
        try:
            sh = parse_idf(p)
        except Exception as e:  # keep going on a damaged file
            log(f"[WARN] {p}: {e}")
            continue
        key = (sh.pipeline, sh.sheet)
        score = (sh.latest_rev, p.stat().st_mtime)
        if key not in best or score > best[key][0]:
            best[key] = (score, sh)
    lines = {}
    for (pl, sheet), (_s, sh) in best.items():
        lines.setdefault(pl, Pipeline(pl)).sheets[sheet] = sh
    return lines


# ---------------------------------------------------------------- helpers
def fmt_pt(p):
    return f"E{p[0]:.0f} N{p[1]:.0f} EL{p[2]:.0f}"


def item_key(sheet: IdfSheet, c):
    """-> (full item code, description, size, short code shown in the ISO BOM)"""
    code20, desc = sheet.material(c.pos)
    code = c.first(-1005) or code20
    size = str(c.bore)
    if c.code == 115:
        size = f"{c.bore}x{c.angle}mm"       # bolt dia code x length
    return code, desc, size, code20


def build_bm(pl: Pipeline):
    bm = defaultdict(float)
    info = {}                                 # key -> (desc, code20, sheets)
    for sh, c in pl.comps:
        if c.pos <= 0 or c.code in (120, 149):
            continue
        code, d, size, code20 = item_key(sh, c)
        if not code and not d:
            continue
        key = (code, size)
        prev = info.get(key, (d, code20, set()))
        prev[2].add(sh.sheet)
        info[key] = (d, code20, prev[2])
        if c.code == 100:
            bm[key] += dist(c.p1, c.p2) / 1000.0     # m
        elif c.code == 115:
            bm[key] += c.qty or 1
        else:
            bm[key] += 1
    return bm, info


def merged_pipe_runs(pl: Pipeline):
    """Pipe segments merged into straight runs (pipe breaks at supports, flow
    arrows or sheet borders are not routing changes). -> [(bore, p1, p2, sheet)]"""
    segs = [(c.bore, c.p1, c.p2, sh.sheet) for sh, c in pl.comps if c.code == 100]
    changed = True
    while changed:
        changed = False
        for i in range(len(segs)):
            for j in range(len(segs)):
                if i == j or segs[i][0] != segs[j][0]:
                    continue
                bi, a1, a2, si = segs[i]
                _bj, b1, b2, _sj = segs[j]
                for (x1, x2), (y1, y2) in (((a1, a2), (b1, b2)), ((a1, a2), (b2, b1))):
                    if dist(x2, y1) <= TOL and _collinear(x1, x2, y2):
                        segs[i] = (bi, x1, y2, si)
                        del segs[j]
                        changed = True
                        break
                if changed:
                    break
            if changed:
                break
    return segs


def _collinear(a, b, c):
    ab = [y - x for x, y in zip(a, b)]
    ac = [y - x for x, y in zip(a, c)]
    cross = (ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0])
    lab = max(dist(a, b), 1e-9)
    return dist(cross, (0, 0, 0)) / lab <= TOL


def _same_seg(s, t):
    return s[0] == t[0] and ((dist(s[1], t[1]) <= TOL and dist(s[2], t[2]) <= TOL)
                             or (dist(s[1], t[2]) <= TOL and dist(s[2], t[1]) <= TOL))


def desc_comp(sh, c):
    code = item_key(sh, c)[0]
    parts = [c.category, f"DN{c.bore}" if c.bore else "", c.skey, code, c.tag]
    return " / ".join(p for p in parts if p)


LINE_RE = re.compile(r"\d{3}-[A-Z0-9]+-\d{4}")


# ---------------------------------------------------------------- compare
def compare_pipeline(old: Pipeline, new: Pipeline):
    ch = []

    # 1. attributes: line level (first sheet) + per sheet
    oa, na = old.first.attrs, new.first.attrs
    for code in LINE_ATTRS:
        o, n = oa.get(code, ""), na.get(code, "")
        if o != n:
            ch.append(Change("속성", "변경", ATTR_LABELS.get(code, f"속성 {code}"), o, n,
                             sheet=old.first.sheet, anchors=[o] if len(o) >= 2 else []))
    for s in sorted(set(old.sheets) & set(new.sheets)):
        osa, nsa = old.sheets[s].attrs, new.sheets[s].attrs
        for code in SHEET_ATTRS:
            o, n = osa.get(code, ""), nsa.get(code, "")
            if o != n:   # -627 DIA (weld inch) is a material quantity -> BM
                ch.append(Change("BM" if code == -627 else "속성", "변경",
                                 ATTR_LABELS.get(code, f"속성 {code}"), o, n,
                                 f"Sheet {s}", sheet=s, anchors=[o] if len(o) >= 3 else []))

    # 2. BM
    obm, oinfo = build_bm(old)
    nbm, ninfo = build_bm(new)
    for key in sorted(set(obm) | set(nbm)):
        o, n = obm.get(key, 0), nbm.get(key, 0)
        d, code20, sheets = oinfo.get(key) or ninfo.get(key)
        if "PIPE" in d:
            if abs(o - n) < 0.01:
                continue
            fo, fn = f"{o:.3f} m", f"{n:.3f} m"
        else:
            if o == n:
                continue
            fo, fn = f"{o:g}", f"{n:g}"
        kind = "추가" if not o else "삭제" if not n else "수량변경"
        osheets = oinfo[key][2] if key in oinfo else set()
        nsheets = ninfo[key][2] if key in ninfo else set()
        ch.append(Change("BM", kind, f"{key[0]} (size {key[1]}) {d}", fo, fn,
                         sheet=min(osheets) if len(osheets) == 1 else "",
                         anchors=[code20] if o and code20 else [],
                         sheets=sorted(osheets | nsheets)))

    # 3. pipe runs -> routing (anchor = cut length of the old run)
    oruns, nruns = merged_pipe_runs(old), merged_pipe_runs(new)
    for s in oruns:
        if not any(_same_seg(s, t) for t in nruns):
            L = dist(s[1], s[2])
            ch.append(Change("Routing", "삭제/변경", f"배관 Run DN{s[0]}",
                             f"{fmt_pt(s[1])} → {fmt_pt(s[2])} ({L:.0f} mm)", "", f"Sheet {s[3]}",
                             sheet=s[3], anchors=[str(round(L))], number_anchor=True))
    for t in nruns:
        if not any(_same_seg(t, s) for s in oruns):
            ch.append(Change("Routing", "추가/변경", f"배관 Run DN{t[0]}", "",
                             f"{fmt_pt(t[1])} → {fmt_pt(t[2])} ({dist(t[1], t[2]):.0f} mm)",
                             sheets=[t[3]]))

    # 4. point components (fittings, valves, instruments, supports ...)
    ch += _compare_points(old, new)

    # 5. notes / connections
    onotes = {t: s.sheet for s, c in old.comps if c.code == 149 for t in c.t(-37)}
    nnotes = {t: s.sheet for s, c in new.comps if c.code == 149 for t in c.t(-37)}
    for t in sorted(set(onotes) - set(nnotes)):
        ch.append(Change("Note", "삭제", "도면 Note/메시지", t, "", sheet=onotes[t], anchors=[t[:20]]))
    for t in sorted(set(nnotes) - set(onotes)):
        ch.append(Change("Note", "추가", "도면 Note/메시지", "", t, sheets=[nnotes[t]]))

    own = {old.name, new.name}
    oc = {(x, s.sheet) for s in old.sheets.values() for x in s.connections if not _is_own(x[1], own)}
    ncs = {x: s.sheet for s in new.sheets.values() for x in s.connections if not _is_own(x[1], own)}
    nc = set(ncs)
    for (k, t), sheet in sorted(oc):
        if (k, t) not in nc:
            m = LINE_RE.search(t)
            ch.append(Change("연결", "삭제/변경", "CONT/CONN 대상", t, "", sheet=sheet,
                             anchors=[m.group(0)] if m else [t]))
    ocs = {x for x, _s in oc}
    for k, t in sorted(nc - ocs):
        ch.append(Change("연결", "추가/변경", "CONT/CONN 대상", "", t, sheets=[ncs[(k, t)]]))
    orev = max((s.latest_rev_text for s in old.sheets.values()), default="")
    nrev = max((s.latest_rev_text for s in new.sheets.values()), default="")
    return ch, orev, nrev


def _is_own(text, own):
    base = text.rsplit("-", 1)[0] if "-" in text else text
    return base in own


def _fam(c):
    return "BLIND" if c.category in ("FLANGE", "BLIND") else c.category


def _compare_points(old: Pipeline, new: Pipeline):
    ch = []

    def pts(pl):
        return [(sh, c) for sh, c in pl.comps
                if c.category in POINT_CATS or c.category == "SUPPORT"]
    o_list, n_list = pts(old), pts(new)
    used_n = set()
    unmatched_o = []

    # pass 1: same location & family (supports also need same name when 2 share a point)
    for osh, oc in o_list:
        best = None
        for ni, (nsh, nc) in enumerate(n_list):
            if ni in used_n or _fam(oc) != _fam(nc) or dist(oc.location, nc.location) > TOL:
                continue
            if oc.category == "SUPPORT" and oc.tag != nc.tag:
                if any(nn.tag == oc.tag and dist(nn.location, oc.location) <= TOL
                       for k, (_x, nn) in enumerate(n_list) if k not in used_n):
                    continue
            best = ni
            break
        if best is None:
            unmatched_o.append((osh, oc))
            continue
        used_n.add(best)
        nsh, nc = n_list[best]
        ch += _diff_matched(osh, oc, nsh, nc, moved=False)

    # pass 2: same tag/name somewhere else -> moved
    remaining_o = []
    for osh, oc in unmatched_o:
        hit = None
        if oc.tag:
            for ni, (nsh, nc) in enumerate(n_list):
                if ni not in used_n and nc.tag == oc.tag and _fam(nc) == _fam(oc):
                    hit = ni
                    break
        if hit is None:
            remaining_o.append((osh, oc))
            continue
        used_n.add(hit)
        nsh, nc = n_list[hit]
        ch += _diff_matched(osh, oc, nsh, nc, moved=True)

    # pass 3: same family + same item code, nearest one -> moved (routing change)
    still_o = []
    for osh, oc in remaining_o:
        okey = item_key(osh, oc)[0]
        cands = [(dist(oc.location, nc.location), ni) for ni, (nsh, nc) in enumerate(n_list)
                 if ni not in used_n and _fam(nc) == _fam(oc) and item_key(nsh, nc)[0] == okey
                 and nc.bore == oc.bore]
        if not cands:
            still_o.append((osh, oc))
            continue
        _d, ni = min(cands)
        used_n.add(ni)
        nsh, nc = n_list[ni]
        ch += _diff_matched(osh, oc, nsh, nc, moved=True)

    for osh, oc in still_o:
        ch.append(Change(_cat_of(oc), "삭제", desc_comp(osh, oc), fmt_pt(oc.location), "",
                         f"Sheet {osh.sheet}", sheet=osh.sheet, anchors=[oc.tag] if oc.tag else []))
    for ni, (nsh, nc) in enumerate(n_list):
        if ni not in used_n:
            ch.append(Change(_cat_of(nc), "추가", desc_comp(nsh, nc), "", fmt_pt(nc.location),
                             f"Sheet {nsh.sheet} (B)", sheets=[nsh.sheet]))
    return ch


def _cat_of(c):
    if c.category == "SUPPORT":
        return "Support"
    if c.category in ("VALVE", "INSTRUMENT", "SPECTACLE"):
        return "Symbol"
    return "Routing"


def _diff_matched(osh, oc, nsh, nc, moved):
    ch = []
    where = f"{oc.category} @ {fmt_pt(oc.location)} (Sheet {osh.sheet})"
    anc = [oc.tag] if oc.tag else []
    common = dict(sheet=osh.sheet, anchors=anc)
    if moved:
        d = dist(oc.location, nc.location)
        cat = "Support" if oc.category == "SUPPORT" else "Routing"
        ch.append(Change(cat, "이동", f"{oc.category} {oc.tag or item_key(osh, oc)[0]}",
                         fmt_pt(oc.location), f"{fmt_pt(nc.location)} (Δ {d:.0f} mm)", where, **common))
    if oc.category == "SUPPORT":
        if oc.tag != nc.tag:
            ch.append(Change("Support", "변경", "Support 번호", oc.tag, nc.tag, where, **common))
        if oc.support_type != nc.support_type:
            ch.append(Change("Support", "변경", f"Support Type {nc.tag}", oc.support_type,
                             nc.support_type, where, **common))
        if oc.skey != nc.skey:
            ch.append(Change("Support", "변경", f"Support SKEY {nc.tag}", oc.skey, nc.skey, where, **common))
        return ch
    if oc.skey != nc.skey or oc.symbol != nc.symbol:
        ch.append(Change("Symbol", "변경", "SKEY / 심볼", f"{oc.skey} ({oc.symbol})",
                         f"{nc.skey} ({nc.symbol})", where, **common))
    if oc.angle != nc.angle and oc.category != "ELBOW":
        ch.append(Change("Symbol", "변경", "방향(angle)", str(oc.angle), str(nc.angle), where, **common))
    if oc.first(-40) != nc.first(-40):
        ch.append(Change("Symbol", "변경", "Orientation", oc.first(-40), nc.first(-40), where, **common))
    if oc.tag != nc.tag:
        ch.append(Change("Tag", "변경", "Tag", oc.tag, nc.tag, where, **common))
    ok, nk = item_key(osh, oc), item_key(nsh, nc)
    if ok[0] != nk[0] or oc.bore != nc.bore:
        ch.append(Change("BM", "자재변경", "Item code / Size", f"{ok[0]} DN{oc.bore}",
                         f"{nk[0]} DN{nc.bore}", where, sheet=osh.sheet,
                         anchors=anc + ([ok[3]] if ok[3] else [])))
    return ch


def compare_sets(old_dir, new_dir, log=print):
    A = load_set(old_dir, log)
    B = load_set(new_dir, log)
    results = []
    for name in sorted(set(A) | set(B)):
        o, n = A.get(name), B.get(name)
        if o and n:
            ch, orev, nrev = compare_pipeline(o, n)
            ch.sort(key=lambda c: CATS.index(c.cat))
            for i, c in enumerate(ch, 1):
                c.no = i
            results.append(PipelineResult(name, "변경" if ch else "변경없음", o, n, ch, orev, nrev))
        elif n:
            results.append(PipelineResult(name, "신규(B만)", None, n, nrev=n.first.latest_rev_text))
        else:
            results.append(PipelineResult(name, "미생성(A만)", o, None, orev=o.first.latest_rev_text))
    return results
