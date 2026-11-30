# flow-bridge

infra팀이 만든 DTCO / PnR DM 설정을 **고객 설계팀의 자체 PnR flow**에 정확히 반영하고,
디자인별로 적합한 DTCO knob을 PnR 검증까지 거쳐 추천하는 agent 스킬 묶음.

```
[평가 run 데이터] ──▶ dtco-catalog-builder ──▶ DTCO 아이템 카드 (항목별 md: 설정 + 평가 결과)
                                                        │ 읽기
                                                        ▼
[고객 flow] ──▶ flow-bridge:  1. 고객 flow 분석 ─▶ 2. 반영 위치 ─▶ 3. 항목 선택(유저 gate) ─▶ 4. PnR 검증
                                                                                              │
                                                  카드 평가 결과표에 검증 결과 추가 ◀──────────┘
```

최종 산출물: **고객 flow 수정안(overlay 방식)** + **디자인별 knob 추천(근거 포함)**.

---

## 설계 원칙

1. **판단은 LLM, 검증은 기계.** flow 구조 파악, 반영 위치, 적합성 판단은 md 가이드를 읽은 LLM이 한다.
   Python은 아이템/flow를 모르는 기계적 계산 · 검증(extract / validate / readback / export)만 담당한다.
   *새 아이템이나 새 flow 패턴 때문에 Python을 고쳐야 한다면 설계가 틀린 것이다.*
2. **사실은 카드에, 관계와 이유는 Brain에.** DTCO 항목 하나 = 카드(md) 하나 (설정, 평가 결과, 이식 주의). 카드 형식은 고정: domain 축 9개(metric_registry)로 동결하고 칸을 늘리지 않는다. 결과가 엇갈리면 카드는 verdict `mixed`로 계산될 뿐 나누지 않고, 이유는 Brain(wiki-forge)이 다룬다. 고객용 카드(JSON)는 결과 행에서 `tools/export.py`가 계산해 뽑는다.
   - 숫자 칸은 `tools/extract.py`가 run에서 계산하고, `validate.py`가 판정을 다시 계산하고 run에서 다시 읽어 대조한다. LLM은 숫자를 옮겨 적지 않는다.
   - 카드(L1)에는 디자인 이름 · run 경로 대신 토큰(D-xx, EV-xxxx). 실제 값은 L0 원장(ledger).
3. **툴의 말이 최종.** 덮어쓰기 판정은 stage 종료 시점 readback(툴이 보고하는 실효값)으로 확정한다.
4. **인용 없는 주장은 무효.** "file:line에 있다"고 하면 그 줄에 실제로 그 문자열이 있어야 한다.
5. **고객 flow 비침습.** 수정안은 stage hook에 `source` 한 줄 + overlay 파일. 원본 로직은 고치지 않는다.
6. **데이터에 없는 건 쓰지 않는다.** 모르는 것은 카드의 "질문" 섹션이나 profile의 unresolved에 남긴다.

## 구성

| 구분 | 이름 | 역할 |
|---|---|---|
| 메인 스킬 | `flow-bridge` | 고객 flow 포팅 4단계 (thin router) |
| 카드 스킬 | `dtco-catalog-builder` | 평가 run 데이터 → DTCO 아이템 카드 생성/누적 |
| main agent | `bridge-pilot` | 4단계 진행, 유저 gate 3개, 결과 분석 |
| sub-agent | `flow-mapper` | 고객 flow / design 읽기 → profile 생성 (read-only) |
| sub-agent | `card-curator` | dtco-catalog-builder 실행 + 카드 쓰기 전담 (writer 1인) |
| sub-agent (재사용) | `pnr-rundori` | 검증 run 실행/폴링 (기존 구현 연결) |

## 디렉토리

