"""Excel (Summary + Data) and HTML report writers.

Summary : one row per ISO -> 비교결과 ("-" or "Routing, BM 불일치") + links to
          <ISO>_Markedup.pdf, <ISO>_Comparison.pdf and the ISO's rows in Data.
Data    : every single change (#No = number shown on the Markedup PDF).
"""
from __future__ import annotations

import csv
import html
import os
from pathlib import Path

# order of the groups in the 비교결과 text: (label, test(change))
GROUPS = [
    ("Routing", lambda c: c.cat == "Routing"),
    ("Condition", lambda c: c.cat == "속성"),
    ("BM", lambda c: c.cat == "BM"),
    ("Support", lambda c: c.cat == "Support"),
    ("Symbol", lambda c: c.cat == "Symbol"),
    ("Tag", lambda c: c.cat == "Tag"),
    ("연결/Note", lambda c: c.cat in ("연결", "Note")),
]
SUMMARY_HEAD = ["ISO", "Line", "비교결과", "Markedup", "Comparison", "Data"]
DATA_HEAD = ["ISO", "Line", "No", "구분", "변경유형", "항목", "이전 (A 이슈본)",
             "현재 (B 3D)", "위치", "도면표시", "A 폴더"]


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
    found = [g for g, f in GROUPS if any(f(c) for c in changes)]
    return f"{', '.join(found)} 불일치" if found else "-"


def build_rows(results, pdfs):
    """-> (summary rows, data rows)."""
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
            data.append({
                "ISO": ", ".join(isos) or r.name, "Line": r.name, "No": f"#{c.no}",
                "구분": c.cat, "변경유형": c.kind, "항목": c.what,
                "이전 (A 이슈본)": c.old, "현재 (B 3D)": c.new, "위치": c.where,
                "도면표시": "O" if marked else "-", "A 폴더": r.a_folder(c.sheet),
                "_ids": set(ids)})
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
            first = next((i for i, d in enumerate(data) if d["Line"] == r.name and sid in d["_ids"]), None)
            pdf = pdfs.get((r.name, sid), {})
            summary.append({"ISO": _iso_name(ash or bsh, r.name), "Line": r.name, "비교결과": result,
                            "markedup": pdf.get("markedup"), "comparison": pdf.get("comparison"),
                            "data_row": first})
    return summary, data


# ---------------------------------------------------------------- Excel
def write_xlsx(results, path, pdfs=None, old_dir="", new_dir=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.hyperlink import Hyperlink

    pdfs = pdfs or {}
    base = Path(path).resolve().parent
    summary, data = build_rows(results, pdfs)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    wd = wb.create_sheet("Data")
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3864")
    link_font = Font(color="0563C1", underline="single")
    bad_fill = PatternFill("solid", fgColor="FCE4D6")
    new_fill = PatternFill("solid", fgColor="DDEBF7")

    wd.append(DATA_HEAD)
    for row in data:
        wd.append([row[h] for h in DATA_HEAD])

    ws.append(SUMMARY_HEAD)
    for s in summary:
        ws.append([s["ISO"], s["Line"], s["비교결과"], "", "", ""])
        rr = ws.max_row
        res = ws.cell(rr, 3)
        if res.value != "-":
            res.fill = bad_fill if res.value.endswith("불일치") else new_fill
            res.font = Font(bold=True, color="C00000")
        else:
            res.alignment = Alignment(horizontal="center")
        for col, key, text in ((4, "markedup", "Markedup"), (5, "comparison", "Comparison")):
            if s[key]:
                cell = ws.cell(rr, col, text)
                cell.hyperlink = os.path.relpath(Path(s[key]).resolve(), base)
                cell.font = link_font
        if s["data_row"] is not None:
            cell = ws.cell(rr, 6, "Data")
            cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'Data'!A{s['data_row'] + 2}")
            cell.font = link_font

    for sheet, ncol, widths in ((ws, len(SUMMARY_HEAD), [46, 42, 45, 12, 12, 8]),
                                (wd, len(DATA_HEAD), [46, 40, 6, 9, 10, 60, 40, 40, 40, 8, 60])):
        for c in range(1, ncol + 1):
            cell = sheet.cell(1, c)
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.auto_filter.ref = f"A1:{get_column_letter(ncol)}{max(sheet.max_row, 1)}"
        sheet.freeze_panes = "B2"
        for i, w in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(i)].width = w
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

    def link(p, text):
        if not p:
            return ""
        rel = os.path.relpath(Path(p).resolve(), base).replace(os.sep, "/")
        return f'<a href="{e(rel)}">{text}</a>'

    rows = []
    for s in summary:
        ok = s["비교결과"] == "-"
        dl = f'<a href="#d{s["data_row"]}">Data</a>' if s["data_row"] is not None else ""
        rows.append(
            f'<tr data-ok="{int(ok)}"><td>{e(s["ISO"])}</td><td>{e(s["Line"])}</td>'
            f'<td class="{"ok" if ok else "bad"}">{e(s["비교결과"])}</td>'
            f'<td>{link(s["markedup"], "Markedup")}</td><td>{link(s["comparison"], "Comparison")}</td>'
            f'<td>{dl}</td></tr>')
    drows = "".join(
        f'<tr id="d{i}"><td>{e(d["ISO"])}</td><td>{e(d["No"])}</td>'
        f'<td><b>{e(d["구분"])}</b></td><td>{e(d["변경유형"])}</td><td>{e(d["항목"])}</td>'
        f'<td class="old">{e(d["이전 (A 이슈본)"])}</td><td class="new">{e(d["현재 (B 3D)"])}</td>'
        f'<td class="sub">{e(d["위치"])}</td><td class="c">{e(d["도면표시"])}</td></tr>'
        for i, d in enumerate(data))
    sh = "".join(f"<th>{h}</th>" for h in SUMMARY_HEAD)
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>IDF 비교 Summary</title>
<style>
body{{font:14px/1.45 system-ui,"Malgun Gothic",sans-serif;margin:24px;color:#1d2330;background:#fff}}
h2{{font-size:16px;margin-top:32px}} .sub{{color:#6b7280;font-size:12px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #e5e7eb;padding:6px 8px;text-align:left;vertical-align:top}}
th{{position:sticky;top:0;background:#1f3864;color:#fff;font-weight:600;white-space:nowrap}}
td.bad{{color:#c00000;font-weight:700;background:#fce4d6}} td.ok,td.c{{text-align:center}}
td.old{{color:#b91c1c}} td.new{{color:#047857}} tr:target{{background:#fff7cc}}
</style></head><body>
<p><label><input type="checkbox" id="hideok" checked> 불일치 없는 ISO("-") 숨기기</label></p>
<table id="sum"><thead><tr>{sh}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2>Data (#No = Markedup PDF 번호)</h2>
<table><thead><tr><th>ISO</th><th>No</th><th>구분</th><th>유형</th><th>항목</th><th>이전 (A)</th><th>현재 (B)</th><th>위치</th><th>도면표시</th></tr></thead>
<tbody>{drows}</tbody></table>
<script>const cb=document.getElementById('hideok');function f(){{document.querySelectorAll('#sum tbody tr').forEach(t=>{{
t.style.display=(cb.checked&&t.dataset.ok==='1')?'none':''}})}}cb.addEventListener('change',f);f();</script>
</body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
