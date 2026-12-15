"""seo-audit 항목별 판정 규칙. audit_score.py가 불러 쓴다.

RULES는 checklist.md 42개 항목마다 mode·측정 키·기계 조건·판정 함수를 둔다.
mode: auto = 측정값으로 확정, semi = 기계 조건이 결론을 확정할 때만(대개 FAIL), manual = 항상 UNSET.
checklist.md 문구가 정하지 않은 경우는 auto여도 UNSET으로 남긴다. 표준 라이브러리만(Python 3.9 이상).
"""
import ast
import re
from collections import namedtuple
from fractions import Fraction

PASS, FAIL, PARTIAL, NA, NM, UNSET = "PASS", "FAIL", "PARTIAL", "N/A", "측정불가", "UNSET"
LOCAL_AREA = "L"   # L 머리말: "병원·클리닉·매장 등 지역 업종만 — 아니면 전체 N/A, 배점 제외"
KB = 1024          # T-05가 "500KB 초과"와 "512,000 bytes 이하"를 같은 경계로 쓴다 → 1KB = 1,024바이트
SEV_NOTICE, SEV_SERIOUS = "주의", "심각"
# checklist.md가 FAIL 조건에서 항목 머리말과 다른 등급을 적은 항목과 그 등급. overrides의 severity는 여기 있는 항목·등급만 받는다.
# O-07 "50~80% (주의로 강등)", P-01 "둘 중 하나만 0 (주의)"는 스크립트가 직접 내고, C-05 "상호 링크마저 없으면 심각으로 승격"은
# manual 항목이라 사람이 overrides로 낸다. L-03 "타 업체 링크 발견 시 치명 이슈로 별도 보고"는 등급 변경이 아니라 별도 보고라 뺐다
# (타 업체 계정 연결은 [치명] S-04가 받고, L-03을 치명으로 올리면 체크리스트에 없는 치명 FAIL 상한이 걸린다).
# 표의 등급은 모두 치명이 아니다 — 배점 규칙 3의 치명 FAIL 수는 항목 머리말 등급으로 센다.
SEVERITY_CHANGES = {"O-07": (SEV_NOTICE,), "P-01": (SEV_NOTICE,), "C-05": (SEV_SERIOUS,)}
MISSING = object()
LOCATION_RE = re.compile(r"^location:\s*(\S+)", re.I)  # summary.txt의 location 헤더 (audit_score.parse_summary도 쓴다)

Rule = namedtuple("Rule", "mode keys cond judge")

# ---------------------------------------------------------------- 판정 도구
_URL_RE = re.compile(r"^(?:(https?):)?//([^/?#]+)([^#]*)", re.I)


def exact_url(u):
    """scheme·host 대소문자와 끝 슬래시만 맞춘 URL (T-01 수렴 비교용)."""
    m = _URL_RE.match((u or "").strip())
    return "%s://%s%s" % ((m.group(1) or "").lower(), m.group(2).lower(), m.group(3).rstrip("/")) if m else (u or "").strip()


def home_key(u, bare=""):
    """scheme·www·끝 슬래시를 뺀 비교 키 (홈을 가리키는지 볼 때). 상대 경로는 bare 호스트 기준."""
    u = (u or "").strip()
    m = _URL_RE.match("//" + bare + u if u.startswith("/") and not u.startswith("//") else u)
    if not m:
        return ""
    host, rest = m.group(2).lower(), m.group(3)
    return (host[4:] if host.startswith("www.") else host) + rest.rstrip("/")


def _as_list(t):
    try:
        return list(ast.literal_eval(t)) if t.startswith("[") else [t]
    except (ValueError, SyntaxError, TypeError):
        return [t]


def flat_types(raw):
    """parse.py jsonld_types를 펼친다. 배열 @type은 parse.py가 "['A', 'B']" 문자열로 남긴다."""
    vals = [str(v).strip() for t in raw or [] for v in _as_list(str(t).strip())]
    return [v if v == "PARSE_ERROR" else re.split(r"[/:#]", v)[-1] for v in vals if v and v != "None"]


class Ctx(object):
    def __init__(self, main, subs, summary, industry):
        self.main, self.subs, self.summary, self.industry = main, subs, summary, industry
        self.row = INDUSTRY_TABLE.get(industry) if industry else None
        self.bare = summary.get("bare", "")

    def pages(self):
        return [("메인", self.main)] + list(self.subs)

    def points_home(self, url):
        homes = {home_key(self.summary.get("base", "") + "/", self.bare), home_key("//%s/" % self.bare)}
        homes.update(home_key(v["final"]) for v in self.summary.get("redirects", []) if v["final_code"] == "200")
        homes.discard("")
        return bool(url) and home_key(url, self.bare) in homes

    def base_redirected(self):
        """collect.sh의 gzip·http_version·헤더 측정은 -L 없이 BASE/에 한 번 요청한 값이다. 모르면 None."""
        base = exact_url(self.summary.get("base", "") + "/")
        for v in self.summary.get("redirects", []):
            if exact_url(v["variant"]) == base and v["status"][:1] in ("2", "3"):
                return v["status"].startswith("3")
        return None


def res(verdict, reason, measured=None, severity=None):
    """severity: checklist.md가 FAIL 조건에서 등급을 바꾼다고 적은 경우에만 준다. 없으면 항목 머리말의 등급을 쓴다."""
    return {"verdict": verdict, "reason": reason, "measured": measured or {}, "todo": None, "severity": severity}


def unset(todo, measured=None):
    todo = [todo] if isinstance(todo, str) else list(todo)
    return {"verdict": UNSET, "reason": "직접 확인 필요", "measured": measured or {}, "todo": todo, "severity": None}


_n = "{:,}".format  # 천 단위 쉼표

_NOT_MAIN = ("collect.sh의 gzip·http_version·Cache-Control 값이 메인 페이지 것인지 확인할 수 없음(BASE/가 리다이렉트이거나 "
             "4개 변형 기록에 없음 — collect.sh는 -L 없이 첫 응답을 잰다). 직접 확인")
_NO_SUB = "측정값 없음: 하위 페이지(--sub·--sub-dir)"
_ROBOTS_BODY = "robots.txt 본문은 입력에 없음 — <OUTDIR>/robots.txt를 읽고 aeo-geo.md의 해당 표로 판정"


# ---------------------------------------------------------------- 항목별 판정 함수 (조건은 RULES 표 참조)
def first(*cases):
    """(조건, 결과) 쌍 중 처음 참인 결과, 없으면 마지막 인자. 결과는 미리 계산되므로 조건에 기대는 값을 넣지 않는다."""
    for cond, result in cases[:-1]:
        if cond:
            return result
    return cases[-1]


