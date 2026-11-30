#!/usr/bin/env python3
"""flow-bridge validate — LLM이 쓴 파일이 스키마/인용/카드 규칙을 지켰는지 기계적으로 검사한다.

이 도구는 DTCO 항목이나 고객 flow 구조를 모른다. 스키마와 카드 규격에 적힌 규칙만 확인한다.
새 항목/새 flow 때문에 이 파일을 고쳐야 한다면 설계가 틀린 것이다.

사용:
    python3 tools/validate.py flow_profile   <file.yaml>
    python3 tools/validate.py design_profile <file.yaml>
    python3 tools/validate.py card           <card.md> [--noise-band fmax=0.3,power=0.3,area=0.3]
                                                       [--ledger <L0 원장.yaml> [--recheck]]
    python3 tools/validate.py ledger         <L0 원장.yaml>
    python3 tools/validate.py stage1|stage2|stage3|stage4 <file.yaml> [--root DIR]
    python3 tools/validate.py brain_page     <page.md>
    python3 tools/validate.py brain          <brain 폴더> [--cards <카드 폴더>]
        --root: contract 안 citation의 기준 디렉토리 (stage2는 flow_root)
        --noise-band: 판정 재계산 기준. 없으면 config/env.yaml policy.noise_band (숫자가 아니면 실패)
        --ledger: L0 원장. 카드에 디자인 이름 · run 경로가 새어 들어갔는지 검사
        --recheck: 원장의 run 폴더에서 축 · 결과를 다시 읽어 카드 행과 대조 (tools/extract.py)
        --cards: Brain 근거(DTCO-xxxx#R-xxx)가 실제 행인지, invalid가 아닌지, measured 조건을 채웠는지 검사

카드 검사 (card)
  ① 스키마 ② 섹션 7개 순서 ③ 결과표 칸 · 행 규칙 ④ 해석의 행 id 인용
  ⑤ 판정 재계산: intent 지표의 delta를 noise band로 다시 판정해 판정 칸과 다르면 실패
  ⑥ L1 노출: 디자인 칸은 D-xx, 근거 칸은 EV-xxxx, 본문에 절대경로 금지 (+ --ledger면 원장의 이름 · 경로)
  ⑦ (--recheck) 재추출 대조

종료 코드: 0 = 통과, 1 = 위반 있음, 2 = 사용법/파일 오류
의존성: PyYAML  # TODO(INHOUSE): 사내 python에 PyYAML 설치 여부 확인
"""
import argparse
import os
import re
import sys

import yaml

FB_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_DIR = os.path.join(FB_ROOT, "schema")

SCHEMAS = {
    "flow_profile": "flow_profile.schema.yaml",
    "design_profile": "design_profile.schema.yaml",
    "card": "item_card.schema.yaml",
    "stage1": "contract/stage1_mapping.schema.yaml",
    "stage2": "contract/stage2_placement.schema.yaml",
    "stage3": "contract/stage3_selection.schema.yaml",
    "stage4": "contract/stage4_ablation.schema.yaml",
    "ledger": "ledger.schema.yaml",
    "brain_page": "brain_page.schema.yaml",
    "brain": "brain_page.schema.yaml",   # 폴더 단위: 페이지 전부 + 페이지 사이 참조
}

ALLOWED_KEYWORDS = {
    "type", "required", "properties", "additionalProperties", "enum", "items",
    "pattern", "minimum", "maximum", "oneOf", "$ref", "const", "description", "$defs",
}

CARD_SECTIONS = ["요약", "설정", "평가 결과", "해석", "고객 flow 이식 주의", "질문", "이력"]


def metric_registry():
    with open(os.path.join(SCHEMA_DIR, "metric_registry.yaml"), encoding="utf-8") as f:
        return {m["name"]: m for m in yaml.safe_load(f)["metrics"]}


