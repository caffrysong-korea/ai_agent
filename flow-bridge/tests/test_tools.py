#!/usr/bin/env python3
"""flow-bridge tools 테스트 (가상 예시 기반). 실행: python3 tests/test_tools.py

의존성: PyYAML. tclsh가 있으면 생성된 readback tcl을 실제로 실행하는 테스트도 돈다.
"""
import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
FB_ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(FB_ROOT, "tools"))

import yaml  # noqa: E402
import validate  # noqa: E402
import readback  # noqa: E402
import traverse  # noqa: E402
import export  # noqa: E402
import extract  # noqa: E402

EX = os.path.join(FB_ROOT, "examples")
FIX = os.path.join(HERE, "fixtures")
CARD = os.path.join(EX, "cards", "DTCO-0001_useful_skew.md")
CARD3 = os.path.join(EX, "cards", "DTCO-0003_tall_cell_mix.md")
PLACEMENT = os.path.join(EX, "placement.example.yaml")
LEDGER = os.path.join(EX, "ledger.example.yaml")
NOISE = {"fmax": 0.3, "power": 0.3, "area": 0.3}   # 테스트용 noise band (사내 값은 env policy.noise_band)


def quiet(fn, *a, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = fn(*a, **kw)
    return rc, buf.getvalue()


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fbtest_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


# ---------------------------------------------------------------- validate

class TestValidateExamples(unittest.TestCase):
    """가상 예시는 전부 통과해야 한다."""

    def test_flow_profile(self):
        self.assertEqual(validate.validate("flow_profile", os.path.join(EX, "flow_profile.example.yaml")), [])

    def test_design_profile(self):
        self.assertEqual(validate.validate("design_profile", os.path.join(EX, "design_profile.example.yaml")), [])

    def test_card(self):
        self.assertEqual(validate.validate("card", CARD, noise=NOISE), [])
        self.assertEqual(validate.validate("card", CARD3, noise=NOISE, ledger=LEDGER), [])

    def test_ledger(self):
        self.assertEqual(validate.validate("ledger", LEDGER), [])

    def test_stage2(self):
        root = os.path.join(EX, "synthetic_flow")
        self.assertEqual(validate.validate("stage2", PLACEMENT, root=root), [])


class TestValidateCatchesErrors(TempDirCase):

    def _flow_profile_with(self, old, new):
        with open(os.path.join(EX, "flow_profile.example.yaml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        text = text.replace(old, new, 1).replace(
            "flow_root: examples/synthetic_flow", "flow_root: %s" % os.path.join(EX, "synthetic_flow"))
        return self.write("fp.yaml", text)

    def _card_with(self, old, new):
        with open(CARD, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        return self.write("card.md", text.replace(old, new, 1))

    def test_hallucinated_citation_line(self):
        # useful skew 설정은 settings.tcl:12 에 있다. 13으로 주장하면 거짓 인용.
        path = self._flow_profile_with(
            'line: 12, excerpt: "-usefulSkew true"', 'line: 13, excerpt: "-usefulSkew true"')
        errors = validate.validate("flow_profile", path)
        self.assertTrue(any("excerpt" in e and "not found" in e for e in errors), errors)

    def test_cited_file_missing(self):
        path = self._flow_profile_with("file: stages/03_place.tcl, line: 3", "file: stages/99_nope.tcl, line: 3")
        errors = validate.validate("flow_profile", path)
        self.assertTrue(any("cited file not found" in e for e in errors), errors)

    def test_schema_enum_violation(self):
        path = self._flow_profile_with("ui_mode: legacy", "ui_mode: classic")
        errors = validate.validate("flow_profile", path)
        self.assertTrue(any("ui_mode" in e for e in errors), errors)

    def test_card_section_order(self):
        path = self._card_with("## 해석", "## 해석X")
        errors = validate.validate("card", path, noise=NOISE)
        self.assertTrue(any("sections must be" in e for e in errors), errors)

    def test_card_row_not_sequential(self):
        path = self._card_with("| R-002 |", "| R-005 |")
        errors = validate.validate("card", path, noise=NOISE)
        self.assertTrue(any("id must be R-002" in e for e in errors), errors)

    def test_card_interpretation_cites_unknown_row(self):
        path = self._card_with("(유효 결과 행 1개: R-001)", "(유효 결과 행 1개: R-009)")
        errors = validate.validate("card", path, noise=NOISE)
        self.assertTrue(any("R-009" in e for e in errors), errors)

    def test_card_unknown_frontmatter_field(self):
        path = self._card_with("stage: post_cts\n", "stage: post_cts\nmagic: 1\n")
        errors = validate.validate("card", path, noise=NOISE)
        self.assertTrue(any("unexpected field 'magic'" in e for e in errors), errors)

    def test_card_invalid_row_needs_reason(self):
        path = self._card_with("| confounded: place_global_cong_effort medium→high 동시 변경 |", "|  |")
        errors = validate.validate("card", path, noise=NOISE)
        self.assertTrue(any("needs a reason" in e for e in errors), errors)

    def test_unsupported_schema_keyword_fails_fast(self):
        store = validate.SchemaStore()
        errors = validate.check_schema("x", {"type": "string", "minLength": 3}, store, "inline")
        self.assertTrue(any("unsupported schema keyword" in e for e in errors), errors)


# ---------------------------------------------------------------- readback

class TestReadback(TempDirCase):

    def _gen(self, placement=PLACEMENT, cards=os.path.join(EX, "cards")):
        out = os.path.join(self.tmp, "rb")
        args = argparse.Namespace(
            placement=placement, cards=cards, out=out, variant=None)
        rc, _ = quiet(readback.cmd_gen, args)
        return rc, out

    def _judge(self, out, log):
        result = os.path.join(self.tmp, "result.yaml")
        rc, text = quiet(readback.main, ["judge", "--expect", os.path.join(out, "expect.yaml"),
                                         "--log", log, "--out", result])
        with open(result, encoding="utf-8") as f:
            rows = yaml.safe_load(f)["readback"]
        return rc, {r["stage"]: r["status"] for r in rows}, text

    def test_gen_creates_stage_files(self):
        rc, out = self._gen()
        self.assertEqual(rc, 0)
        for stage in ("post_cts", "route", "post_route"):
            self.assertTrue(os.path.isfile(os.path.join(out, "readback_%s.tcl" % stage)))
        with open(os.path.join(out, "expect.yaml"), encoding="utf-8") as f:
            exp = yaml.safe_load(f)
        self.assertEqual(exp["entries"][0]["key"], "DTCO-0001.1")
        self.assertEqual(exp["entries"][0]["expect"], "true")

    def test_override_detected(self):
        """핵심 케이스: post_cts/route에서는 켜져 있다가 post_route에서 design override로 꺼짐."""
        _, out = self._gen()
        rc, status, _ = self._judge(out, os.path.join(FIX, "run_blkA_override.txt"))
        self.assertEqual(status, {"post_cts": "applied", "route": "applied", "post_route": "overridden"})
        self.assertEqual(rc, 1)

    def test_missing_stage_and_bool_normalization(self):
        _, out = self._gen()
        rc, status, text = self._judge(out, os.path.join(FIX, "run_missing_stage.txt"))
        self.assertEqual(status["post_cts"], "applied")  # "1" == "true"
        self.assertEqual(status["route"], "missing")
        self.assertEqual(status["post_route"], "missing")
        self.assertIn("probably not sourced", text)
        self.assertEqual(rc, 1)

    def test_readback_error_is_not_checkable(self):
        _, out = self._gen()
        rc, status, _ = self._judge(out, os.path.join(FIX, "run_readback_error.txt"))
        self.assertEqual(status["post_route"], "not_checkable")
        self.assertEqual(rc, 0)

    def test_stale_card_version_rejected(self):
        with open(PLACEMENT, encoding="utf-8") as f:
            text = f.read().replace("item_version: 1", "item_version: 2")
        rc, _ = self._gen(placement=self.write("placement_v2.yaml", text))
        self.assertEqual(rc, 2)

    @unittest.skipUnless(shutil.which("tclsh"), "tclsh not available")
    def test_generated_tcl_runs_end_to_end(self):
        """생성된 tcl을 실제 Tcl로 실행 → 로그 → judge 까지 한 번에."""
        _, out = self._gen()
        driver = self.write("drive.tcl", "\n".join([
            "set ::uskew true",
            "proc getOptMode {opt} { return $::uskew }",
            "source %s/readback_post_cts.tcl" % out,
            "source %s/readback_route.tcl" % out,
            "set ::uskew false",
            "source %s/readback_post_route.tcl" % out,
        ]) + "\n")
        log = os.path.join(self.tmp, "run.txt")
        with open(log, "w") as f:
            subprocess.check_call(["tclsh", driver], stdout=f)
        _, status, _ = self._judge(out, log)
        self.assertEqual(status, {"post_cts": "applied", "route": "applied", "post_route": "overridden"})


# ---------------------------------------------------------------- brain / card rules

BRAIN = os.path.join(EX, "brain")
DESIGN = os.path.join(EX, "design_profile.example.yaml")


def page(pid, ptype="concept", links="[]", extra=""):
    return "---\nid: %s\ntype: %s\n%slinks: %s\n---\n# %s\n본문\n" % (pid, ptype, extra, links, pid)


class TestBrainValidate(TempDirCase):

    def test_examples_pass(self):
        self.assertEqual(validate.validate("brain", BRAIN, cards=os.path.join(EX, "cards")), [])

    def test_link_without_evidence(self):
        p = self.write("x.md", page("x", links="\n  - {id: LK-0100, type: shares, to: DTCO-0003, evidence: [], status: hypothesis}"))
        self.assertTrue(any("evidence" in e for e in validate.validate("brain_page", p)))

    def test_inbox_memo_is_not_evidence(self):
        p = self.write("x.md", page("x", links="\n  - {id: LK-0100, type: shares, to: DTCO-0003, evidence: [IN-0001], status: hypothesis}"))
        self.assertTrue(any("IN-0001" in e for e in validate.validate("brain_page", p)))

    def test_machine_condition_unknown_metric(self):
        p = self.write("x.md", page("x", links="\n  - {id: LK-0100, type: hidden_axis, to: DTCO-0003, condition: \"foo_ps > 0\", machine: true, evidence: [IV-0001], status: hypothesis}"))
        self.assertTrue(any("metric_registry" in e for e in validate.validate("brain_page", p)))

    def test_domain_axis_usable_in_condition(self):
        p = self.write("x.md", page("x", links="\n  - {id: LK-0100, type: hidden_axis, to: DTCO-0003, condition: \"macro_area_pct > 30\", machine: true, evidence: [DTCO-0003#R-002], status: hypothesis}"))
        self.assertEqual(validate.validate("brain_page", p), [])

    def test_verdict_page_cannot_link(self):
        p = self.write("x.md", page("x", "verdict", links="\n  - {id: LK-0100, type: shares, to: DTCO-0003, evidence: [IV-0001], status: hypothesis}"))
        self.assertTrue(any("traversal end" in e for e in validate.validate("brain_page", p)))

    def test_dangling_page_reference(self):
        d = os.path.join(self.tmp, "b"); os.mkdir(d)
        with open(os.path.join(d, "x.md"), "w", encoding="utf-8") as fh:
            fh.write(page("x", links="\n  - {id: LK-0100, type: shares, to: nowhere, evidence: [IV-0001], status: hypothesis}"))
        self.assertTrue(any("unknown page" in e for e in validate.validate("brain", d)))

    def _brain_with(self, links):
        d = os.path.join(self.tmp, "b"); os.mkdir(d)
        with open(os.path.join(d, "x.md"), "w", encoding="utf-8") as fh:
            fh.write(page("x", links=links))
        return validate.validate("brain", d, cards=os.path.join(EX, "cards"))

    def test_evidence_row_must_exist(self):
        errors = self._brain_with("\n  - {id: LK-0100, type: shares, to: DTCO-0003, evidence: [DTCO-0003#R-009], status: hypothesis}")
        self.assertTrue(any("R-009 not in card" in e for e in errors), errors)

    def test_invalid_row_is_not_evidence(self):
        errors = self._brain_with("\n  - {id: LK-0100, type: shares, to: DTCO-0001, evidence: [DTCO-0001#R-002], status: hypothesis}")
        self.assertTrue(any("invalid row" in e for e in errors), errors)

    def test_measured_needs_three_bridge_rows(self):
        errors = self._brain_with("\n  - {id: LK-0100, type: shares, to: DTCO-0003, evidence: [DTCO-0003#R-001, DTCO-0003#R-003, DTCO-0003#R-004, IV-0001], status: measured}")
        self.assertTrue(any("bridge rows" in e for e in errors), errors)   # eval 행 3건 + 인터뷰로는 measured가 안 된다


class TestCardRules(TempDirCase):
    """카드 검사 ⑤ 판정 재계산 ⑥ L1 노출 ⑦ 재추출 대조."""

    def card_with(self, src, old, new):
        with open(src, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn(old, text)
        return self.write("c.md", text.replace(old, new, 1))

    def test_columns_follow_registry(self):
        reg = validate.metric_registry()
        axes = [m["card_column"] for m in reg.values() if m.get("card_column")]
        self.assertEqual(len(axes), 9)
        self.assertEqual(validate.AXIS_COLUMNS, axes)

    def test_verdict_recomputed(self):
        # +0.10은 noise band 0.3 안 → same. LLM이 better로 쓰면 반려
        p = self.card_with(CARD3, "| +0.10 | +0.001 | +0.02 | +0.020 | +0.30 | +0.80 | fmax:same |",
                           "| +0.10 | +0.001 | +0.02 | +0.020 | +0.30 | +0.80 | fmax:better |")
        errors = validate.validate("card", p, noise=NOISE)
        self.assertTrue(any("noise band" in e and "same" in e for e in errors), errors)

    def test_power_lower_is_better(self):
        self.assertEqual(validate.effect_of("power", -1.0, NOISE), "better")
        self.assertEqual(validate.effect_of("fmax", -1.0, NOISE), "worse")
        self.assertEqual(validate.effect_of("area", 0.2, NOISE), "same")

    def test_noise_band_required(self):
        errors = validate.validate("card", CARD)     # repo env의 noise band는 TODO(INHOUSE) 문자열
        self.assertTrue(any("판정 재계산 불가" in e for e in errors), errors)

    def test_verdict_must_follow_intent(self):
        p = self.card_with(CARD3, "intent: [fmax]", "intent: [fmax, power]")
        self.assertTrue(any("intent metrics" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_design_name_rejected(self):
        p = self.card_with(CARD3, "| eval | D-03 |", "| eval | blkC |")
        self.assertTrue(any("token D-xx" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_run_path_rejected(self):
        p = self.card_with(CARD3, "| EV-7f3a |", "| blkC_base → blkC_tall_on |")
        self.assertTrue(any("token EV-xxxx" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_absolute_path_rejected(self):
        p = self.card_with(CARD3, "- 근거: EV-7f3a 외 3쌍", "- 근거: /proj/ref/runs/blkC_base 외 3쌍")
        self.assertTrue(any("absolute path" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_ledger_name_leak_rejected(self):
        p = self.card_with(CARD3, "macro% 18~25 블록.", "macro% 18~25 블록 (blkD 포함).")
        errors = validate.validate("card", p, noise=NOISE, ledger=LEDGER)
        self.assertTrue(any("'blkD'" in e for e in errors), errors)

    def test_recheck_passes_on_example(self):
        self.assertEqual(validate.validate("card", CARD, noise=NOISE, ledger=LEDGER, recheck=True), [])

    def test_recheck_catches_copied_number(self):
        p = self.card_with(CARD, "| +2.05 | +0.012 |", "| +2.50 | +0.012 |")
        ledger = validate.load_ledger(LEDGER)
        errors = validate.validate("card", p, noise=NOISE, ledger=ledger, recheck=True)
        self.assertTrue(any("fmax%" in e and "from the run" in e for e in errors), errors)

    def test_recheck_catches_axis(self):
        p = self.card_with(CARD, "| on | 850 | 12 |", "| on | 950 | 12 |")
        ledger = validate.load_ledger(LEDGER)
        errors = validate.validate("card", p, noise=NOISE, ledger=ledger, recheck=True)
        self.assertTrue(any("규모K" in e for e in errors), errors)

    def test_extract_row_matches_card(self):
        row = extract.make_row(os.path.join(EX, "synthetic_runs", "blkA_base"),
                               os.path.join(EX, "synthetic_runs", "blkA_uskew_on"), ["fmax"], NOISE)
        self.assertEqual((row["fmax%"], row["WNS"], row["TNS"], row["판정"]), ("+2.05", "+0.012", "+0.90", "fmax:better"))
        self.assertEqual(row["규모K"], "850")

    def test_card_measure_stage_required(self):
        p = self.card_with(CARD, "| 3.6 | post_route | +2.05", "| 3.6 | lib | +2.05")
        self.assertTrue(any("측정" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_card_has_no_relation_field(self):
        p = self.card_with(CARD, "stage: post_cts\n", "stage: post_cts\nconflicts_with: []\n")
        self.assertTrue(any("conflicts_with" in e for e in validate.validate("card", p, noise=NOISE)))

    def test_position_required(self):
        p = self.card_with(CARD, "    position: before_main\n", "")
        self.assertTrue(any("position" in e for e in validate.validate("card", p, noise=NOISE)))


class TestTraverse(TempDirCase):
    """docs/brain-traversal.md의 테스트 케이스."""

    def brain(self, *extra):
        d = os.path.join(self.tmp, "brain")
        shutil.copytree(BRAIN, d)
        for pid, text in extra:
            with open(os.path.join(d, pid + ".md"), "w", encoding="utf-8") as fh:
                fh.write(text)
        return traverse.load_pages(d)

    def design(self, **metrics):
        return {"metrics": [{"name": k, "value": v} for k, v in metrics.items()]}

    def test_example_chain_reaches_verdict(self):
        tr = traverse.traverse("DTCO-0003", self.brain(), self.design(mac_boundary_deficit_ps=80))
        nodes = {v["node"] for v in tr["visited"]}
        self.assertIn("sram-port-skew", nodes)                  # 2 hop: 이웃 R2R slack → SRAM 포트 skew
        self.assertIn("mem-ccd-off-ab", {t["page"] for t in tr["terminals"]})
        self.assertTrue(tr["hypothesis_only"])                  # R6: 전부 가설 링크

    def test_condition_false_not_followed(self):
        tr = traverse.traverse("DTCO-0003", self.brain(), self.design(mac_boundary_deficit_ps=0))
        nodes = {v["node"] for v in tr["visited"]}
        self.assertNotIn("mac-boundary-deficit", nodes)
        self.assertNotIn("sram-port-skew", nodes)
        self.assertTrue(any("condition false" in s["reason"] for s in tr["stopped"]))

    def test_missing_metric_is_unresolved(self):
        tr = traverse.traverse("DTCO-0003", self.brain(), self.design())
        self.assertTrue(any(u["link"] == "LK-0001" for u in tr["unresolved"]))
        self.assertNotIn("mac-boundary-deficit", {v["node"] for v in tr["visited"]})

    def test_hub_not_expanded(self):
        hub_links = "".join("\n  - {id: LK-%04d, type: shares, to: DTCO-%04d, evidence: [IV-0001], status: hypothesis}" % (200 + i, 100 + i) for i in range(9))
        hub_links += "\n  - {id: LK-0300, type: shares, to: DTCO-0003, evidence: [IV-0001], status: hypothesis}"
        pages = self.brain(("ccd", page("ccd", links=hub_links)))
        tr = traverse.traverse("DTCO-0003", pages, self.design(mac_boundary_deficit_ps=80))
        self.assertIn("ccd", {v["node"] for v in tr["visited"]})
        self.assertTrue(any(s.get("at") == "ccd" and "hub" in s["reason"] for s in tr["stopped"]))
        self.assertNotIn("DTCO-0100", {v["node"] for v in tr["visited"]})

    def test_max_depth(self):
        pages = self.brain(
            ("far1", page("far1", links="\n  - {id: LK-0400, type: shares, to: sram-port-skew, evidence: [IV-0001], status: hypothesis}")),
            ("far2", page("far2", links="\n  - {id: LK-0401, type: shares, to: far1, evidence: [IV-0001], status: hypothesis}")))
        tr = traverse.traverse("DTCO-0003", pages, self.design(mac_boundary_deficit_ps=80), max_depth=3)
        nodes = {v["node"] for v in tr["visited"]}
        self.assertIn("far1", nodes)
        self.assertNotIn("far2", nodes)
        self.assertTrue(any("max_depth" in s["reason"] for s in tr["stopped"]))

    def test_evidence_counted_once(self):
        tr = traverse.traverse("DTCO-0003", self.brain(), self.design(mac_boundary_deficit_ps=80))
        self.assertEqual(tr["evidence_rows"], ["DTCO-0003#R-001", "DTCO-0003#R-002"])



class TestExport(TempDirCase):

    def export(self, path=CARD3, **kw):
        kw.setdefault("noise", NOISE)
        kw.setdefault("ledger", LEDGER)
        return export.export_card(path, "1.0", **kw)

    def test_exports_computed_fields(self):
        out, problems = self.export()
        self.assertEqual(problems, [])
        # R-001~R-004가 대상 (R-005는 default 아님). better 3 · same 1 → 0.75 < 0.8 → mixed, n 4 → low
        self.assertEqual((out["verdict"], out["tier"], out["n"]), ("mixed", "low", 4))
        self.assertEqual(out["same_direction"], {"fmax": 0.75})
        self.assertNotIn("pdk_rev", out)
        self.assertNotIn("brain", out)

    def test_result_lines_not_averaged(self):
        out, _ = self.export()
        lines = {(l["metric"], l["effect"]): l for l in out["result"]}
        self.assertEqual(lines[("fmax", "better")]["range_pct"], "+1.2–+1.8")
        self.assertEqual(lines[("fmax", "better")]["n"], 3)
        self.assertEqual(lines[("fmax", "same")]["domain"]["macro_area_pct"], "42")
        self.assertEqual(lines[("fmax", "better")]["domain"]["macro_area_pct"], "18–25")
        self.assertEqual(out["other_values"], [{"value": "ratio=10%", "n": 1}])
        self.assertEqual(out["side_effects"]["area_pct"], "+0.7–+0.9")

    def test_hidden_has_no_numbers(self):
        p = self.write("c.md", open(CARD3, encoding="utf-8").read().replace("| 1.0 | invs 23.1 | ratio=20% | 1500", "| 0.9 | invs 23.1 | ratio=20% | 1500", 1)
                       .replace("| 1.0 | invs 23.1 | ratio=20% | 1100", "| 0.9 | invs 23.1 | ratio=20% | 1100", 1))
        out, problems = self.export(p)
        self.assertEqual(problems, [])
        self.assertEqual(out["tier"], "hidden")     # 다른 PDK 행 2개 제외 → n 2
        for key in ("result", "side_effects", "other_values"):
            self.assertNotIn(key, out)

    def test_pdk_compat_counts_rows(self):
        p = self.write("c.md", open(CARD3, encoding="utf-8").read().replace("| 1.0 | invs 23.1 | ratio=20% | 1500", "| 0.9 | invs 23.1 | ratio=20% | 1500", 1))
        out, _ = export.export_card(p, "1.0", compat=["0.9"], noise=NOISE, ledger=LEDGER)
        self.assertEqual(out["n"], 4)

    def test_seed_repeat_counted_once(self):
        text = open(CARD3, encoding="utf-8").read()
        dup = "| R-006 | 2026-11-23 | 1 | eval | D-05 | 1.0 | invs 23.1 | ratio=20% | 1500 | 12 | 6 | 1.6 | 22 | 11 | 88 | 0.55 | 3.7 | post_route | +1.25 | +0.008 | +0.30 | 0.000 | +0.30 | +0.70 | fmax:better | EV-d001 | seed 반복 |\n"
        text = text.replace("| default 아님 (값 비교용) |\n", "| default 아님 (값 비교용) |\n" + dup, 1)   # R-003과 같은 디자인 · 같은 조건
        out, problems = export.export_card(self.write("c.md", text), "1.0", noise=NOISE)
        self.assertEqual(problems, [])
        self.assertEqual(out["n"], 4)

    def test_no_internal_names_leak(self):
        out, _ = self.export()
        text = str(out)
        for banned in ("blkC", "blkS", "_base", "D-0", "EV-", "inbox"):
            self.assertNotIn(banned, text)

    def test_draft_card_blocked(self):
        out, problems = self.export(CARD)
        self.assertIsNone(out)
        self.assertTrue(any("approved" in p for p in problems))

    def test_ref_dependency_blocked(self):
        p = self.write("c.md", open(CARD3, encoding="utf-8").read().replace("requires: []", "requires: [ref_proc]", 1))
        out, problems = self.export(p)
        self.assertIsNone(out)
        self.assertTrue(any("REF-only" in p for p in problems))

    def test_forbidden_pattern_in_settings_blocked(self):
        p = self.write("c.md", open(CARD3, encoding="utf-8").read().replace(
            'set: "<tall cell 혼합 허용 설정 (가상)>"', 'set: "source /proj/ref/blkC_setup.tcl"', 1))
        out, problems = self.export(p)
        self.assertIsNone(out)
        self.assertTrue(problems)

    def test_match_design_inside_better_line(self):
        out, problems = export.match_design(CARD3, DESIGN, "1.0", noise=NOISE)
        self.assertEqual(problems, [])
        lines = {l["effect"]: l for l in out["lines"]}
        self.assertTrue(lines["better"]["inside"])
        self.assertFalse(lines["same"]["inside"])
        self.assertIn("macro_area_pct", lines["same"]["outside_axes"])

    def test_queue_lists_mixed(self):
        rc, text = quiet(export.main, ["queue", os.path.join(EX, "cards"), "--pdk", "1.0", "--noise-band", "fmax=0.3,power=0.3,area=0.3"])
        self.assertEqual(rc, 0)
        self.assertIn("DTCO-0003", text)
        self.assertNotIn("DTCO-0001", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
