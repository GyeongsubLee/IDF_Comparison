# IDF Comparison — 이슈 ISO vs 현재 3D 변경 검출

AVEVA E3D Isodraft가 ISO 생성 시 함께 만드는 **IDF 파일**을 비교해서,
이슈된 ISO(A)와 현재 3D에서 다시 뽑은 ISO(B) 사이의 변경사항을 리포트합니다.

```
python -m idfcompare  <A_이슈본_폴더>  <B_현재_폴더>  -o <리포트_폴더>
```

* A 폴더는 **하위폴더까지 전부 검색**합니다. 같은 Sheet가 여러 이슈 폴더에 있으면
  Title block의 최신 Rev(-628/-634/-640) → 파일 수정시각 순으로 가장 최신 것을 사용합니다.
* 비교 단위는 **Pipeline**(‑6 레코드에서 Sheet 번호를 뗀 이름)입니다. Sheet 분할이 바뀌어도
  좌표가 글로벌 좌표라서 Pipeline 전체로 합쳐서 비교합니다.
* 출력 (리포트 폴더)
  * `IDF_Report.xlsx` (탭은 Summary / Data 두 개)
    * **Summary**: ISO당 1줄 — `ISO | Line | 비교결과 | Markedup | Comparison | Data`
      * 비교결과: 이상 없으면 `-`, 다르면 `Routing, Condition, BM 불일치` 처럼 한 칸에
        (순서: Routing, Condition, BM, Support, Symbol, Tag, 연결/Note). B에만/A에만 있는 ISO는 그렇게 표기
      * Markedup / Comparison 클릭 → PDF 열림 (PDF가 없으면 빈칸)
      * Data `보기` 클릭 → Data 시트의 **ISO 선택칸**으로 이동
    * **Data**: 맨 위 노란 **ISO 선택칸(드롭다운)** 에서 ISO를 고르면 그 ISO의 변경만 표시, 비우면 전체.
      ISO → 구분(Routing, Condition, BM …) 순으로 정렬. `No` = Markedup PDF의 `#번호`
      * FILTER 함수 사용 → **Excel 2021 / Microsoft 365 필요**. 이전 버전은 숨긴 시트 `_raw`
        (전체 원본, 자동필터 설정됨)를 숨기기 취소해서 사용
    * DIA(627, Weld inch)는 BM으로 분류, REV/ISO 번호는 비교하지 않음
  * `IDF_Summary.html` : 같은 Summary. `보기`를 누르면 선택한 ISO의 변경만 아래에 표시
  * `pdf/<원본PDF명>_Markedup.pdf` : 이슈 ISO에 변경 위치를 `#번호`로 표시
  * `pdf/<원본PDF명>_Comparison.pdf` : BEFORE(빨강) / AFTER(파랑) 겹쳐보기 — B 폴더에 같은 Sheet의 ISO PDF가 있을 때만
* **PDF 없이 ISO gen 한 경우도 정상 동작**: PDF가 없으면 Markedup/Comparison만 건너뛰고 리포트는 그대로 만듭니다.
* Python 3.9+, `pip install pymupdf xlsxwriter`
  (pymupdf 없으면 PDF 생략, xlsxwriter 없으면 엑셀 대신 CSV. 테스트는 openpyxl도 사용)

## Markedup / Comparison PDF

A 폴더 구조는 `A\<ISO No>\IDF_....IDF` + `<ISO No>-<Sheet>.pdf` (Title block -600 값) 를 가정합니다.
B 폴더의 AFTER ISO PDF도 같은 규칙(IDF 옆, 같은 파일명)으로 찾습니다.

* **Markedup**: 이슈 ISO는 축척이 없는(Isodraft) 도면이라 3D 좌표를 도면 위치로 바꿀 수 없어,
  **이슈 도면에 인쇄된 글자**를 기준으로 표시합니다.
  * BM 변경 → BOM 표의 Item code / Support·Tag 변경 → 도면의 Support 번호·Tag
  * Routing(배관 Run) → CUT PIPE LENGTH 표의 이전 길이 / 연결 → CONT. ON 의 라인번호 / 속성 → Title block 값
  * 색 사각형 + `#번호`, 마우스를 올리면 A→B 내용 팝업. 도면에 없는 신규 항목은 엑셀 Data 시트에만 나옵니다(도면표시 "-").
* **Comparison**: 두 PDF를 같은 용지 크기로 겹침. BEFORE에만 있는 것 = **빨강**, AFTER에만 = **파랑**, 동일 = 회색.
  Title block·BOM은 잘 비교되지만, Isodraft가 배치를 새로 잡은 도면 부분은 전부 빨강/파랑으로 보일 수 있습니다.