# domain 축 9개 = metric_registry에서 card_column이 있는 것 (순서 그대로). 카드 칸 이름과 registry 이름이 한 곳에서 나온다
DOMAIN_AXES = [(m["name"], m["card_column"]) for m in metric_registry().values() if m.get("card_column")]
AXIS_COLUMNS = [c for _, c in DOMAIN_AXES]
ID_COLUMNS = ["id", "날짜", "ver", "출처", "디자인", "pdk", "tool", "설정값"]
RESULT_VALUE_COLUMNS = ["측정", "fmax%", "WNS", "TNS", "mac_wns", "power%", "area%"]
RESULT_COLUMNS = ID_COLUMNS + AXIS_COLUMNS + RESULT_VALUE_COLUMNS + ["판정", "근거", "비고"]
# 측정 = QoR를 읽은 단계. lib 성능을 signoff 이득으로 착각하지 않도록 반드시 적는다
MEASURE_STAGES = {"place", "cts", "post_cts", "route", "post_route", "signoff"}
RESULT_SOURCES = {"eval", "bridge"}
EFFECTS = ("better", "same", "worse")
NUMERIC_COLUMNS = ["fmax%", "WNS", "TNS", "mac_wns", "power%", "area%"]
NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
DESIGN_TOKEN_RE = re.compile(r"^D-[0-9]{2,}$")
EV_TOKEN_RE = re.compile(r"^EV-[0-9a-f]{4,}$")
ABS_PATH_RE = re.compile(r"(^|[\s\"'`(])/[A-Za-z0-9_.-]+/")
# intent 지표 → 결과 칸, 좋아지는 방향 (+1 = 커질수록 좋음, -1 = 작을수록 좋음), noise band 키
INTENT_METRICS = {
    "fmax":  ("fmax%", +1, "fmax_pct"),
    "power": ("power%", -1, "power_pct"),
    "area":  ("area%", -1, "area_pct"),
}


# ---------------------------------------------------------------- noise band / 판정

def load_noise_band(spec=None):
    """'fmax=0.3,power=0.3,area=0.2' 또는 env policy.noise_band → {intent: float}. 숫자가 아니면 ValueError."""
    if spec:
        band = {}
        for part in spec.split(","):
            k, _, v = part.partition("=")
            band[k.strip()] = float(v)
        missing = [k for k in INTENT_METRICS if k not in band]
        if missing:
            raise ValueError("--noise-band needs %s" % ", ".join(missing))
        return band
    with open(os.path.join(FB_ROOT, "config", "env.yaml"), encoding="utf-8") as f:
        env = yaml.safe_load(f)
    raw = ((env.get("policy") or {}).get("noise_band") or {})
    band = {}
    for intent, (_, _, key) in INTENT_METRICS.items():
        v = raw.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ValueError("policy.noise_band.%s is not a number (set it in config/env.yaml or pass --noise-band)" % key)
        band[intent] = float(v)
    return band


def effect_of(intent, delta, band):
    """intent 지표 delta(%) → better / same / worse. noise band 이하면 same."""
    _, sign, _ = INTENT_METRICS[intent]
    if abs(delta) <= band[intent]:
        return "same"
    return "better" if delta * sign > 0 else "worse"


def parse_verdict(cell):
    """판정 칸 'fmax:better,power:same' → {'fmax': 'better', ...}. 'invalid' → None. 형식이 틀리면 ValueError."""
    cell = cell.strip()
    if cell == "invalid":
        return None
    out = {}
    for part in cell.split(","):
        m, _, e = part.strip().partition(":")
        if m not in INTENT_METRICS or e not in EFFECTS:
            raise ValueError("판정 %r must be 'invalid' or '<fmax|power|area>:<better|same|worse>[,...]'" % cell)
        out[m] = e
    return out


# ---------------------------------------------------------------- schema subset

class SchemaStore:
    """schema/ 아래 YAML 스키마를 읽고 $ref를 해석한다."""

    def __init__(self):
        self._cache = {}

    def load(self, path):
        path = os.path.normpath(path)
        if path not in self._cache:
            with open(path, encoding="utf-8") as f:
                self._cache[path] = yaml.safe_load(f)
        return self._cache[path]

    def resolve(self, ref, base_path):
        file_part, _, frag = ref.partition("#")
        target = os.path.join(os.path.dirname(base_path), file_part) if file_part else base_path
        target = os.path.normpath(target)
        node = self.load(target)
        for key in [k for k in frag.split("/") if k]:
            if not isinstance(node, dict) or key not in node:
                raise KeyError("unresolvable $ref: %s (from %s)" % (ref, base_path))
            node = node[key]
        return node, target