def j_t01(ctx, it):
    vs = ctx.summary["redirects"]
    used302 = [v["variant"] for v in vs if v["status"] == "302"]
    served = [v["variant"] for v in vs if v["status"] == "200"]
    finals = sorted({exact_url(v["final"]) for v in vs if v["final_code"] == "200"})
    odd = ["%s(%s)" % (v["variant"], v["status"] or "응답 없음") for v in vs if v["status"] not in ("200", "301")]
    return first(
        (used302, res(FAIL, "302 사용(FAIL 조건 ②): " + ", ".join(used302))),
        (len(served) >= 2, res(FAIL, "여러 변형이 200으로 따로 응답(FAIL 조건 ①): " + ", ".join(served))),
        (len(finals) >= 2, res(FAIL, "변형들이 서로 다른 URL에서 200으로 끝남(FAIL 조건 ①): " + ", ".join(finals))),
        (odd, unset("301·302·200이 아닌 응답: %s — 체크리스트 문구에 없는 경우" % ", ".join(odd))),
        (len(finals) != 1 or any(v["final_code"] != "200" for v in vs), unset("최종 응답이 200이 아닌 변형이 있음")),
        res(PASS, "4개 변형 모두 %s 로 301 수렴" % ", ".join(finals)))


def j_t02(ctx, it):
    absent = [lab for lab, p in ctx.pages() if not p["canonical"]]
    home = [lab for lab, p in ctx.subs if ctx.points_home(p["canonical"])]
    todo = ([] if ctx.subs else [_NO_SUB]) + [
        "하위 페이지마다 canonical이 자기 URL인지 — parse.py 출력에 페이지 URL이 없어 기계로 대조하지 못함",
        "③ www/비www가 각자 자기참조로 갈라져 있는지 (에이전트 A·B 결과)"]
    if not ctx.points_home(ctx.main["canonical"]):
        todo.append("메인 canonical(%s)이 홈 URL이 아님 — 자기참조인지 확인" % ctx.main["canonical"])
    return first((absent, res(FAIL, "canonical 부재(FAIL 조건 ②): " + ", ".join(absent))),
                 (home, res(FAIL, "하위 페이지 canonical이 홈을 가리킴(FAIL 조건 ①): " + ", ".join(home))),
                 unset(todo))


def j_t03(ctx, it):
    st, loc = ctx.summary["notfound_status"], LOCATION_RE.match(ctx.summary["notfound_location"])
    target = loc.group(1) if loc else ""
    return first(
        (st in ("404", "410"), res(PASS, "없는 URL이 status=%s" % st)),
        (st == "200", res(FAIL, "없는 URL이 status=200 (soft-404, FAIL 조건 ①)")),
        (st in ("301", "302") and ctx.points_home(target), res(FAIL, "없는 URL이 %s로 홈에 리다이렉트 (FAIL 조건 ②)" % st)),
        unset("status=%s location=%s — 체크리스트 문구(404·410 PASS, 200·홈 리다이렉트 FAIL)에 없는 응답" % (st, target or "없음")))


def j_t04(ctx, it):
    s = ctx.summary
    status, loc = s.get("sitemap_retry_status") or s["sitemap_status"], s["sitemap_loc_count"]
    empty = [u for u, n in s.get("sitemap_children", []) if n == 0]
    rest = ["② URL 수(loc_count=%d, collect.sh는 <loc>이 든 줄 수를 셈)가 실제 콘텐츠 페이지의 절반 이상인지" % loc,
            "③ lastmod 전체 동일 날짜인지 (고유값 %s개, lastmod 개수는 재지 않음)" % s["sitemap_lastmod_unique"],
            "⑤ 1년 이상 미갱신인지, lastmod가 실제 수정일을 반영하는지 (에이전트 B 결과)"]
    # collect.sh는 -L 없이 요청하고 <loc> 줄 수를 센다 → 요청 실패·차단(403·5xx)·리다이렉트(3xx)·gz 압축 파일·HTML 응답도 0개로 남는다.
    # "없음/404"(FAIL ①)는 404·410으로 확인됐을 때만, 빈 하위 사이트맵(FAIL ④)은 0개만으로는 확정하지 않는다.
    return first(
        (loc == 0 and status in ("404", "410"), res(FAIL, "사이트맵 없음(FAIL 조건 ①): <loc> 0개, status=%s" % status)),
        (loc == 0 and status == "000", unset("사이트맵 요청 실패(status=000) — 다시 수집하거나 직접 확인")),
        (loc == 0, unset("사이트맵 <loc> 0개, status=%s — 404·410이 아니라 '없음'(FAIL 조건 ①)으로 확정할 수 없음. 차단(403·5xx)·리다이렉트(3xx, "
                         "collect.sh는 -L 없이 요청)·gz 압축 파일·HTML 응답이면 0개로 남는다. 직접 열어 확인" % (status or "없음"))),
        (empty, unset(["④ 하위 사이트맵 <loc> 0개: %s — 빈 파일이어서 FAIL인지 확정할 수 없음(요청 실패·시간 초과·gz 압축 파일도 0으로 "
                       "기록됨). 직접 열어 확인" % ", ".join(empty)] + rest)),
        unset(rest))


def j_t05(ctx, it):
    size, directive = ctx.summary["robots_bytes"], ctx.summary.get("robots_sitemap_directive")
    return first(
        (size > 500 * KB, res(FAIL, "robots.txt %s바이트 > 512,000바이트 (FAIL 조건 ①)" % _n(size))),
        unset(["robots.txt 본문은 입력에 없음 — <OUTDIR>/robots.txt에서 ② `User-agent: * Disallow: /`, ③ 정상 콘텐츠 경로 "
               "차단, ④ 초안·비공개 경로 노출, 파일 존재(404 HTML이 아닌지)를 확인",
               "Sitemap 지시어: " + (directive or "없음 — PASS 조건 미충족")]))


def j_t06(ctx, it):
    https, http = ctx.summary["m_https"], ctx.summary["m_http"]
    redirected = https.startswith("3") or http.startswith("3")
    return first(
        (https == "000" and http == "200", res(FAIL, "m. 서브도메인이 HTTPS 불가인데 HTTP로 200 응답 (FAIL 조건 ②)")),
        ("200" in (https, http), res(FAIL, "m. 서브도메인이 리다이렉트 없이 200 응답 (FAIL 조건 ①): https=%s http=%s" % (https, http))),
        unset(["③ 색인에 변형 서브도메인(m., blog. 등)이 섞여 있는지 (에이전트 A 결과)"] + [
            "m. 리다이렉트 목적지가 대표 도메인인지 (http → %s, https 목적지는 재지 않음)"
            % (ctx.summary.get("m_http_redirect") or "기록 없음")] * redirected))


