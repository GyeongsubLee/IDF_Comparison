"""Mark changes on the issued ISO PDF (A folder) with PDF comments.

The ISO PDF is not drawn to scale (Isodraft), so 3D coordinates cannot be
projected onto the sheet. Changes are therefore anchored on *text* that is
printed on the issued drawing:
  * BM change          -> item code in the ERECTION MATERIALS table
  * support / tag      -> support number or valve/instrument tag
  * routing (pipe run) -> old length in the CUT PIPE LENGTH table
  * connection         -> line number in the CONT. ON / CONN. TO text
  * attribute          -> old value in the title block
Every change gets a number (#n, same as the HTML/CSV report). Changes that
cannot be anchored (e.g. newly added items) are listed on an extra page
appended to the PDF, so nothing is lost.

Requires PyMuPDF:  pip install pymupdf
"""
from __future__ import annotations

from pathlib import Path

try:
    import pymupdf
except ImportError:          # pragma: no cover
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

COLORS = {
    "속성": (0.5, 0.2, 0.7), "BM": (0.85, 0.1, 0.1), "Routing": (0.9, 0.45, 0.0),
    "Symbol": (0.1, 0.4, 0.85), "Tag": (0.0, 0.55, 0.3), "Support": (0.75, 0.0, 0.55),
    "연결": (0.3, 0.3, 0.3), "Note": (0.3, 0.3, 0.3),
}
MAX_HITS = 4             # per anchor, avoid flooding the drawing
FONT_FILES = ["C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/gulim.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"]
_FONT = None


def _font():
    """Korean-capable font with real glyph widths (맑은 고딕 on Windows)."""
    global _FONT
    if _FONT is None:
        for f in FONT_FILES:
            if Path(f).exists():
                try:
                    _FONT = pymupdf.Font(fontfile=f)
                    break
                except Exception:
                    pass
        if _FONT is None:
            _FONT = pymupdf.Font("cjk")
    return _FONT


def _put(page, pos, text, size, color=(0, 0, 0), max_w=None):
    font = _font()
    text = str(text or "")
    if max_w:
        while text and font.text_length(text, size) > max_w:
            text = text[:-2] + "…" if len(text) > 2 else ""
    if not text:
        return
    tw = pymupdf.TextWriter(page.rect)
    tw.append(pos, text, font=font, fontsize=size)
    tw.write_text(page, color=color)


def available():
    return pymupdf is not None


def find_issued_pdf(sheet):
    """PDF is next to the IDF and named '<ISO No>-<sheet>.pdf' (title block -600)."""
    folder = sheet.path.parent
    pdfs = [p for p in folder.iterdir() if p.suffix.lower() == ".pdf" and not p.stem.endswith("_IDF비교")]
    iso = sheet.attrs.get(-600, "").strip()
    for p in pdfs:
        if iso and p.stem.upper() == iso.upper():
            return p
    iso_base = sheet.attrs.get(-601, "").strip()
    cands = [p for p in pdfs if iso_base and iso_base.upper() in p.stem.upper()
             and p.stem.endswith(f"-{sheet.sheet}")]
    if len(cands) == 1:
        return cands[0]
    return pdfs[0] if len(pdfs) == 1 else None


def _find(page, words, change):
    hits = []
    for a in change.anchors:
        a = (a or "").strip()
        if not a:
            continue
        found = []
        if change.number_anchor:
            try:
                target = int(a)
            except ValueError:
                continue
            for w in words:
                t = w[4].strip()
                if t.isdigit() and abs(int(t) - target) <= 1:
                    found.append(pymupdf.Rect(w[:4]))
        elif " " in a:
            found = page.search_for(a)
        else:
            up = a.upper()
            for w in words:
                t = w[4].strip().upper()
                if (len(up) >= 6 and up in t) or t == up:
                    found.append(pymupdf.Rect(w[:4]))
        hits += found[:MAX_HITS]
    return hits


OVERLAY_DPI = 150
OVERLAY_ALPHA = 0.75     # 1.0 = full ink, lower = lighter ("약간 불투명")