* 원본 PDF는 수정하지 않습니다.
* 전제: PDF 글자가 **검색 가능한 텍스트**여야 Markedup 표시가 됩니다 (SHX 글꼴을 선으로 출력한 PDF는 불가).

## 검출 항목

| 구분 | 내용 |
|---|---|
| 속성 | Spec, Rating, P&ID, 유체, 설계/운전 조건, 보온 등 Title block 값, Sheet 수 |
| BM | Item code(-1005 전체코드) + Size 별 수량 비교. 배관은 길이(m), 볼트는 set 수 |
| Routing | 배관 직관 Run(서포트·Flow arrow·Sheet 경계로 끊긴 파이프는 합쳐서 비교), Elbow/Tee/Olet/Reducer/End 위치 이동(Δmm) |
| Symbol | 같은 위치 부품의 SKEY 변경 (예: ELSW→ELBW, 밸브 타입), Orientation |
| Tag | 밸브·계기 Tag(-22) 변경 |
| Support | 서포트 추가/삭제/이동, 번호·Type(Z-GS1→Z-S1)·SKEY 변경 |
| 연결 | CONT. ON / CONN. TO 대상 라인/노즐 변경 |
| Note | 도면 메시지(-37 on 149) 추가/삭제 |

Rev 이력, 생성 날짜(-14), 출력 경로(-102/-108)처럼 매번 바뀌는 값은 비교에서 제외합니다.

## IDF 형식 분석 (샘플 기준)

```
       0       1       0     280 ...      <- 1~10행: 14개 정수, 플로팅 설정 (무시)
   -6 19900-07-1000                       <- 텍스트 레코드: "%5d %s", 텍스트 최대 13자
   -1 /101-IA-0001-                       <- -1 = 앞 텍스트의 연속
    3     -600   10000     350 ...        <- 3 : 텍스트 배치 위치 (무시)
  501 / 502                               <- 사용자 심볼 정의 (무시)
  300 ...                                 <- 부품 섹션 시작
  100 x1 y1 z1 x2 y2 z2 bore pos, ,qty ,SKEY, angle flag   <- 부품 레코드
-1004 P            <- 심볼 키            -1005 PPSL00401S00 <- 자재 전체코드(사이즈 포함)
  -39 123459306/.. <- DB 참조            -22 101-GV-0091    <- 밸브/계기 Tag
  -37 19900-07-SUP-00146 / Z-RS1C       <- 서포트 번호 / 타입 (또는 Note 문구)
  999                                     <- 부품 섹션 끝
  -20 PPSL0040 / -21 PIPE, PE, ...        <- 자재 리스트. 부품의 pos = 이 리스트의 1-based 순번
```

* 좌표 단위 **1/100 mm** (DN50 LR 90°엘보 center-to-end = 7620 → 76.2 mm 로 확인)
* 주요 코드: 100 Pipe, 35/36 Elbow(입/출), 45/46/47 Tee(주관 입/분기/주관 출),
  40/41/42 Olet(주관 분할/분기 부품/주관), 41 + bore 0 = Earth lug, 55 Reducer,
  105 Flange, 107 Blind, 110 Gasket, 115 Bolt(qty, 길이), 120 End/연결부, 126 Coupling,
  130 Valve, 90/93 Instrument, 95/96 Spectacle·Spacer, 102 Plug, 150 Support,
  149 Flow arrow / Note, -30 CONT. ON/FROM, -31 Nozzle 연결, -33 분기 끝
* -6xx = Title block (프로젝트 설정 기준)
  600 ISO, 605 LINE NO, 607 PID, 610 DP, 611 DT, 612 OP, 613 OT, 614 TEST PRESSURE,
  615 TEST MEDIUM, 616 WELD, 617 PWHT, 618 CRITICAL, 619 PAINT, 620 TRACING, 621 INSUL,
  622 TRCU, 623 GOST, 624 DN, 626 STRESS, 627 DIA, 628/629 REV1·date, 634/635 REV2·date, 640/641 REV3·date
  (600, 627, REV 는 Sheet별로, 나머지는 라인 단위로 비교)

## 알려진 한계 / 확인 필요

* 좌표 허용오차 2 mm. 그 이하의 미세 이동은 무시합니다.
* 실제 A/B 폴더로 돌려보며 노이즈(불필요한 변경 표시)를 조정해야 합니다.

## 테스트

```
python tests/make_b_samples.py      # A 샘플에 의도적인 변경을 넣어 B 생성
python tests/make_sample_pdfs.py    # A/B 폴더에 모의 ISO PDF 생성 (pymupdf)
python -m pytest tests
```