def _type_ok(value, t):
    if t == "string":
        return isinstance(value, str)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    raise ValueError("unsupported type keyword value: %s" % t)


def check_schema(value, schema, store, base_path, where="$"):
    """value를 schema 부분집합으로 검사해 오류 문자열 목록을 반환한다."""
    errors = []
    if not isinstance(schema, dict):
        return ["%s: schema node is not a mapping" % where]
    unknown = set(schema) - ALLOWED_KEYWORDS
    if unknown:
        # 지원하지 않는 키워드는 조용히 무시하지 않는다 (fail-fast)
        return ["%s: unsupported schema keyword(s) %s in %s" % (where, sorted(unknown), base_path)]

    if "$ref" in schema:
        target, target_path = store.resolve(schema["$ref"], base_path)
        return check_schema(value, target, store, target_path, where)

    if "oneOf" in schema:
        matches = [opt for opt in schema["oneOf"]
                   if not check_schema(value, opt, store, base_path, where)]
        if len(matches) != 1:
            errors.append("%s: value %r matches %d of oneOf options (need exactly 1)"
                          % (where, _short(value), len(matches)))
        return errors

    if "const" in schema and value != schema["const"]:
        return ["%s: expected const %r, got %r" % (where, schema["const"], _short(value))]

    if "type" in schema and not _type_ok(value, schema["type"]):
        return ["%s: expected %s, got %s" % (where, schema["type"], type(value).__name__)]

    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r not in %s" % (where, _short(value), schema["enum"]))

    if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
        errors.append("%s: %r does not match pattern %s" % (where, value, schema["pattern"]))

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: %r < minimum %r" % (where, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: %r > maximum %r" % (where, value, schema["maximum"]))

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing required field '%s'" % (where, key))
        props = schema.get("properties", {})
        for key, sub in value.items():
            if key in props:
                errors += check_schema(sub, props[key], store, base_path, "%s.%s" % (where, key))
            elif schema.get("additionalProperties") is False:
                errors.append("%s: unexpected field '%s'" % (where, key))

    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += check_schema(item, schema["items"], store, base_path, "%s[%d]" % (where, i))

    return errors


def _short(v):
    s = repr(v)
    return s if len(s) <= 60 else s[:57] + "..."


# ---------------------------------------------------------------- citations

def iter_citations(node, where="$"):
    if isinstance(node, dict):
        if {"file", "line", "excerpt"} <= set(node):
            yield where, node
        for k, v in node.items():
            for item in iter_citations(v, "%s.%s" % (where, k)):
                yield item
    elif isinstance(node, list):
        for i, v in enumerate(node):
            for item in iter_citations(v, "%s[%d]" % (where, i)):
                yield item


def _norm_ws(s):
    return " ".join(str(s).split())


def check_citations(data, root):
    """citation의 line 줄에 excerpt가 실제로 있는지 대조한다."""
    errors = []
    if not root:
        return ["citation root is not set (profile root field or --root)"]
    file_cache = {}
    for where, c in iter_citations(data):
        path = os.path.join(root, str(c["file"]))
        if path not in file_cache:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    file_cache[path] = f.read().split("\n")
            except OSError:
                file_cache[path] = None
        lines = file_cache[path]
        if lines is None:
            errors.append("%s: cited file not found: %s" % (where, c["file"]))
            continue
        line_no = c["line"]
        if not isinstance(line_no, int) or line_no < 1 or line_no > len(lines):
            errors.append("%s: line %r out of range for %s (%d lines)"
                          % (where, line_no, c["file"], len(lines)))
            continue
        if _norm_ws(c["excerpt"]) not in _norm_ws(lines[line_no - 1]):
            errors.append("%s: excerpt %r not found at %s:%d (line is %r)"
                          % (where, c["excerpt"], c["file"], line_no,
                             lines[line_no - 1].strip()[:80]))
    return errors


