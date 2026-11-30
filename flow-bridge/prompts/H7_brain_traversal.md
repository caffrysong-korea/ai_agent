# H7 — Brain 연결 (wiki-forge Brain이 생긴 뒤)

**붙여넣기 전 확인:** wiki-forge가 만든 Brain 폴더가 있어야 한다. 탐색 도구(tools/traverse.py)와 규격(schema/brain_page.schema.yaml)은 이미 repo에 있다.

---

flow-bridge 3단계에 사내 Brain을 연결하자. 코드는 고치지 말고 연결과 확인만 한다.

할 일:
1. `$FB_ROOT/config/env.yaml`의 `paths.brain`을 실제 경로로 채운다.
2. `python3 $FB_ROOT/tools/validate.py brain <paths.brain> --cards <paths.item_cards>` — 근거 행 실재 · invalid 여부 · measured 조건까지 검사. 실패하면 고치지 말고 위반 목록을 보고 (Brain은 wiki-forge 몫).
3. `python3 $FB_ROOT/tools/export.py queue <paths.item_cards> --pdk <현재 PDK>` — verdict mixed 카드 목록 (wiki-forge 할 일). 목록만 보고.
4. approved 카드 하나와 디자인 profile 하나로 `python3 $FB_ROOT/tools/traverse.py --card <id> --brain <paths.brain> --design <profile>` 실행.
5. `python3 $FB_ROOT/tests/test_tools.py` 통과 확인.

규칙:
- traverse.py, validate.py, 스키마를 고치지 마. 규격이 안 맞으면 보고만.
- Brain 파일을 수정하지 마.

보고 형식:
```
[validate brain] PASS / FAIL N건 (상위 5개)
[queue] mixed 카드 N개
[traverse] visited N / terminals N / stopped N / unresolved N
[tests] N개 통과
```
