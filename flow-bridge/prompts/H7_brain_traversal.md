# H7 — Brain 탐색 규칙 넣기 (Brain 연결 후)

**붙여넣기 전 확인:** wiki-forge가 만든 Brain 폴더 경로가 있고, 링크에 타입(shares/conflicts/hidden_axis/requires/stage_gap)과 상태(hypothesis/measured)가 붙어 있어야 한다. 없으면 H7은 하지 않는다.

---

`$FB_ROOT/docs/brain-traversal.md`를 읽고, flow-bridge 3단계에 Brain 링크 탐색을 넣자.

할 일:
1. Brain 폴더 경로를 `$FB_ROOT/config/env.yaml`의 `paths.brain`에 추가.
2. `$FB_ROOT/tools/traverse.py` 작성. 입력: 출발 카드 id, design profile, Brain 경로. 출력: 탐색 기록 yaml (지나간 링크, 멈춘 이유, 미탐색 목록, 도달한 verdict/check 페이지).
   - R1~R6을 **코드로** 구현한다. LLM 판단에 맡기지 않는다.
   - R2 깊이(3), R4 허브 기준(8)은 env.yaml `policy.traversal.*` 값으로 뺀다.
3. `method/3-select.md`에 "카드별로 traverse.py 실행 → 탐색 기록을 근거에 포함" 단계 추가. R6에 걸린 결론은 adopt 금지.
4. `tests/test_tools.py`에 docs의 테스트 케이스 5개를 가상 Brain fixture로 추가.

규칙:
- 기존 카드/스키마 필드 이름 바꾸지 마. 추가만.
- 실제 디자인명, run 경로는 fixture에 넣지 마.

보고 형식:
```
[traverse.py] 구현 규칙 R1~R6 중 N개 / 테스트 N개 통과
[3-select] 바뀐 줄 요약
[미결] 비교 불가 조건 유형 (있으면)
```