def _resolve_root(root, data_file):
    """상대 root는 현재 디렉토리 → 데이터 파일 위치 → flow-bridge 루트 순으로 찾는다."""
    if not root:
        return None
    if os.path.isabs(root) or os.path.isdir(root):
        return root
    for base in (os.path.dirname(os.path.abspath(data_file)), FB_ROOT):
        alt = os.path.join(base, root)
        if os.path.isdir(alt):
            return alt
    return root


# ---------------------------------------------------------------- card

def split_card(text):
    """'---' frontmatter와 본문을 분리한다."""
    if not text.startswith("---"):
        raise ValueError("card must start with '---' frontmatter")
    parts = text.split("\n---", 1)
    if len(parts) != 2:
        raise ValueError("frontmatter closing '---' not found")
    front = yaml.safe_load(parts[0][3:])
    body = parts[1].split("\n", 1)[1] if "\n" in parts[1] else ""
    return front, body


def _sections(body):
    """'## 제목' 단위로 본문을 나눈다. (제목, 내용) 목록."""
    out, title, buf = [], None, []
    for line in body.split("\n"):
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
            if title is not None:
                out.append((title, "\n".join(buf)))
            title, buf = m.group(1), []
        elif title is not None:
            buf.append(line)
    if title is not None:
        out.append((title, "\n".join(buf)))
    return out


def _table_rows(section_text):
    rows = []
    for line in section_text.split("\n"):
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def card_rows(body):
    """본문 → 결과표 행 dict 목록 (칸 이름이 맞을 때만). 칸이 틀리면 []."""
    content = dict(_sections(body))
    rows = _table_rows(content.get("평가 결과", ""))
    if not rows or rows[0] != RESULT_COLUMNS:
        return []
    data = [r for r in rows[1:] if not all(set(c) <= set("-: ") for c in r)]
    return [dict(zip(RESULT_COLUMNS, r)) for r in data if len(r) == len(RESULT_COLUMNS)]