def j_t08(ctx, it):
    reach = [v for v in ctx.summary["redirects"] if v["final_code"] != "000"]
    hsts = ctx.summary["hsts"] not in ("", "없음")
    plain = ", ".join(v["variant"] for v in reach if not v["final"].lower().startswith("https://"))
    all_plain = all(not v["final"].lower().startswith("https://") for v in reach)
    note = " (응답 없는 변형 %d개 제외)" % (4 - len(reach)) if len(reach) < 4 else ""
    return first(
        (not reach or any(v["final_code"] != "200" for v in reach), unset("최종 응답이 200이 아닌 변형이 있거나 모두 응답 없음")),
        (all_plain, res(FAIL, "HTTPS로 끝나는 변형 없음 — PASS·부분 PASS 조건 모두 미충족" + note)),
        (not plain and hsts, res(PASS, "전면 HTTPS + HSTS 헤더 있음" + note)),
        (not plain, res(PARTIAL, "전면 HTTPS, HSTS 헤더 없음" + note)),
        (hsts, res(FAIL, "전면 HTTPS 아님(%s는 http로 끝남). HSTS가 있어 부분 PASS('HSTS 없음')도 아님" % plain)),
        unset("일부 변형만 HTTPS(%s는 http로 끝남)이고 HSTS 없음 — 부분 PASS 'HTTPS만 되고 HSTS 없음'이 전면 HTTPS를 "
              "전제하는지 문구로 정해지지 않음" % plain))


def _robots_tokens(raw):
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def j_t11(ctx, it):
    """메인 noindex는 FAIL로 확정한다. 하위 페이지는 URL을 몰라 공개 페이지인지(로그인·약관 등 의도적 noindex가 아닌지) 못 가려 UNSET."""
    raw = ctx.main["meta_robots"]
    toks = _robots_tokens(raw)
    sub_toks = [(lab, p["meta_robots"], _robots_tokens(p["meta_robots"])) for lab, p in ctx.subs]
    sub_noindex = ["%s=%s" % (lab, r) for lab, r, t in sub_toks if "noindex" in t or "none" in t]
    sub_nofollow = ["%s=%s" % (lab, r) for lab, r, t in sub_toks if "nofollow" in t and "noindex" not in t and "none" not in t]
    todo = (["하위 페이지 meta robots에 noindex: %s — 공개 콘텐츠 페이지면 T-11 FAIL, 로그인·약관 등 T-09 대상이라 의도적 noindex면 PASS. "
             "parse.py 출력에 페이지 URL이 없어 기계로 가르지 못함" % ", ".join(sub_noindex)] * bool(sub_noindex)
            + ["meta robots=%s — nofollow가 'index, follow 계열'에 드는지 직접 판정" % raw] * ("nofollow" in toks)
            + ["하위 페이지 nofollow: %s — 'index, follow 계열'에 드는지 직접 판정" % ", ".join(sub_nofollow)] * bool(sub_nofollow)
            + [_NO_SUB + " — 메인만 봤음, 공개 페이지 전체의 noindex 여부를 확정할 수 없음"] * (not ctx.subs))
    return first(
        ("noindex" in toks or "none" in toks, res(FAIL, "메인 페이지 meta robots에 noindex: %s" % raw)),
        (todo, unset(todo)),
        res(PASS, ("index 계열: %s" % raw if toks else "meta robots 없음(기본 index)") + " (하위 %d개도 noindex 없음)" % len(ctx.subs)))


def _dup_judge(ctx, field, len_field, lo, hi, absent_fails, rest):
    """O-01·O-02 공통: 부재(O-02만)·홈과 같은 하위 2개 이상은 FAIL, 나머지는 UNSET."""
    absent = [lab for lab, p in ctx.pages() if not p[field]]
    same = [lab for lab, p in ctx.subs if ctx.main[field] and p[field] == ctx.main[field]]
    bad = ["%s %d자" % (lab, p[len_field]) for lab, p in ctx.pages() if not lo <= p[len_field] <= hi]
    todo = (["%s 빈 값: %s — PASS 조건 미충족, FAIL 조건에는 없음" % (field, ", ".join(absent))] * bool(absent)
            + [_NO_SUB + " — 고유성 확인 불가"] * (not ctx.subs)
            + ["홈과 같은 하위 페이지 1개(%s) — FAIL 기준(2개 이상)에 못 미침" % ", ".join(same)] * (len(same) == 1)
            + ["%d~%d자 벗어남(PASS ②, FAIL 조건에는 없음): %s" % (lo, hi, ", ".join(bad))] * bool(bad) + [rest])
    return first(
        (absent and absent_fails, res(FAIL, "%s 부재 (FAIL 조건 ②): %s" % (field, ", ".join(absent)))),
        (len(same) >= 2, res(FAIL, "하위 %d개 %s가 홈과 같음 (FAIL 조건 ① 전 페이지 동일): %s" % (len(same), field, ", ".join(same)))),
        unset(todo))


def j_o01(ctx, it):
    return _dup_judge(ctx, "title", "title_length", 15, 60, False,
                      "핵심 키워드 포함(PASS ③)·문장/구 형태(PASS ④), 브랜드명만(FAIL ②)·키워드 나열(FAIL ③)인지")


def j_o02(ctx, it):
    return _dup_judge(ctx, "meta_description", "meta_description_length", 70, 160, True,
                      "자연 문장(PASS ③)·클릭 유도 요소(PASS ④), 키워드 콤마 나열(FAIL ③)인지")


def _h1_problem(p):
    return first((p["h1_count"] == 0, "H1 없음(①)"), (not p["h1_is_text"], "텍스트 없는 H1(②)"),
                 (p["h1_count"] >= 2, "H1 %d개(③)" % p["h1_count"]), None)


def j_o03(ctx, it):
    bad = ["%s %s" % (lab, _h1_problem(p)) for lab, p in ctx.pages() if _h1_problem(p)]
    return first((bad, res(FAIL, "; ".join(bad))),
                 unset(["H1이 브랜드명만인지(FAIL ④), 핵심 키워드를 포함하는지(PASS) — h1_texts 참고"]
                       + [_NO_SUB + " — 메인만 봤음"] * (not ctx.subs)))


