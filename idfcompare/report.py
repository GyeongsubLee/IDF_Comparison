"""Excel / HTML report writers.

Excel  : Summary   one row per ISO -> 비교결과 ("-" or "Routing, BM 불일치")
                   + links to Markedup / Comparison PDF and to Data
         Data      ISO 선택칸(드롭다운) + FILTER: only the chosen ISO's changes
         _raw      (hidden) all changes, source of the filter
HTML   : same Summary; clicking Data shows only the selected ISO's changes.
PDF links are left empty when no ISO PDF exists (ISO gen without PDF is normal).
"""
from __future__ import annotations

import csv
import html
import os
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


# ---------------------------------------------------------------- Excel
def write_xlsx(results, path, pdfs=None, old_dir="", new_dir=""):
    """Summary + Data (ISO 선택칸 + FILTER) + hidden _raw.  Needs XlsxWriter.
    Data!A2 is a drop-down of ISOs; the FILTER formula below shows only that
    ISO's changes (empty = all). Requires Excel 2021 / 365 (dynamic arrays)."""
    import xlsxwriter

    pdfs = pdfs or {}
    base = Path(path).resolve().parent
    summary, data = build_rows(results, pdfs)
    order = {label: k for k, (label, _c) in enumerate(GROUPS)}
    data_sorted = sorted(data, key=lambda d: (d["Line"], d["ISO"], order.get(d["구분"], 99),
                                              int(d["No"][1:])))
    isos = [s["ISO"] for s in summary if s["rows"]]

    wb = xlsxwriter.Workbook(str(path))
    F = wb.add_format
    head = F({"bold": True, "font_color": "white", "bg_color": "#1F3864", "align": "center",
              "valign": "vcenter", "border": 1, "border_color": "#BFBFBF"})
    link = F({"font_color": "#0563C1", "underline": 1})
    bad = F({"bold": True, "font_color": "#C00000", "bg_color": "#FCE4D6"})
    new = F({"bold": True, "font_color": "#C00000", "bg_color": "#DDEBF7"})
    center = F({"align": "center"})
    wrap = F({"text_wrap": True, "valign": "top"})

    # --- Summary
    ws = wb.add_worksheet("Summary")
    ws.write_row(0, 0, SUMMARY_HEAD, head)
    for r, s in enumerate(summary, 1):
        ws.write(r, 0, s["ISO"])
        ws.write(r, 1, s["Line"])
        res = s["비교결과"]
        ws.write(r, 2, res, center if res == "-" else bad if res.endswith("불일치") else new)
        for c, key, text in ((3, "markedup", "Markedup"), (4, "comparison", "Comparison")):
            if s[key]:
                ws.write_url(r, c, "external:" + os.path.relpath(Path(s[key]).resolve(), base), link, text)
        if s["rows"]:
            ws.write_url(r, 5, "internal:'Data'!A2", link, "보기",
                         tip="Data 시트의 ISO 선택칸으로 이동 → 드롭다운에서 ISO 선택")
    ws.autofilter(0, 0, max(len(summary), 1), len(SUMMARY_HEAD) - 1)
    ws.freeze_panes(1, 1)
    for c, w in enumerate([46, 42, 45, 12, 12, 8]):
        ws.set_column(c, c, w)

    # --- hidden _raw (source of the filter, also the drop-down list)
    wr = wb.add_worksheet("_raw")
    wr.write_row(0, 0, DATA_HEAD, head)
    for r, d in enumerate(data_sorted, 1):
        wr.write_row(r, 0, [d[h] for h in DATA_HEAD])
    wr.write(0, 12, "ISO 목록", head)
    for r, iso in enumerate(isos, 1):
        wr.write(r, 12, iso)
    wr.autofilter(0, 0, max(len(data_sorted), 1), len(DATA_HEAD) - 1)
    wr.hide()

    # --- Data: ISO 선택칸 + FILTER
    wd = wb.add_worksheet("Data")
    wd.write(0, 0, "ISO 선택 ▼  (비우면 전체 표시)", F({"bold": True}))
    wd.write(0, 2, "※ Excel 2021/365 기능(FILTER). 이전 버전은 숨긴 시트 '_raw'를 숨기기 취소해서 필터로 사용",
             F({"font_color": "#7F7F7F", "italic": True}))
    pick = F({"bold": True, "bg_color": "#FFF2CC", "border": 2, "border_color": "#C65911"})
    wd.write_blank(1, 0, None, pick)
    if isos:
        wd.data_validation(1, 0, 1, 0, {
            "validate": "list", "source": f"=_raw!$M$2:$M${len(isos) + 1}",
            "ignore_blank": True, "show_error": False,
            "input_title": "ISO 선택", "input_message": "ISO를 고르면 그 ISO 변경만 표시, 지우면 전체"})
    wd.write_row(3, 0, DATA_HEAD, head)
    n = max(len(data_sorted), 1) + 1
    cols = f"_raw!$A$2:$K${n}"
    key = f"_raw!$A$2:$A${n}"
    wd.write_dynamic_array_formula(
        4, 0, 4, 0,
        f'=FILTER({cols},IF($A$2="",{key}<>"",ISNUMBER(SEARCH($A$2,{key}))),"해당 ISO 변경 없음")')
    last = 4 + len(data_sorted) + 1
    rng = f"A5:K{last}"
    wd.conditional_format(rng, {"type": "formula", "criteria": '=$A5<>""',
                                "format": F({"bottom": 1, "bottom_color": "#D9D9D9"})})
    wd.conditional_format(f"D5:D{last}", {"type": "no_blanks", "format": F({"bold": True})})
    wd.conditional_format(f"G5:G{last}", {"type": "no_blanks", "format": F({"font_color": "#C00000"})})
    wd.conditional_format(f"H5:H{last}", {"type": "no_blanks", "format": F({"font_color": "#00804A"})})
    wd.freeze_panes(4, 1)
    for c, w in enumerate([46, 40, 6, 11, 10, 60, 40, 40, 40, 9, 60]):
        wd.set_column(c, c, w, wrap if c in (5, 6, 7) else None)
    ws.activate()
    wb.close()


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
