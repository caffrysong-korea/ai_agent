#!/usr/bin/env python3
"""flow-bridge export — 사내 카드(md, L1)에서 고객용 카드(ADK급 JSON, L2)를 계산해 뽑고, 릴리즈 검사를 한다.

고객용 JSON의 verdict / tier / n / result / domain은 사람도 LLM도 쓰지 않는다. 결과 행에서 계산한다.
디자인 토큰, 근거 토큰, 비고, 해석 문장은 나가지 않는다.

사용:
    python3 tools/export.py card  <card.md> --pdk 1.0 [--pdk-compat 0.9,1.0] [--ledger L0.yaml]
                                  [--layer customer|internal] [--out card.json] [--forbid patterns.txt] [--noise-band ...]
    python3 tools/export.py match <card.md> --design <design profile.yaml> --pdk 1.0 [...]
    python3 tools/export.py queue <카드 폴더> --pdk 1.0 [...]        (verdict mixed 카드 = wiki-forge 할 일 목록)

계산 규칙 (schema/item_card.spec.md "고객용 JSON 계산")
  대상 행   = 판정이 invalid가 아님 · ver = 카드 version · 설정값 = default · 측정 = 기준 단계(env policy.measure_stage)
              · pdk가 --pdk 또는 --pdk-compat 안
  n         = 대상 행의 서로 다른 (디자인, 축 9개 값) 수. 같은 디자인 · 같은 조건 반복(seed)은 1건 (첫 행)
  same_direction = intent 지표마다 (가장 많은 효과의 건수 / n). 효과 없음(same)도 분모에 넣는다
  verdict   = 모든 intent 지표에서 same_direction ≥ 0.8 이면 그 효과 (better → positive, worse → negative, same → none;
              intent가 둘 이상이고 지표마다 효과가 다르면 tradeoff), 하나라도 0.8 미만이면 mixed (→ wiki-forge 할 일)
  tier      = n<3 hidden, 3–5 low, 6–9 medium, ≥10 high. medium 이상은 same_direction 0.8 미만이면 한 단계 강등
  result    = intent 지표마다 · 효과마다 한 줄: 그 행들의 지표 범위(최소~최대, 평균 안 냄) + 9축 범위(domain)
  hidden    = result · side_effects · other_values를 빼고 "검증 사례 부족"만

릴리즈 검사 (하나라도 걸리면 종료 코드 1, JSON은 쓰지 않음)
  ① status approved   ② settings.requires 비어 있음 (REF 전용 의존성 없음)
  ③ 금지 패턴 0: 절대경로 · TODO(INHOUSE) · 토큰(D-xx, EV-xxxx) · --ledger의 디자인 이름과 run 경로 · --forbid 파일의 줄
"""
import argparse
import json
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402

AXIS_KEYS = [name for name, _ in validate.DOMAIN_AXES]
SIDE_METRICS = [("fmax%", "fmax_pct", "fmax"), ("power%", "power_pct", "power"),
                ("area%", "area_pct", "area"), ("mac_wns", "mac_wns_ns", None)]
VERDICT_OF = {"better": "positive", "worse": "negative", "same": "none"}
TOKEN_RE = re.compile(r"\b(D-[0-9]{2,}|EV-[0-9a-f]{4,})\b")


def measure_stage():
    with open(os.path.join(validate.FB_ROOT, "config", "env.yaml"), encoding="utf-8") as f:
        return ((yaml.safe_load(f).get("policy") or {}).get("measure_stage")) or "post_route"


def tier_of(n, ratio):
    tiers = ["hidden", "low", "medium", "high"]
    t = 0 if n < 3 else 1 if n <= 5 else 2 if n <= 9 else 3
    if t >= 2 and ratio < 0.8:
        t -= 1
    return tiers[t]


def _num(cell):
    return float(cell) if validate.NUM_RE.match(cell.lstrip("+")) else None


def _range(vals, signed=False):
    vals = sorted(vals)
    if not vals:
        return None
    fmt = "%+g" if signed else "%g"
    lo, hi = fmt % vals[0], fmt % vals[-1]
    return lo if lo == hi else "%s–%s" % (lo, hi)


def axis_ranges(rows):
    """행들의 9축 → ({축: 'lo–hi'}, {축: (lo, hi)}). '?'만 있는 축은 뺀다."""
    shown, raw = {}, {}
    for name, col in validate.DOMAIN_AXES:
        vals = [v for v in (_num(r[col]) for r in rows) if v is not None]
        if vals:
            shown[name], raw[name] = _range(vals), (min(vals), max(vals))
    return shown, raw


