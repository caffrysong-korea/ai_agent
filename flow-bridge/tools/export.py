#!/usr/bin/env python3
"""flow-bridge export — 사내 카드(md)에서 고객용 카드(ADK급 JSON)를 계산해 뽑고, 릴리즈 검사를 한다.

고객용 JSON의 domain / verdict / tier / n은 사람이 쓰지 않는다. 결과 행에서 계산한다.
run 경로, 디자인명, 비고, 해석 문장은 나가지 않는다.

사용:
    python3 tools/export.py <card.md> --pdk-rev X.Y [--layer customer] [--out card.json] [--forbid patterns.txt]

계산 규칙 (docs: schema/item_card.spec.md, 덱 11장)
  유효 행 = 판정 positive / negative / neutral (inconclusive · invalid 제외)
  n       = 유효 행의 서로 다른 (디자인, 조건) 수   ← 근거 1건 = 다른 디자인 또는 조건의 run 쌍 하나
  verdict = positive만 → positive, negative만 → negative, 둘 다 → mixed, neutral만 → neutral, 없으면 insufficient
  tier    = n<3 hidden, 3–5 low, 6–9 medium, ≥10 high. 같은 방향 비율 < 80%면 medium/high 한 단계 강등
  domain  = positive 행 조건의 freq / util 범위
  result  = positive 행 지표 범위 + 측정 단계 (hidden이면 내보내지 않음)

릴리즈 검사 (하나라도 걸리면 종료 코드 1, JSON은 쓰지 않음)
  ① status approved   ② settings.requires 비어 있음 (REF 전용 의존성 없음)
  ③ 금지 패턴 0: 결과표의 디자인명 · run 경로 · 절대경로 · TODO(INHOUSE) · --forbid 파일의 줄
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402

VALID = ("positive", "negative", "neutral")
METRICS = [("fmax%", "fmax_pct"), ("mac_wns", "mac_wns_ns"), ("power%", "power_pct"), ("area%", "area_pct")]
FREQ_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(GHz|MHz)", re.I)
UTIL_RE = re.compile(r"util\s*(\d+(?:\.\d+)?)", re.I)
ABS_PATH_RE = re.compile(r"(^|[\s\"'])/[A-Za-z0-9_.-]+/")


def read_rows(body):
    content = dict(validate._sections(body))
    rows = validate._table_rows(content.get("평가 결과", ""))
    data = [r for r in rows[1:] if not all(set(c) <= set("-: ") for c in r)]
    return [dict(zip(validate.RESULT_COLUMNS, r)) for r in data]


def tier_of(n, ratio):
    tiers = ["hidden", "low", "medium", "high"]
    t = 0 if n < 3 else 1 if n <= 5 else 2 if n <= 9 else 3
    if t >= 2 and ratio < 0.8:
        t -= 1
    return tiers[t]


def _range(vals, unit=""):
    vals = sorted(vals)
    if not vals:
        return None
    lo, hi = vals[0], vals[-1]
    return ("%g" % lo + unit) if lo == hi else "%g–%g%s" % (lo, hi, unit)


def summarize(front, rows):
    valid = [r for r in rows if r["판정"] in VALID]
    n = len({(r["디자인"], r["조건"]) for r in valid})
    pos = [r for r in valid if r["판정"] == "positive"]
    neg = [r for r in valid if r["판정"] == "negative"]
    ratio = max(len(pos), len(neg)) / float(len(pos) + len(neg)) if (pos or neg) else 0.0
    if not valid:
        verdict = "insufficient"
    elif pos and neg:
        verdict = "mixed"
    elif pos:
        verdict = "positive"
    elif neg:
        verdict = "negative"
    else:
        verdict = "neutral"
    tier = tier_of(n, ratio)

    freqs, utils = [], []
    for r in pos:
        for v, u in FREQ_RE.findall(r["조건"]):
            freqs.append(float(v) if u.lower() == "ghz" else float(v) / 1000.0)
        utils += [float(v) for v in UTIL_RE.findall(r["조건"])]
    domain = {}
    if freqs:
        domain["freq"] = _range(freqs, "GHz")
    if utils:
        domain["util"] = _range(utils)

    out = {
        "id": front["item_id"], "name": front["name"], "stage": front["stage"],
        "set": [{"set": s["set"], **({"readback": s["readback"]} if s.get("readback") else {}),
                 **({"expect": s["expect"]} if s.get("expect") else {})} for s in front.get("settings") or []],
        "verdict": verdict, "tier": tier, "n": n, "same_direction": round(ratio, 2),
        "domain": domain,
    }
    if tier == "hidden":
        out["note"] = "검증 사례 부족 (n < 3)"
    else:
        result = {}
        for col, key in METRICS:
            vals = [float(r[col]) for r in pos if r[col] != "-" and validate.NUM_RE.match(r[col])]
            if vals:
                result[key] = _range(vals)
        result["measured_at"] = sorted({r["측정"] for r in pos})
        out["result"] = result
    return out


def release_checks(front, rows, text, extra_patterns):
    problems = []
    if front.get("status") != "approved":
        problems.append("status is %s (only approved cards are released)" % front.get("status"))
    for i, s in enumerate(front.get("settings") or []):
        if s.get("requires"):
            problems.append("settings[%d].requires %s: REF-only dependency, not portable" % (i, s["requires"]))
    banned = {r["디자인"] for r in rows if r["디자인"] not in ("", "-")}
    banned |= {p for r in rows for p in re.split(r"\s*→\s*", r["run"]) if p not in ("", "-")}
    banned |= set(extra_patterns)
    banned.add("TODO(INHOUSE)")
    for b in sorted(banned):
        if re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(b), text):
            problems.append("forbidden pattern in output: %r" % b)
    if ABS_PATH_RE.search(text):
        problems.append("absolute path in output")
    return problems


def export_card(path, pdk_rev, layer="customer", extra_patterns=()):
    errors = validate.validate("card", path)
    if errors:
        return None, ["card fails validate: %s" % e for e in errors]
    with open(path, encoding="utf-8") as f:
        front, body = validate.split_card(f.read())
    rows = read_rows(body)
    out = summarize(front, rows)
    out["pdk_rev"], out["layer"] = pdk_rev, layer
    text = json.dumps(out, ensure_ascii=False, indent=2)
    problems = release_checks(front, rows, text, extra_patterns)
    return (None if problems else out), problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="card → customer JSON")
    ap.add_argument("card")
    ap.add_argument("--pdk-rev", required=True)
    ap.add_argument("--layer", default="customer", choices=["customer", "internal"])
    ap.add_argument("--out")
    ap.add_argument("--forbid", help="금지 패턴 파일 (한 줄에 하나: 사내 호스트, 래퍼 이름 등)")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.card):
        print("ERROR: card not found")
        return 2
    extra = []
    if args.forbid:
        with open(args.forbid, encoding="utf-8") as f:
            extra = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    out, problems = export_card(args.card, args.pdk_rev, args.layer, extra)
    if problems:
        print("BLOCKED %s: %d issue(s)" % (args.card, len(problems)))
        for p in problems:
            print("  - " + p)
        return 1
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("EXPORTED %s → %s (verdict %s, tier %s, n %d)" % (args.card, args.out, out["verdict"], out["tier"], out["n"]))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
