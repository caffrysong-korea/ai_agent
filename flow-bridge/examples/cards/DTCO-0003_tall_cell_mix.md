---
item_id: DTCO-0003
name: tall_cell_mix
version: 1
status: approved
category: dtco
family: cell
intent: [fmax]
default: "ratio=20%"
stage: place
settings:
  - variant: invs_legacy
    set: "<tall cell 혼합 허용 설정 (가상)>"
    position: before_main
    readback: "<실효값 확인 명령 (가상)>"
    expect: "20%"
    sticky: "yes"
    requires: []
    verified: true
---
# DTCO-0003 tall cell 혼합

## 요약
short cell 기준 블록에서 critical 셀 일부를 tall cell로 바꿀 수 있게 한다. (**가상 예시 카드** — 숫자와 디자인은 지어낸 값)

## 설정
```tcl
<tall cell 혼합 허용 설정 (가상)>
```
- 근거: EV-7f3a 외 3쌍 (원본 cmd log 줄 인용은 L0 원장)
- 켜고 끄는 방식: 비율 값 (설정값 칸 `ratio=…`)
- 위치: place + pre-CTS opt 커맨드 **앞** → stage place, position before_main

## 평가 결과
| id | 날짜 | ver | 출처 | 디자인 | pdk | tool | 설정값 | 규모K | metal | lib_T | freqGHz | macro% | flop% | icg% | cell_mm2 | 핀/셀 | 측정 | fmax% | WNS | TNS | mac_wns | power% | area% | 판정 | 근거 | 비고 |
|----|------|-----|------|--------|-----|------|--------|-------|-------|-------|---------|--------|-------|------|----------|-------|------|-------|-----|-----|---------|--------|-------|------|------|------|
| R-001 | 2026-11-20 | 1 | eval | D-03 | 1.0 | invs 23.1 | ratio=20% | 1200 | 12 | 6 | 2 | 18 | 12 | 85 | 0.41 | 3.6 | post_route | +1.80 | +0.010 | +0.50 | +0.001 | +0.40 | +0.90 | fmax:better | EV-7f3a | util 0.70 |
| R-002 | 2026-11-20 | 1 | eval | D-04 | 1.0 | invs 23.1 | ratio=20% | 900 | 12 | 6 | 1.8 | 42 | 14 | 80 | 0.30 | 3.5 | post_route | +0.10 | +0.001 | +0.02 | +0.020 | +0.30 | +0.80 | fmax:same | EV-91c2 | util 0.72. CCD 전 from-mac −80ps (place timing report) |
| R-003 | 2026-11-21 | 1 | eval | D-05 | 1.0 | invs 23.1 | ratio=20% | 1500 | 12 | 6 | 1.6 | 22 | 11 | 88 | 0.55 | 3.7 | post_route | +1.20 | +0.008 | +0.30 | 0.000 | +0.30 | +0.70 | fmax:better | EV-a04d | util 0.65 |
| R-004 | 2026-11-21 | 1 | eval | D-06 | 1.0 | invs 23.1 | ratio=20% | 1100 | 13 | 6 | 1.9 | 25 | 13 | 82 | 0.38 | 3.6 | post_route | +1.50 | +0.009 | +0.40 | +0.002 | +0.40 | +0.80 | fmax:better | EV-5be0 | util 0.68 |
| R-005 | 2026-11-22 | 1 | eval | D-03 | 1.0 | invs 23.1 | ratio=10% | 1200 | 12 | 6 | 2 | 18 | 12 | 85 | 0.41 | 3.6 | post_route | +0.90 | +0.005 | +0.20 | 0.000 | +0.20 | +0.50 | fmax:better | EV-c311 | default 아님 (값 비교용) |

## 해석
- R-001, R-003, R-004: fmax +1.2~1.8%. macro% 18~25 블록.
- R-002: R2R fmax는 noise band 안(+0.10), mac_wns만 +0.020 개선. macro% 42로 다른 행보다 높다. 왜 갈렸는지는 데이터로 판단 불가 (질문 Q1, wiki 몫).
- R-005: ratio=10%에서 +0.90 (1건). default가 아니라 범위 · 등급에는 넣지 않는다.

## 고객 flow 이식 주의
- REF 전용 의존성: 없음
- 덮어쓰기 위험: sticky. 고객 flow가 place 뒤에 셀 제한을 다시 걸면 효과가 없어진다

## 질문
- Q1. D-04에서 R2R fmax가 안 움직인 이유 (mac 경계 부족분? util?)

## 이력
- 2026-11-21 카드 생성 (EV-7f3a, EV-91c2, EV-a04d, EV-5be0), 사용자 승인 (가상)
- 2026-11-22 결과 행 추가 R-005 (EV-c311)