def check_card_body(front, body, band=None):
    """band = load_noise_band() 결과. None이면 판정 재계산을 못 하므로 실패로 기록한다."""
    errors = []
    item_id = front.get("item_id", "")
    h1 = re.search(r"^#\s+(\S+)", body, re.M)
    if not h1 or h1.group(1) != item_id:
        errors.append("body: first '# ' heading must start with item_id %s" % item_id)

    sections = _sections(body)
    titles = [t for t, _ in sections]
    if titles != CARD_SECTIONS:
        errors.append("body: sections must be exactly %s in order, got %s" % (CARD_SECTIONS, titles))
    content = dict(sections)

    rows = _table_rows(content.get("평가 결과", ""))
    if not rows:
        errors.append("평가 결과: result table not found")
        return errors
    if rows[0] != RESULT_COLUMNS:
        errors.append("평가 결과: columns must be %s, got %s" % (RESULT_COLUMNS, rows[0]))
        return errors
    data_rows = [r for r in rows[1:] if not all(set(c) <= set("-: ") for c in r)]

    intents = front.get("intent") or []
    if not intents:
        errors.append("intent: at least one of %s" % sorted(INTENT_METRICS))
    if len(set(intents)) != len(intents):
        errors.append("intent: duplicated metric %s" % intents)

    valid_ids, all_ids = set(), set()
    version = front.get("version", 0)
    for n, r in enumerate(data_rows, start=1):
        tag = "평가 결과 row %d" % n
        if len(r) != len(RESULT_COLUMNS):
            errors.append("%s: expected %d cells, got %d" % (tag, len(RESULT_COLUMNS), len(r)))
            continue
        row = dict(zip(RESULT_COLUMNS, r))
        expected_id = "R-%03d" % n
        if row["id"] != expected_id:
            errors.append("%s: id must be %s (sequential, append-only), got %s" % (tag, expected_id, row["id"]))
        all_ids.add(row["id"])
        if not row["ver"].isdigit() or int(row["ver"]) > version:
            errors.append("%s: ver %r must be an integer <= card version %s" % (tag, row["ver"], version))
        if row["출처"] not in RESULT_SOURCES:
            errors.append("%s: 출처 %r not in %s" % (tag, row["출처"], sorted(RESULT_SOURCES)))
        if not DESIGN_TOKEN_RE.match(row["디자인"]):
            errors.append("%s: 디자인 %r must be a token D-xx (real name goes to the L0 ledger)" % (tag, row["디자인"]))
        if not EV_TOKEN_RE.match(row["근거"]):
            errors.append("%s: 근거 %r must be a token EV-xxxx (run paths go to the L0 ledger)" % (tag, row["근거"]))
        for col in ("pdk", "tool", "설정값"):
            if not row[col]:
                errors.append("%s: %s is empty" % (tag, col))
        for col in AXIS_COLUMNS:
            if row[col] != "?" and not NUM_RE.match(row[col].lstrip("+")):
                errors.append("%s: axis %s %r must be a number or '?'" % (tag, col, row[col]))
        if row["측정"] not in MEASURE_STAGES:
            errors.append("%s: 측정 %r not in %s" % (tag, row["측정"], sorted(MEASURE_STAGES)))
        for col in NUMERIC_COLUMNS:
            if row[col] != "-" and not NUM_RE.match(row[col]):
                errors.append("%s: %s %r must be a signed number or '-'" % (tag, col, row[col]))
        try:
            verdict = parse_verdict(row["판정"])
        except ValueError as e:
            errors.append("%s: %s" % (tag, e))
            continue
        if verdict is None:
            if not row["비고"]:
                errors.append("%s: invalid row needs a reason in 비고" % tag)
            continue
        valid_ids.add(row["id"])
        if list(verdict) != list(intents):
            errors.append("%s: 판정 must list exactly the intent metrics %s in order, got %s" % (tag, intents, list(verdict)))
            continue
        # ⑤ 판정 재계산 (LLM이 쓴 판정을 믿지 않는다)
        if band is None:
            continue
        for m in intents:
            col = INTENT_METRICS[m][0]
            if not NUM_RE.match(row[col]):
                errors.append("%s: intent %s needs a number in %s, got %r" % (tag, m, col, row[col]))
                continue
            expect = effect_of(m, float(row[col]), band)
            if verdict[m] != expect:
                errors.append("%s: 판정 %s:%s but %s %s with noise band %g → %s"
                              % (tag, m, verdict[m], col, row[col], band[m], expect))

    interp = content.get("해석", "")
    cited = set(re.findall(r"R-\d{3}", interp))
    for rid in sorted(cited - all_ids):
        errors.append("해석: cites %s which is not in the result table" % rid)
    if valid_ids and not (cited & valid_ids):
        errors.append("해석: must cite at least one valid result row id (%s)" % ", ".join(sorted(valid_ids)))
    return errors


def check_l1_exposure(text, ledger=None):
    """⑥ L1 노출: 절대경로, 그리고 원장(L0)에 있는 디자인 이름 · run 경로가 카드에 나오면 실패."""
    errors = []
    m = ABS_PATH_RE.search(text)
    if m:
        errors.append("L1 exposure: absolute path in card near %r" % text[m.start():m.start() + 40].strip())
    for b in sorted(ledger_banned(ledger) if ledger else ()):
        if re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(b), text):
            errors.append("L1 exposure: %r (from the L0 ledger) appears in the card" % b)
    return errors


# ---------------------------------------------------------------- L0 ledger

def load_ledger(path):
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    data["_dir"] = os.path.dirname(os.path.abspath(path))
    return data


def ledger_dir(ledger, p):
    """원장의 run 폴더 경로. 상대경로면 원장 파일 위치 기준."""
    return p if os.path.isabs(p) else os.path.join(ledger["_dir"], p)


def ledger_banned(ledger):
    """카드 · 출력에 나오면 안 되는 문자열: 디자인 이름, run 경로, run 폴더 이름."""
    banned = {d["name"] for d in ledger.get("designs") or []}
    for ev in ledger.get("evidence") or []:
        for key in ("baseline", "treatment"):
            p = ev.get(key) or ""
            banned.add(p)
            banned.add(os.path.basename(p.rstrip("/")))
    return {b for b in banned if b and len(b) >= 3}


