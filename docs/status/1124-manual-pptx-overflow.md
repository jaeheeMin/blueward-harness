# #1124 매뉴얼 pptx 넘침: PR 의 레이아웃 검사 불능 표시, 모든 칸 넘침 추정, 렌더 검사

## 한 일

1. **PR 결과(`scripts/check_changed.py`·`scripts/render_report.py`)**: 바뀐 파일에 pptx(`templates/` 밖)가 있으면 `layout_unchecked` 키에 싣고,
   PR 코멘트에 「pptx 레이아웃 · 레이아웃 검사 불능」 절을 따로 낸다. doc-guard 의 통과 줄도 "모두 템플릿을 따릅니다" 대신 "pptx 는 파일 이름만
   검사했고 레이아웃은 검사 불능" 으로 바꾼다. **종료코드는 바꾸지 않았다**(아래 "정할 것").
2. **넘침 추정(`checker/export_pptx.py`)**: 엔진이 채우는 모든 글 칸(`칸`·`순번`)에 `overflow_reason` 을 걸어 `est-overflow` 로 경고한다.
   줄 수 추정은 상자에 들어갈 줄 수(`fit_lines`, 최소 1)와 비교한다. 글자 폭은 한글 1, 숫자 0.56, 대문자 0.67, 소문자 0.5, 공백·문장부호 0.33,
   그 밖 0.6 으로 나눴다(모두 0.6 이면 양식이 딱 맞춘 표지 날짜 칸 `2026-12-14` 가 넘친다고 나왔다). `export.py` 는 이 경고가 있으면
   "사람 확인만 남았다" 고 하지 않고 글을 줄이라고 안내한다.
3. **목차**: 번호·제목이 다른 상자라 `_check_toc` 가 제목이 한 줄을 넘으면 `toc-wrap`, 두 상자 줄 높이가 2% 넘게 다르면 `toc-misaligned`,
   줄이 칸 높이를 넘으면 `est-overflow`("N번부터 칸 밖")를 낸다. 양식 파일은 바꾸지 않는다(시험이 확인).
4. **번호 동그라미**: 복제한 동그라미의 bodyPr 안쪽 여백 4개를 0 으로 둔다(양식은 그대로).
5. **렌더 검사(`checker/pptx_render.py`, 새)**: `python -m checker.pptx_render <pptx> [--images 폴더]`. 0 넘침 없음, 3 넘침·안 그려짐, 2 검사 불능.
   `run_engine.py` 의 모듈 목록에 넣었다. 웹 콘솔 자동 허용 목록(`harness_modules`)에는 넣지 않았다(앱을 띄운다).
   - Mac: Keynote 로 열기 → 쪽 그림(PNG) 내보내기 → 닫기만 한다. 원래 꺼져 있었으면 끝에 종료하고, 스크립트 뒤에도 남아 있으면 Python 이
     `pgrep` 으로 보고 다시 종료한다(실물 시험에서 `quit saving no` 가 듣지 않은 일이 있었다). Keynote 는 상자 위치를 돌려주지 않아서 **탐침**
     사본을 그린다: 그림·표·묶음·선·마스터 도형을 빼고 배경을 희게, 도형 채우기·선은 흰색(있던 것만, 선 굵기는 그대로), 잴 글 상자마다 다른 색.
     한 번에 8색(45°)이고 차례로 놓인 상자는 3칸씩 건너 색을 받는다. 더 많으면 쪽을 복제해 나눠 칠한다. 끝에 **색 보정 쪽**을 붙여 실제로
     그려진 색을 배운다(Keynote 색 관리로 초록 `0,255,64` 가 `117,251,97` 로 20° 넘게 밀린다). 그림에서 색마다 상자 밖 화소를 세어
     6개 이상이면 `render-overflow`, 글이 있는데 화소가 0 이면 `render-missing`.
   - Windows: PowerShell 로 PowerPoint COM 을 띄워 `Presentations.Open(path, ReadOnly=msoTrue, Untitled=msoFalse, WithWindow=msoFalse)` 로 열고
     도형마다 `TextFrame2.TextRange.BoundLeft/Top/Width/Height`(글 테두리, 포인트, 쪽 좌표)를 읽어 상자와 비교한 뒤 닫는다. 원래 PowerPoint 가
     안 켜져 있었으면 `Quit()`. 근거: https://learn.microsoft.com/en-us/office/vba/api/office.textrange2.boundheight ,
     https://learn.microsoft.com/en-us/office/vba/api/office.textrange2.boundtop (문서 예제가 Bound* 를 그대로 `AddShape` 좌표로 쓴다 — 쪽 좌표),
     https://learn.microsoft.com/en-us/office/vba/api/powerpoint.presentations.open
   - 그 밖의 OS·앱 없음·실패·시간 초과는 검사 불능(2). 통과라고 하지 않는다.
