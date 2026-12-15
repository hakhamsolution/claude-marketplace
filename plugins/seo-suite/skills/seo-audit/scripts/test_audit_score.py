#!/usr/bin/env python3
"""audit_score.py 테스트 (표준 라이브러리 unittest, 네트워크 없음).

실행: python3 -m unittest discover -s <이 폴더> -p 'test_*.py' -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit_rules as R  # noqa: E402
import audit_score as A  # noqa: E402
import parse as P  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
REFS = os.path.join(HERE, "..", "references")
CL = A.load_checklist(A.DEFAULT_CHECKLIST)
ITEMS = {it.id: it for it in CL.items}


def fixture_json(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def fixture_summary():
    with open(os.path.join(FIX, "summary_pass.txt"), encoding="utf-8") as f:
        return A.parse_summary(f.read())


def make_ctx(main=None, subs=None, summary=None, industry="병원"):
    main = main if main is not None else fixture_json("main_pass.json")
    if subs is None:
        subs = [("하위%d" % i, fixture_json("sub_%d.json" % i)) for i in (1, 2, 3)]
    return R.Ctx(main, subs, summary if summary is not None else fixture_summary(), industry)


def verdict(item_id, ctx):
    return R.judge_item(ITEMS[item_id], ctx)["verdict"]


def with_main(**patch):
    main = fixture_json("main_pass.json")
    main.update(patch)
    return make_ctx(main=main)


def with_summary(**patch):
    s = fixture_summary()
    s.update(patch)
    return make_ctx(summary=s)


def with_redirects(*specs):
    """specs: (variant, status, final, final_code) 4개."""
    rows = [{"variant": v, "status": st, "location": "", "final": fin, "final_code": code} for v, st, fin, code in specs]
    return with_summary(redirects=rows)


GOOD_REDIRECTS = (("http://example.test/", "301", "https://example.test/", "200"),
                  ("https://example.test/", "200", "https://example.test/", "200"),
                  ("http://www.example.test/", "301", "https://example.test/", "200"),
                  ("https://www.example.test/", "301", "https://example.test/", "200"))


def redirects_with(index, **change):
    rows = [list(r) for r in GOOD_REDIRECTS]
    for k, v in change.items():
        rows[index][("variant", "status", "final", "final_code").index(k)] = v
    return with_redirects(*[tuple(r) for r in rows])


def run_cli(*args):
    cmd = [sys.executable, "-B", os.path.join(HERE, "audit_score.py")] + list(args)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return p.returncode, p.stdout, p.stderr


BASE_ARGS = ("--parse", os.path.join(FIX, "main_pass.json"), "--summary", os.path.join(FIX, "summary_pass.txt"),
             "--sub", os.path.join(FIX, "sub_1.json"), os.path.join(FIX, "sub_2.json"), os.path.join(FIX, "sub_3.json"),
             "--industry", "병원")


class ChecklistParseTest(unittest.TestCase):
    def test_42_items_unique(self):
        ids = [it.id for it in CL.items]
        self.assertEqual(len(ids), 42)
        self.assertEqual(len(set(ids)), 42)

    def test_area_totals(self):
        sums = {}
        for it in CL.items:
            if it.area != "S":
                sums[it.area] = sums.get(it.area, 0) + it.weight
        expected = {"T": 35, "O": 23, "C": 18, "P": 9, "A": 13, "L": 10}
        self.assertEqual(sums, expected)
        self.assertEqual(CL.totals, expected)
        self.assertTrue(all(it.weight < 0 for it in CL.items if it.area == "S"))

    def test_critical_set_partials_caps_bands(self):
        self.assertEqual({it.id for it in CL.items if it.severity == "치명"},
                         {"T-01", "T-02", "O-01", "C-01", "S-01", "S-04"})
        self.assertEqual({it.id: it.partial for it in CL.items if it.partial}, {"T-08": 1, "C-03": 2, "A-01": 2})
        self.assertEqual(CL.caps, [(1, 60), (3, 45)])
        self.assertEqual([(lo, hi) for lo, hi, _ in CL.bands], [(0, 39), (40, 54), (55, 69), (70, 84), (85, 100)])

    def _broken(self, old, new):
        with open(A.DEFAULT_CHECKLIST, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        tmp.write(text.replace(old, new, 1))
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def test_weight_change_is_error(self):
        path = self._broken("**T-01 도메인 통합 리다이렉트** [치명] (5점)", "**T-01 도메인 통합 리다이렉트** [치명] (6점)")
        with self.assertRaises(A.InputError):
            A.load_checklist(path)
        code, _, err = run_cli(*(BASE_ARGS + ("--checklist", path)))
        self.assertEqual(code, 2)
        self.assertIn("영역 T", err)

    def test_missing_item_is_error(self):
        path = self._broken("**O-08 ", "**O-08X ")
        code, _, err = run_cli(*(BASE_ARGS + ("--checklist", path)))
        self.assertEqual(code, 2)
        self.assertIn("항목 수 41개", err)


class RulesTableTest(unittest.TestCase):
    def test_rule_ids_equal_checklist_ids(self):
        self.assertEqual(set(R.RULES), set(ITEMS))

    def test_modes_and_keys(self):
        modes = {}
        for rid, rule in sorted(R.RULES.items()):
            self.assertIn(rule.mode, ("auto", "semi", "manual"), rid)
            self.assertTrue(rule.cond.strip(), rid)
            for key in rule.keys:
                self.assertRegex(key, r"^(main|sub|summary)\.\w+$", rid)
            modes.setdefault(rule.mode, []).append(rid)
        sys.stderr.write("\n[모드별 개수] " + "; ".join(
            "%s %d개: %s" % (m, len(modes[m]), " ".join(modes[m])) for m in ("auto", "semi", "manual")) + "\n")
        self.assertEqual(sum(len(v) for v in modes.values()), 42)

    def test_industry_table_matches_aeo_geo(self):
        with open(os.path.join(REFS, "aeo-geo.md"), encoding="utf-8") as f:
            text = f.read()
        section = text.split("A-01 판정표", 1)[1].split("\n## ", 1)[0]
        rows = {}
        for line in section.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and not cells[0].startswith("---") and cells[0] != "업종":
                rows[cells[0]] = cells[1]
        self.assertEqual(rows, {k: v["cell"] for k, v in R.INDUSTRY_TABLE.items()})

    def test_md_header_matches_report_template(self):
        with open(os.path.join(REFS, "report-template.md"), encoding="utf-8") as f:
            self.assertIn("| ID | 항목 | 판정 | 측정값 요약 |", f.read())


class AutoRuleTest(unittest.TestCase):
    """auto 규칙마다 PASS·FAIL과 경계."""

    def test_t01(self):
        self.assertEqual(verdict("T-01", make_ctx()), "PASS")
        self.assertEqual(verdict("T-01", redirects_with(0, status="302")), "FAIL")
        self.assertEqual(verdict("T-01", redirects_with(3, status="200", final="https://www.example.test/")), "FAIL")
        self.assertEqual(verdict("T-01", redirects_with(2, final="https://other.example.test/")), "FAIL")
        self.assertEqual(verdict("T-01", redirects_with(0, status="307")), "UNSET")

    def test_t03(self):
        for st, loc, want in (("404", "", "PASS"), ("410", "", "PASS"), ("200", "", "FAIL"),
                              ("301", "location: https://example.test/", "FAIL"), ("302", "location: /", "FAIL"),
                              ("301", "location: https://example.test/notice/", "UNSET")):
            self.assertEqual(verdict("T-03", with_summary(notfound_status=st, notfound_location=loc)), want, (st, loc))

    def test_t08(self):
        self.assertEqual(verdict("T-08", make_ctx()), "PASS")
        self.assertEqual(verdict("T-08", with_summary(hsts="없음")), "PARTIAL")
        http_only = [(v, st, "http://example.test/", "200") for v, st, _, _ in GOOD_REDIRECTS]
        self.assertEqual(verdict("T-08", with_redirects(*http_only)), "FAIL")
        mixed = redirects_with(0, status="200", final="http://example.test/")
        self.assertEqual(verdict("T-08", mixed), "FAIL")
        mixed.summary["hsts"] = "없음"
        self.assertEqual(verdict("T-08", mixed), "UNSET")

    def test_t11(self):
        for raw, want in (("", "PASS"), ("index, follow", "PASS"), ("noindex, follow", "FAIL"), ("none", "FAIL"),
                          ("index, nofollow", "UNSET")):
            self.assertEqual(verdict("T-11", with_main(meta_robots=raw)), want, raw)

    @staticmethod
    def _subs_robots(*values):
        return [("하위%d" % i, dict(fixture_json("sub_1.json"), meta_robots=v)) for i, v in enumerate(values, 1)]

    def test_t11_sampled_subpage_noindex_is_not_pass(self):
        # 체크리스트 FAIL 조건은 "공개 페이지에 noindex"다. 하위 페이지가 noindex인데 메인만 보고 PASS를 내면 안 된다.
        for raw in ("noindex", "noindex, follow", "NONE", "index, nofollow"):
            r = R.judge_item(ITEMS["T-11"], make_ctx(subs=self._subs_robots("", raw, "")))
            self.assertEqual(r["verdict"], "UNSET", raw)
            self.assertIn("하위2", r["todo"][0], raw)  # 어느 페이지인지 남긴다

    def test_t11_main_noindex_fails_even_with_subpages(self):
        ctx = with_main(meta_robots="noindex")
        ctx.subs = self._subs_robots("noindex", "")
        self.assertEqual(verdict("T-11", ctx), "FAIL")

    def test_t11_pass_needs_every_page_indexable(self):
        subs = self._subs_robots("", "index, follow", "max-snippet:-1, max-image-preview:large")
        self.assertEqual(verdict("T-11", make_ctx(subs=subs)), "PASS")

    def test_t11_without_subpages_cannot_pass(self):
        r = R.judge_item(ITEMS["T-11"], make_ctx(subs=[]))
        self.assertEqual(r["verdict"], "UNSET")
        self.assertIn("하위 페이지", r["todo"][0])
        ctx = with_main(meta_robots="noindex")
        ctx.subs = []
        self.assertEqual(verdict("T-11", ctx), "FAIL")  # 메인이 noindex면 하위 없이도 확정

    def test_t11_missing_subpage_measurement(self):
        sub = fixture_json("sub_1.json")
        del sub["meta_robots"]
        r = R.judge_item(ITEMS["T-11"], make_ctx(subs=[("하위", sub)]))
        self.assertEqual((r["verdict"], r["todo"]), ("UNSET", ["측정값 없음: sub.meta_robots"]))

    def test_o05_comma_boundary(self):
        for kw, want in (("", "PASS"), ("a,b,c,d,e", "PASS"), ("a,b,c,d,e,f", "UNSET"), ("a,b,c,d,e,f,g", "FAIL")):
            ctx = with_main(meta_keywords=kw, meta_keywords_comma_count=kw.count(","))
            self.assertEqual(verdict("O-05", ctx), want, kw)

    def test_o07_ratio_boundary(self):
        for ok, want in ((8, "PASS"), (7, "FAIL"), (5, "FAIL"), (4, "FAIL")):
            r = R.judge_item(ITEMS["O-07"], with_main(img_total=10, img_meaningful_alt=ok))
            self.assertEqual(r["verdict"], want, ok)
        self.assertIn("50~80%", R.judge_item(ITEMS["O-07"], with_main(img_total=10, img_meaningful_alt=5))["reason"])
        self.assertIn("50% 미만", R.judge_item(ITEMS["O-07"], with_main(img_total=10, img_meaningful_alt=4))["reason"])
        self.assertEqual(verdict("O-07", with_main(img_total=0, img_meaningful_alt=0)), "UNSET")

    def test_o08(self):
        for lang, want in (("ko", "PASS"), ("ko-KR", "PASS"), ("", "FAIL"), ("en", "UNSET")):
            self.assertEqual(verdict("O-08", with_main(lang=lang)), want, lang)

    def test_c03_boundaries(self):
        self.assertEqual(verdict("C-03", make_ctx()), "PASS")  # sub_3 = 2,000자 경계
        self.assertEqual(verdict("C-03", with_main(text_length=2999)), "FAIL")
        self.assertEqual(verdict("C-03", with_main(text_length=3000)), "PASS")
        short = [("하위", {"text_length": 1999})]
        self.assertEqual(verdict("C-03", make_ctx(subs=short)), "PARTIAL")
        mixed = [("하위1", {"text_length": 2500}), ("하위2", {"text_length": 1999})]
        self.assertEqual(verdict("C-03", make_ctx(subs=mixed)), "UNSET")
        self.assertEqual(verdict("C-03", make_ctx(subs=[])), "UNSET")

    def test_p02_is_never_decided_from_main_html_header(self):
        # checklist P-02: PASS = "정적 콘텐츠에 캐시 허용", FAIL = "no-store, no-cache 전면 적용". collect.sh는 cache_control을
        # 메인 HTML 응답에서만 얻고 정적 자원(CSS·JS·이미지) 헤더는 수집하지 않는다. HTML만 동적이고 정적 자원은 캐시되는 사이트가
        # 흔해서, 메인 헤더로 PASS·FAIL을 내면 어느 쪽이든 틀릴 수 있다.
        self.assertEqual(R.RULES["P-02"].mode, "manual")
        for raw in ("cache-control: public, max-age=600", "cache-control: no-store, no-cache", "cache-control: no-cache, no-store, must-revalidate",
                    "cache-control: max-age=0", "cache-control: s-maxage=3600", "없음", ""):
            r = R.judge_item(ITEMS["P-02"], with_summary(cache_control=raw))
            self.assertEqual(r["verdict"], "UNSET", raw)
            self.assertIn("정적 자원", r["todo"][0], raw)
            self.assertTrue(any("메인 HTML" in t and (raw or "없음") in t for t in r["todo"]), (raw, r["todo"]))  # 수집된 값을 남긴다
            self.assertEqual(r["measured"]["summary.cache_control"], raw)
        r = R.judge_item(ITEMS["P-02"], redirects_with(1, status="301"))  # BASE/가 리다이렉트면 그 값이 메인 것인지도 불확실
        self.assertEqual(r["verdict"], "UNSET")
        self.assertTrue(any("리다이렉트" in t for t in r["todo"]), r["todo"])

    def test_p03_boundaries(self):
        kb = 1024
        for gz, raw, files, want in ((100 * kb, 85000, 30, "PASS"), (100 * kb + 1, 85000, 30, "UNSET"),
                                     (100 * kb, 85000, 31, "UNSET"), (150 * kb, 85000, 12, "UNSET"),
                                     (150 * kb + 1, 200000, 12, "FAIL"), (21000, 300 * kb + 1, 12, "FAIL")):
            ctx = make_ctx(main=dict(fixture_json("main_pass.json"), css_files=files, js_files=0))
            ctx.summary.update(gzip_transfer_bytes=gz, main_size_bytes=raw)
            self.assertEqual(verdict("P-03", ctx), want, (gz, raw, files))

    def _p03(self, gz, raw, **main_patch):
        ctx = make_ctx(main=dict(fixture_json("main_pass.json"), **main_patch))
        ctx.summary.update(gzip_transfer_bytes=gz, main_size_bytes=raw)
        return R.judge_item(ITEMS["P-03"], ctx)

    def test_p03_zero_measurement_never_passes(self):
        # collect.sh는 압축 전송 요청이 본문을 받기 전에 실패하면 gzip_transfer_bytes=0을, 메인 수집이 실패하면
        # size_bytes=0을 쓴다. 0을 "100KB 이하"로 읽어 PASS(2점)를 주면 안 된다. PASS는 실측값이 있을 때만.
        for gz, raw in ((0, 85000), (21000, 0), (0, 0)):
            r = self._p03(gz, raw)
            self.assertEqual(r["verdict"], "UNSET", (gz, raw))
            self.assertIn("측정 실패", r["todo"][0], (gz, raw))
        self.assertEqual(self._p03(21000, 85000)["verdict"], "PASS")

    def test_p03_fail_needs_no_transfer_measurement(self):
        # FAIL 조건은 값 하나로 확정된다. 다른 쪽이 측정 실패(0)여도 FAIL은 그대로다 — 측정 실패는 PASS만 막는다.
        self.assertEqual(self._p03(0, 300 * 1024 + 1)["verdict"], "FAIL")
        self.assertEqual(self._p03(150 * 1024 + 1, 0)["verdict"], "FAIL")

    def test_p04(self):
        self.assertEqual(verdict("P-04", make_ctx()), "PASS")
        self.assertEqual(verdict("P-04", with_summary(gzip_transfer_bytes=85000)), "FAIL")
        self.assertEqual(verdict("P-04", with_summary(http_version="1.1")), "FAIL")
        self.assertEqual(verdict("P-04", with_summary(gzip_transfer_bytes=0)), "UNSET")

    def test_p04_zero_original_size_is_measurement_failure(self):
        # 원본 크기 0(메인 수집 실패)을 "전송 ≥ 원본 → 압축 미작동"으로 읽어 FAIL을 내면 안 된다. gzip=0과 같은 측정 실패다.
        self.assertEqual(verdict("P-04", with_summary(main_size_bytes=0)), "UNSET")

    def test_p05(self):
        self.assertEqual(verdict("P-05", make_ctx()), "PASS")
        vp = "width=device-width, user-scalable=no"
        self.assertEqual(verdict("P-05", with_main(viewport=vp, viewport_blocks_zoom=True)), "FAIL")
        self.assertEqual(verdict("P-05", with_main(viewport="", viewport_blocks_zoom=False)), "UNSET")

    def test_a01(self):
        self.assertEqual(verdict("A-01", make_ctx()), "PASS")
        self.assertEqual(verdict("A-01", with_main(jsonld_block_count=0, jsonld_types=[])), "FAIL")
        self.assertEqual(verdict("A-01", with_main(jsonld_types=["['Hospital', 'FAQPage']"])), "PASS")
        org = with_main(jsonld_types=["Organization", "WebSite"])
        self.assertEqual(verdict("A-01", org), "PARTIAL")
        org.industry, org.row = "커머스/플랫폼", R.INDUSTRY_TABLE["커머스/플랫폼"]
        self.assertEqual(verdict("A-01", org), "PASS")
        self.assertEqual(verdict("A-01", with_main(jsonld_types=["LocalBusiness", "Organization"])), "UNSET")
        dentist = make_ctx(main=dict(fixture_json("main_pass.json"), jsonld_types=["Dentist"]), industry="치과")
        self.assertEqual(verdict("A-01", dentist), "UNSET")  # 'LocalBusiness 정보' 확인이 남음
        self.assertEqual(verdict("A-01", make_ctx(industry=None)), "UNSET")

    def test_a05(self):
        for st, want in (("200", "PASS"), ("404", "FAIL"), ("410", "FAIL"), ("000", "UNSET"), ("301", "UNSET"),
                         ("403", "UNSET"), ("429", "UNSET"), ("500", "UNSET")):  # "없음" FAIL은 404·410으로 확인됐을 때만
            self.assertEqual(verdict("A-05", with_summary(llms_status=st)), want, st)

    def test_a05_soft_404_site_cannot_confirm_llms_txt(self):
        # 없는 URL도 200을 돌려주는 사이트(T-03 FAIL ①)에서는 llms.txt가 200이어도 파일이 있다는 증거가 못 된다.
        r = R.judge_item(ITEMS["A-05"], with_summary(llms_status="200", notfound_status="200"))
        self.assertEqual(r["verdict"], "UNSET")
        self.assertIn("soft-404", r["todo"][0])
        self.assertEqual(verdict("A-05", with_summary(llms_status="200", notfound_status="404")), "PASS")
        self.assertEqual(verdict("A-05", with_summary(llms_status="404", notfound_status="200")), "FAIL")


class SemiManualTest(unittest.TestCase):
    def test_semi_fail_conditions(self):
        cases = (("T-02", make_ctx(subs=[("하위", dict(fixture_json("sub_1.json"), canonical=""))])),
                 ("T-02", make_ctx(subs=[("하위", dict(fixture_json("sub_1.json"), canonical="https://example.test/"))])),
                 ("T-04", with_summary(sitemap_loc_count=0, sitemap_status="404")),
                 ("T-04", with_summary(sitemap_loc_count=0, sitemap_status="410")),
                 ("T-05", with_summary(robots_bytes=512001)),
                 ("T-06", with_summary(m_https="000", m_http="200")),
                 ("T-06", with_summary(m_https="200", m_http="301")),
                 ("O-02", with_main(meta_description="", meta_description_length=0)),
                 ("O-03", with_main(h1_count=2)),
                 ("O-03", with_main(h1_is_text=False)),
                 ("O-04", with_main(h2_count=0)),
                 ("O-06", with_main(og_image="")),
                 ("C-01", with_main(onepage_suspect=True)),
                 ("P-01", with_main(webp_references=0, img_lazy=3)))
        for rid, ctx in cases:
            self.assertEqual(verdict(rid, ctx), "FAIL", rid)

    def test_p01_avif_counts_like_webp(self):
        # 체크리스트 P-01 PASS: "WebP(또는 AVIF) 사용". AVIF만 쓰는 페이지를 webp=0으로 FAIL 처리하면 안 된다.
        r = R.judge_item(ITEMS["P-01"], with_main(webp_references=0, avif_references=4, img_lazy=8))
        self.assertEqual((r["verdict"], r["severity"]), ("UNSET", "심각"))  # 200KB 조건만 사람이 본다
        self.assertEqual(verdict("P-01", with_main(webp_references=3, avif_references=0, img_lazy=8)), "UNSET")

    def test_p01_fail_levels(self):
        cases = ((dict(webp_references=0, avif_references=0, img_lazy=0), "심각"),
                 (dict(webp_references=0, avif_references=0, img_lazy=5), "주의"),
                 (dict(webp_references=0, avif_references=2, img_lazy=0), "주의"),
                 (dict(webp_references=6, avif_references=0, img_lazy=0), "주의"))
        for patch, severity in cases:
            r = R.judge_item(ITEMS["P-01"], with_main(**patch))
            self.assertEqual((r["verdict"], r["severity"]), ("FAIL", severity), patch)

    def test_p01_missing_avif_measurement_is_unset(self):
        main = fixture_json("main_pass.json")
        del main["avif_references"]
        r = R.judge_item(ITEMS["P-01"], make_ctx(main=main))
        self.assertEqual((r["verdict"], r["todo"]), ("UNSET", ["측정값 없음: main.avif_references"]))

    def test_t04_missing_sitemap_fails_only_on_404_or_410(self):
        # checklist FAIL ①은 "없음/404". collect.sh는 -L 없이 요청하고 차단·요청 실패·gz 파일도 <loc> 0개로 센다.
        for st in ("403", "429", "503", "301", "302", "200", "000", ""):
            r = R.judge_item(ITEMS["T-04"], with_summary(sitemap_loc_count=0, sitemap_status=st, sitemap_retry_status=""))
            self.assertEqual(r["verdict"], "UNSET", st)
            self.assertIn("요청 실패" if st == "000" else "확정할 수 없음", r["todo"][0], st)
        r = R.judge_item(ITEMS["T-04"], with_summary(sitemap_loc_count=0, sitemap_status="200", sitemap_retry_status=""))
        self.assertIn("status=200", r["todo"][0])
        self.assertEqual(verdict("T-04", with_summary(sitemap_loc_count=0, sitemap_status="404", sitemap_retry_status="404")), "FAIL")

    def test_t04_empty_child_sitemap_is_not_confirmed(self):
        # 하위 사이트맵 <loc> 0개는 요청 실패·시간 초과·gz 압축 파일에서도 0으로 기록된다(collect.sh) → FAIL ④로 확정하지 않는다.
        child = "https://example.test/post-sitemap.xml"
        r = R.judge_item(ITEMS["T-04"], with_summary(sitemap_children=[(child, 0), ("https://example.test/b.xml", 12)]))
        self.assertEqual(r["verdict"], "UNSET")
        self.assertIn(child, r["todo"][0])
        self.assertIn("④", r["todo"][0])
        self.assertTrue(any("②" in t for t in r["todo"]))  # 나머지 확인 사항도 그대로 남는다

    def test_semi_gaps_stay_unset(self):
        self.assertEqual(verdict("T-04", with_summary(sitemap_loc_count=0, sitemap_status="000")), "UNSET")
        self.assertEqual(verdict("T-05", with_summary(robots_bytes=512000)), "UNSET")
        same = [("하위%d" % i, dict(fixture_json("sub_%d.json" % i), title=fixture_json("main_pass.json")["title"]))
                for i in (1, 2)]
        self.assertEqual(verdict("O-01", make_ctx(subs=same)), "FAIL")
        self.assertEqual(verdict("O-01", make_ctx(subs=same[:1])), "UNSET")
        self.assertEqual(verdict("A-04", with_main(jsonld_types=["Hospital"])), "UNSET")
        self.assertEqual(verdict("L-04", with_main(naver_site_verification=False)), "UNSET")

    def test_semi_never_pass_except_positive_only(self):
        ctx = make_ctx()
        for rid, rule in R.RULES.items():
            if rule.mode == "semi" and rid not in ("A-04", "L-04"):
                self.assertNotEqual(verdict(rid, ctx), "PASS", rid)
            if rule.mode == "manual":
                self.assertEqual(verdict(rid, ctx), "UNSET", rid)

    def test_missing_measurement(self):
        main = fixture_json("main_pass.json")
        del main["lang"]
        r = R.judge_item(ITEMS["O-08"], make_ctx(main=main))
        self.assertEqual((r["verdict"], r["todo"]), ("UNSET", ["측정값 없음: main.lang"]))

    def test_local_area_applicability(self):
        ctx = make_ctx(industry="커머스/플랫폼")
        self.assertEqual({verdict(i, ctx) for i in ("L-01", "L-02", "L-03", "L-04")}, {"N/A"})
        self.assertEqual(verdict("L-04", make_ctx(industry="없는 업종")), "UNSET")


class SeverityFieldTest(unittest.TestCase):
    """판정 이유가 등급을 바꾼다고 말하면 출력 severity도 그 값이어야 한다 (SKILL.md Phase 4 ④는 severity를 그대로 쓴다)."""

    def test_o07_downgrade_reaches_severity(self):
        for ok, want in ((8, "심각"), (7, "주의"), (5, "주의"), (4, "심각")):  # 8 = PASS(체크리스트 값 그대로)
            r = R.judge_item(ITEMS["O-07"], with_main(img_total=10, img_meaningful_alt=ok))
            self.assertEqual(r["severity"], want, ok)

    def test_severity_vocabulary_is_checklist_vocabulary(self):
        self.assertIn(R.SEV_NOTICE, {it.severity for it in CL.items})

    def test_only_stated_downgrades_differ_from_checklist(self):
        ctxs = [make_ctx()] + [with_main(img_total=10, img_meaningful_alt=k) for k in range(11)]
        ctxs += [with_main(webp_references=w, avif_references=a, img_lazy=lz) for w in (0, 2) for a in (0, 2) for lz in (0, 3)]
        seen = set()
        for ctx in ctxs:
            for it in CL.items:
                r = R.judge_item(it, ctx)
                if "강등" in r["reason"]:
                    self.assertNotEqual(r["severity"], it.severity, (it.id, r["reason"]))
                if r["severity"] != it.severity:
                    seen.add(it.id)
                    self.assertEqual(r["verdict"], "FAIL", it.id)
        self.assertEqual(seen, {"O-07", "P-01"})

    def test_cli_output_carries_downgraded_severity(self):
        main = dict(fixture_json("main_pass.json"), img_total=10, img_meaningful_alt=6)
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(main, tmp, ensure_ascii=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        args = ("--parse", tmp.name) + BASE_ARGS[2:]
        _, out, _ = run_cli(*args)
        row = next(r for r in json.loads(out)["items"] if r["id"] == "O-07")
        self.assertEqual((row["verdict"], row["severity"]), ("FAIL", "주의"))
        _, out, _ = run_cli(*BASE_ARGS)
        row = next(r for r in json.loads(out)["items"] if r["id"] == "O-07")
        self.assertEqual((row["verdict"], row["severity"]), ("PASS", "심각"))


class SeverityOverrideTest(unittest.TestCase):
    """overrides의 선택 필드 severity: checklist.md가 FAIL 조건에서 등급 변경을 적은 항목(O-07·P-01·C-05)만 받는다."""

    # checklist.md가 머리말과 다른 등급을 적은 항목 가운데 허용 표에 넣지 않은 것.
    # L-03 "타 업체 링크 발견 시 치명 이슈로 별도 보고"는 등급 변경이 아니라 별도 보고다. 타 업체 계정 연결은 [치명] S-04가
    # 따로 받는다. 치명으로 올리면 치명 FAIL 상한(60·45점)이 걸리는데 체크리스트가 L-03에 그 효과를 정하지 않았다.
    NOT_ALLOWED = {"L-03"}

    def _run(self, overrides, *extra):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(overrides, tmp, ensure_ascii=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        code, out, err = run_cli(*(BASE_ARGS + ("--overrides", tmp.name) + extra))
        return code, (json.loads(out) if out.strip() else None), err

    @staticmethod
    def _row(out, item_id):
        return next(r for r in out["items"] if r["id"] == item_id)

    def test_c05_escalation_reaches_output(self):
        entry = {"verdict": "FAIL", "evidence": "blog. 서브도메인이고 상호 링크 없음 (에이전트 A)"}
        code, out, _ = self._run({"C-05": dict(entry, severity="심각")})
        row = self._row(out, "C-05")
        self.assertEqual((code, row["verdict"], row["severity"], row["source"]), (3, "FAIL", "심각", "override"))
        self.assertNotIn("C-05", out["critical_fail_ids"])
        _, out, _ = self._run({"C-05": entry})  # severity를 안 주면 머리말 등급 그대로
        self.assertEqual(self._row(out, "C-05")["severity"], "주의")
        _, out, _ = self._run({"C-05": dict(entry, severity="주의")})  # 머리말 등급을 적어도 된다
        self.assertEqual(self._row(out, "C-05")["severity"], "주의")

    def test_invalid_severity_is_rejected(self):
        ev = "근거"
        cases = (("T-07", {"verdict": "FAIL", "severity": "심각", "evidence": ev}),   # 허용 표에 없는 항목
                 ("L-03", {"verdict": "FAIL", "severity": "치명", "evidence": ev}),   # 허용 표에서 뺀 항목
                 ("C-05", {"verdict": "FAIL", "severity": "치명", "evidence": ev}),   # 표에 없는 등급
                 ("C-05", {"verdict": "FAIL", "severity": "경미", "evidence": ev}),
                 ("C-05", {"verdict": "FAIL", "severity": "중요", "evidence": ev}),   # 등급 집합 밖
                 ("C-05", {"verdict": "FAIL", "severity": None, "evidence": ev}),
                 ("C-05", {"verdict": "FAIL", "severity": ["심각"], "evidence": ev}),
                 ("C-05", {"verdict": "PASS", "severity": "심각", "evidence": ev}))    # FAIL이 아닌 판정
        for oid, entry in cases:
            code, out, err = self._run({oid: entry})
            self.assertEqual(code, 2, (oid, entry))
            self.assertIsNone(out, (oid, entry))
            self.assertIn(oid, err)
            self.assertIn("severity", err)

    def test_flip_auto_verdict_with_downgrade(self):
        flip = {"O-07": {"verdict": "FAIL", "severity": "주의", "evidence": "실측 alt 6/10"}}
        code, out, _ = self._run(flip, "--allow-override-auto")
        row = self._row(out, "O-07")
        self.assertEqual((code, row["verdict"], row["severity"], row["machine_verdict"], row["machine_severity"]),
                         (3, "FAIL", "주의", "PASS", "심각"))

    def test_same_verdict_with_different_severity_is_not_silently_ignored(self):
        def rows():
            return [R.judge_item(ITEMS["O-07"], with_main(img_total=10, img_meaningful_alt=6))]  # FAIL, 주의
        escalate = {"O-07": {"verdict": "FAIL", "severity": "심각", "evidence": "실측 alt 3/10"}}
        with self.assertRaises(A.InputError) as ctx:
            A.apply_overrides(rows(), escalate, CL.items, False)
        self.assertIn("--allow-override-auto", str(ctx.exception))
        done = rows()
        A.apply_overrides(done, escalate, CL.items, True)
        self.assertEqual((done[0]["verdict"], done[0]["severity"], done[0]["overridden"]), ("FAIL", "심각", True))
        same = rows()  # severity가 없거나 같으면 예전처럼 경고만
        warns = A.apply_overrides(same, {"O-07": {"verdict": "FAIL", "evidence": "확인"}}, CL.items, False)
        self.assertEqual((same[0]["severity"], same[0]["source"], len(warns)), ("주의", "script", 1))

    def test_table_matches_checklist_wording(self):
        with open(A.DEFAULT_CHECKLIST, encoding="utf-8") as f:
            lines = f.read().splitlines()
        mentioned, cur, heading, found = {}, None, {}, {}
        for line in lines:
            m = A._ITEM_RE.match(line)
            if m:
                cur = "%s-%s" % (m.group(1), m.group(2))
                heading[cur], found[cur] = m.group(4), set()
            elif cur and not line.strip():
                cur = None
            elif cur:
                found[cur] |= set(re.findall(r"치명|심각|주의|경미", line))
        for iid, words in found.items():
            if words - {heading[iid]}:
                mentioned[iid] = words - {heading[iid]}
        self.assertEqual(set(R.SEVERITY_CHANGES) | self.NOT_ALLOWED, set(mentioned))
        self.assertFalse(set(R.SEVERITY_CHANGES) & self.NOT_ALLOWED)
        for iid, targets in R.SEVERITY_CHANGES.items():
            self.assertEqual(set(targets), mentioned[iid], iid)

    def test_table_stays_inside_non_critical_levels(self):
        # 치명 상한(배점 규칙 3)은 항목 머리말 등급으로 센다. 표의 변경이 치명 경계를 넘지 않으면 override의 severity가
        # 점수·critical_fail_ids에 영향을 주지 않는다. 치명으로 바꾸는 항목을 표에 넣으려면 집계부터 고친다.
        for iid, targets in R.SEVERITY_CHANGES.items():
            self.assertNotEqual(ITEMS[iid].severity, "치명", iid)
            self.assertNotIn("치명", targets, iid)
            self.assertTrue(set(targets) <= {it.severity for it in CL.items}, iid)


def rows_for(verdicts, local=True):
    rows = []
    for it in CL.items:
        v = verdicts.get(it.id, "PASS")
        if it.area == "L" and not local:
            v = "N/A"
        rows.append({"id": it.id, "verdict": v})
    return rows


def final_of(verdicts, local=True):
    return A.compute_score(CL, rows_for(verdicts, local))


class ScoreTest(unittest.TestCase):
    def test_all_pass(self):
        s = final_of({})
        self.assertEqual((s["earned"], s["applicable"], s["final"], s["cap"]), (108, 108, 100, None))
        self.assertTrue(s["grade"].startswith("모범"))
        self.assertEqual(final_of({}, local=False)["applicable"], 98)

    def test_na_and_unmeasurable_leave_denominator(self):
        fails = {"C-02": "FAIL", "C-04": "FAIL", "T-03": "FAIL"}
        self.assertEqual(final_of(fails)["final"], 92)               # 99/108 = 91.67
        self.assertEqual(final_of(fails, local=False)["final"], 91)  # 89/98 = 90.82
        s = final_of({"T-03": "N/A", "T-04": "측정불가"})
        self.assertEqual((s["applicable"], s["final"]), (101, 100))

    def test_critical_caps(self):
        self.assertEqual(final_of({"O-02": "FAIL"})["final"], 96)                                     # 치명 0개
        self.assertEqual(final_of({"T-01": "FAIL"})["final"], 60)                                     # 1개
        self.assertEqual(final_of({"T-01": "FAIL", "T-02": "FAIL"})["final"], 60)                     # 2개
        self.assertEqual(final_of({"T-01": "FAIL", "T-02": "FAIL", "O-01": "FAIL"})["final"], 45)     # 3개
        low = {i: "FAIL" for i in ("T-01", "T-02", "O-01", "C-01", "O-02", "O-03", "T-04", "T-05", "T-06", "C-02", "C-03",
                                   "C-04", "C-05", "A-01", "A-02")}
        s = final_of(low)  # 45/108 = 41.67 → 상한(45)보다 낮으면 그대로
        self.assertEqual((s["cap"], s["final"]), (45, 42))
        self.assertEqual(final_of({"S-01": "FAIL"})["final"], 60)  # S-01은 [치명]: 상한 대상으로 셈

    def test_s_deduction(self):
        s = final_of({"S-02": "FAIL"})
        self.assertEqual((s["deduction"], s["final"]), (5, 95))
        self.assertEqual(final_of({"S-02": "FAIL", "S-03": "FAIL"})["final"], 90)

    def test_rounding_half_up(self):
        base = {it.id: "N/A" for it in CL.items if it.area != "S"}
        base.update({"T-08": "PARTIAL", "O-04": "FAIL", "O-06": "FAIL", "P-02": "FAIL"})  # 1/8 = 12.5
        s = final_of(base)
        self.assertEqual((s["applicable"], s["final"]), (8, 13))  # round()는 12를 낸다
        base.update({"O-04": "PASS", "O-06": "PASS", "P-02": "PASS"})  # 7/8 = 87.5
        self.assertEqual(final_of(base)["final"], 88)
        self.assertEqual(A.round_half_up(Fraction(329, 4)), 82)
        self.assertEqual(A.round_half_up(Fraction(165, 2)), 83)

    def test_grade_boundaries(self):
        want = {100: "모범", 85: "모범", 84: "양호", 70: "양호", 69: "미흡", 55: "미흡", 54: "심각", 40: "심각",
                39: "위험", 0: "위험"}
        for score, label in want.items():
            self.assertTrue(A.grade_for(score, CL.bands).startswith(label), score)
        self.assertIsNone(A.grade_for(-1, CL.bands))

    def test_unset_gives_null_unless_partial(self):
        rows = rows_for({"T-07": "UNSET"})
        self.assertIsNone(A.compute_score(CL, rows))
        s = A.compute_score(CL, rows, partial=True)
        self.assertEqual((s["applicable"], s["provisional"]), (106, True))

    # 아래 세 테스트는 체크리스트 문구가 모호해 구현이 정한 동작을 고정한다. 바꾸려면 checklist.md 문구부터 정한다.

    def test_cap_after_deduction(self):
        # 모호: 규칙 2 "S 항목은 환산 후 점수에서 차감"과 규칙 3 "최종 점수는 60점을 넘을 수 없다"의 순서가 문구에 없다.
        # 이렇게 정했다: 규칙 번호 순서(1 환산 → 2 차감 → 3 상한)대로 min(103/108×100 − 5, 60) = 60.
        # 다른 읽기: 상한을 먼저 걸고 차감하면 min(95.4, 60) − 5 = 55.
        s = final_of({"T-01": "FAIL", "S-02": "FAIL"})
        self.assertEqual((s["deduction"], s["cap"], s["final"]), (5, 60, 60))

    def test_negative_final_is_kept(self):
        # 모호: 배점 규칙에 0점 하한이 없고 등급표는 0~100만 덮는다.
        # 이렇게 정했다: 음수를 그대로 두고 grade는 None, warnings에 경고를 넣는다(다른 읽기: 0점 하한).
        out = A.build_output(CL, rows_for({i: "FAIL" for i in ITEMS}), False, [])
        self.assertEqual((out["score"]["final"], out["score"]["grade"]), (-30, None))
        self.assertTrue(any("등급표(0~100) 밖" in w for w in out["warnings"]), out["warnings"])

    def test_o01_fail_counts_as_critical(self):
        # 모호: O-01 FAIL 조건 가운데 "① 전 페이지 동일 title(치명)"에만 치명이 붙어 있고 ②③은 표시가 없다.
        # 이렇게 정했다: 어느 조건으로 FAIL이든 항목 심각도([치명])대로 상한을 건다. 102/108 → 94.4 → 상한 60.
        s = final_of({"O-01": "FAIL"})
        self.assertEqual((s["cap"], s["final"]), (60, 60))


class CliTest(unittest.TestCase):
    def _overrides(self, data):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(data, tmp, ensure_ascii=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def test_unset_exit3_score_null(self):
        code, out, _ = run_cli(*BASE_ARGS)
        o = json.loads(out)
        self.assertEqual(code, 3)
        self.assertIsNone(o["score"])
        self.assertIn("T-07", o["unset"])

    def _fill_all(self):
        _, out, _ = run_cli(*BASE_ARGS)
        return {i: {"verdict": "PASS", "evidence": "테스트용 확인 근거"} for i in json.loads(out)["unset"]}

    def test_all_filled_exit0(self):
        code, out, err = run_cli(*(BASE_ARGS + ("--overrides", self._overrides(self._fill_all()))))
        self.assertEqual(code, 0, err)
        o = json.loads(out)
        self.assertEqual((o["score"]["final"], o["unset"], o["fail_ids"]), (100, [], []))

    def test_flip_auto_verdict(self):
        flip = {"O-08": {"verdict": "FAIL", "evidence": "다른 언어 사이트"}}
        code, _, err = run_cli(*(BASE_ARGS + ("--overrides", self._overrides(flip))))
        self.assertEqual(code, 2)
        self.assertIn("--allow-override-auto", err)
        code, out, _ = run_cli(*(BASE_ARGS + ("--overrides", self._overrides(flip), "--allow-override-auto")))
        row = next(r for r in json.loads(out)["items"] if r["id"] == "O-08")
        self.assertEqual((code, row["verdict"], row["overridden"], row["machine_verdict"]), (3, "FAIL", True, "PASS"))

    def test_bad_overrides(self):
        for bad in ({"T-07": {"verdict": "PASS", "evidence": "  "}}, {"Z-99": {"verdict": "PASS", "evidence": "x"}},
                    {"T-07": {"verdict": "PARTIAL", "evidence": "x"}}, {"T-07": {"verdict": "OK", "evidence": "x"}},
                    {"T-07": "PASS"}):
            code, _, _ = run_cli(*(BASE_ARGS + ("--overrides", self._overrides(bad))))
            self.assertEqual(code, 2, bad)

    def test_same_verdict_override_ignored_with_warning(self):
        same = {"O-08": {"verdict": "PASS", "evidence": "확인"}}
        code, _, err = run_cli(*(BASE_ARGS + ("--overrides", self._overrides(same))))
        self.assertEqual(code, 3)
        self.assertIn("무시", err)

    def test_partial_flag(self):
        code, out, _ = run_cli(*(BASE_ARGS + ("--partial",)))
        o = json.loads(out)
        self.assertEqual((code, o["score"]["provisional"]), (3, True))

    def test_md_table(self):
        code, out, _ = run_cli(*(BASE_ARGS + ("--format", "md")))
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "| ID | 항목 | 판정 | 측정값 요약 |")
        self.assertEqual(len(lines), 44)
        self.assertTrue(any(re.match(r"^\| T-07 \| .+ \| 미판정 \|", ln) for ln in lines))

    def test_input_errors(self):
        code, _, _ = run_cli("--parse", os.path.join(FIX, "main_pass.json"), "--summary", os.path.join(FIX, "nope.txt"))
        self.assertEqual(code, 2)
        code, _, _ = run_cli("--parse", os.path.join(FIX, "main_pass.json"), "--summary", os.path.join(FIX, "sub_1.json"))
        self.assertEqual(code, 2)


class SubDirTest(unittest.TestCase):
    def _dir_with(self, files):
        tmp = tempfile.mkdtemp()
        for name, data in files.items():
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        self.addCleanup(shutil.rmtree, tmp)
        return tmp

    def _args(self, *extra):
        return ("--parse", os.path.join(FIX, "main_pass.json"), "--summary", os.path.join(FIX, "summary_pass.txt"),
                "--industry", "병원") + extra

    def test_same_as_three_sub_files(self):
        self.assertEqual(run_cli(*self._args("--sub-dir", FIX)), run_cli(*BASE_ARGS))

    def test_empty_dir_means_no_sub_pages(self):
        code, out, _ = run_cli(*self._args("--sub-dir", self._dir_with({"main.json": {}})))
        row = next(r for r in json.loads(out)["items"] if r["id"] == "C-03")
        self.assertEqual((code, row["verdict"]), (3, "UNSET"))
        self.assertIn("하위 페이지", row["todo"][0])

    def test_numeric_order_after_sub(self):
        sub = fixture_json("sub_1.json")
        tmp = self._dir_with({"sub_10.json": dict(sub, text_length=2010), "sub_2.json": dict(sub, text_length=2002),
                              "sub_x.json": sub})
        self.assertEqual([os.path.basename(p) for p in A.sub_dir_files(tmp)], ["sub_2.json", "sub_10.json"])
        code, out, _ = run_cli(*self._args("--sub", os.path.join(FIX, "sub_3.json"), "--sub-dir", tmp))
        reason = next(r for r in json.loads(out)["items"] if r["id"] == "C-03")["reason"]
        self.assertIn("하위1(sub_3.json) 2,000자, 하위2(sub_2.json) 2,002자, 하위3(sub_10.json) 2,010자", reason)

    def test_not_a_dir(self):
        for bad in (os.path.join(FIX, "main_pass.json"), os.path.join(FIX, "no_such_dir")):
            code, _, err = run_cli(*self._args("--sub-dir", bad))
            self.assertEqual(code, 2, bad)
            self.assertIn("--sub-dir", err)


class ParseExtractTest(unittest.TestCase):
    """parse.py extract()의 viewport 확대 차단·alt 측정."""

    def _vp(self, content):
        return P.extract('<meta name="viewport" content="%s">' % content)["viewport_blocks_zoom"]

    def test_viewport_blocks_zoom(self):
        cases = {"width=device-width, maximum-scale=1": True, "maximum-scale=1.0": True, "maximum-scale=1.00": True,
                 "maximum-scale=10": False, "maximum-scale=1.5": False, "MAXIMUM-SCALE=1": True,
                 "maximum-scale = 1": True, "user-scalable=NO": True, "user-scalable = no": True,
                 "maximum-scale=0.5": False, "user-scalable=0": False, "width=device-width, initial-scale=1": False}
        for content, want in cases.items():
            self.assertEqual(self._vp(content), want, content)

    def test_avif_references(self):
        # P-01은 WebP(또는 AVIF)를 같은 자격으로 본다. 확장자는 대소문자를 가리지 않는다.
        r = P.extract('<img src="a.avif"><picture><source srcset="B.AVIF 2x" type="image/avif"></picture>')
        self.assertEqual((r["avif_references"], r["webp_references"]), (2, 0))
        r = P.extract('<img src="a.webp"><img src="b.png">')
        self.assertEqual((r["avif_references"], r["webp_references"]), (0, 1))

    def _alt(self, img):
        r = P.extract(img)
        return r["img_with_alt_attr"], r["img_empty_alt"], r["img_meaningful_alt"]

    def test_alt_attribute_only(self):
        self.assertEqual(self._alt('<img src="a.jpg" data-alt="설명">'), (0, 0, 0))
        self.assertEqual(self._alt('<img src="a.jpg" alt="설명" data-alt="">'), (1, 0, 1))
        self.assertEqual(self._alt('<img src="a.jpg" alt = "">'), (1, 1, 0))
        self.assertEqual(self._alt('<img src="a.jpg" alt="  ">'), (1, 1, 0))
        self.assertEqual(self._alt('<img src="a.jpg" ALT="설명">'), (1, 0, 1))


class PipelineTest(unittest.TestCase):
    """fixtures/html을 parse.py로 파싱해 audit_score에 넣는다 (네트워크 없음)."""

    def test_parse_then_score(self):
        tmp = tempfile.mkdtemp()
        paths = {}
        for name in ("main", "sub_1", "sub_2"):
            p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "parse.py"), os.path.join(FIX, "html", name + ".html")],
                               stdout=subprocess.PIPE, universal_newlines=True, check=True)
            paths[name] = os.path.join(tmp, name + ".json")
            with open(paths[name], "w", encoding="utf-8") as f:
                f.write(p.stdout)
        code, out, err = run_cli("--parse", paths["main"], "--sub", paths["sub_1"], paths["sub_2"],
                                 "--summary", os.path.join(FIX, "summary_pass.txt"), "--industry", "병원")
        for path in paths.values():
            os.unlink(path)
        os.rmdir(tmp)
        got = {r["id"]: r["verdict"] for r in json.loads(out)["items"]}
        self.assertEqual(code, 3, err)
        want = {"T-01": "PASS", "T-02": "FAIL", "O-07": "FAIL", "O-08": "PASS", "C-03": "FAIL", "P-05": "PASS",
                "A-01": "PASS", "A-04": "UNSET", "L-04": "UNSET"}
        self.assertEqual({k: got[k] for k in want}, want)


if __name__ == "__main__":
    unittest.main()
