# 3단계 — 디자인별 항목 선택

gate ①을 통과한 카드 중 **이 디자인에 무엇을 적용할지** 추천한다. 근거는 카드의 평가 결과표다.

## 입력
- gate ① 승인된 카드 목록
- 디자인별 design profile (SDC fingerprint, traits)

## 할 일 — 디자인 × 카드마다

- [ ] **domain 비교는 도구로 한다** (LLM이 "비슷하다"고 판단하지 않는다)
  - `python3 $FB_ROOT/tools/export.py match <카드> --design 1_map/design_<id>.yaml --pdk <현재 PDK>`
  - 출력: 카드 result 줄마다 (지표 · 효과 · n) 이 디자인의 9축 값이 그 줄의 domain 안인지 (`inside`), 밖인 축, 모르는 축
- [ ] 판단 이유에 **어느 줄 안/밖인지와 축 이름**을 쓰고, 그 줄을 만든 행 id를 인용 (`DTCO-0003#R-001`)
- [ ] **Brain이 연결돼 있으면** (env `paths.brain`) 카드마다 탐색 기록을 만든다. LLM이 직접 링크를 따라가지 않는다
  - `python3 $FB_ROOT/tools/traverse.py --card <DTCO-xxxx> --brain <paths.brain> --design 1_map/design_<id>.yaml --out 3_select/trace_<design>_<card>.yaml`
  - 도달한 verdict/check 페이지 = 이 디자인에서 확인할 항목. 판단 이유에 링크 id를 인용
  - `hypothesis_only: true`면 그 판단은 근거 레벨 `heuristic` 이하 → adopt 금지
  - `unresolved`가 있으면 gate ② 표에 "확인 못한 조건"으로 그대로 보여준다 (추측으로 채우지 않는다)
- [ ] 근거 레벨 결정

| 근거 레벨 | 조건 |
|---|---|
| `measured` | match에서 `inside: true`인 result 줄이 있고 카드 tier가 low 이상 |
| `rule` | 카드의 이식 주의/순서 제약으로 판단 가능 (예: 전제조건 불충족) |
| `heuristic` | 휴리스틱만 있음 (상태 seed/candidate/promoted 표시) |
| `none` | 근거 없음 |

- [ ] 추천 결정

| 추천 | 조건 |
|---|---|
| `adopt` | measured + 안에 드는 줄이 better뿐 (same · worse 줄의 domain에는 들지 않음) |
| `skip` | 안에 드는 줄이 worse뿐, 또는 rule로 제외 |
| `experiment` | 그 외 전부 (heuristic / none이면 adopt 금지) |

- [ ] `3_select/select_<design>.yaml` ($FB_ROOT/schema/contract/stage3_selection.schema.yaml) + validate

## gate ② — 사용자에게 보여줄 표 (디자인마다)

| 카드 | 추천 | 근거 레벨 | 근거 (행 id) | 이유 |
|---|---|---|---|---|

사용자가 포함/제외를 정한다. 포함된 항목만 4단계로 간다.

## 멈출 조건
- 모든 카드가 skip → 보고 후 멈춤 (4단계 불필요)