def j_o04(ctx, it):
    n = ctx.main["h2_count"]
    return first((n == 0, res(FAIL, "h2_count=0")),
                 (n < 3, unset("H2 %d개 — PASS(3개 이상)와 FAIL(0개) 사이" % n)),
                 unset("H2 %d개가 본문에 있는지 (푸터에만 있으면 FAIL) — parse.py는 위치를 재지 않음" % n))


def j_o05(ctx, it):
    commas = ctx.main["meta_keywords_comma_count"]
    return first(
        (not ctx.main["meta_keywords"].strip(), res(PASS, "keywords 태그 없음")),
        (commas >= 6, res(FAIL, "keywords 콤마 %d개 (6개 이상)" % commas)),
        (commas <= 4, res(PASS, "keywords 콤마 %d개 (키워드 5개 이하)" % commas)),
        unset("콤마 5개(키워드 6개): PASS '5개 이하'를 키워드 수로 읽으면 PASS 아님, 콤마 수로 읽으면 PASS"))


def j_o06(ctx, it):
    lacking = ", ".join(k for k in ("og_title", "og_description") if not ctx.main[k])
    return first((not ctx.main["og_image"], res(FAIL, "og:image 부재")),
                 unset(["%s 없음 — PASS 조건 미충족, FAIL 조건(og:image 부재)에는 해당 안 됨" % lacking] * bool(lacking)
                       + ["og:image 규격 명시(1200×630 권장) 확인 — parse.py가 og:image:width/height를 재지 않음"]))


def j_o07(ctx, it):
    total, ok = ctx.main["img_total"], ctx.main["img_meaningful_alt"]
    ratio = Fraction(ok, total) if total else Fraction(0)
    text = "유효 alt %d/%d (%.1f%%)" % (ok, total, float(ratio) * 100)
    return first((total == 0, unset("이미지 0개 — 유효 alt 비율을 낼 수 없음. N/A인지 직접 판정")),
                 (ratio >= Fraction(4, 5), res(PASS, text)),
                 (ratio < Fraction(1, 2), res(FAIL, text + " — 50% 미만 (심각)")),
                 res(FAIL, text + " — 50~80% (주의로 강등)", severity=SEV_NOTICE))


def j_o08(ctx, it):
    lang = ctx.main["lang"].strip()
    return first((lang.lower() in ("ko", "ko-kr"), res(PASS, "lang=%s" % lang)),
                 (not lang, res(FAIL, "lang 속성 없음")),
                 unset("lang=%s — 한국어 사이트면 FAIL. 사이트 언어를 확인" % lang))


def j_c01(ctx, it):
    return first((ctx.main["onepage_suspect"], res(FAIL, "onepage_suspect=true (앵커 링크 %s개, 콘텐츠 페이지 링크 %s개)"
                                                   % (ctx.main.get("anchor_link_count"), ctx.main["page_link_unique"]))),
                 unset("핵심 서비스·시술·제품마다 독립 URL이 있고 내비게이션 텍스트 링크로 닿는지 (sample_page_links 참고)"))


def j_c03(ctx, it):
    main_len = ctx.main["text_length"]
    lens = ", ".join("%s %s자" % (lab, _n(p["text_length"])) for lab, p in ctx.subs)
    longs = [lab for lab, p in ctx.subs if p["text_length"] >= 2000]
    return first(
        (main_len < 3000, res(FAIL, "메인 본문 %s자 < 3,000자" % _n(main_len))),
        (not ctx.subs, unset(_NO_SUB + " — 메인은 %s자" % _n(main_len))),
        (len(longs) == len(ctx.subs), res(PASS, "메인 %s자, 하위 모두 2,000자 이상 (%s)" % (_n(main_len), lens))),
        (not longs, res(PARTIAL, "메인만 3,000자 이상 (%s)" % lens)),
        unset("하위 일부만 2,000자 이상 (%s) — 어느 페이지가 '핵심 하위 페이지'인지 보고 PASS·PARTIAL 판정" % lens))


def j_p01(ctx, it):
    """PASS가 "WebP(또는 AVIF) 사용"이라 둘을 합쳐 본다. FAIL 조건의 webp=0은 WebP·AVIF 둘 다 없다는 뜻으로 읽는다."""
    webp, avif, lazy = ctx.main["webp_references"], ctx.main["avif_references"], ctx.main["img_lazy"]
    seen = "webp=%d, avif=%d, lazy=%d" % (webp, avif, lazy)
    return first(
        (ctx.main["img_total"] == 0, unset("이미지 0개 — FAIL 조건(webp=0·lazy=0)을 그대로 쓰면 이미지 없는 페이지도 FAIL. 직접 판정")),
        (webp + avif == 0 and lazy == 0, res(FAIL, "WebP·AVIF 없음 AND lazy=0 (심각): " + seen)),
        (webp + avif == 0 or lazy == 0,
         res(FAIL, "WebP·AVIF 없음 또는 lazy=0 가운데 하나만 해당 (주의): " + seen, severity=SEV_NOTICE)),
        unset("200KB 초과 이미지가 예외적인지 — collect.sh가 이미지 크기를 재지 않음"))


def j_p02(ctx, it):
    """checklist P-02는 정적 콘텐츠(CSS·JS·이미지)의 캐시를 본다. collect.sh의 cache_control은 메인 HTML 응답 헤더라 대상이 다르다.
    HTML만 no-store, no-cache이고 정적 자원은 캐시되는 사이트(PASS)와 그 반대(FAIL)가 모두 흔해서 메인 헤더로는 확정하지 않는다."""
    raw = ctx.summary.get("cache_control") or "없음"
    note = ["수집된 메인 HTML 응답의 Cache-Control: %s" % raw]
    if ctx.base_redirected() is not False:
        note.append("그 값이 메인 페이지 것인지도 불확실 — " + _NOT_MAIN)
    return unset(["대표 정적 자원(CSS·JS·이미지) 1~2개의 Cache-Control을 직접 확인(`curl -sI <자원 URL>`): 캐시를 허용(max-age 등)하면 PASS, "
                  "정적 자원까지 no-store, no-cache가 전면 적용이면 FAIL. 수집기는 정적 자원 헤더를 받지 않음"] + note)