6. 문서: `plugins/harness/skills/manual/SKILL.md`("렌더 검사" 절, 종료코드 3 안내, PR 은 파일 이름만), `spec/SKILL.md`·`spec/form-map.md`·
   `checker/README.md`, 길잡이 `docs/guide/harness-guide.html`(매뉴얼 탭, PR 검사 표에 `pptx 레이아웃` 줄), `whats_new.d/1124.json`.
   `workflow.json` 의 manual 인용 문장은 바뀌지 않아 그대로다.

## 시험

- 단위 시험 `checker/tests/test_pptx_overflow.py` 33개(엔진 쪽은 먼저 실패하는 것을 확인한 뒤 고쳤다). Keynote·PowerPoint 호출은 가짜다.
- **Windows 실물 확인 못 함.** PowerPoint COM 경로는 가짜 실행으로만 시험했다(이 Mac 에서 못 돈다).

### 실물 시험(Mac, Keynote 14.4)

public-cloud 복사본(12/13 점검본)을 다시 복사해 `/harness:manual` 산출 명령(`checker.export --spec … --root …`, 엔진은 이 작업 트리)으로 뽑고
`checker.pptx_render` 로 그렸다. 그림: `/private/tmp/claude-501/s/627341237830/scratchpad/i1124/` (`load_orig/` 원본을 그린 것, `load_probe/` 탐침,
`normal/` 보통 매뉴얼). 끝난 뒤 `pgrep -lf Keynote` 로 Keynote 가 없음을 확인했고 console-check 헤드리스 Chrome 은 띄우지 않았다(남은 것 없음).

**부하 시험 `9.부하 시험`(화면 15개, 21쪽)** — 긴 기능 설명(화면 01·05·09·13), 긴 화면 제목(02·06), 긴 업무명(03·07), 긴 번호 설명(04·08), 번호 설명 8개(10).

| 쪽 | 내용 | 원본 그림에서 본 것 | 추정(산출 경고) | 렌더 검사 |
|---|---|---|---|---|
| 1 | 표지 | 넘침 없음 | 없음 | 없음 |
| 2 | 목차 15개 | 11번부터 칸 아래로 잘림, 긴 제목 2개가 두 줄로 접혀 번호와 어긋남 | `est-overflow`(글 6번부터·번호 8번부터), `toc-wrap`(2·6번) | 제목 상자 아래 71pt, 번호 상자 아래 83pt |
| 3 | 화면01 | 기능 설명이 상자 위아래로 넘쳐 번호 설명 1과 겹침 | `est-overflow` 기능 설명(9줄/4줄) | 기능 설명 위 21pt·아래 20pt |
| 4 | 화면02 | 화면 제목 두 줄이지만 상자(2줄 높이) 안 | 없음 | 없음 |
| 5 | 화면03 | 업무명이 머리 띠 밖으로 두 줄 | `est-overflow` 업무명 | 업무명 위아래 6pt |
| 6·7 | 화면04(쪽 나눔) | 긴 번호 설명이 쪽마다 하나, 넘침 없음 | `pages-split` | 없음 |
| 8 | 화면05 | 기능 설명 넘침 | `est-overflow` 기능 설명 | 위 21pt·아래 20pt |
| 9 | 화면06 | 화면 제목 두 줄, 상자 안 | 없음 | 없음 |
| 10 | 화면07 | 업무명 넘침 | `est-overflow` 업무명 | 위아래 6pt |
| 11·12 | 화면08(쪽 나눔) | 넘침 없음 | `pages-split` | 없음 |
| 13 | 화면09 | 기능 설명 넘침 | `est-overflow` 기능 설명 | 위 21pt·아래 20pt |
| 14·15 | 화면10(번호 설명 8개, 6+2) | 넘침 없음, 동그라미 숫자 1~8 모두 보임 | `pages-split` | 없음 |
| 16·17 | 화면11·12 | 넘침 없음 | 없음 | 없음 |
| 18 | 화면13 | 기능 설명 넘침 | `est-overflow` 기능 설명 | 위 21pt·아래 20pt |
| 19·20 | 화면14·15 | 넘침 없음 | 없음 | 없음 |
| 21 | 끝 | 없음 | 없음 | 없음 |