def check_ledger(data, path):
    errors, seen = [], set()
    designs = {d.get("id") for d in data.get("designs") or []}
    data = dict(data, _dir=os.path.dirname(os.path.abspath(path)))
    for i, ev in enumerate(data.get("evidence") or []):
        tag = "evidence[%d] %s" % (i, ev.get("id", "?"))
        if ev.get("id") in seen:
            errors.append("%s: duplicate id" % tag)
        seen.add(ev.get("id"))
        if ev.get("design") not in designs:
            errors.append("%s: design %s is not in designs" % (tag, ev.get("design")))
        if ev.get("setting_at"):
            errors += ["%s: %s" % (tag, e) for e in
                       check_citations({"setting_at": ev["setting_at"]}, ledger_dir(data, ev["treatment"]))]
    return errors


def recheck_rows(front, body, ledger, band):
    """⑦ 재추출 대조: 원장의 run 폴더에서 축 · 결과 · 판정을 다시 계산해 카드 행과 비교한다."""
    import extract  # 같은 tools 폴더
    errors = []
    evs = {e["id"]: e for e in ledger.get("evidence") or []}
    for row in card_rows(body):
        if row["판정"].strip() == "invalid":
            continue
        tag = "recheck %s (%s)" % (row["id"], row["근거"])
        ev = evs.get(row["근거"])
        if not ev:
            errors.append("%s: evidence token not in the L0 ledger" % tag)
            continue
        if ev["design"] != row["디자인"]:
            errors.append("%s: 디자인 %s but ledger says %s" % (tag, row["디자인"], ev["design"]))
        try:
            fresh = extract.make_row(ledger_dir(ledger, ev["baseline"]), ledger_dir(ledger, ev["treatment"]),
                                     front.get("intent") or [], band)
        except (OSError, ValueError, KeyError) as e:
            errors.append("%s: cannot re-extract: %s" % (tag, e))
            continue
        for col, value in fresh.items():
            if not extract.same_value(row[col], value):
                errors.append("%s: %s is %r in the card but %r from the run" % (tag, col, row[col], value))
    return errors


# ---------------------------------------------------------------- metrics

def check_metric_names(metrics):
    known = metric_registry()
    errors = []
    for i, m in enumerate(metrics):
        if isinstance(m, dict) and m.get("name") not in known:
            errors.append("$.metrics[%d]: %r is not in schema/metric_registry.yaml" % (i, m.get("name")))
    return errors


# ---------------------------------------------------------------- brain

CARD_ID_RE = re.compile(r"^DTCO-[0-9]{4}$")
ROW_REF_RE = re.compile(r"^(DTCO-[0-9]{4})#(R-[0-9]{3})$")
INTERVIEW_RE = re.compile(r"^IV-[0-9]{4}$")
MEASURED_MIN_BRIDGE_ROWS = 3
COND_RE = re.compile(r"^\s*([a-z][a-z0-9_]*)\s*(<=|>=|==|!=|<|>)\s*(-?\d+(?:\.\d+)?)\s*$")


def parse_condition(cond):
    """'<metric> <op> <number>' → (metric, op, number) 또는 None."""
    m = COND_RE.match(cond or "")
    return (m.group(1), m.group(2), float(m.group(3))) if m else None


def check_brain_page(front, body):
    errors = []
    pid = front.get("id", "")
    h1 = re.search(r"^#\s+\S", body, re.M)
    if not h1:
        errors.append("body: page needs a '# ' heading")
    ptype = front.get("type")
    links = front.get("links") or []
    if ptype == "card_ref" and not front.get("card"):
        errors.append("card_ref page needs 'card'")
    if ptype in ("verdict", "check") and links:
        errors.append("%s page is a traversal end: it must not have links" % ptype)
    known = metric_registry()
    for i, ln in enumerate(links):
        tag = "links[%d] %s" % (i, ln.get("id", "?"))
        if not ln.get("evidence"):
            errors.append("%s: evidence must have at least one id" % tag)
        for ev in ln.get("evidence") or []:
            if not (ROW_REF_RE.match(ev) or INTERVIEW_RE.match(ev)):
                errors.append("%s: evidence %r must be a card row (DTCO-xxxx#R-xxx) or an interview (IV-xxxx)" % (tag, ev))
        if ln.get("to") == pid:
            errors.append("%s: link points to its own page" % tag)
        if ln.get("type") == "stage_gap" and len(ln.get("stages") or []) != 2:
            errors.append("%s: stage_gap needs stages [before, after]" % tag)
        if ln.get("machine"):
            parsed = parse_condition(ln.get("condition"))
            if not parsed:
                errors.append("%s: machine condition must be '<metric> <op> <number>', got %r" % (tag, ln.get("condition")))
            elif parsed[0] not in known:
                errors.append("%s: metric %r is not in schema/metric_registry.yaml" % (tag, parsed[0]))
    return errors