def j_p03(ctx, it):
    raw, gz = ctx.summary["main_size_bytes"], ctx.summary["gzip_transfer_bytes"]
    files = ctx.main["css_files"] + ctx.main["js_files"]
    return first(
        (raw > 300 * KB, res(FAIL, "원본 HTML %s바이트 > 300KB" % _n(raw))),
        (ctx.base_redirected() is not False, unset(_NOT_MAIN)),
        (gz > 150 * KB, res(FAIL, "gzip 전송 %s바이트 > 150KB" % _n(gz))),
        (gz == 0 or raw == 0, unset("gzip_transfer_bytes=%s, main_size_bytes=%s — 0은 측정 실패(collect.sh는 본문을 받지 못하면 0을 "
                                    "기록): PASS 조건(전송 100KB 이하)을 확인할 수 없음. 다시 수집하거나 직접 확인" % (_n(gz), _n(raw)))),
        (gz <= 100 * KB and files <= 30, res(PASS, "gzip 전송 %s바이트, CSS+JS %d개" % (_n(gz), files))),
        unset("gzip 전송 %s바이트, CSS+JS %d개 — PASS(100KB 이하·30개 이하)와 FAIL(150KB 초과) 사이" % (_n(gz), files)))


def j_p04(ctx, it):
    gz, raw, ver = ctx.summary["gzip_transfer_bytes"], ctx.summary["main_size_bytes"], ctx.summary["http_version"]
    version = float(ver) if re.match(r"^\d+(\.\d+)?$", ver) else 0.0
    lacks = ["압축 미작동(전송 %s ≥ 원본 %s바이트)" % (_n(gz), _n(raw))] * (gz >= raw) + ["HTTP/%s" % ver] * (version < 2)
    return first(
        (ctx.base_redirected() is not False, unset(_NOT_MAIN)),
        (gz == 0 or raw == 0 or version == 0,
         unset("gzip_transfer_bytes=%s, main_size_bytes=%s, http_version=%s — 측정 실패" % (gz, raw, ver or "없음"))),
        (lacks, res(FAIL, ", ".join(lacks))),
        res(PASS, "압축 작동(전송 %s < 원본 %s바이트), HTTP/%s" % (_n(gz), _n(raw), ver)))


def j_p05(ctx, it):
    vp = ctx.main["viewport"]
    return first((ctx.main["viewport_blocks_zoom"], res(FAIL, "확대 차단: %s" % vp)),
                 (not vp.strip(), unset("viewport 없음 — PASS 조건(viewport 존재) 미충족, FAIL 조건(확대 차단)에는 해당 안 됨")),
                 res(PASS, "viewport=%s" % vp))


def _industry_todo(ctx):
    return "측정값 없음: 업종(--industry)" if not ctx.industry else "업종 '%s'이 aeo-geo.md 업종표에 없음 — 업종표 기준을 직접 적용" % ctx.industry


def j_a01(ctx, it):
    if ctx.main["jsonld_block_count"] == 0:
        return res(FAIL, "JSON-LD 없음 (jsonld_block_count=0)")
    if ctx.row is None:
        return unset(_industry_todo(ctx))
    types = flat_types(ctx.main["jsonld_types"])
    have = set(types) - {"PARSE_ERROR"}
    meas = {"jsonld_types_flat": types, "industry_required": ctx.row["cell"]}
    met = all(have & set(group) for group in ctx.row["require"])
    return first(
        (met and ctx.row.get("todo"), unset(ctx.row.get("todo") or "", meas)),
        (met, res(PASS, "업종(%s) 필수 스키마 있음: %s" % (ctx.industry, ", ".join(sorted(have))), meas)),
        ("PARSE_ERROR" in types, unset("파싱 실패한 JSON-LD 블록이 있어 필수 스키마 유무를 확정할 수 없음", meas)),
        (have and have <= {"Organization", "WebSite"}, res(PARTIAL, "Organization/WebSite만 있음: " + ", ".join(sorted(have)), meas)),
        unset("필수 스키마(%s) 없음. 있는 타입(%s)이 필수 타입의 하위 타입이면 PASS, 아니면 FAIL. Organization/WebSite가 다른 "
              "타입과 함께 있으면 '부분(Organization/WebSite만 존재)'에 드는지는 문구로 정해지지 않음"
              % (ctx.row["cell"], ", ".join(sorted(have)) or "없음"), meas))


def j_a04(ctx, it):
    return first(("FAQPage" in flat_types(ctx.main["jsonld_types"]), res(PASS, "FAQPage 스키마 있음")),
                 unset("FAQPage 스키마 없음 — 본문에 명확한 Q&A 섹션이 있는지 (aeo-geo.md 'AEO 콘텐츠 신호')"))


def j_a05(ctx, it):
    st, nf = ctx.summary["llms_status"], ctx.summary["notfound_status"]
    return first((st == "200" and nf == "200", unset("llms.txt status=200이지만 없는 URL도 200(soft-404, T-03) — 상태코드만으로는 "
                                                    "llms.txt가 있다고 할 수 없음. 본문이 llms.txt인지 직접 확인")),
                 (st == "200", res(PASS, "llms.txt status=200")),
                 (st in ("404", "410"), res(FAIL, "llms.txt status=%s" % st)),
                 unset("llms.txt status=%s — 404·410이 아니라 '없음'으로 확정할 수 없음(요청 실패·차단·리다이렉트). 직접 확인" % st))


def j_l04(ctx, it):
    g, n = ctx.main["google_site_verification"], ctx.main["naver_site_verification"]
    lack = "·".join(name for name, ok in (("google", g), ("naver", n)) if not ok)
    return first((g and n, res(PASS, "google·naver 인증 메타 태그 모두 있음")),
                 unset("%s 인증 메타 태그 없음 — DNS 인증일 수 있음(체크리스트: false여도 '확인 필요'로 서술). "
                       "서치콘솔·서치어드바이저 소유 확인 결과로 판정" % lack))


def manual(*extra):
    """manual 규칙: 항상 UNSET. checklist.md의 '측정' 줄을 확인할 것으로 붙인다."""
    def judge(ctx, it):
        return unset(["체크리스트 기준으로 직접 판정 — 측정: " + it.measure] + list(extra))
    return judge


# 업종표: aeo-geo.md "업종별 필수 JSON-LD (A-01 판정표)"의 '필수 (없으면 FAIL)' 열. cell은 원문 그대로이고
# 테스트가 aeo-geo.md와 대조한다. local은 L 머리말 "병원·클리닉·매장 등 지역 업종만"을 업종표에 대응시킨 값.
INDUSTRY_TABLE = {
    "치과": {"cell": "Dentist 또는 MedicalClinic + LocalBusiness 정보", "local": True, "require": (("Dentist", "MedicalClinic"),),
           "todo": "Dentist/MedicalClinic 있음 — 필수 열의 'LocalBusiness 정보'(주소·전화 등)가 들어 있는지 확인"},
    "병원": {"cell": "Hospital 또는 MedicalClinic", "local": True, "require": (("Hospital", "MedicalClinic"),)},
    "지역 매장/서비스": {"cell": "LocalBusiness (하위 타입 권장)", "local": True, "require": (("LocalBusiness",),)},
    "커머스/플랫폼": {"cell": "Organization + WebSite", "local": False, "require": (("Organization",), ("WebSite",))},
    "콘텐츠/미디어": {"cell": "Organization + Article", "local": False, "require": (("Organization",), ("Article",))},
    "B2B/SaaS": {"cell": "Organization + WebSite", "local": False, "require": (("Organization",), ("WebSite",))},
}

