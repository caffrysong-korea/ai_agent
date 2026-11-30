#!/usr/bin/env python3
"""flow-bridge extract — run 쌍에서 카드 결과 행의 숫자 칸을 계산한다. LLM이 숫자를 옮겨 적지 않게 하기 위한 도구.

card-curator는 이 출력을 그대로 결과 행에 붙인다. validate card --recheck는 같은 함수로 다시 계산해 대조한다.
이 도구는 DTCO 항목을 모른다. 두 파일 형식만 안다.

  1) QoR 요약 (run 폴더의 env run_data.qor_summary, 기본 qor_summary.txt) — "key: value" 줄
       fmax_mhz, wns_ns, tns_ns, power_mw, area_um2, status (+ 있으면 mac_wns_ns = from/to-mac WNS)
       fmax · WNS · TNS는 R2R 기준
  2) domain 축 (baseline run 폴더의 fb_axes.yaml) — schema/metric_registry.yaml의 domain 축 이름: 값
       TODO(INHOUSE): SDC · netlist · floorplan · tech에서 이 파일을 만드는 사내 추출 스크립트 연결
       (값이 없으면 '?'로 둔다. 추정 금지)

계산
  축 9개            = baseline run의 fb_axes.yaml (item이 cell 면적 같은 축 자체를 바꾸므로 baseline 기준)
  fmax% / power% / area% = (treatment / baseline − 1) × 100, 소수 둘째 자리
  WNS / TNS / mac_wns    = treatment − baseline (ns)
  판정              = intent 지표마다 noise band로 better / same / worse. run 실패면 invalid

사용:
    python3 tools/extract.py row --baseline <run 폴더> --treatment <run 폴더> --intent fmax[,power]
                                 [--noise-band fmax=0.3,power=0.3,area=0.2]
"""
import argparse
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402

QOR_FILE_DEFAULT = "qor_summary.txt"
AXES_FILE = "fb_axes.yaml"


def qor_file_name():
    with open(os.path.join(validate.FB_ROOT, "config", "env.yaml"), encoding="utf-8") as f:
        name = ((yaml.safe_load(f).get("run_data") or {}).get("qor_summary") or "")
    return QOR_FILE_DEFAULT if (not name or "TODO" in name) else name


def read_qor(run_dir):
    out = {}
    with open(os.path.join(run_dir, qor_file_name()), encoding="utf-8") as f:
        for line in f:
            k, sep, v = line.partition(":")
            if sep:
                out[k.strip()] = v.strip()
    return out


def read_axes(run_dir):
    path = os.path.join(run_dir, AXES_FILE)
    data = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    out = {}
    for name, col in validate.DOMAIN_AXES:
        v = data.get(name)
        out[col] = "?" if v is None else ("%g" % v)
    return out


def _pct(t, b):
    return "%+.2f" % ((float(t) / float(b) - 1.0) * 100.0)


def _diff(t, b, digits):
    return "%+.*f" % (digits, float(t) - float(b))


def make_row(baseline_dir, treatment_dir, intents, band):
    """결과 행의 기계 칸 dict (축 9개 + 결과 + 판정). 식별 칸 · 근거 · 비고는 card-curator가 채운다."""
    b, t = read_qor(baseline_dir), read_qor(treatment_dir)
    row = read_axes(baseline_dir)
    if b.get("status") != "done" or t.get("status") != "done":
        row.update({c: "-" for c in validate.NUMERIC_COLUMNS})
        row["판정"] = "invalid"
        return row
    row["fmax%"] = _pct(t["fmax_mhz"], b["fmax_mhz"])
    row["WNS"] = _diff(t["wns_ns"], b["wns_ns"], 3)
    row["TNS"] = _diff(t["tns_ns"], b["tns_ns"], 2)
    row["mac_wns"] = _diff(t["mac_wns_ns"], b["mac_wns_ns"], 3) if ("mac_wns_ns" in t and "mac_wns_ns" in b) else "-"
    row["power%"] = _pct(t["power_mw"], b["power_mw"])
    row["area%"] = _pct(t["area_um2"], b["area_um2"])
    effects = []
    for m in intents:
        col = validate.INTENT_METRICS[m][0]
        effects.append("%s:%s" % (m, validate.effect_of(m, float(row[col]), band)))
    row["판정"] = ",".join(effects)
    return row


def same_value(card_cell, fresh):
    """카드 칸과 재추출 값이 같은가. 숫자는 카드에 적힌 자릿수로 반올림해 비교한다."""
    a, b = card_cell.strip(), str(fresh).strip()
    if a == b:
        return True
    if validate.NUM_RE.match(a.lstrip("+")) and validate.NUM_RE.match(b.lstrip("+")):
        digits = len(a.split(".")[1]) if "." in a else 0
        return abs(float(a) - float(b)) <= 0.5 * 10 ** (-digits) + 1e-9
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="run 쌍 → 카드 결과 행의 기계 칸")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("row")
    r.add_argument("--baseline", required=True)
    r.add_argument("--treatment", required=True)
    r.add_argument("--intent", required=True, help="fmax / power / area, 여러 개면 쉼표")
    r.add_argument("--noise-band")
    args = ap.parse_args(argv)
    try:
        band = validate.load_noise_band(args.noise_band)
        row = make_row(args.baseline, args.treatment, args.intent.split(","), band)
    except (OSError, ValueError, KeyError) as e:
        print("ERROR: %s" % e)
        return 2
    cols = validate.AXIS_COLUMNS + validate.RESULT_VALUE_COLUMNS[1:] + ["판정"]
    print("| " + " | ".join(cols) + " |")
    print("| " + " | ".join(row[c] for c in cols) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
