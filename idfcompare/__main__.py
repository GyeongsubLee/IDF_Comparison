"""Usage:  python -m idfcompare <A_issued_folder> <B_current_folder> [-o report_dir]"""
import argparse
from pathlib import Path

from .compare import compare_sets
from .pdf_annotate import annotate_results
from .report import write_csv, write_html, write_xlsx


def main():
    ap = argparse.ArgumentParser(description="E3D Isodraft IDF 비교 (이슈본 A vs 현재 3D B)")
    ap.add_argument("old", help="A 폴더 (이슈된 IDF/PDF, 하위폴더 포함 검색)")
    ap.add_argument("new", help="B 폴더 (현재 ISO GEN IDF/PDF)")
    ap.add_argument("-o", "--out", default="idf_report", help="리포트 출력 폴더")
    ap.add_argument("--no-pdf", action="store_true", help="Markedup/Comparison PDF 생성 안 함")
    a = ap.parse_args()

    results = compare_sets(a.old, a.new)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pdfs = {} if a.no_pdf else annotate_results(results, out)
    write_html(results, out / "IDF_Summary.html", a.old, a.new, pdfs)
    try:
        write_xlsx(results, out / "IDF_Report.xlsx", pdfs, a.old, a.new)
        rep = out / "IDF_Report.xlsx"
    except ImportError:
        print("[INFO] XlsxWriter 미설치 -> CSV로 저장 (pip install xlsxwriter)")
        write_csv(results, out / "IDF_Report.csv", pdfs)
        rep = out / "IDF_Report.csv"
    changed = sum(1 for r in results if r.status != "변경없음")
    print(f"Pipeline {len(results)}개 비교, 변경/신규/누락 {changed}개")
    print(f"리포트: {rep}  /  {out / 'IDF_Summary.html'}" + (f"  /  {out / 'pdf'}" if pdfs else ""))


if __name__ == "__main__":
    main()
