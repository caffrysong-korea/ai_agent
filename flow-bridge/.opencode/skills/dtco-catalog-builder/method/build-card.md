# 카드 만들기 절차

## 0. run 쌍 표 확정

처리 전에 아래 표를 만들어 사용자에게 보여주고 확인받는다. (다른 루프의 목록 파일로 받았으면 표만 보여주고 바로 진행)

| 항목 | 디자인 | baseline run | treatment run | 설정값 |
|---|---|---|---|---|

- **같은 카드인지 기준: 바꾸는 knob 묶음과 readback이 같으면 같은 카드** ($FB_ROOT/schema/item_card.spec.md "카드 하나의 기준"). 값만 다르면 같은 카드의 새 행, 툴만 다르면 같은 카드에 variant 추가. 판단이 안 되면 묻는다.
- 이 표는 사용자 확인용이다. 카드에는 디자인 이름 · run 경로를 쓰지 않는다 (3단계에서 토큰으로).

## 1. 설정 diff — 무엇이 바뀌었나

run 쌍마다 baseline과 treatment를 비교한다. 소스 우선순위:

1. **툴 커맨드 로그** (실제로 실행된 커맨드 기록, env `run_data.cmd_log`) — 가장 정확
2. run 스크립트 / 템플릿으로 생성된 tcl
3. run 설정 파일 (yaml/csv 등)

비교할 때 무시할 것: 경로, run 이름, 날짜, 호스트, 랜덤 seed 같은 run마다 다른 값.

결과 판정:

| diff 결과 | 처리 |
|---|---|
| 항목 설정만 다름 | **clean** → settings에 커맨드 원문, L0 원장 `setting_at`에 파일:줄 |
| 항목 설정 + 다른 변경 | **confounded** → 결과 행 판정 `invalid`, 비고에 섞인 변경 기록 |
| 차이 없음 | 설정이 안 걸린 것 → 결과 행 `invalid`, 비고 "diff 없음" |

clean diff에서 같이 확인할 것:
- **stage**: 바뀐 커맨드가 어느 stage에서 실행됐나 ($FB_ROOT/schema/stage_taxonomy.yaml 기준)
- **position**: 그 stage 주 커맨드(taxonomy `main`)보다 앞이면 `before_main`, 뒤면 `after_main`, 상관없으면 `any`. cmd log 순서로 확인 못하면 `unknown` (추측 금지)
- **sticky**: mode/attribute 설정이면 `yes`, 특정 커맨드 옵션이면 `no`, 모르면 `unknown`
- **requires**: 커맨드가 run 쪽에서 정의된 proc/변수/파일을 쓰면 기록 (고객 flow 이식 위험)
- **readback**: 같은 툴에서 실효값을 묻는 커맨드. 확실할 때만 초안으로 쓰고 `verified: false`

## 2. 숫자 칸 — extract.py 출력만 쓴다

LLM이 리포트 숫자를 옮겨 적지 않는다. run 쌍마다 아래를 돌려 나온 줄을 결과 행 숫자 칸에 그대로 붙인다.

```
python3 $FB_ROOT/tools/extract.py row --baseline <baseline run> --treatment <treatment run> --intent <카드 intent, 쉼표>
```

- 출력: domain 축 9개(baseline run의 `fb_axes.yaml`) + fmax% · WNS · TNS · mac_wns · power% · area% + 판정
- `fb_axes.yaml`이 없으면 축은 `?`로 나온다. 채우려면 사내 추출 스크립트 연결 (extract.py 주석 TODO(INHOUSE)). 추정해서 쓰지 않는다
- **측정** 칸(QoR를 읽은 단계)은 card-curator가 적는다. 모르면 행을 쓰지 말고 질문에 올린다
- confounded / diff 없음이면 판정을 `invalid`로 바꾸고 비고에 사유
- noise band는 env `policy.noise_band` (숫자가 아니면 extract와 validate가 실패한다 → H1에서 설정)

## 3. 카드 쓰기

**카드 없음 → 새로 만들기**
- templates/item_card.md 복사. item_id는 기존 최대 + 1 (삭제된 번호 재사용 금지).
- status: draft, version: 1.
- index.md에 한 줄 추가.

**토큰 (L0 원장, env `paths.ledger`)**
- 디자인 이름 → `D-xx` (원장 `designs`에 없으면 다음 번호로 추가)
- run 쌍 → `EV-xxxx` (원장 `evidence`에 baseline / treatment / setting_at 추가, 재사용 금지)
- 카드에는 토큰만 쓴다. 원장 검증: `python3 $FB_ROOT/tools/validate.py ledger <paths.ledger>`

**카드 있음 → 결과 추가**
- 평가 결과표에 새 행 추가 (`R-` 번호 이어서). 기존 행은 건드리지 않는다.
- 식별 칸: 날짜, ver(현재 카드 version), 출처 `eval`, 디자인 토큰, pdk, tool(+버전), 설정값, 근거 토큰
- 이번 diff의 settings가 카드와 다르면: settings 갱신 + version +1 + status → draft + 이력 기록.
- 해석 섹션을 결과표 전체 기준으로 다시 쓴다 (행 id 인용).

## 3-1. 결과가 엇갈려도 카드는 나누지 않는다

같은 항목이 디자인마다 better / same / worse로 갈려도 카드에 할 일은 없다.
- 해석에 "어느 행이 어떻게 나왔다"만 행 id로 쓴다. **왜 갈렸는지 추측하지 않는다** (질문 섹션에 올린다)
- verdict는 export가 계산한다. 같은 방향이 80% 미만이면 `mixed` → wiki-forge가 `export.py queue`로 집어 간다
- Brain(wiki)은 쓰지 않는다

## 4. 검증

- 카드 검증: `python3 $FB_ROOT/tools/validate.py card <카드 파일> --ledger <paths.ledger> --recheck`
  - frontmatter · 섹션 순서 · 결과표 · 해석 인용
  - 판정 재계산 (noise band) · L1 노출 (토큰, 절대경로, 원장의 이름 · 경로) · 재추출 대조 (원장의 run에서 다시 계산)
- 실패하면 고치고 다시. 통과 전에는 "완료" 보고 금지.

## 5. approved 승격 (사용자 요청 시에만)

조건: clean diff 결과 행이 1개 이상 + settings에 빈 값 없음 + 사용자 승인.
→ status: approved, 이력에 "YYYY-MM-DD 사용자 승인 (<승인자>)".
