# Brain 링크 탐색 규칙 (3단계 선택용, 설계)

상태: **구현됨** — `tools/traverse.py` (R1~R6), 테스트는 tests/test_tools.py `TestTraverse`. 3단계(method/3-select.md)에서 Brain이 연결돼 있으면 쓴다.
Brain 형식: schema/brain_page.schema.yaml, 검사: `tools/validate.py brain <폴더>`, 예시: examples/brain/. 예시의 카드 번호와 디자인 특징은 모두 가상.

## 왜 필요한가

LLM Wiki는 그대로 두면 링크를 계속 타고 들어간다. 원조 패턴(Karpathy LLM Wiki gist, 2026.04)에는
멈춤 기준과 질의 한도가 없다. 연구에서 확인된 위험:

| # | 위험 | 근거 |
|---|---|---|
| W1 | 멈춤 기준 없음 | Karpathy gist: index를 읽고 관련 페이지로 들어감. 멈춤 기준 명시 없음 |
| W2 | 과탐색으로 답 희석 | RLM-on-KG (arXiv 2604.17056): 12 hop · 54 entity 탐색 시 F1 −40.0pp. 근거가 흩어진 질문에선 +26.1pp |
| W3 | 허브 페이지 쏠림 | CatRAG (arXiv 2602.01965): 연결 많은 노드가 semantic sink |
| W4 | 같은 근거 중복 계산 | GraphEcho (arXiv 2609.17695): 경로가 늘어도 독립 근거는 그대로인데 추가 근거로 착각 |
| W5 | 오류 누적 | Search-on-Graph (arXiv 2510.08825): 단계별 오류가 사슬 따라 누적 |
| W6 | context rot | VLDB 2026 Agent+Graph 워크숍: 고르고 버리는 장치 없이 맥락이 커지면 성능 저하 |

## 규칙 (프롬프트 지시가 아니라 도구 코드로)

| 규칙 | 내용 | 막는 위험 |
|---|---|---|
| R1 조건 게이트 | `hidden_axis` · `requires` 링크는 조건을 design profile 값과 숫자/참거짓으로 비교해 맞을 때만 탄다. 비교 불가면 타지 않고 unresolved로 남긴다 | W2, W5 |
| R2 깊이 상한 | 출발 카드에서 최대 3 hop (초기값). 넘으면 멈추고 미탐색 링크 목록 출력 | W1, W2 |
| R3 종점 노드 | 페이지 타입 `verdict` / `check`에 닿으면 그 가지 종료 | W1 |
| R4 허브 비확장 | 링크 8개 초과 페이지(초기값)는 읽기만, 펼치지 않음 | W3 |
| R5 근거 단위 | 근거 = 서로 다른 디자인의 on/off 비교 1쌍 = 1건. 경로 수로 세지 않고 행 id로 중복 제거 | W4 |
| R6 가설 전파 | `hypothesis` 링크를 지난 결론은 근거 레벨 `heuristic` 이하, adopt 금지, 고객용 출력 제외 | W5 |

3단계 산출물에 탐색 기록(지나간 링크, 멈춘 이유, 미탐색 목록)을 남겨 gate ②에서 보여준다.

## 테스트 케이스 (가상)

디자인: SRAM 경로가 목표 주파수에서 빠듯함 (mac 경계 부족분 > 0), fmax는 R2R 평가, 기준 라이브러리 short cell.

| 케이스 | 기대 |
|---|---|
| TALL-0003 출발 | hidden_axis(mac 경계 부족분) 비교 → 범위 밖. shares(이웃 R2R slack) → stage_gap(CTS 뒤 CCD) → verdict "mem 경로 CCD 제외 A/B"에서 종료 |
| 디자인에 없는 조건의 링크 | R1로 타지 않음 |
| 허브 페이지 도달 | R4로 펼치지 않음 |
| 같은 행이 두 경로로 등장 | R5로 1건 |
| 3 hop 초과 | R2로 멈추고 미탐색 목록 출력 |

## 출처
- https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- https://arxiv.org/pdf/2604.17056
- https://arxiv.org/html/2602.01965v1
- https://arxiv.org/pdf/2609.17695
- https://arxiv.org/pdf/2510.08825
- https://www.vldb.org/2026/Workshops/VLDB-Workshops-2026/Agents+Graphs/AgentGraph26-2.pdf