넘치는 칸(목차 2, 기능 설명 4, 업무명 2)은 추정·렌더 모두 경고했다. 화면 제목은 양식 상자가 두 줄 높이라 실제로 넘치지 않았고 둘 다 경고하지 않았다.
고치기 전 산출물(12/13 점검본 `사용자매뉴얼_Sales_9.부하 시험_v0.1.pptx`)을 그리면 번호 동그라미 15곳이 `render-missing` 으로 나왔고, 여백 0 뒤에는 모두 그려진다.

**보통 매뉴얼(오탐 확인)** — 판을 0.9 로 올린 복사본에서 산출.

| 매뉴얼 | 쪽 | 추정 | 렌더 |
|---|---|---|---|
| Production 1.생산실적 모니터링 | 9 | 없음 | 없음 |
| Production 2.반복제조 실적 업로드 | 5 | 없음 | 없음 |
| Production 3.반복제조 자재출고 업로드 | 5 | 없음 | 없음 |
| Production 4.생산오더 실적 업로드 | 5 | 없음 | 없음 |
| Production 5.생산계획 조정 업로드 | 7 | 없음 | 없음 |
| Production 6.생산계획 보드 | 7 | 없음 | 없음 |
| Sales 1.판매문서 일괄 취소 대상 오더 유형 등록 | 6 | 표지 제목, 업무명 2곳 | 표지 제목 아래 30pt, 업무명 3쪽 |
| Sales 2.판매오더 조회 | - | 캡처 그림 파일이 없어 산출 거부(이 일과 무관) | - |

Sales 1 의 경고는 오탐이 아니다 — 그린 그림에서 표지 제목이 두 줄로 상자 밖에, 업무명이 머리 띠 밖으로 두 줄 나온 것을 눈으로 확인했다.

## 정할 것·뺀 것

- **PR 종료코드**: 레이아웃 검사 불능은 코멘트에만 따로 내고 종료코드(통과 0)는 그대로 뒀다. 2(검사 불능)로 올리면 매뉴얼 pptx 가 든 PR 은 늘
  "규칙·엔진 문제, 담당자에게 알린다" 로 막힌다(Actions 에는 그릴 앱이 없다). 막을지는 사용자가 정한다.
- **렌더 결과를 PR 로 넘기기**: 산출 때 돈 렌더 검사 결과를 PR 이 읽게 하는 것(결과 파일을 같이 올리는 등)은 하지 않았다. 형식을 정해야 한다.
- **목차를 한 문단으로 합치기**: 양식의 두 상자(번호·제목)를 엔진이 하나로 합치는 것은 양식 구조를 바꾸는 일이라 하지 않고 검사(`toc-wrap`·`toc-misaligned`·넘침)만 넣었다.
- **목차 어긋남의 렌더 판정**: 번호와 제목 줄이 어긋났는지를 그림에서 가르는 것은 줄 맞춤 기준을 정해야 해서 넣지 않았다(추정으로만 경고).
- 한글에 east-asian 글꼴이 Arial 로 박힌 것(이슈 배경)은 이번 범위 밖이다.
- GenOffice 검토는 사용자가 미룬 대로 하지 않았다.
