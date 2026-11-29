---
id: neighbor-r2r-slack
type: concept
title: 이웃 R2R slack
links:
  - id: LK-0002
    type: shares
    to: DTCO-0003
    evidence: [DTCO-0003#R-002, IV-0001]
    status: hypothesis
    note: "셀 아이템으로 번 시간이 쌓이는 곳"
  - id: LK-0003
    type: shares
    to: sram-port-skew
    condition: "mac_boundary_deficit_ps > 0"
    machine: true
    evidence: [IV-0001]
    status: hypothesis
---
# 이웃 R2R slack
SRAM 앞뒤 R2R 경로의 slack. 셀 아이템 이득과 SRAM 포트 skew가 이 slack을 나눠 쓴다.
