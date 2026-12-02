"""Compare issued IDF set (A) against current 3D IDF set (B) per pipeline."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .parser import ATTR_LABELS, REV_BLOCKS, VOLATILE, IdfSheet, dist, parse_idf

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


@dataclass
class PipelineResult:
    name: str
    status: str                     # 변경없음 / 변경 / 신규(B만) / 미생성(A만)
    old: Pipeline | None
    new: Pipeline | None
    changes: list = field(default_factory=list)

    def count(self, cat):
        return sum(1 for c in self.changes if c.cat == cat)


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
    code20, desc = sheet.material(c.pos)
    code = c.first(-1005) or code20
    size = str(c.bore)
    if c.code == 115:
        size = f"{c.bore}x{c.angle}mm"       # bolt dia code x length
    return code, desc, size


def build_bm(pl: Pipeline):
    bm = defaultdict(float)
    desc = {}
    for sh, c in pl.comps:
        if c.pos <= 0 or c.code in (120, 149):
            continue
        code, d, size = item_key(sh, c)
        if not code and not d:
            continue
        key = (code, size)
        desc[key] = d
        if c.code == 100:
            bm[key] += dist(c.p1, c.p2) / 1000.0     # m
        elif c.code == 115:
            bm[key] += c.qty or 1
        else:
            bm[key] += 1
    return bm, desc


def merged_pipe_runs(pl: Pipeline):
    """Pipe segments merged into straight runs (pipe breaks at supports, flow
    arrows or sheet borders are not routing changes)."""
    segs = [(c.bore, c.p1, c.p2) for _sh, c in pl.comps if c.code == 100]
    changed = True
    while changed:
        changed = False
        for i in range(len(segs)):
            for j in range(len(segs)):
                if i == j:
                    continue
                bi, a1, a2 = segs[i]
                bj, b1, b2 = segs[j]
                if bi != bj:
                    continue
                for (x1, x2), (y1, y2) in (((a1, a2), (b1, b2)), ((a1, a2), (b2, b1))):
                    if dist(x2, y1) <= TOL and _collinear(x1, x2, y2):
                        segs[i] = (bi, x1, y2)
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
    code, d, size = item_key(sh, c)
    tag = c.tag
    parts = [c.category, f"DN{c.bore}" if c.bore else "", c.skey, code, tag]
    return " / ".join(p for p in parts if p)


# ---------------------------------------------------------------- compare
def compare_pipeline(old: Pipeline, new: Pipeline):
    ch = []

    # 1. attributes (line level, from first sheet)
    oa, na = old.first.attrs, new.first.attrs
    for code in sorted(set(oa) | set(na), key=lambda x: -x):
        if code in VOLATILE or code in (-6, -1) or -699 <= code <= -628:
            continue   # revision block is shown separately (Rev column)
        if not (code in ATTR_LABELS or -627 <= code <= -600 or -20 < code < 0):
            continue
        if oa.get(code, "") != na.get(code, ""):
            ch.append(Change("속성", "변경", ATTR_LABELS.get(code, f"속성 {code}"),
                             oa.get(code, ""), na.get(code, "")))
    if len(old.sheets) != len(new.sheets):
        ch.append(Change("속성", "변경", "Sheet 수", str(len(old.sheets)), str(len(new.sheets))))
    orev = max((s.latest_rev_text for s in old.sheets.values()), default="")
    nrev = max((s.latest_rev_text for s in new.sheets.values()), default="")

    # 2. BM
    obm, odesc = build_bm(old)
    nbm, ndesc = build_bm(new)
    for key in sorted(set(obm) | set(nbm)):
        o, n = obm.get(key, 0), nbm.get(key, 0)
        is_pipe = key in odesc and "PIPE" in odesc.get(key, "") or "PIPE" in ndesc.get(key, "")
        if is_pipe:
            if abs(o - n) < 0.01:
                continue
            fo, fn = f"{o:.3f} m", f"{n:.3f} m"
        else:
            if o == n:
                continue
            fo, fn = f"{o:g}", f"{n:g}"
        kind = "추가" if not o else "삭제" if not n else "수량변경"
        d = ndesc.get(key) or odesc.get(key, "")
        ch.append(Change("BM", kind, f"{key[0]} (size {key[1]}) {d}", fo, fn))

    # 3. pipe runs -> routing
    oruns, nruns = merged_pipe_runs(old), merged_pipe_runs(new)
    for s in oruns:
        if not any(_same_seg(s, t) for t in nruns):
            ch.append(Change("Routing", "삭제/변경", f"배관 Run DN{s[0]}",
                             f"{fmt_pt(s[1])} → {fmt_pt(s[2])} ({dist(s[1], s[2]):.0f} mm)", ""))
    for t in nruns:
        if not any(_same_seg(t, s) for s in oruns):
            ch.append(Change("Routing", "추가/변경", f"배관 Run DN{t[0]}", "",
                             f"{fmt_pt(t[1])} → {fmt_pt(t[2])} ({dist(t[1], t[2]):.0f} mm)"))

    # 4. point components (fittings, valves, instruments, supports ...)
    ch += _compare_points(old, new)

    # 5. notes / connections
    onotes = {t for _s, c in old.comps if c.code == 149 for t in c.t(-37)}
    nnotes = {t for _s, c in new.comps if c.code == 149 for t in c.t(-37)}
    for t in sorted(onotes - nnotes):
        ch.append(Change("Note", "삭제", "도면 Note/메시지", t, ""))
    for t in sorted(nnotes - onotes):
        ch.append(Change("Note", "추가", "도면 Note/메시지", "", t))

    own = {old.name, new.name}
    oc = {x for s in old.sheets.values() for x in s.connections if not _is_own(x[1], own)}
    nc = {x for s in new.sheets.values() for x in s.connections if not _is_own(x[1], own)}
    for k, t in sorted(oc - nc):
        ch.append(Change("연결", "삭제", "CONT/CONN 대상", t, ""))
    for k, t in sorted(nc - oc):
        ch.append(Change("연결", "추가", "CONT/CONN 대상", "", t))
    return ch, orev, nrev


def _is_own(text, own):
    base = text.rsplit("-", 1)[0] if "-" in text else text
    return base in own


def _compare_points(old: Pipeline, new: Pipeline):
    ch = []
    def pts(pl):
        return [(sh, c) for sh, c in pl.comps
                if c.category in POINT_CATS or c.category == "SUPPORT"]
    o_list, n_list = pts(old), pts(new)
    used_n = set()
    unmatched_o = []

    def fam(c):
        return "BLIND" if c.category in ("FLANGE", "BLIND") else c.category

    # pass 1: same location & family (supports also need same name when 2 share a point)
    for oi, (osh, oc) in enumerate(o_list):
        best = None
        for ni, (nsh, nc) in enumerate(n_list):
            if ni in used_n or fam(oc) != fam(nc):
                continue
            if dist(oc.location, nc.location) > TOL:
                continue
            if oc.category == "SUPPORT" and oc.tag != nc.tag:
                # several supports can sit on one point -> prefer same name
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
                if ni not in used_n and nc.tag == oc.tag and fam(nc) == fam(oc):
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
                 if ni not in used_n and fam(nc) == fam(oc) and item_key(nsh, nc)[0] == okey
                 and nc.bore == oc.bore]
        if not cands:
            still_o.append((osh, oc))
            continue
        _d, ni = min(cands)
        used_n.add(ni)
        nsh, nc = n_list[ni]
        ch += _diff_matched(osh, oc, nsh, nc, moved=True)
    remaining_o = still_o

    for osh, oc in remaining_o:
        cat = _cat_of(oc)
        ch.append(Change(cat, "삭제", desc_comp(osh, oc), fmt_pt(oc.location), "", f"Sheet {oc.sheet}"))
    for ni, (nsh, nc) in enumerate(n_list):
        if ni not in used_n:
            cat = _cat_of(nc)
            ch.append(Change(cat, "추가", desc_comp(nsh, nc), "", fmt_pt(nc.location), f"Sheet {nc.sheet}"))
    return ch


def _cat_of(c):
    if c.category == "SUPPORT":
        return "Support"
    if c.category in ROUTING_CATS:
        return "Routing"
    return "Symbol" if c.category in ("VALVE", "INSTRUMENT", "SPECTACLE") else "Routing"


def _diff_matched(osh, oc, nsh, nc, moved):
    ch = []
    where = f"{oc.category} @ {fmt_pt(nc.location)} (Sheet {nc.sheet})"
    if moved:
        d = dist(oc.location, nc.location)
        cat = "Support" if oc.category == "SUPPORT" else "Routing"
        ch.append(Change(cat, "이동", f"{oc.category} {oc.tag or item_key(osh, oc)[0]}", fmt_pt(oc.location),
                         f"{fmt_pt(nc.location)} (Δ {d:.0f} mm)", where))
    if oc.category == "SUPPORT":
        if oc.tag != nc.tag:
            ch.append(Change("Support", "변경", "Support 번호", oc.tag, nc.tag, where))
        if oc.support_type != nc.support_type:
            ch.append(Change("Support", "변경", f"Support Type {nc.tag}", oc.support_type, nc.support_type, where))
        if oc.skey != nc.skey:
            ch.append(Change("Support", "변경", f"Support SKEY {nc.tag}", oc.skey, nc.skey, where))
        return ch
    if oc.skey != nc.skey or oc.symbol != nc.symbol:
        ch.append(Change("Symbol", "변경", "SKEY / 심볼", f"{oc.skey} ({oc.symbol})", f"{nc.skey} ({nc.symbol})", where))
    if oc.angle != nc.angle and oc.category not in ("ELBOW",):
        ch.append(Change("Symbol", "변경", "방향(angle)", str(oc.angle), str(nc.angle), where))
    if oc.first(-40) != nc.first(-40):
        ch.append(Change("Symbol", "변경", "Orientation", oc.first(-40), nc.first(-40), where))
    if oc.tag != nc.tag:
        ch.append(Change("Tag", "변경", "Tag", oc.tag, nc.tag, where))
    ok, nk = item_key(osh, oc), item_key(nsh, nc)
    if ok[0] != nk[0] or oc.bore != nc.bore:
        ch.append(Change("BM", "자재변경", "Item code / Size", f"{ok[0]} DN{oc.bore}", f"{nk[0]} DN{nc.bore}", where))
    return ch


def compare_sets(old_dir, new_dir, log=print):
    A = load_set(old_dir, log)
    B = load_set(new_dir, log)
    results = []
    for name in sorted(set(A) | set(B)):
        o, n = A.get(name), B.get(name)
        if o and n:
            ch, orev, nrev = compare_pipeline(o, n)
            r = PipelineResult(name, "변경" if ch else "변경없음", o, n, ch)
            r.orev, r.nrev = orev, nrev
        elif n:
            r = PipelineResult(name, "신규(B만)", None, n)
            r.orev, r.nrev = "", n.first.latest_rev_text
        else:
            r = PipelineResult(name, "미생성(A만)", o, None)
            r.orev, r.nrev = o.first.latest_rev_text, ""
        results.append(r)
    return results