def select_rows(front, rows, pdk, compat=()):
    """대상 행 고르기 → (대상 행, 제외 사유별 건수)."""
    stage = measure_stage()
    pdks = {pdk} | set(compat)
    target, skipped, seen = [], {}, set()

    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1

    for r in rows:
        if r["판정"].strip() == "invalid":
            skip("invalid")
        elif str(r["ver"]) != str(front["version"]):
            skip("older_version")
        elif r["설정값"] != front["default"]:
            skip("other_value")
        elif r["측정"] != stage:
            skip("other_stage")
        elif r["pdk"] not in pdks:
            skip("other_pdk")
        else:
            key = (r["디자인"],) + tuple(r[c] for c in validate.AXIS_COLUMNS)
            if key in seen:
                skip("repeat")
            else:
                seen.add(key)
                target.append(r)
    return target, skipped


def summarize(front, rows, pdk, compat=()):
    """고객용 JSON (layer 제외) + 내부용 raw domain (match용)."""
    intents = front["intent"]
    target, skipped = select_rows(front, rows, pdk, compat)
    n = len(target)
    effects = {m: [validate.parse_verdict(r["판정"])[m] for r in target] for m in intents}
    ratios, majors = {}, {}
    for m in intents:
        counts = {e: effects[m].count(e) for e in validate.EFFECTS}
        majors[m] = max(validate.EFFECTS, key=lambda e: counts[e])
        ratios[m] = counts[majors[m]] / float(n) if n else 0.0
    ratio = min(ratios.values()) if ratios else 0.0
    if n == 0:
        verdict = "insufficient"
    elif all(ratios[m] >= 0.8 for m in intents):
        kinds = {majors[m] for m in intents}
        verdict = VERDICT_OF[kinds.pop()] if len(kinds) == 1 else "tradeoff"
    else:
        verdict = "mixed"
    tier = tier_of(n, ratio)

    out = {
        "id": front["item_id"], "name": front["name"], "family": front["family"], "intent": intents,
        "stage": front["stage"],
        "settings": [dict({k: s[k] for k in ("variant", "set", "position", "sticky")},
                          **{k: s[k] for k in ("readback", "expect") if s.get(k)})
                     for s in front.get("settings") or []],
        "default": front["default"],
        "verdict": verdict, "tier": tier, "n": n,
        "same_direction": {m: round(ratios[m], 2) for m in intents},
        "measured_at": measure_stage(),
    }
    raw_lines = []
    if tier == "hidden":
        out["note"] = "검증 사례 부족 (n < 3)"
    else:
        result = []
        for m in intents:
            col = validate.INTENT_METRICS[m][0]
            for e in validate.EFFECTS:
                grp = [r for r in target if validate.parse_verdict(r["판정"])[m] == e]
                if not grp:
                    continue
                shown, raw = axis_ranges(grp)
                result.append({"metric": m, "effect": e,
                               "range_pct": _range([float(r[col]) for r in grp], signed=True),
                               "n": len(grp), "domain": shown})
                raw_lines.append(raw)
        out["result"] = result
        side = {}
        for col, key, intent in SIDE_METRICS:
            if intent in intents:
                continue
            vals = [v for v in (_num(r[col]) for r in target) if v is not None]
            if vals:
                side[key] = _range(vals, signed=True)
        if side:
            out["side_effects"] = side
        others = {}
        for r in rows:
            if r["판정"].strip() != "invalid" and r["설정값"] != front["default"]:
                others[r["설정값"]] = others.get(r["설정값"], 0) + 1
        if others:
            out["other_values"] = [{"value": v, "n": k} for v, k in sorted(others.items())]
    return out, raw_lines, skipped


def release_checks(front, text, ledger=None, extra_patterns=()):
    problems = []
    if front.get("status") != "approved":
        problems.append("status is %s (only approved cards are released)" % front.get("status"))
    for i, s in enumerate(front.get("settings") or []):
        if s.get("requires"):
            problems.append("settings[%d].requires %s: REF-only dependency, not portable" % (i, s["requires"]))
    banned = set(extra_patterns) | {"TODO(INHOUSE)"}
    if ledger:
        banned |= validate.ledger_banned(ledger)
    for b in sorted(banned):
        if re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(b), text):
            problems.append("forbidden pattern in output: %r" % b)
    if TOKEN_RE.search(text):
        problems.append("internal token in output: %r" % TOKEN_RE.search(text).group(0))
    if validate.ABS_PATH_RE.search(text):
        problems.append("absolute path in output")
    return problems


