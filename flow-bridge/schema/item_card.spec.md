# DTCO item card — 본문 규격

> 카드에는 **이 항목의 사실만** 쓴다 (설정, readback, 결과 행). 다른 카드·개념과의 관계, 결과가 엇갈리는 **이유**는 Brain(wiki, schema/brain_page.schema.yaml)에서만 다룬다.
> 결과가 엇갈리면 카드는 나누지 않는다. verdict가 `mixed`로 계산되고, wiki-forge가 그 카드를 집어 간다 (`tools/export.py queue`).

카드 하나 = DTCO/DM 항목 하나. 사람이 읽는 설명서이자, flow-bridge가 판단 근거로 읽는 데이터다.
**섹션 이름과 순서, 평가 결과표 컬럼은 고정.** (tools/validate가 확인)

## 카드 하나의 기준

**바꾸는 knob 묶음과 readback이 같으면 같은 카드.** 사람이 "비슷해 보인다"로 묶지 않는다.

| 경우 | 처리 |
|---|---|
| 같은 knob, 값만 다름 (비율 10% / 20%) | 같은 카드, 다른 결과 행 (`설정값` 칸). 범위 · 등급은 frontmatter `default` 값의 행만 |
| 같은 의도, 툴만 다름 (Innovus legacy / stylus / FC) | 같은 카드, settings에 variant 추가 |
| 비슷한 의도, 다른 knob | 다른 카드, 같은 `family` |
| infra가 한 번에 켜는 묶음 | 묶음 카드 하나 (settings 여러 개) |
| 따로 있는 아이템을 같이 켠 run | 카드 행이 아님 (단독 on/off가 아니라 invalid). 관계 근거는 wiki |

## 층 (L0 / L1)

카드는 **L1(사내)** 이다. run 경로 · 디자인 이름은 쓰지 않는다.

| 카드 칸 | 값 | 실제 값이 있는 곳 |
|---|---|---|
| 디자인 | `D-01` 같은 토큰 | L0 원장 (schema/ledger.schema.yaml) `designs` |
| 근거 | `EV-7f3a` 같은 토큰 | L0 원장 `evidence`: baseline / treatment run 경로, 설정 커맨드 원본 줄(setting_at) |

`validate card --ledger`가 원장의 이름 · 경로가 카드에 새어 들어갔는지 검사한다. 절대경로는 원장 없이도 반려.

```
---
<frontmatter: item_card.schema.yaml>
---
# <item_id> <제목>

## 요약
## 설정
## 평가 결과
## 해석
## 고객 flow 이식 주의
## 질문
## 이력
```

## 섹션별 규칙

| 섹션 | 쓰는 것 | 규칙 |
|---|---|---|
| 요약 | 무엇을 바꾸는 항목인지 1~2줄 | 효과 주장 금지 (그건 해석에) |
| 설정 | 바뀐 커맨드 원문, 근거 토큰, 켜고 끄는 방식, 위치(stage · position) 근거 | run diff로 확인된 것만. 원본 파일:줄은 L0 원장 `setting_at` |
| 평가 결과 | 아래 표. **행 추가만, 수정/삭제 금지** (정정은 새 행 + 비고에 `R-xxx 정정`) | 숫자 칸은 `tools/extract.py row` 출력만 (옮겨 적기 금지) |
| 해석 | 어떤 조건에서 좋고 나빴는지 | **반드시 결과 행 id 인용** (`R-002, R-005 근거`). 행 수가 적으면 "근거 부족". 갈린 이유는 추측하지 않는다 (질문으로) |
| 고객 flow 이식 주의 | REF 전용 의존성, 덮어쓰기 위험(sticky), 순서 제약 | |
| 질문 | 데이터로 알 수 없는 것 (의도, 미확인 조건, 갈린 이유) | 없으면 "없음" |
| 이력 | 날짜 · 무엇을 · 출처. approved 승격은 승인자와 함께 | 한 줄씩 |

## 평가 결과표 (컬럼 고정 · 27칸)

```
| id | 날짜 | ver | 출처 | 디자인 | pdk | tool | 설정값 | 규모K | metal | lib_T | freqGHz | macro% | flop% | icg% | cell_mm2 | 핀/셀 | 측정 | fmax% | WNS | TNS | mac_wns | power% | area% | 판정 | 근거 | 비고 |
```

