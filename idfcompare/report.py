"""Excel / HTML report writers.

Excel  : Summary   one row per ISO -> 비교결과 ("-" or "Routing, BM 불일치")
                   + links to Markedup / Comparison PDF and to the ISO's own sheet
         <ISO>     one sheet per ISO with differences: only that ISO's changes,
                   grouped (Routing, Condition, BM, ...), link back to Summary
         Data      every change of every ISO (for filtering / sorting)
HTML   : same Summary; clicking Data shows only the selected ISO's changes.
PDF links are left empty when no ISO PDF exists (ISO gen without PDF is normal).
"""
from __future__ import annotations

import csv
import html
import os
import re
from pathlib import Path

# group order used for 비교결과 text and for the ISO sheets: (label, categories)
GROUPS = [
    ("Routing", ("Routing",)),
    ("Condition", ("속성",)),
    ("BM", ("BM",)),
    ("Support", ("Support",)),
    ("Symbol", ("Symbol",)),
    ("Tag", ("Tag",)),
    ("연결/Note", ("연결", "Note")),
]
CAT_LABEL = {cat: label for label, cats in GROUPS for cat in cats}
SUMMARY_HEAD = ["ISO", "Line", "비교결과", "Markedup", "Comparison", "Data"]
DATA_HEAD = ["ISO", "Line", "No", "구분", "변경유형", "항목", "이전 (A 이슈본)",
             "현재 (B 3D)", "위치", "도면표시", "A 폴더"]
DETAIL_HEAD = ["No", "구분", "변경유형", "항목", "이전 (A 이슈본)", "현재 (B 3D)", "위치", "도면표시"]


def _iso_name(sh, fallback=""):
    """ISO No-Sheet (title block -600), else -601 + sheet, else the IDF name."""
    if not sh:
        return fallback
    if sh.attrs.get(-600):
        return sh.attrs[-600]
    if sh.attrs.get(-601):
        return f"{sh.attrs[-601]}-{sh.sheet}"
    return sh.path.stem


def _sheet(r, sid):
    """IdfSheet for a sheet number: issued (A) first, else current (B)."""
    if r.old and sid in r.old.sheets:
        return r.old.sheets[sid]
    if r.new and sid in r.new.sheets:
        return r.new.sheets[sid]
    return None


def _result_text(changes):
    found = [g for g, cats in GROUPS if any(c.cat in cats for c in changes)]
    return f"{', '.join(found)} 불일치" if found else "-"


def build_rows(results, pdfs):
    """-> (summary rows, data rows). summary["rows"] = indices of its data rows."""
    summary, data = [], []
    for r in results:
        all_ids = sorted(set(r.old.sheets if r.old else {}) | set(r.new.sheets if r.new else {}))
        for c in r.changes:
            ids = [c.sheet] if c.sheet else (c.sheets or all_ids)
            isos = sorted({_iso_name(_sheet(r, s)) for s in ids if _sheet(r, s)})
            if c.sheet:
                marked = pdfs.get((r.name, c.sheet), {}).get("marked", {}).get(c.no)
            else:
                marked = any(v.get("marked", {}).get(c.no) for (n, _s), v in pdfs.items() if n == r.name)
            has_pdf = any(n == r.name and "marked" in v for (n, _s), v in pdfs.items())
            data.append({
                "ISO": ", ".join(isos) or r.name, "Line": r.name, "No": f"#{c.no}",
                "구분": CAT_LABEL.get(c.cat, c.cat), "변경유형": c.kind, "항목": c.what,
                "이전 (A 이슈본)": c.old, "현재 (B 3D)": c.new, "위치": c.where,
                "도면표시": ("O" if marked else "-") if has_pdf else "PDF 없음",
                "A 폴더": r.a_folder(c.sheet), "_ids": set(ids)})
        for sid in all_ids:
            ash = r.old.sheets.get(sid) if r.old else None
            bsh = r.new.sheets.get(sid) if r.new else None
            if not ash:
                result = "신규 (B에만 있음)"
            elif not bsh:
                result = "B에 없음 (A에만 있음)"
            else:
                result = _result_text([c for c in r.changes
                                       if c.sheet == sid or (not c.sheet and sid in (c.sheets or all_ids))])
            rows = [i for i, d in enumerate(data) if d["Line"] == r.name and sid in d["_ids"]]
            pdf = pdfs.get((r.name, sid), {})
            summary.append({"ISO": _iso_name(ash or bsh, r.name), "Line": r.name, "비교결과": result,
                            "markedup": pdf.get("markedup"), "comparison": pdf.get("comparison"),
                            "rows": rows})
    return summary, data


