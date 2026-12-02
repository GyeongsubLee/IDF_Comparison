"""HTML + CSV report writer."""
from __future__ import annotations

import csv
import datetime as dt
import html
from pathlib import Path

from .compare import CATS

STATUS_CLASS = {"변경없음": "ok", "변경": "chg", "신규(B만)": "new", "미생성(A만)": "gone"}


def write_csv(results, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Pipeline", "상태", "No", "구분", "변경유형", "항목", "이전(A)", "현재(B)", "위치",
                    "A 폴더(ISO)", "B 폴더"])
        for r in results:
            if not r.changes:
                w.writerow([r.name, r.status, "", "", "", "", "", "", "", r.a_folder(), r.b_folder()])
            for c in r.changes:
                w.writerow([r.name, r.status, f"#{c.no}", c.cat, c.kind, c.what, c.old, c.new, c.where,
                            r.a_folder(c.sheet), r.b_folder()])


def write_html(results, path, old_dir, new_dir, pdfs=None):
    pdfs = pdfs or {}
    base = Path(path).parent
    e = html.escape
    rows, details = [], []
    totals = {s: 0 for s in STATUS_CLASS}
    for i, r in enumerate(results):
        totals[r.status] = totals.get(r.status, 0) + 1
        so = len(r.old.sheets) if r.old else "-"
        sn = len(r.new.sheets) if r.new else "-"
        cells = "".join(
            f'<td class="num{" hot" if r.count(c) else ""}">{r.count(c) or ""}</td>' for c in CATS)
        link = f'<a href="#p{i}">{e(r.name)}</a>' if r.changes else e(r.name)
        afold = "<br>".join(e(Path(f).name) for f in (r.old.folders() if r.old else []))
        rows.append(
            f'<tr data-status="{e(r.status)}"><td>{link}</td>'
            f'<td><span class="badge {STATUS_CLASS.get(r.status, "")}">{e(r.status)}</span></td>'
            f'<td class="where" title="{e(r.a_folder())}">{afold}</td><td>{so} → {sn}</td><td class="rev">{e(r.orev)}<br>→ {e(r.nrev)}</td>{cells}</tr>')
        if r.changes:
            trs = "".join(
                f'<tr><td>#{c.no}</td><td><span class="cat">{e(c.cat)}</span></td><td>{e(c.kind)}</td><td>{e(c.what)}</td>'
                f'<td class="old">{e(c.old)}</td><td class="new">{e(c.new)}</td><td class="where">{e(c.where)}</td></tr>'
                for c in r.changes)
            plinks = " ".join(
                f'<a href="{e(str(p.relative_to(base)) if p.is_relative_to(base) else str(p))}">PDF Sheet {s}</a>'
                for (nm, s), p in sorted(pdfs.items()) if nm == r.name)
            paths = "<br>".join(f"A: {e(f)}" for f in r.old.folders()) + "<br>" + \
                "<br>".join(f"B: {e(f)}" for f in r.new.folders())
            details.append(
                f'<section id="p{i}"><h3>{e(r.name)}</h3><div class="where">{paths}<br>주석 PDF: {plinks or "-"}</div>'
                f'<table class="det"><thead><tr><th>No</th><th>구분</th><th>유형</th><th>항목</th>'
                f'<th>이전 (A, 이슈본)</th><th>현재 (B, 3D)</th><th>위치</th></tr></thead>'
                f'<tbody>{trs}</tbody></table></section>')

    head = "".join(f"<th>{c}</th>" for c in CATS)
    summary = " · ".join(f"{k} <b>{v}</b>" for k, v in totals.items())
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IDF 비교 리포트</title>
<style>
:root{{--bg:#fff;--fg:#1d2330;--mut:#6b7280;--line:#e5e7eb;--chg:#b45309;--chgbg:#fef3c7;
--new:#1d4ed8;--newbg:#dbeafe;--gone:#b91c1c;--gonebg:#fee2e2;--ok:#047857;--okbg:#d1fae5;--hot:#fff7ed}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111418;--fg:#e5e7eb;--mut:#9ca3af;--line:#2a2f37;
--chgbg:#3b2a0a;--chg:#fbbf24;--newbg:#172554;--new:#93c5fd;--gonebg:#3f1515;--gone:#fca5a5;--okbg:#0b2e22;--ok:#6ee7b7;--hot:#2a1f10}}}}
body{{font:14px/1.45 system-ui,"Malgun Gothic",sans-serif;background:var(--bg);color:var(--fg);margin:24px}}
h1{{font-size:20px;margin:0 0 4px}} .meta{{color:var(--mut);margin-bottom:16px}}
table{{border-collapse:collapse;width:100%;margin-bottom:20px}}
th,td{{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
th{{position:sticky;top:0;background:var(--bg);font-weight:600}}
td.num{{text-align:center}} td.hot{{background:var(--hot);font-weight:700}}
.badge{{padding:2px 8px;border-radius:10px;font-size:12px;white-space:nowrap}}
.ok{{background:var(--okbg);color:var(--ok)}} .chg{{background:var(--chgbg);color:var(--chg)}}
.new{{background:var(--newbg);color:var(--new)}} .gone{{background:var(--gonebg);color:var(--gone)}}
td.old{{color:var(--gone)}} td.new{{color:var(--ok)}} .rev,.where{{color:var(--mut);font-size:12px}}
.cat{{font-weight:600}} section{{margin-top:28px}} h3{{font-size:15px}}
.filters label{{margin-right:12px}}
</style></head><body>
<h1>IDF 비교 리포트 (이슈 ISO ↔ 현재 3D)</h1>
<div class="meta">A(이슈본): {e(str(old_dir))}<br>B(현재 3D): {e(str(new_dir))}<br>
생성: {dt.datetime.now():%Y-%m-%d %H:%M} · {summary}</div>
<div class="filters"><label><input type="checkbox" id="hideok" checked> 변경없음 숨기기</label></div>
<table id="sum"><thead><tr><th>Pipeline</th><th>상태</th><th>A 폴더 (ISO)</th><th>Sheet</th><th>Rev (A → B)</th>{head}</tr></thead>
<tbody>{''.join(rows)}</tbody></table>
{''.join(details)}
<script>
const cb=document.getElementById('hideok');
function f(){{document.querySelectorAll('#sum tbody tr').forEach(tr=>{{
tr.style.display=(cb.checked&&tr.dataset.status==='변경없음')?'none':''}})}}
cb.addEventListener('change',f);f();
</script></body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
