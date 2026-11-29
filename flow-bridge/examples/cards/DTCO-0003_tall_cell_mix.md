---
item_id: DTCO-0003
name: tall_cell_mix
version: 1
status: approved
category: dtco
stage: place
settings:
  - variant: invs_legacy
    set: "<tall cell 혼합 허용 설정 (가상)>"
    readback: "<실효값 확인 명령 (가상)>"
    expect: "true"
    sticky: "yes"
    requires: []
    verified: true
---
# DTCO-0003 tall cell 혼합

## 요약
short cell 기준 블록에서 critical 셀을 tall cell로 바꿀 수 있게 한다. (**가상 예시 카드** — 숫자와 블록은 지어낸 값)

## 설정
```tcl
# <가상 run>/innovus.cmd:12
<tall cell 혼합 허용 설정 (가상)>
```
- 켜고 끄는 방식: 플래그 (가상)
- stage 근거: place 전에 설정
- 확인한 run: blkC_base → blkC_tall_on 외 3쌍 (clean diff)

## 평가 결과
| id | 날짜 | ver | 출처 | 디자인 | 조건 | 측정 | fmax% | WNS | TNS | mac_wns | power% | area% | 판정 | run | 비고 |
|----|------|-----|------|--------|------|------|-------|-----|-----|---------|--------|-------|------|-----|------|
| R-001 | 2026-11-20 | 1 | eval | blkC | 2.0GHz, util 0.70 | post_route | +1.8 | +0.010 | +0.50 | - | +0.40 | +0.90 | positive | blkC_base → blkC_tall_on | |
| R-002 | 2026-11-20 | 1 | eval | blkS | 1.8GHz, util 0.72 | post_route | +0.1 | +0.001 | +0.02 | +0.020 | +0.30 | +0.80 | inconclusive | blkS_base → blkS_tall_on | SRAM 경로가 빠듯한 블록. R2R은 노이즈 폭 안, mac_wns는 개선 |
| R-003 | 2026-11-21 | 1 | eval | blkD | 1.5GHz, util 0.65 | post_route | +1.2 | +0.008 | +0.30 | - | +0.30 | +0.70 | positive | blkD_base → blkD_tall_on | |
| R-004 | 2026-11-21 | 1 | eval | blkE | 1.8GHz, util 0.68 | post_route | +1.5 | +0.009 | +0.40 | - | +0.40 | +0.80 | positive | blkE_base → blkE_tall_on | |

## 해석
R-001, R-003, R-004: macro가 없는 블록에서 fmax +1.2~1.8% (가상). R-002는 SRAM 경로가 빠듯한 블록이라 R2R fmax는 노이즈 폭 안이었고 mac_wns가 좋아졌다 → 이득이 macro 경계로 갔을 가능성 (inbox IN-0001).

## 고객 flow 이식 주의
- REF 전용 의존성: 없음
- 덮어쓰기 위험: sticky. 이후 stage 재설정 여부 확인

## 질문
- Q1. blkS를 mem 경로 CCD 제외 A/B로 다시 돌릴 수 있는지

## 이력
- 2026-11-21 카드 생성, 사용자 승인 (가상)
