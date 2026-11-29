---
id: mac-boundary-deficit
type: concept
title: mac 경계 부족분
verdicts: [mem-ccd-off-ab]
links:
  - id: LK-0001
    type: hidden_axis
    to: DTCO-0003
    condition: "mac_boundary_deficit_ps > 0"
    machine: true
    evidence: [DTCO-0003#R-001, DTCO-0003#R-002, IV-0001]
    status: hypothesis
    note: "카드 결과는 부족분 0인 블록에서 잰 것. 부족분이 있으면 R2R fmax에서 효과가 안 보일 수 있다"
---
# mac 경계 부족분
목표 주파수에서 from-mac / to-mac 경로가 모자란 양 (metric: mac_boundary_deficit_ps).
부족분이 있으면 CCD가 SRAM 쪽 클럭을 조정하면서 이웃 R2R 경로의 slack을 빌려 쓴다.
