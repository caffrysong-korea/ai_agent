---
item_id: DTCO-XXXX
name: short_name
version: 1
status: draft
category: dm            # dtco / dm (모르면 이 줄 삭제)
family: clock           # cell / clock / route / place / power
intent: [fmax]          # fmax / power / area 중 노리는 것 (여러 개 가능)
default: "on"           # 결과표 설정값 중 기본값 (예: on, ratio=20%)
stage: post_cts
settings:
  - variant: invs_legacy
    set: "<커맨드 원문>"
    position: before_main   # stage 주 커맨드 앞 before_main / 뒤 after_main / any / 모르면 unknown
    readback: "<실효값 출력 커맨드, 모르면 이 줄 삭제>"
    expect: "<default 값으로 켜졌을 때 readback 출력>"
    sticky: "yes"       # yes / no / unknown
    requires: []
    verified: false
---
# DTCO-XXXX <제목>

## 요약
<무엇을 바꾸는 항목인지 1~2줄>

## 설정
```tcl
<커맨드 원문>
```
- 근거: <EV-xxxx> (원본 cmd log 줄 인용은 L0 원장 setting_at)
- 켜고 끄는 방식: <플래그 / 값 / 별도 파일 / 기타>
- 위치: <stage 주 커맨드 앞/뒤 → stage, position>

## 평가 결과
| id | 날짜 | ver | 출처 | 디자인 | pdk | tool | 설정값 | 규모K | metal | lib_T | freqGHz | macro% | flop% | icg% | cell_mm2 | 핀/셀 | 측정 | fmax% | WNS | TNS | mac_wns | power% | area% | 판정 | 근거 | 비고 |
|----|------|-----|------|--------|-----|------|--------|-------|-------|-------|---------|--------|-------|------|----------|-------|------|-------|-----|-----|---------|--------|-------|------|------|------|

## 해석
근거 부족 (결과 행 N개)

## 고객 flow 이식 주의
- REF 전용 의존성: <없음 / 목록>
- 덮어쓰기 위험: <sticky면 이후 stage 재설정 여부 확인 필요>

## 질문
- <데이터로 알 수 없는 것, 없으면 "없음">

## 이력
- YYYY-MM-DD 카드 생성 (<EV 토큰>)