# ---------------------------------------------------------------- 판정 규칙 표
# 항목마다 주석 = checklist.md 원문(PASS / 부분 / FAIL 조건, '측정' 줄은 실행 때 읽음), 아래 = Rule(mode, 측정 키, 기계 조건, 함수).
# 측정 키: main.* = --parse, sub.* = --sub 전부, summary.* = --summary. 키가 입력에 없으면 "측정값 없음"으로 UNSET.
RULES = {
    # T-01 PASS: 4개 변형 모두 하나의 대표 URL로 **301** 수렴 | FAIL: ① 어느 변형이 200으로 별도 응답(중복 사이트) ② 302 사용 ③ 리다이렉트 없음
    "T-01": Rule("auto", ("summary.redirects",), "302 FAIL; 200 응답 변형 2개↑·최종 URL 2개↑ FAIL; 모두 301로 한 URL PASS; 그 밖 UNSET", j_t01),
    # T-02 PASS: 모든 페이지가 자기 자신 URL을 canonical로 선언 (대표 도메인 기준) | FAIL: ① 하위 페이지 canonical이 홈을 가리킴 ② canonical 부재 ③ www/비www 각자 자기참조(분열)
    #      SKILL.md Phase 2 판정 표: "하위 페이지 canonical == 홈 URL → T-02 치명 FAIL"
    "T-02": Rule("semi", ("main.canonical", "sub.canonical"), "빈 canonical FAIL ②; 하위가 홈 FAIL ①; 자기참조·③ UNSET", j_t02),
    # T-03 PASS: status=404 (또는 410) | FAIL: ① status=200 (soft-404) ② 302/301로 홈 리다이렉트
    "T-03": Rule("auto", ("summary.notfound_status", "summary.notfound_location"), "404·410 PASS; 200·홈 리다이렉트 FAIL; 그 밖 UNSET", j_t03),
    # T-04 PASS: 존재 + 실제 콘텐츠 페이지 수와 대략 일치 + lastmod가 실제 수정일 반영
    #      FAIL: ① 없음/404 ② URL 수가 실제 페이지의 절반 미만 ③ lastmod 전체 동일 날짜(가짜 신호) ④ 빈 하위 사이트맵 ⑤ 1년 이상 미갱신
    "T-04": Rule("semi", ("summary.sitemap_status", "summary.sitemap_loc_count", "summary.sitemap_lastmod_unique"),
                 "loc_count=0이고 status 404·410 FAIL ①; loc_count=0인 그 밖의 status·하위 사이트맵 loc_count=0(요청 실패·gz도 0)·②③⑤ UNSET", j_t04),
    # T-05 PASS: 존재, 512,000 bytes 이하, 정상 콘텐츠 미차단, Sitemap 지시어 존재
    #      FAIL: ① 500KB 초과 ② `User-agent: * Disallow: /` (전체 차단) ③ 정상 콘텐츠 경로 차단 ④ 내부 초안·비공개 정보 노출
    "T-05": Rule("semi", ("summary.robots_bytes",), "bytes > 512,000 FAIL ①; ②③④는 robots.txt 본문이 입력에 없어 UNSET", j_t05),
    # T-06 PASS: m./www 등 변형 서브도메인이 대표 도메인으로 301 되거나 존재하지 않음 | FAIL: ① m.이 리다이렉트 없이 200 ② 서브도메인 HTTPS 불가인데 HTTP로 서빙 ③ 색인에 변형 서브도메인 혼재
    "T-06": Rule("semi", ("summary.m_https", "summary.m_http"), "https=000·http=200 FAIL ②; 어느 쪽이든 200 FAIL ①; ③ UNSET", j_t06),
    # T-07 PASS: 구 도메인이 없거나, 있으면 대표 도메인으로 301 | FAIL: 색인에 남은 구 도메인이 403/404/방치 상태
    "T-07": Rule("manual", (), "에이전트 A 결과로 직접 판정", manual()),
    # T-08 PASS: 전면 HTTPS + HSTS 헤더 존재 | 부분 PASS(1점): HTTPS만 되고 HSTS 없음 | (FAIL 조건 줄 없음)
    "T-08": Rule("auto", ("summary.redirects", "summary.hsts"), "모두 https 종착 + HSTS PASS, HSTS 없음 PARTIAL; https 종착 없음·"
                 "일부만 https + HSTS FAIL; 일부만 https + HSTS 없음 UNSET", j_t08),
    # T-09 PASS: login/register/mypage/약관/admin이 noindex이거나 색인에 없음 | FAIL: ① 관리자 페이지 색인 노출 ② 저가치 페이지가 사이트맵에 포함 ③ index 상태로 색인됨
    "T-09": Rule("manual", (), "색인 조사·사이트맵 URL 목록(입력에 없음)으로 직접 판정", manual()),
    # T-10 PASS: 의미 있는 슬러그 (`/implant/`, `/about/`) | FAIL: 쿼리스트링 기반 (`/page/?M2_IDX=123`) 또는 무의미한 숫자 경로가 주요 콘텐츠 URL
    "T-10": Rule("manual", ("main.sample_page_links",), "'주요 콘텐츠 URL'을 가를 기준이 문구에 없어 직접 판정", manual()),
    # T-11 PASS: 없거나(기본 index) `index, follow` 계열 | FAIL: 공개 페이지에 noindex
    "T-11": Rule("auto", ("main.meta_robots", "sub.meta_robots"),
                 "메인 noindex·none FAIL; 하위 noindex·none(공개 여부 모름)·nofollow(메인·하위)·하위 없음 UNSET; 그 밖(빈 값 포함) PASS", j_t11),
    # O-01 PASS: ① 페이지마다 고유 ② 15~60자 ③ 핵심 키워드 포함 ④ 문장/구 형태 | FAIL: ① 전 페이지 동일 title(치명) ② 브랜드명만 존재 ③ 키워드 나열 스터핑(S-02와 함께 기록)
    #      SKILL.md Phase 2 판정 표: "하위 페이지 title == 홈 title (2개 이상) → O-01 치명 FAIL"
    "O-01": Rule("semi", ("main.title", "main.title_length", "sub.title", "sub.title_length"),
                 "홈과 같은 title인 하위 2개↑ FAIL ①; 길이·키워드·형태 UNSET", j_o01),
    # O-02 PASS: ① 페이지별 고유 ② 70~160자 ③ 자연 문장 ④ 클릭 유도 요소 | FAIL: ① 전 페이지 동일 ② 부재 ③ 키워드 콤마 나열
    #      SKILL.md Phase 2 판정 표: "하위 description == 홈 description (2개 이상) → O-02 심각 FAIL"
    "O-02": Rule("semi", ("main.meta_description", "main.meta_description_length", "sub.meta_description",
                          "sub.meta_description_length"), "빈 값 FAIL ②; 홈과 같은 하위 2개↑ FAIL ①; 나머지 UNSET", j_o02),
    # O-03 PASS: 페이지당 텍스트 H1 정확히 1개 + 핵심 키워드 포함 | FAIL: ① h1_count=0 ② h1_is_text=false(이미지/빈 H1) ③ 2개 이상 ④ 브랜드명만
    "O-03": Rule("semi", ("main.h1_count", "main.h1_is_text", "main.h1_texts", "sub.h1_count", "sub.h1_is_text", "sub.h1_texts"),
                 "어느 페이지든 ①②③ FAIL; ④·키워드 UNSET", j_o03),
    # O-04 PASS: 본문에 H2 3개 이상으로 주제 구조화 | FAIL: h2_count=0 또는 헤딩이 푸터에만 존재
    "O-04": Rule("semi", ("main.h2_count", "main.h3_count"), "h2_count=0 FAIL; 1~2개·3개 이상(위치 모름) UNSET", j_o04),
    # O-05 PASS: keywords 태그 없음 또는 5개 이하 | FAIL: 콤마 6개 이상
    "O-05": Rule("auto", ("main.meta_keywords", "main.meta_keywords_comma_count"),
                 "태그 없음·콤마 ≤4 PASS; 콤마 ≥6 FAIL; 콤마 5는 '5개'가 키워드 수인지 콤마 수인지 모호해 UNSET", j_o05),
    # O-06 PASS: og:title/description/image 존재 + 이미지 규격 명시(1200×630 권장) | FAIL: og:image 부재
    "O-06": Rule("semi", ("main.og_title", "main.og_description", "main.og_image"), "og:image 빈 값 FAIL; 규격 명시는 UNSET", j_o06),
    # O-07 PASS: 유효 alt 비율 80% 이상 | FAIL: 유효 alt 비율 50% 미만 (심각) / 50~80% (주의로 강등)
    "O-07": Rule("auto", ("main.img_total", "main.img_meaningful_alt"), "비율 ≥ 80% PASS; < 80% FAIL; 이미지 0개 UNSET", j_o07),
    # O-08 PASS: `ko` 또는 `ko-KR` (한국어 사이트 기준) | (FAIL 조건 줄 없음)
    "O-08": Rule("auto", ("main.lang",), "ko·ko-KR(대소문자 무시) PASS; 빈 값 FAIL; 다른 언어는 사이트 언어 확인이 필요해 UNSET", j_o08),
    # C-01 PASS: 핵심 서비스/시술/제품마다 독립 URL 존재 + 내비게이션에서 텍스트 링크로 도달 가능 | FAIL: onepage_suspect=true
    "C-01": Rule("semi", ("main.onepage_suspect", "main.page_link_unique"), "onepage_suspect=true FAIL; false면 UNSET", j_c01),
    # C-02 PASS: 색인된 콘텐츠 페이지가 모두 내부 링크·사이트맵으로 연결됨 | FAIL: 색인은 됐는데 어디에서도 링크되지 않는 페이지 존재
    "C-02": Rule("manual", (), "색인 목록 대조로 직접 판정", manual()),
    # C-03 PASS: 메인 3,000자 이상 AND 핵심 하위 페이지 2,000자 이상 | 부분(2점): 메인만 3,000자 이상 | FAIL: 메인 3,000자 미만
    "C-03": Rule("auto", ("main.text_length", "sub.text_length"),
                 "메인 < 3,000 FAIL; 하위 전부 ≥ 2,000 PASS; 하위 모두 < 2,000 PARTIAL; 하위 일부만·하위 없음 UNSET", j_c03),
    # C-04 PASS: 핵심 정보(가격·진료시간·서비스 설명)가 HTML 텍스트로 존재 | FAIL: 핵심 정보가 이미지 파일 안에만 존재
    "C-04": Rule("manual", ("main.text_length", "main.img_total"), "이미지를 직접 확인", manual()),
    # C-05 PASS: 블로그가 `/blog/` 하위 디렉터리이거나 없음 | FAIL: 콘텐츠 허브가 서브도메인(권위 분산) — 상호 링크마저 없으면 심각으로 승격
    "C-05": Rule("manual", (), "에이전트 A 결과로 직접 판정", manual()),
    # P-01 PASS: WebP(또는 AVIF) 사용 + lazy loading 적용 + 200KB 초과 이미지가 예외적 | FAIL: webp=0 AND lazy=0 (심각) / 둘 중 하나만 0 (주의)
    "P-01": Rule("semi", ("main.img_total", "main.webp_references", "main.avif_references", "main.img_lazy"),
                 "(webp+avif)=0 AND lazy=0 FAIL 심각; 둘 중 하나만 0 FAIL 주의; 둘 다 있으면 200KB 조건이 남아 UNSET; 이미지 0개 UNSET",
                 j_p01),
    # P-02 PASS: 정적 콘텐츠에 캐시 허용 (max-age 등) | FAIL: `no-store, no-cache` 전면 적용
    #      측정 줄은 메인 응답의 cache_control이지만 판정 대상은 정적 콘텐츠라 값을 todo에 싣고 직접 확인으로 넘긴다
    "P-02": Rule("manual", ("summary.cache_control",), "메인 HTML 헤더는 정적 콘텐츠의 캐시와 대상이 달라 항상 UNSET (값은 todo에 싣는다)", j_p02),
    # P-03 PASS: gzip 전송 100KB 이하 AND CSS+JS 파일 합계 30개 이하 | FAIL: gzip 전송 150KB 초과 또는 원본 HTML 300KB 초과
    "P-03": Rule("auto", ("summary.main_size_bytes", "summary.gzip_transfer_bytes", "main.css_files", "main.js_files"),
                 "원본 > 300KB·gzip > 150KB FAIL; gzip·원본 0(측정 실패)은 PASS 불가라 UNSET; gzip ≤ 100KB·파일 ≤ 30 PASS; 사이 UNSET (1KB=1,024)", j_p03),
    # P-04 PASS: gzip/brotli 작동 + HTTP/2 이상 | (FAIL 조건 줄 없음)
    "P-04": Rule("auto", ("summary.gzip_transfer_bytes", "summary.main_size_bytes", "summary.http_version"),
                 "gzip < 원본 AND HTTP ≥ 2 PASS; 아니면 FAIL; 측정 실패(gzip·원본·http_version 0)·BASE 리다이렉트 UNSET", j_p04),
    # P-05 PASS: viewport 존재 + 확대 차단 없음 | FAIL: `maximum-scale=1` 또는 `user-scalable=no`
    "P-05": Rule("auto", ("main.viewport", "main.viewport_blocks_zoom"), "확대 차단 FAIL; viewport 있음 PASS; 없음 UNSET", j_p05),
    # A-01 PASS: 업종 필수 스키마 존재 (aeo-geo.md의 업종표 기준) | 부분(2점): Organization/WebSite만 존재 | FAIL: jsonld_block_count=0
    "A-01": Rule("auto", ("main.jsonld_block_count", "main.jsonld_types"), "블록 0개 FAIL; 업종표 필수 타입 PASS(치과는 'LocalBusiness "
                 "정보'가 남아 UNSET); Organization·WebSite뿐 PARTIAL; 그 밖 UNSET", j_a01),
    # A-02 PASS: 주요 AI 검색 크롤러 허용 (전체 허용 포함) | FAIL: AI 크롤러 차단
    "A-02": Rule("manual", (), "robots.txt 본문이 입력에 없어 직접 판정", manual(_ROBOTS_BODY)),
    # A-03 PASS: 차단하지 않음 | FAIL: 화이트리스트 방식인데 미리보기 봇 누락
    "A-03": Rule("manual", (), "robots.txt 본문이 입력에 없어 직접 판정", manual(_ROBOTS_BODY)),
    # A-04 PASS: FAQPage 스키마 또는 명확한 Q&A 섹션 존재
    "A-04": Rule("semi", ("main.jsonld_types",), "PASS 쪽만 기계 확정: FAQPage 있으면 PASS, 없으면 본문 Q&A 확인이 남아 UNSET", j_a04),
    # A-05 PASS: 200 (가산 요소, 없어도 감점은 1점뿐)
    "A-05": Rule("auto", ("summary.llms_status", "summary.notfound_status"),
                 "200 PASS(없는 URL도 200이면 UNSET); 404·410 FAIL; 그 밖(000·3xx·403·5xx) UNSET", j_a05),
    # L-01 PASS: 3요소 모두 텍스트 존재 (이미지 안에만 있으면 FAIL)
    "L-01": Rule("manual", (), "상호·주소·전화 값을 알아야 해서 직접 판정", manual()),
    # L-02 PASS: 4개 중 3개 이상 포함 (측정: JSON-LD에 address, telephone, openingHours(또는 openingHoursSpecification), geo)
    "L-02": Rule("manual", ("main.jsonld_types",), "parse.py가 JSON-LD 필드를 내지 않아 직접 판정",
                 manual("parse.py는 JSON-LD 타입만 낸다 — main.html의 JSON-LD에서 4개 필드 가운데 몇 개가 있는지 센다")),
    # L-03 PASS: 1개 이상 연동. **연결된 계정이 자사 것인지 반드시 확인**
    "L-03": Rule("manual", (), "외부 링크·계정 확인이 필요해 직접 판정", manual()),
    # L-04 PASS: 둘 다 true (DNS 인증 가능성이 있으므로 false여도 "확인 필요"로 서술)
    "L-04": Rule("semi", ("main.google_site_verification", "main.naver_site_verification"),
                 "PASS 쪽만 기계 확정: 둘 다 true면 PASS, 하나라도 false면 DNS 인증 확인이 남아 UNSET", j_l04),
    # S-01 판정: 5개 이상 발견 + 페이지별 고유 콘텐츠 없음 → FAIL
    "S-01": Rule("manual", (), "색인·사이트맵 조사로 직접 판정", manual()),
    # S-02 판정: 2개 이상 해당 시 FAIL (title 키워드 나열 / description 무공백 검색어로 시작 / keywords 6개 이상)
    "S-02": Rule("manual", ("main.title", "main.meta_description", "main.meta_keywords"), "세 신호 중 기계로 보는 것은 keywords 하나라 직접 판정", manual()),
    # S-03 판정: 발견 즉시 FAIL (측정: 사이트맵 등재 URL의 canonical이 홈(또는 타 URL)을 가리킴)
    "S-03": Rule("manual", ("sub.canonical",), "하위 페이지의 사이트맵 등재 여부를 몰라 직접 판정", manual()),
    # S-04 판정: 발견 즉시 FAIL (측정: 배너·전화번호·예약 링크가 타 업체 계정으로 연결)
    "S-04": Rule("manual", (), "계정 대조로 직접 판정", manual()),
}