| 묶음 | 컬럼 | 값 | 누가 |
|---|---|---|---|
| 식별 | id | `R-001`부터 증가 | card-curator |
| | ver | 평가 당시 카드 version | |
| | 출처 | `eval` (기존 평가 run) / `bridge` (flow-bridge 4단계 고객 flow 검증) | |
| | 디자인 | `D-xx` 토큰 | |
| | pdk | 평가한 PDK 버전 | |
| | tool | 툴 + 버전 (예: `invs 23.1`) | |
| | 설정값 | knob 값 (`on`, `ratio=20%`, 여러 개면 `a=1; b=2`) | |
| **domain 축 9개** | 규모K · metal · lib_T · freqGHz · macro% · flop% · icg% · cell_mm2 · 핀/셀 | **baseline run**에서 읽은 숫자. 없으면 `?` | `extract.py` |
| 결과 | 측정 | QoR를 읽은 단계: `place` / `cts` / `post_cts` / `route` / `post_route` / `signoff` | `extract.py` (단계는 card-curator) |
| | fmax% / power% / area% | baseline 대비 % (+ = 증가). 없으면 `-` | `extract.py` |
| | WNS / TNS | baseline 대비 차이 (ns). fmax와 같은 기준(R2R) | `extract.py` |
| | mac_wns | from-mac / to-mac WNS의 baseline 대비 차이 (ns). macro가 없으면 `-`. R2R fmax에서 안 보이는 이득이 macro 경계로 갔는지 보려고 같이 기록 | `extract.py` |
| 판정 | 판정 | intent 지표마다 `<지표>:<better|same|worse>` (intent 순서대로, 쉼표) 또는 `invalid` | `extract.py`, validate가 재계산 |
| | 근거 | `EV-xxxx` 토큰 | card-curator |
| | 비고 | invalid 사유, util 같은 참고값, 관찰 (자유) | card-curator |

domain 축 정의 · 읽는 법: schema/metric_registry.yaml (`card_column`이 있는 9개). **동결** — 결과를 가르는 다른 조건은 카드 칸을 늘리지 않고 wiki에서 다룬다.

### 판정 규칙 (코드가 계산, validate가 재계산해서 다르면 반려)

| 판정 | 조건 |
|---|---|
| invalid | run diff에 이 항목 외 다른 변경이 섞임 (confounded) · flow-bridge 검증에서 readback이 `applied`가 아님 · 둘 중 한 run 실패. 비고에 사유 필수 |
| `<지표>:same` | 그 intent 지표 delta가 noise band(config/env.yaml `policy.noise_band`) 이하 |
| `<지표>:better` / `<지표>:worse` | noise band 밖에서 좋아짐 / 나빠짐. fmax는 클수록, power · area는 작을수록 좋음 |

- intent가 둘 이상이면 지표마다 따로 판정하고 합치지 않는다 (예: `fmax:better,power:worse`).
- `invalid` 행도 지우지 않는다 (같은 실패 반복 방지). 해석과 계산에서는 제외.
- 절대값(fmax 2.1GHz 등)은 결과 칸에 쓰지 않는다. 디자인 간 비교가 안 되기 때문.

## 고객용 JSON 계산 (tools/export.py — 사람도 LLM도 쓰지 않음)

| 값 | 규칙 |
|---|---|
| 대상 행 | invalid 아님 · ver = 카드 version · 설정값 = `default` · 측정 = env `policy.measure_stage`(기본 post_route) · pdk = 현재 PDK 또는 호환 목록 |
| n | 대상 행의 서로 다른 (디자인, 축 9개 값) 수. 같은 디자인 · 같은 조건 반복(seed)은 1건 |
| same_direction | intent 지표마다 가장 많은 효과의 건수 / n. **효과 없음(same)도 분모에 넣는다** |
| verdict | 모든 intent에서 same_direction ≥ 0.8 → positive / negative / none (지표마다 다르면 tradeoff). 하나라도 0.8 미만 → **mixed** (wiki-forge 할 일). 대상 행이 없으면 insufficient |
| tier | n < 3 hidden · 3–5 low · 6–9 medium · ≥ 10 high. medium 이상은 same_direction 0.8 미만이면 한 단계 강등 |
| result | intent 지표마다 · 효과마다 한 줄: 지표 범위(최소~최대, **평균 안 냄**) + n + 그 행들의 9축 범위(domain) |
| side_effects | intent가 아닌 지표와 mac_wns의 범위 |
| other_values | default가 아닌 설정값의 유효 행 수 |
| hidden일 때 | result · side_effects · other_values 없음. "검증 사례 부족"만 |

3단계(항목 선택)는 `export.py match`로 디자인 profile의 축 값이 각 result 줄의 domain 안에 드는지 본다.

## 상태

| 상태 | 조건 |
|---|---|
| draft | 카드 생성 직후 |
| approved | 설정이 confounded 아닌 run diff로 1회 이상 확인됨 + settings에 빈 값 없음 + **사용자가 승인** (이력에 승인자와 기록) |

- settings가 바뀌면 version +1, status는 draft로 돌아간다. 등급 계산은 현재 version 행만 쓴다.