def _gray(page, size):
    """Render page to an 8-bit gray pixmap of exactly size=(w, h) pixels."""
    r = page.rect
    m = pymupdf.Matrix(size[0] / r.width, size[1] / r.height)
    pm = page.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY, alpha=False)
    if (pm.width, pm.height) != size:           # rounding guard
        pm = pymupdf.Pixmap(pm, size[0], size[1], None)
    return pm.samples


def overlay_page(doc, before_page, after_page, label):
    """New page: BEFORE ink red, AFTER ink blue, identical ink dark gray.
    R = after, B = before, G = min(both)  (white paper stays white)."""
    pr = before_page.rect
    size = (int(pr.width * OVERLAY_DPI / 72), int(pr.height * OVERLAY_DPI / 72))
    lighten = bytes(255 - int((255 - v) * OVERLAY_ALPHA) for v in range(256))
    b = _gray(before_page, size).translate(lighten)
    a = _gray(after_page, size).translate(lighten)
    n = len(b)
    g = (int.from_bytes(a, "big") & int.from_bytes(b, "big")).to_bytes(n, "big")  # ~min for line art
    rgb = bytearray(n * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = a, g, b
    pm = pymupdf.Pixmap(pymupdf.csRGB, size[0], size[1], bytes(rgb), False)
    pg = doc.new_page(width=pr.width, height=pr.height)
    pg.insert_image(pg.rect, pixmap=pm)
    _put(pg, (pr.x0 + 40, pr.y0 + 12), label, 9, (0, 0, 0))
    _put(pg, (pr.x0 + 40, pr.y0 + 24), "■ 빨강 = BEFORE(이슈본)에만 있음", 9, (0.9, 0, 0))
    _put(pg, (pr.x0 + 240, pr.y0 + 24), "■ 파랑 = AFTER(현재 3D)에만 있음", 9, (0, 0, 0.9))
    _put(pg, (pr.x0 + 440, pr.y0 + 24), "■ 회색 = 동일", 9, (0.35, 0.35, 0.35))
    return pg


def annotate_sheet(pdf_in: Path, pdf_out: Path, result, sheet_id, changes, header, after_pdf=None):
    doc = pymupdf.open(pdf_in)
    page = doc[0]
    if page.rotation:
        page.remove_rotation()
    words = page.get_text("words")
    marked = {}
    for c in changes:
        hits = _find(page, words, c)
        marked[c.no] = len(hits)
        col = COLORS.get(c.cat, (1, 0, 0))
        for r in hits:
            box = r + (-2, -2, 2, 2)
            annot = page.add_rect_annot(box)
            annot.set_colors(stroke=col)
            annot.set_border(width=1.2)
            annot.set_info(title=f"#{c.no} {c.cat} {c.kind}",
                           content=f"{c.what}\nA(이슈): {c.old}\nB(현재): {c.new}\n{c.where}")
            annot.update()
            lab = pymupdf.Rect(box.x1, box.y0 - 10, box.x1 + 6 + 5 * len(str(c.no)), box.y0)
            fa = page.add_freetext_annot(lab, f"#{c.no}", fontsize=7, text_color=col,
                                         fill_color=(1, 1, 1), border_width=0)
            fa.update()

    n_mark = sum(1 for v in marked.values() if v)
    pr = page.rect
    _put(page, (pr.x0 + 40, pr.y0 + 12),
         f"[IDF 비교] {result.name} Sheet {sheet_id} : 변경 {len(changes)}건, "
         f"도면 표시 {n_mark}건 (#번호)" +
         (" | 2p AFTER ISO, 3p 겹쳐보기, 4p~ 변경 목록" if after_pdf else " | 2p~ 변경 목록"),
         9, (0.85, 0, 0))
    if after_pdf:
        adoc = pymupdf.open(after_pdf)
        if adoc[0].rotation:
            adoc[0].remove_rotation()
        doc.insert_pdf(adoc, from_page=0, to_page=0)
        _put(doc[-1], (pr.x0 + 40, pr.y0 + 12),
             f"[AFTER - 현재 3D ISO] {Path(after_pdf).name}", 9, (0, 0, 0.85))
        clean = pymupdf.open(pdf_in)               # without the #n marks
        if clean[0].rotation:
            clean[0].remove_rotation()
        overlay_page(doc, clean[0], adoc[0],
                     f"[겹쳐보기] BEFORE {Path(pdf_in).name}  vs  AFTER {Path(after_pdf).name}")
        clean.close()
        adoc.close()
    _summary_pages(doc, pr, result, sheet_id, changes, marked, header)
    pdf_out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(pdf_out, garbage=3, deflate=True)
    doc.close()
    return n_mark


def _summary_pages(doc, pr, result, sheet_id, changes, marked, header):
    cols = [("No", 28), ("구분", 45), ("유형", 50), ("항목", 380), ("A (이슈본)", 255),
            ("B (현재 3D)", 255), ("도면표시", 40)]
    lh, fs = 12, 7.5
    x0, y_top = pr.x0 + 30, pr.y0 + 40
    rows_per_page = int((pr.height - 140) // lh)
    chunks = [changes[i:i + rows_per_page] for i in range(0, len(changes), rows_per_page)] or [[]]
    for pi, chunk in enumerate(chunks):
        pg = doc.new_page(width=pr.width, height=pr.height)
        y = y_top
        _put(pg, (x0, y), f"IDF 변경 목록 - {result.name} (Sheet {sheet_id})  {pi + 1}/{len(chunks)}", 12)
        y += 16
        for line in header:
            _put(pg, (x0, y), line, 7.5, (0.3, 0.3, 0.3), max_w=pr.width - 60)
            y += 10
        y += 8
        x = x0
        for name, w in cols:
            _put(pg, (x, y), name, fs)
            x += w
        y += 4
        pg.draw_line((x0, y), (pr.x1 - 30, y), color=(0.6, 0.6, 0.6), width=0.5)
        y += lh
        for c in chunk:
            vals = [f"#{c.no}", c.cat, c.kind, c.what, c.old, c.new,
                    "O" if marked.get(c.no) else "-"]
            x = x0
            for (name, w), v in zip(cols, vals):
                _put(pg, (x, y), v, fs, COLORS.get(c.cat, (0, 0, 0)) if name in ("No", "구분") else (0, 0, 0),
                     max_w=w - 6)
                x += w
            y += lh


def annotate_results(results, out_dir, log=print):
    """Write '<pdf>_IDF비교.pdf' for every A sheet that has changes. -> {(pipeline, sheet): path}"""
    out = {}
    if not available():
        log("[INFO] PyMuPDF 미설치 -> PDF 주석 생략 (pip install pymupdf)")
        return out
    for r in results:
        if not r.old or not r.changes:
            continue
        for sid, sh in sorted(r.old.sheets.items()):
            pdf = find_issued_pdf(sh)
            if not pdf:
                log(f"[WARN] PDF 없음: {sh.path.parent}")
                continue
            rel = [c for c in r.changes if c.sheet in (sid, "")]
            if not rel:
                continue
            bsh = r.new.sheets.get(sid) if r.new else None
            apdf = find_issued_pdf(bsh) if bsh else None
            header = [f"A IDF : {sh.path}", f"A PDF : {pdf}",
                      f"B IDF : {bsh.path if bsh else '-'}", f"B PDF : {apdf or '(없음)'}",
                      f"Rev  : {r.orev}  ->  {r.nrev}"]
            dst = Path(out_dir) / "pdf" / f"{pdf.stem}_IDF비교.pdf"
            try:
                n = annotate_sheet(pdf, dst, r, sid, rel, header, apdf)
            except Exception as e:  # damaged / protected PDF
                log(f"[WARN] {pdf}: {e}")
                continue
            out[(r.name, sid)] = dst
            log(f"  PDF {dst.name}: 변경 {len(rel)}건 중 {n}건 도면 표시"
                + (" + AFTER/겹쳐보기" if apdf else ""))
    return out
