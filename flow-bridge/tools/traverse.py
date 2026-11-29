#!/usr/bin/env python3
"""flow-bridge traverse — 카드 하나에서 Brain 링크를 정해진 규칙(R1~R6)대로 따라가고 기록을 남긴다.

LLM이 "어디까지 볼지"를 정하지 않게 하려는 도구다. 규칙은 docs/brain-traversal.md.
  R1 조건 게이트  : 링크에 condition이 있으면 design profile metrics로 비교. 참이면 따라감, 거짓이면 멈춤,
                    비교 못하면(machine false, metric 없음) unresolved로 남기고 멈춤
  R2 깊이 상한    : 출발 카드에서 max_depth hop까지
  R3 종점        : verdict / check 페이지는 종점 (펼치지 않음). 개념 페이지의 verdicts도 종점으로 기록
  R4 허브 비확장  : 링크가 hub_links개를 넘는 페이지는 읽기만 하고 펼치지 않음
  R5 근거 단위    : 근거 id는 중복 없이 센다 (같은 행이 여러 경로로 나와도 1건)
  R6 가설 전파    : hypothesis 링크를 지난 결론은 hypothesis로 표시 (adopt 금지 근거)

사용:
    python3 tools/traverse.py --card DTCO-0003 --brain <brain 폴더> --design <design profile.yaml> [--out trace.yaml]
        [--max-depth N] [--hub-links N]   (기본값은 config/env.yaml policy.traversal, 없으면 3 / 8)

종료 코드: 0 = 정상, 2 = 사용법/파일 오류
"""
import argparse
import os
import sys
from collections import deque

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402  (split_card, parse_condition, CARD_ID_RE 재사용)

FB_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL_TYPES = ("verdict", "check")
OPS = {
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
}


def policy_defaults():
    try:
        with open(os.path.join(FB_ROOT, "config", "env.yaml"), encoding="utf-8") as f:
            pol = (yaml.safe_load(f).get("policy") or {}).get("traversal") or {}
    except (OSError, yaml.YAMLError):
        pol = {}
    depth = pol.get("max_depth") if isinstance(pol.get("max_depth"), int) else 3
    hub = pol.get("hub_links") if isinstance(pol.get("hub_links"), int) else 8
    return depth, hub


def load_pages(brain_dir):
    pages = {}
    for name in sorted(os.listdir(brain_dir)):
        if name.endswith(".md"):
            with open(os.path.join(brain_dir, name), encoding="utf-8") as f:
                front, _ = validate.split_card(f.read())
            pages[front["id"]] = front
    return pages


def build_edges(pages):
    """링크를 양방향 인접 목록으로. 각 항목: (상대 노드, 링크, 링크를 가진 페이지)"""
    adj = {}
    for pid, front in pages.items():
        for ln in front.get("links") or []:
            adj.setdefault(pid, []).append((ln["to"], ln, pid))
            adj.setdefault(ln["to"], []).append((pid, ln, pid))
    # card_ref 페이지는 카드와 같은 노드로 본다
    for pid, front in pages.items():
        if front.get("type") == "card_ref" and front.get("card"):
            adj.setdefault(front["card"], []).extend(adj.get(pid, []))
    return adj


def eval_condition(link, metrics):
    """'follow' / 'false' / 'unresolved' 와 이유"""
    cond = link.get("condition")
    if not cond:
        return "follow", None
    if not link.get("machine"):
        return "unresolved", "condition is not machine-comparable: %s" % cond
    parsed = validate.parse_condition(cond)
    if not parsed:
        return "unresolved", "condition not parseable: %s" % cond
    name, op, num = parsed
    if name not in metrics:
        return "unresolved", "metric %s missing in design profile" % name
    return ("follow" if OPS[op](metrics[name], num) else "false"), "%s=%s %s %s" % (name, metrics[name], op, num)


