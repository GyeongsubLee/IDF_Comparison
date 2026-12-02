"""Excel (Summary + Data) and HTML report writers.

Summary : one row per ISO sheet -> what kind of change (Routing / Condition / BM ...)
          with links to <ISO>_Markedup.pdf, <ISO>_Comparison.pdf and the Data rows.
Data    : every single change (#No = number shown on the Markedup PDF).
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import os
from pathlib import Path

# Summary flag columns: (header, test(change) -> bool)
FLAGS = [
    ("Routing", lambda c: c.cat == "Routing"),
    ("Condition", lambda c: c.cat == "속성" and not c.what.startswith(("REV", "ISO", "Sheet"))),
    ("BM", lambda c: c.cat == "BM"),
    ("Support", lambda c: c.cat == "Support"),
    ("Tag/Symbol", lambda c: c.cat in ("Tag", "Symbol")),
    ("연결/Note", lambda c: c.cat in ("연결", "Note")),
    ("Rev/ISO", lambda c: c.cat == "속성" and c.what.startswith(("REV", "ISO", "Sheet"))),
]
DATA_HEAD = ["ISO", "Line", "Sheet", "No", "구분", "변경유형", "항목", "이전 (A 이슈본)",
             "현재 (B 3D)", "위치", "도면표시", "A 폴더", "B 폴더"]


def _iso_name(sh, fallback):
    """ISO No-Sheet (title block -600), else -601 + sheet, else the IDF name."""
    if not sh:
        return fallback
    if sh.attrs.get(-600):
        return sh.attrs[-600]
    if sh.attrs.get(-601):
        return f"{sh.attrs[-601]}-{sh.sheet}"
    return sh.path.stem


def build_rows(results, pdfs):
    """-> (summary rows, data rows). Summary row per ISO sheet."""
    summary, data = [], []
    for r in results:
        sheets = sorted(set(r.old.sheets if r.old else {}) | set(r.new.sheets if r.new else {}))
        first_data = len(data)
        for c in r.changes:
            ash = r.old.sheets.get(c.sheet) if (r.old and c.sheet) else None
            mk = pdfs.get((r.name, c.sheet), {}) if c.sheet else {}
            marked = mk.get("marked", {}).get(c.no)
            if not c.sheet:   # pipeline-wide change: marked on any sheet?
                marked = any(v.get("marked", {}).get(c.no) for (n, _s), v in pdfs.items() if n == r.name)
            data.append({
                "ISO": _iso_name(ash, ""), "Line": r.name, "Sheet": c.sheet or "전체",
                "No": f"#{c.no}", "구분": c.cat, "변경유형": c.kind, "항목": c.what,
                "이전 (A 이슈본)": c.old, "현재 (B 3D)": c.new, "위치": c.where,
                "도면표시": "O" if marked else "-",
                "A 폴더": r.a_folder(c.sheet), "B 폴더": r.b_folder()})
        for sid in sheets:
            ash = r.old.sheets.get(sid) if r.old else None
            bsh = r.new.sheets.get(sid) if r.new else None
            rel = [c for c in r.changes if c.sheet in (sid, "")]
            if r.status in ("신규(B만)", "미생성(A만)"):
                status = r.status
            elif not ash:
                status = "Sheet 추가(B)"
            elif not bsh:
                status = "Sheet 삭제(B 없음)"
            else:
                status = "변경" if rel else "변경없음"
            pdf = pdfs.get((r.name, sid), {})
            summary.append({
                "ISO": _iso_name(ash or bsh, r.name), "Line": r.name, "Sheet": sid,
                "상태": status,
                "flags": {h: sum(1 for c in rel if f(c)) for h, f in FLAGS},
                "건수": len(rel),
                "Rev": f"{r.orev} → {r.nrev}",
                "A 폴더": str(ash.path.parent) if ash else "",
                "B 폴더": str(bsh.path.parent) if bsh else "",
                "markedup": pdf.get("markedup"), "comparison": pdf.get("comparison"),
                "data_row": first_data if r.changes else None,
            })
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
    flag_fill = PatternFill("solid", fgColor="FCE4D6")
    status_fill = {"변경": "FFF2CC", "신규(B만)": "DDEBF7", "미생성(A만)": "F8CBAD",
                   "Sheet 추가(B)": "DDEBF7", "Sheet 삭제(B 없음)": "F8CBAD", "변경없음": "E2EFDA"}

    # Data sheet first (Summary links point into it)
    wd.append(DATA_HEAD)
    for row in data:
        wd.append([row[h] for h in DATA_HEAD])

    ws.append([f"IDF 비교 Summary   A(이슈본): {old_dir}   B(현재 3D): {new_dir}   "
               f"생성 {dt.datetime.now():%Y-%m-%d %H:%M}"])
    ws.append([])
    shead = ["ISO", "Line", "Sheet", "상태", *[h for h, _ in FLAGS], "건수",
             "Markedup", "Comparison", "Data", "Rev (A → B)", "A 폴더", "B 폴더"]
    ws.append(shead)
    hrow = 3
    for s in summary:
        ws.append([s["ISO"], s["Line"], s["Sheet"], s["상태"],
                   *[("●" if s["flags"][h] else "") for h, _ in FLAGS], s["건수"] or "",
                   "", "", "", s["Rev"], s["A 폴더"], s["B 폴더"]])
        rr = ws.max_row
        ws.cell(rr, 4).fill = PatternFill("solid", fgColor=status_fill.get(s["상태"], "FFFFFF"))
        for i, (h, _f) in enumerate(FLAGS):
            cell = ws.cell(rr, 5 + i)
            cell.alignment = Alignment(horizontal="center")
            if s["flags"][h]:
                cell.fill = flag_fill
                cell.font = Font(bold=True, color="C00000")
        col = 5 + len(FLAGS) + 1
        for j, key in enumerate(("markedup", "comparison")):
            p = s[key]
            if p:
                cell = ws.cell(rr, col + j, "열기")
                cell.hyperlink = os.path.relpath(Path(p).resolve(), base)
                cell.font = link_font
        if s["data_row"] is not None:
            cell = ws.cell(rr, col + 2, "Data")
            cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'Data'!A{s['data_row'] + 2}")
            cell.font = link_font

    for sheet, hr, ncol in ((ws, hrow, len(shead)), (wd, 1, len(DATA_HEAD))):
        for c in range(1, ncol + 1):
            cell = sheet.cell(hr, c)
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sheet.auto_filter.ref = f"A{hr}:{get_column_letter(ncol)}{max(sheet.max_row, hr)}"
        sheet.freeze_panes = sheet.cell(hr + 1, 3)
    widths_s = [42, 40, 6, 16] + [10] * len(FLAGS) + [6, 10, 11, 7, 28, 50, 50]
    widths_d = [40, 40, 6, 6, 9, 10, 60, 40, 40, 40, 8, 50, 50]
    for sheet, widths in ((ws, widths_s), (wd, widths_d)):
        for i, w in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(i)].width = w
    ws["A1"].font = Font(bold=True, size=12)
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
        return f'<a href="{e(os.path.relpath(Path(p).resolve(), base).replace(os.sep, "/"))}">{text}</a>'

    rows = []
    for s in summary:
        flags = "".join(f'<td class="f{" on" if s["flags"][h] else ""}">{"●" if s["flags"][h] else ""}</td>'
                        for h, _ in FLAGS)
        dl = f'<a href="#d{s["data_row"]}">Data</a>' if s["data_row"] is not None else ""
        rows.append(
            f'<tr data-status="{e(s["상태"])}"><td>{e(s["ISO"])}<div class="sub">{e(s["Line"])}'
            f' · Sheet {e(s["Sheet"])}</div><div class="sub">{"A: " + e(s["A 폴더"]) if s["A 폴더"] else "B: " + e(s["B 폴더"])}</div></td>'
            f'<td><span class="st">{e(s["상태"])}</span></td>{flags}<td class="n">{s["건수"] or ""}</td>'
            f'<td>{link(s["markedup"], "Markedup")}</td><td>{link(s["comparison"], "Comparison")}</td>'
            f'<td>{dl}</td></tr>')
    drows = "".join(
        f'<tr id="d{i}"><td>{e(d["Line"])}<div class="sub">{e(d["ISO"])}</div></td><td>{e(d["No"])}</td>'
        f'<td><b>{e(d["구분"])}</b></td><td>{e(d["변경유형"])}</td><td>{e(d["항목"])}</td>'
        f'<td class="old">{e(d["이전 (A 이슈본)"])}</td><td class="new">{e(d["현재 (B 3D)"])}</td>'
        f'<td class="sub">{e(d["위치"])}</td><td class="n">{e(d["도면표시"])}</td></tr>'
        for i, d in enumerate(data))
    fhead = "".join(f"<th>{h}</th>" for h, _ in FLAGS)
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>IDF 비교 Summary</title>
<style>
body{{font:14px/1.45 system-ui,"Malgun Gothic",sans-serif;margin:24px;color:#1d2330;background:#fff}}
h1{{font-size:20px;margin:0 0 4px}} h2{{font-size:16px;margin-top:32px}} .meta,.sub{{color:#6b7280;font-size:12px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #e5e7eb;padding:6px 8px;text-align:left;vertical-align:top}}
th{{position:sticky;top:0;background:#1f3864;color:#fff;font-weight:600;white-space:nowrap}}
td.f{{text-align:center;color:#c00000;font-weight:700}} td.f.on{{background:#fce4d6}} td.n{{text-align:center}}
td.old{{color:#b91c1c}} td.new{{color:#047857}} tr:target{{background:#fff7cc}}
tr[data-status="변경"] .st{{background:#fff2cc}} tr[data-status="변경없음"] .st{{background:#e2efda}}
.st{{padding:2px 8px;border-radius:10px;font-size:12px;white-space:nowrap;background:#ddebf7}}
</style></head><body>
<h1>IDF 비교 Summary</h1>
<div class="meta">A(이슈본): {e(str(old_dir))} · B(현재 3D): {e(str(new_dir))} · 생성 {dt.datetime.now():%Y-%m-%d %H:%M}</div>
<p><label><input type="checkbox" id="hideok" checked> 변경없음 숨기기</label></p>
<table id="sum"><thead><tr><th>ISO</th><th>상태</th>{fhead}<th>건수</th><th>Markedup</th><th>Comparison</th><th>Data</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h2>Data (변경 상세, #No = Markedup PDF 번호)</h2>
<table><thead><tr><th>Line / ISO</th><th>No</th><th>구분</th><th>유형</th><th>항목</th><th>이전 (A)</th><th>현재 (B)</th><th>위치</th><th>도면표시</th></tr></thead>
<tbody>{drows}</tbody></table>
<script>const cb=document.getElementById('hideok');function f(){{document.querySelectorAll('#sum tbody tr').forEach(t=>{{
t.style.display=(cb.checked&&t.dataset.status==='변경없음')?'none':''}})}}cb.addEventListener('change',f);f();</script>
</body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