```
flow-bridge/
├── README.md
├── HANDOFF.md                  # 사내 opencode 작업 가이드 (여기부터 읽기)
├── prompts/                    # 사내 opencode 단계별 프롬프트 H0~H7
├── docs/brain-traversal.md     # Brain 탐색 규칙 R1~R6 (traverse.py)
├── config/env.yaml             # 환경 의존값 단일 집약
├── schema/
│   ├── stage_taxonomy.yaml     # 툴 무관 stage 정의
│   ├── item_card.schema.yaml   # 카드 frontmatter
│   ├── item_card.spec.md       # 카드 본문 규격 (카드 하나의 기준, 섹션, 결과표 27칸, 판정 · 고객 JSON 계산 규칙)
│   ├── ledger.schema.yaml      # L0 근거 원장 (토큰 → run 경로 · 디자인 이름, 사내 전용)
│   ├── flow_profile.schema.yaml
│   ├── design_profile.schema.yaml
│   ├── common.schema.yaml
│   ├── metric_registry.yaml    # 판단용 수치 이름. card_column 있는 9개 = 카드 domain 축 (design profile · Brain 조건과 같은 이름)
│   ├── brain_page.schema.yaml  # Brain 페이지 + 링크 레코드 (wiki-forge가 씀)
│   └── contract/               # flow-bridge 단계 간 handoff
├── examples/                   # 가상 데이터만
│   ├── synthetic_runs/         #   평가 run 예시 (clean / confounded) + fb_axes.yaml
│   ├── cards/ + ledger.example.yaml  #   카드 예시 (DTCO-0001 draft, DTCO-0003 approved · mixed) + L0 원장
│   ├── brain/                  #   Brain 예시 (덱 7장 사례)
│   └── synthetic_flow/ + *_profile.example.yaml   # 가상 고객 flow + profile 예시
├── .opencode/                  # 스킬 2개 + 에이전트 3개
├── tools/
│   ├── extract.py              # run 쌍 → 결과 행 숫자 칸 (축 9개 · QoR delta · 판정)
│   ├── validate.py             # 스키마 · 인용 · 카드 규칙 · 판정 재계산 · L1 노출 · 재추출 대조 · Brain 근거
│   ├── readback.py             # stage별 readback tcl 생성 + 로그 판정
│   ├── traverse.py             # Brain 탐색 (R1~R6, 기록 남김)
│   └── export.py               # 카드 → 고객용 JSON (계산 + 릴리즈 검사) · match (디자인 vs domain) · queue (mixed 카드)
└── tests/                      # python3 tests/test_tools.py (가상 예시 기반 63개)
```

## 사내 설치 요약

opencode는 기존처럼 스킬/에이전트를 모아둔 공간(AGENT_HOME)에서 실행한다.
`.opencode/` 안의 **스킬 2개 + 에이전트 3개만 골라서 AGENT_HOME의 `.opencode`에 추가**하고,
나머지는 `<AGENT_HOME>/flow-bridge/`(= `$FB_ROOT`)에 둔다. 자세한 명령은 HANDOFF.md "설치".

## 마커 규칙 (사내 작업용)

| 마커 | 의미 | 처리 |
|---|---|---|
| `TODO(INHOUSE): <무엇을, 왜>` | 사내 환경 지식이 있어야 확정 가능한 곳 | `grep -rn "TODO(INHOUSE)"`로 목록화 → 사내 opencode가 채움 |
| `ASK` | 사람의 답이 필요한 profile 필드 | 추론으로 채우기 금지 |

## 보안 규칙

- 이 repo(public)에는 **가상 데이터만** 둔다. 실제 고객 flow, run 데이터, 카드 실내용, 사내 경로/모델명은 사내에만 둔다.
- 실데이터 위치는 `config/env.yaml`의 `paths.*`, `run_data.*`로 지정.

## 진행 상태

| Phase | 내용 | 상태 |
|---|---|---|
| P1 | 골격 + 스키마 | 완료 (P2 재설계 반영) |
| P2 | dtco-catalog-builder (run 데이터 → 카드) | 완료 |
| P3 | flow-bridge 스킬 + 에이전트 + 관찰 가이드 | 완료 |
| P4 | Python validate / readback + 테스트 | 완료 |
| P5 | HANDOFF + 프롬프트 H0~H6 | 완료 |
