---
item_id: DTCO-0001
name: useful_skew
version: 1
status: draft
category: dm
family: clock
intent: [fmax]
default: "on"
stage: post_cts
settings:
  - variant: invs_legacy
    set: "setOptMode -usefulSkew true"
    position: before_main
    readback: "getOptMode -usefulSkew"
    expect: "true"
    sticky: "yes"
    requires: []
    verified: false
---
# DTCO-0001 post-CTS useful skew

## 요약
post-CTS optimization 전에 useful skew를 켠다. (**가상 예시 카드** — examples/synthetic_runs 기반)

## 설정
```tcl
setOptMode -usefulSkew true
```
- 근거: EV-a1b2 (원본 cmd log 줄 인용은 L0 원장 `setting_at`)
- 켜고 끄는 방식: 미확인 (cmd log에는 실행 결과만 남음 → 질문 Q1)
- 위치: CTS 커맨드 다음, post-CTS opt 커맨드 **앞** → stage post_cts, position before_main
- 확인한 run 쌍: EV-a1b2 (clean diff, 경로/날짜 차이 외 위 한 줄만 다름)

## 평가 결과
| id | 날짜 | ver | 출처 | 디자인 | pdk | tool | 설정값 | 규모K | metal | lib_T | freqGHz | macro% | flop% | icg% | cell_mm2 | 핀/셀 | 측정 | fmax% | WNS | TNS | mac_wns | power% | area% | 판정 | 근거 | 비고 |
|----|------|-----|------|--------|-----|------|--------|-------|-------|-------|---------|--------|-------|------|----------|-------|------|-------|-----|-----|---------|--------|-------|------|------|------|
| R-001 | 2026-10-14 | 1 | eval | D-01 | 1.0 | invs 21.1 | on | 850 | 12 | 6 | 2 | 0 | 12 | 85 | 0.29 | 3.6 | post_route | +2.05 | +0.012 | +0.90 | - | +1.00 | 0.00 | fmax:better | EV-a1b2 | util 0.70 |
| R-002 | 2026-10-14 | 1 | eval | D-02 | 1.0 | invs 21.1 | on | 600 | 12 | 6 | 1.5 | 20 | 14 | 80 | 0.21 | 3.5 | post_route | - | - | - | - | - | - | invalid | EV-c3d4 | confounded: place_global_cong_effort medium→high 동시 변경 |

## 해석
근거 부족 (유효 결과 행 1개: R-001).
- R-001: 고주파(2GHz) · macro 없는 블록에서 fmax +2.05%, power +1.00%. 한 디자인뿐이라 일반화 불가.
- R-002는 다른 설정이 섞여 해석에서 제외.

## 고객 flow 이식 주의
- REF 전용 의존성: 없음 (툴 내장 커맨드)
- 덮어쓰기 위험: sticky 설정. 고객 flow가 post_route 등 이후 stage에서 `-usefulSkew`를 다시 설정하는지 확인 필요

## 질문
- Q1. REF flow에서 이 항목을 켜고 끄는 방식 (플래그 이름 등)
- Q2. D-02를 useful skew 단독으로 다시 평가할 수 있는지 (R-002 invalid)

## 이력
- 2026-10-14 카드 생성 (EV-a1b2, EV-c3d4)