# ---------------------------------------------------------------- 판정 실행
def lookup(ctx, key):
    src, _, name = key.partition(".")
    if src == "sub":
        vals = [p.get(name, MISSING) for _, p in ctx.subs]
        return MISSING if any(v is MISSING for v in vals) else vals
    return {"main": ctx.main, "summary": ctx.summary}[src].get(name, MISSING)


def applicability(ctx, it):
    """L 영역 적용 여부. 여기서 끝나면 결과를, 계속 판정하면 None을 돌려준다."""
    if it.area != LOCAL_AREA or (ctx.row and ctx.row["local"]):
        return None
    if ctx.row is None:
        return unset(_industry_todo(ctx) + " — 지역 업종이면 판정하고, 아니면 N/A")
    return res(NA, "지역 업종 아님(%s) — L 영역 전체 N/A, 배점 제외" % ctx.industry)


def judge_item(it, ctx):
    rule = RULES[it.id]
    found = [(k, lookup(ctx, k)) for k in rule.keys]
    measured = {k: v for k, v in found if v is not MISSING}
    missing = [k for k, v in found if v is MISSING]
    r = applicability(ctx, it)
    if r is None and missing and rule.mode != "manual":
        r = unset(["측정값 없음: " + k for k in missing])
    r = r or rule.judge(ctx, it)
    measured.update(r["measured"])
    return {"id": it.id, "area": it.area, "name": it.name, "weight": it.weight, "severity": r["severity"] or it.severity,
            "mode": rule.mode, "verdict": r["verdict"], "reason": r["reason"], "measured": measured,
            "todo": r["todo"], "source": "script"}