def _sheet_title(iso, used):
    """Excel sheet name (max 31 chars, unique): 'ISO-00102-01' part of the ISO No."""
    i = iso.upper().find("ISO-")
    name = iso[i:] if i >= 0 else iso
    name = re.sub(r"[\[\]:*?/\\']", "_", name)[-31:] or "ISO"
    base, k = name, 2
    while name.lower() in used or name.lower() in ("summary", "data"):
        suf = f"~{k}"
        name, k = base[:31 - len(suf)] + suf, k + 1
    used.add(name.lower())
    return name


# ---------------------------------------------------------------- Excel
def write_xlsx(results, path, pdfs=None, old_dir="", new_dir=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.hyperlink import Hyperlink

    pdfs = pdfs or {}
    base = Path(path).resolve().parent
    summary, data = build_rows(results, pdfs)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3864")
    link_font = Font(color="0563C1", underline="single")
    bad_fill = PatternFill("solid", fgColor="FCE4D6")
    new_fill = PatternFill("solid", fgColor="DDEBF7")
    band_fill = PatternFill("solid", fgColor="D9E1F2")
    wrap = Alignment(wrap_text=True, vertical="top")

    def header(ws, row, names):
        for c, n in enumerate(names, 1):
            cell = ws.cell(row, c, n)
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

    def widths(ws, ws_w):
        for i, w in enumerate(ws_w, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def file_link(cell, p, text):
        cell.value = text
        cell.hyperlink = os.path.relpath(Path(p).resolve(), base)
        cell.font = link_font

    def sheet_link(cell, title, text, target="A1"):
        cell.value = text
        cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{title}'!{target}")
        cell.font = link_font

    def result_style(cell):
        if cell.value != "-":
            cell.fill = bad_fill if str(cell.value).endswith("불일치") else new_fill
            cell.font = Font(bold=True, color="C00000")
        else:
            cell.alignment = Alignment(horizontal="center")

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    used = set()
    for s in summary:
        s["title"] = _sheet_title(s["ISO"], used) if s["rows"] else None

    # Summary
    header(ws, 1, SUMMARY_HEAD)
    for s in summary:
        ws.append([s["ISO"], s["Line"], s["비교결과"]])
        rr = ws.max_row
        result_style(ws.cell(rr, 3))
        if s["markedup"]:
            file_link(ws.cell(rr, 4), s["markedup"], "Markedup")
        if s["comparison"]:
            file_link(ws.cell(rr, 5), s["comparison"], "Comparison")
        if s["title"]:
            sheet_link(ws.cell(rr, 6), s["title"], "보기")
    ws.auto_filter.ref = f"A1:F{max(ws.max_row, 1)}"
    ws.freeze_panes = "B2"
    widths(ws, [46, 42, 45, 12, 12, 8])

    # one sheet per ISO with differences
    for s in summary:
        if not s["title"]:
            continue
        wi = wb.create_sheet(s["title"])
        sheet_link(wi.cell(1, 1), "Summary", "← Summary")
        if s["markedup"]:
            file_link(wi.cell(1, 2), s["markedup"], "Markedup PDF")
        if s["comparison"]:
            file_link(wi.cell(1, 3), s["comparison"], "Comparison PDF")
        wi.cell(2, 1, s["ISO"]).font = Font(bold=True, size=13)
        wi.cell(3, 1, s["Line"]).font = Font(color="595959")
        res = wi.cell(4, 1, s["비교결과"])
        result_style(res)
        row = 6
        header(wi, row, DETAIL_HEAD)
        rows = [data[i] for i in s["rows"]]
        for label, _cats in GROUPS:
            grp = [d for d in rows if d["구분"] == label]
            if not grp:
                continue
            row += 1
            wi.cell(row, 1, f"■ {label}  ({len(grp)}건)").font = Font(bold=True)
            for c in range(1, len(DETAIL_HEAD) + 1):
                wi.cell(row, c).fill = band_fill
            for d in grp:
                row += 1
                for c, h in enumerate(DETAIL_HEAD, 1):
                    cell = wi.cell(row, c, d[h])
                    cell.alignment = wrap
                wi.cell(row, 5).font = Font(color="C00000")
                wi.cell(row, 6).font = Font(color="00804A")
        wi.freeze_panes = "A7"
        widths(wi, [7, 11, 10, 55, 42, 42, 38, 9])

    # Data (everything)
    wd = wb.create_sheet("Data")
    header(wd, 1, DATA_HEAD)
    for d in data:
        wd.append([d[h] for h in DATA_HEAD])
    wd.auto_filter.ref = f"A1:{get_column_letter(len(DATA_HEAD))}{max(wd.max_row, 1)}"
    wd.freeze_panes = "B2"
    widths(wd, [46, 40, 6, 11, 10, 60, 40, 40, 40, 9, 60])
    wb.save(path)


def write_csv(results, path, pdfs=None):
    """Fallback when openpyxl is not installed."""
    _summary, data = build_rows(results, pdfs or {})
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(DATA_HEAD)
        for row in data:
            w.writerow([row[h] for h in DATA_HEAD])


# ---------------------------------------------------------------- HTML
def write_html(results, path, old_dir, new_dir, pdfs=None):
    e = html.escape
    pdfs = pdfs or {}
    base = Path(path).resolve().parent
    summary, data = build_rows(results, pdfs)
    owner = {}                                   # data index -> summary indices
    for si, s in enumerate(summary):
        for i in s["rows"]:
            owner.setdefault(i, []).append(si)

    def link(p, text):
        if not p:
            return ""
        rel = os.path.relpath(Path(p).resolve(), base).replace(os.sep, "/")
        return f'<a href="{e(rel)}" target="_blank">{text}</a>'

    rows = []
    for si, s in enumerate(summary):
        ok = s["비교결과"] == "-"
        dl = f'<a href="#detail" onclick="show({si})">보기</a>' if s["rows"] else ""
        rows.append(
            f'<tr data-ok="{int(ok)}"><td>{e(s["ISO"])}</td><td>{e(s["Line"])}</td>'
            f'<td class="{"ok" if ok else "bad"}">{e(s["비교결과"])}</td>'
            f'<td>{link(s["markedup"], "Markedup")}</td><td>{link(s["comparison"], "Comparison")}</td>'
            f'<td>{dl}</td></tr>')
    order = {label: k for k, (label, _c) in enumerate(GROUPS)}
    idx = sorted(range(len(data)), key=lambda i: (data[i]["Line"], order.get(data[i]["구분"], 99),
                                                  int(data[i]["No"][1:])))
    drows = "".join(
        f'<tr data-s=" {" ".join(map(str, owner.get(i, [])))} "><td>{e(data[i]["No"])}</td>'
        f'<td><b>{e(data[i]["구분"])}</b></td><td>{e(data[i]["변경유형"])}</td><td>{e(data[i]["항목"])}</td>'
        f'<td class="old">{e(data[i]["이전 (A 이슈본)"])}</td><td class="new">{e(data[i]["현재 (B 3D)"])}</td>'
        f'<td class="sub">{e(data[i]["위치"])}</td><td class="c">{e(data[i]["도면표시"])}</td></tr>'
        for i in idx)
    names = [s["ISO"] + "  ·  " + s["비교결과"] for s in summary]
    sh = "".join(f"<th>{h}</th>" for h in SUMMARY_HEAD)
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>IDF 비교 Summary</title>
<style>
body{{font:14px/1.45 system-ui,"Malgun Gothic",sans-serif;margin:24px;color:#1d2330;background:#fff}}
h2{{font-size:16px;margin-top:32px}} .sub{{color:#6b7280;font-size:12px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #e5e7eb;padding:6px 8px;text-align:left;vertical-align:top}}
th{{position:sticky;top:0;background:#1f3864;color:#fff;font-weight:600;white-space:nowrap}}
td.bad{{color:#c00000;font-weight:700;background:#fce4d6}} td.ok,td.c{{text-align:center}}
td.old{{color:#b91c1c}} td.new{{color:#047857}} #detail[hidden]{{display:none}}
button{{margin-left:12px}}
</style></head><body>
<p><label><input type="checkbox" id="hideok" checked> 불일치 없는 ISO("-") 숨기기</label></p>
<table id="sum"><thead><tr>{sh}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<section id="detail" hidden><h2><span id="dtitle"></span><button onclick="hideDetail()">닫기</button></h2>
<table><thead><tr><th>No</th><th>구분</th><th>유형</th><th>항목</th><th>이전 (A)</th><th>현재 (B)</th><th>위치</th><th>도면표시</th></tr></thead>
<tbody id="drows">{drows}</tbody></table></section>
<script>
const names={names!r};
const cb=document.getElementById('hideok');function f(){{document.querySelectorAll('#sum tbody tr').forEach(t=>{{
t.style.display=(cb.checked&&t.dataset.ok==='1')?'none':''}})}}cb.addEventListener('change',f);f();
function show(i){{document.getElementById('detail').hidden=false;
document.getElementById('dtitle').textContent=names[i];
document.querySelectorAll('#drows tr').forEach(t=>{{t.style.display=t.dataset.s.includes(' '+i+' ')?'':'none'}});}}
function hideDetail(){{document.getElementById('detail').hidden=true;}}
</script></body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