def load_brain(brain_dir):
    """폴더의 *.md 페이지를 읽는다 → {id: (front, body, path)}"""
    pages = {}
    for name in sorted(os.listdir(brain_dir)):
        if name.endswith(".md"):
            path = os.path.join(brain_dir, name)
            with open(path, encoding="utf-8") as f:
                front, body = split_card(f.read())
            pages[front.get("id")] = (front, body, path)
    return pages


def check_brain_dir(brain_dir, store, schema, schema_path, cards_dir=None):
    errors, link_ids = [], {}
    pages = {}
    for name in sorted(os.listdir(brain_dir)):
        if not name.endswith(".md"):
            continue
        path = os.path.join(brain_dir, name)
        with open(path, encoding="utf-8") as f:
            try:
                front, body = split_card(f.read())
            except ValueError as e:
                errors.append("%s: %s" % (name, e))
                continue
        errs = check_schema(front, schema, store, schema_path)
        errs = errs or check_brain_page(front, body)
        errors += ["%s: %s" % (name, e) for e in errs]
        if front.get("id") and name != front["id"] + ".md":
            errors.append("%s: file name must be <id>.md (id %s)" % (name, front.get("id")))
        if front.get("id") in pages:
            errors.append("%s: duplicate page id %s" % (name, front["id"]))
        pages[front.get("id")] = front
    for pid, front in pages.items():
        for ln in front.get("links") or []:
            lid = ln.get("id")
            if lid in link_ids:
                errors.append("%s: duplicate link id %s (also in %s)" % (pid, lid, link_ids[lid]))
            link_ids[lid] = pid
            to = ln.get("to", "")
            if not CARD_ID_RE.match(to) and to not in pages:
                errors.append("%s: %s points to unknown page %r" % (pid, lid, to))
        for v in front.get("verdicts") or []:
            if v not in pages or pages[v].get("type") not in ("verdict", "check"):
                errors.append("%s: verdicts entry %r is not a verdict/check page" % (pid, v))
    if cards_dir:
        errors += check_brain_evidence(pages, load_card_rows(cards_dir))
    return errors


def load_card_rows(cards_dir):
    """카드 폴더 → {item_id: {row_id: row}}"""
    out = {}
    for name in sorted(os.listdir(cards_dir)):
        if not (name.startswith("DTCO-") and name.endswith(".md")):
            continue
        with open(os.path.join(cards_dir, name), encoding="utf-8") as f:
            front, body = split_card(f.read())
        out[front.get("item_id")] = {r["id"]: r for r in card_rows(body)}
    return out


def check_brain_evidence(pages, cards):
    """근거 검사: ① 실재 (카드 · 행이 있다) ② 자격 (invalid 행은 근거가 아니다)
    ③ measured는 출처 bridge 행 3건 이상이 같은 효과여야 한다 (인터뷰만으로는 measured가 될 수 없다)."""
    errors = []
    for pid, front in pages.items():
        for ln in front.get("links") or []:
            tag = "%s %s" % (pid, ln.get("id"))
            bridge_effects = []
            for ev in ln.get("evidence") or []:
                m = ROW_REF_RE.match(ev)
                if not m:
                    continue
                card, rid = m.groups()
                row = (cards.get(card) or {}).get(rid)
                if card not in cards:
                    errors.append("%s: evidence %s: card %s not found" % (tag, ev, card))
                elif row is None:
                    errors.append("%s: evidence %s: row %s not in card %s" % (tag, ev, rid, card))
                elif row["판정"].strip() == "invalid":
                    errors.append("%s: evidence %s is an invalid row (not evidence)" % (tag, ev))
                elif row["출처"] == "bridge":
                    bridge_effects.append(row["판정"].strip())
            if ln.get("status") == "measured":
                top = max((bridge_effects.count(e) for e in set(bridge_effects)), default=0)
                if top < MEASURED_MIN_BRIDGE_ROWS:
                    errors.append("%s: status measured needs >= %d bridge rows with the same 판정 (has %d)"
                                  % (tag, MEASURED_MIN_BRIDGE_ROWS, top))
    return errors