def load_card(path, noise=None, ledger=None):
    errors = validate.validate("card", path, noise=noise, ledger=ledger)
    if errors:
        return None, None, ["card fails validate: %s" % e for e in errors]
    with open(path, encoding="utf-8") as f:
        front, body = validate.split_card(f.read())
    return front, validate.card_rows(body), []


def export_card(path, pdk, compat=(), layer="customer", extra_patterns=(), noise=None, ledger=None):
    led = validate.load_ledger(ledger) if isinstance(ledger, str) else ledger
    front, rows, errors = load_card(path, noise, led)
    if errors:
        return None, errors
    out, _, _ = summarize(front, rows, pdk, compat)
    out["layer"] = layer
    text = json.dumps(out, ensure_ascii=False, indent=2)
    problems = release_checks(front, text, led, extra_patterns) if layer == "customer" else []
    return (None if problems else out), problems


def match_design(path, design_path, pdk, compat=(), noise=None):
    """디자인 profile의 축 값이 카드 result 줄의 domain 안에 드는지. 3단계(항목 선택)의 근거."""
    front, rows, errors = load_card(path, noise)
    if errors:
        return None, errors
    out, raw_lines, _ = summarize(front, rows, pdk, compat)
    with open(design_path, encoding="utf-8") as f:
        design = yaml.safe_load(f)
    values = {m["name"]: m["value"] for m in design.get("metrics") or []}
    lines = []
    for line, raw in zip(out.get("result") or [], raw_lines):
        outside = [a for a, (lo, hi) in raw.items() if a in values and not (lo <= values[a] <= hi)]
        unknown = [a for a in raw if a not in values]
        lines.append({"metric": line["metric"], "effect": line["effect"], "n": line["n"],
                      "inside": not outside and not unknown, "outside_axes": outside, "unknown_axes": unknown})
    return {"card": front["item_id"], "verdict": out["verdict"], "tier": out["tier"], "lines": lines}, []


def _common(ap):
    ap.add_argument("--pdk", required=True, help="현재 PDK 버전 (이 버전 행만 셈)")
    ap.add_argument("--pdk-compat", default="", help="같이 셀 PDK 버전, 쉼표")
    ap.add_argument("--noise-band")


def main(argv=None):
    ap = argparse.ArgumentParser(description="card → customer JSON / design match / wiki queue")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("card")
    c.add_argument("card")
    _common(c)
    c.add_argument("--layer", default="customer", choices=["customer", "internal"])
    c.add_argument("--ledger", help="L0 원장 (디자인 이름 · run 경로 유출 검사)")
    c.add_argument("--out")
    c.add_argument("--forbid", help="금지 패턴 파일 (한 줄에 하나: 사내 호스트, 래퍼 이름 등)")
    m = sub.add_parser("match")
    m.add_argument("card")
    m.add_argument("--design", required=True)
    _common(m)
    q = sub.add_parser("queue")
    q.add_argument("cards_dir")
    _common(q)
    args = ap.parse_args(argv)
    compat = [p for p in args.pdk_compat.split(",") if p]

    if args.cmd == "match":
        out, problems = match_design(args.card, args.design, args.pdk, compat, args.noise_band)
        if problems:
            print("\n".join(problems))
            return 1
        print(yaml.safe_dump(out, allow_unicode=True, sort_keys=False))
        return 0

    if args.cmd == "queue":
        mixed = []
        for name in sorted(os.listdir(args.cards_dir)):
            if name.startswith("DTCO-") and name.endswith(".md"):
                front, rows, errors = load_card(os.path.join(args.cards_dir, name), args.noise_band)
                if errors:
                    print("SKIP %s: fails validate (%d)" % (name, len(errors)))
                    continue
                out, _, _ = summarize(front, rows, args.pdk, compat)
                if out["verdict"] == "mixed":
                    mixed.append("%s (n %d, same_direction %s)" % (front["item_id"], out["n"], out["same_direction"]))
        print("wiki-forge queue: %d card(s) with mixed results" % len(mixed))
        for line in mixed:
            print("  - " + line)
        return 0

    extra = []
    if args.forbid:
        with open(args.forbid, encoding="utf-8") as f:
            extra = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    out, problems = export_card(args.card, args.pdk, compat, args.layer, extra, args.noise_band, args.ledger)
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