def traverse(card, pages, design, max_depth=3, hub_links=8):
    metrics = {m["name"]: m["value"] for m in (design.get("metrics") or [])}
    adj = build_edges(pages)
    visited = {card: {"depth": 0, "path": [], "hypothesis": False}}
    trace = {"card": card, "visited": [], "terminals": [], "stopped": [], "unresolved": []}
    evidence, terminals_seen = set(), set()
    queue = deque([card])

    def add_terminal(node, path, hyp):
        key = (node, tuple(path))
        if key not in terminals_seen:
            terminals_seen.add(key)
            trace["terminals"].append({"page": node, "path": list(path), "hypothesis": hyp})

    while queue:
        node = queue.popleft()
        info = visited[node]
        front = pages.get(node, {})
        # R3: 개념 페이지의 verdicts는 종점으로 기록
        for v in front.get("verdicts") or []:
            add_terminal(v, info["path"], info["hypothesis"])
        if front.get("type") in TERMINAL_TYPES:
            add_terminal(node, info["path"], info["hypothesis"])
            continue
        # R4: 허브는 펼치지 않음 (출발 카드는 예외)
        if node != card and len(adj.get(node, [])) > hub_links:
            trace["stopped"].append({"at": node, "reason": "hub (%d links)" % len(adj[node])})
            continue
        for other, ln, owner in adj.get(node, []):
            if other in visited:
                continue
            # R2
            if info["depth"] + 1 > max_depth:
                trace["stopped"].append({"link": ln["id"], "at": other, "reason": "max_depth %d" % max_depth})
                continue
            # R1
            verdict, why = eval_condition(ln, metrics)
            if verdict == "false":
                trace["stopped"].append({"link": ln["id"], "at": other, "reason": "condition false (%s)" % why})
                continue
            if verdict == "unresolved":
                trace["unresolved"].append({"link": ln["id"], "at": other, "reason": why})
                continue
            hyp = info["hypothesis"] or ln.get("status") == "hypothesis"  # R6
            visited[other] = {"depth": info["depth"] + 1, "path": info["path"] + [ln["id"]], "hypothesis": hyp}
            evidence.update(ln.get("evidence") or [])  # R5
            trace["visited"].append({"node": other, "depth": info["depth"] + 1, "via": ln["id"],
                                     "type": ln["type"], "status": ln.get("status"), "hypothesis": hyp})
            queue.append(other)

    trace["evidence"] = sorted(evidence)
    trace["evidence_rows"] = sorted(e for e in evidence if "#R-" in e)
    trace["hypothesis_only"] = bool(trace["terminals"]) and all(t["hypothesis"] for t in trace["terminals"])
    return trace


def main(argv=None):
    d_depth, d_hub = policy_defaults()
    ap = argparse.ArgumentParser(description="Brain traversal (R1-R6)")
    ap.add_argument("--card", required=True)
    ap.add_argument("--brain", required=True)
    ap.add_argument("--design", required=True)
    ap.add_argument("--out")
    ap.add_argument("--max-depth", type=int, default=d_depth)
    ap.add_argument("--hub-links", type=int, default=d_hub)
    args = ap.parse_args(argv)
    if not validate.CARD_ID_RE.match(args.card):
        print("ERROR: --card must be DTCO-xxxx")
        return 2
    if not os.path.isdir(args.brain) or not os.path.isfile(args.design):
        print("ERROR: brain folder or design profile not found")
        return 2
    try:
        pages = load_pages(args.brain)
        with open(args.design, encoding="utf-8") as f:
            design = yaml.safe_load(f)
    except (ValueError, yaml.YAMLError, KeyError) as e:
        print("ERROR: %s" % e)
        return 2
    trace = traverse(args.card, pages, design, args.max_depth, args.hub_links)
    text = yaml.safe_dump(trace, allow_unicode=True, sort_keys=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    print("[traverse] %s: visited %d / terminals %d / stopped %d / unresolved %d / evidence rows %d%s"
          % (args.card, len(trace["visited"]), len(trace["terminals"]), len(trace["stopped"]),
             len(trace["unresolved"]), len(trace["evidence_rows"]),
             " / hypothesis only" if trace["hypothesis_only"] else ""))
    if not args.out:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