# ---------------------------------------------------------------- main

def validate(kind, path, root=None, noise=None, ledger=None, recheck=False, cards=None):
    """noise: load_noise_band() 결과 dict 또는 '--noise-band' 문자열. None이면 env에서 읽는다 (card)."""
    store = SchemaStore()
    schema_path = os.path.join(SCHEMA_DIR, SCHEMAS[kind])
    schema = store.load(schema_path)
    if kind == "brain":
        return check_brain_dir(path, store, schema, schema_path, cards)
    with open(path, encoding="utf-8") as f:
        text = f.read()

    if kind == "brain_page":
        try:
            data, body = split_card(text)
        except ValueError as e:
            return [str(e)]
        errors = check_schema(data, schema, store, schema_path)
        return errors or check_brain_page(data, body)

    if kind == "card":
        try:
            data, body = split_card(text)
        except ValueError as e:
            return [str(e)]
        errors = check_schema(data, schema, store, schema_path)
        if errors:
            return errors
        band = None
        try:
            band = noise if isinstance(noise, dict) else load_noise_band(noise)
        except ValueError as e:
            errors.append("판정 재계산 불가: %s" % e)
        errors += check_card_body(data, body, band)
        led = load_ledger(ledger) if isinstance(ledger, str) else ledger
        errors += check_l1_exposure(text, led)
        if recheck:
            if not led:
                errors.append("--recheck needs --ledger")
            elif band is not None:
                errors += recheck_rows(data, body, led, band)
        return errors

    data = yaml.safe_load(text)
    errors = check_schema(data, schema, store, schema_path)
    if kind == "ledger" and isinstance(data, dict) and not errors:
        return check_ledger(data, path)
    if kind == "design_profile" and isinstance(data, dict):
        errors += check_metric_names(data.get("metrics") or [])
    if kind == "flow_profile":
        root = root or data.get("flow_root")
    elif kind == "design_profile":
        root = root or data.get("design_root")
    if any(True for _ in iter_citations(data)):
        errors += check_citations(data, _resolve_root(root, path))
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="flow-bridge validator")
    ap.add_argument("kind", choices=sorted(SCHEMAS))
    ap.add_argument("file")
    ap.add_argument("--root", help="citation 기준 디렉토리 (contract용)")
    ap.add_argument("--noise-band", help="판정 재계산 기준, 예: fmax=0.3,power=0.3,area=0.2 (기본: env policy.noise_band)")
    ap.add_argument("--ledger", help="L0 원장 (card: L1 노출 검사, --recheck)")
    ap.add_argument("--recheck", action="store_true", help="원장의 run 폴더에서 다시 읽어 카드 행과 대조")
    ap.add_argument("--cards", help="brain: 근거 행을 확인할 카드 폴더")
    args = ap.parse_args(argv)
    if not (os.path.isfile(args.file) or (args.kind == "brain" and os.path.isdir(args.file))):
        print("ERROR: file not found: %s" % args.file)
        return 2
    try:
        errors = validate(args.kind, args.file, args.root, args.noise_band, args.ledger, args.recheck, args.cards)
    except (yaml.YAMLError, KeyError, ValueError) as e:
        print("ERROR: %s" % e)
        return 2
    if errors:
        print("FAIL %s (%s): %d issue(s)" % (args.file, args.kind, len(errors)))
        for e in errors:
            print("  - " + e)
        return 1
    print("PASS %s (%s)" % (args.file, args.kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
