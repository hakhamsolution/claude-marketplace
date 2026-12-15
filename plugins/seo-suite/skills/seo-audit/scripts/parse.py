#!/usr/bin/env python3
"""SEO 진단용 HTML 파서 (결정론적).

사용법: python3 parse.py <html파일> [--json]
어떤 페이지 HTML이든 동일 기준으로 측정값을 출력한다.
메인 페이지와 하위 페이지 샘플 모두 이 스크립트로 파싱할 것.
"""
import json
import re
import sys


def extract(html: str) -> dict:
    r = {}

    # --- 기본 태그 ---
    m = re.search(r"<title[^>]*>([^<]*)</title>", html, re.I)
    title = m.group(1).strip() if m else ""
    r["title"] = title
    r["title_length"] = len(title)

    m = re.search(r'<html[^>]*\blang="([^"]*)"', html, re.I)
    r["lang"] = m.group(1) if m else ""

    def meta(name):
        m = re.search(
            r'<meta[^>]*(?:name|property)=["\']%s["\'][^>]*content=["\']([^"\']*)' % name,
            html, re.I)
        if not m:  # content가 앞에 오는 형태
            m = re.search(
                r'<meta[^>]*content=["\']([^"\']*)["\'][^>]*(?:name|property)=["\']%s["\']' % name,
                html, re.I)
        return m.group(1).strip() if m else ""

    r["meta_description"] = meta("description")
    r["meta_description_length"] = len(r["meta_description"])
    r["meta_robots"] = meta("robots")
    r["meta_keywords"] = meta("keywords")
    r["meta_keywords_comma_count"] = r["meta_keywords"].count(",")
    r["og_title"] = meta("og:title")
    r["og_description"] = meta("og:description")
    r["og_image"] = meta("og:image")
    r["og_url"] = meta("og:url")
    r["twitter_card"] = meta("twitter:card")
    r["google_site_verification"] = bool(meta("google-site-verification"))
    r["naver_site_verification"] = bool(meta("naver-site-verification"))

    m = re.search(r'<link[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']*)', html, re.I)
    if not m:
        m = re.search(r'<link[^>]*href=["\']([^"\']*)["\'][^>]*rel=["\']canonical["\']', html, re.I)
    r["canonical"] = m.group(1).strip() if m else ""

    m = re.search(r'<meta[^>]*name=["\']viewport["\'][^>]*content=["\']([^"\']*)', html, re.I)
    vp = m.group(1) if m else ""
    r["viewport"] = vp
    # 확대 차단 = maximum-scale 값이 1(1.0·1.00 포함)이거나 user-scalable=no. 대소문자·`=` 앞뒤 공백은 무시한다.
    # 1 미만 값(0.5 등)과 user-scalable=0은 체크리스트 P-05 문구에 없어 차단으로 세지 않는다.
    m = re.search(r"maximum-scale\s*=\s*(\d*\.?\d+)", vp, re.I)
    scale_is_one = bool(m) and float(m.group(1)) == 1.0
    r["viewport_blocks_zoom"] = scale_is_one or bool(re.search(r"user-scalable\s*=\s*no", vp, re.I))

    # --- 헤딩 ---
    h1s = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    h1_texts = [re.sub(r"<[^>]+>", "", h).strip() for h in h1s]
    r["h1_count"] = len(h1s)
    r["h1_texts"] = [t[:80] for t in h1_texts[:3]]
    r["h1_is_text"] = any(len(t) > 1 for t in h1_texts)  # 이미지-only H1 감지
    r["h2_count"] = len(re.findall(r"<h2[^>]*>", html, re.I))
    r["h3_count"] = len(re.findall(r"<h3[^>]*>", html, re.I))

    # --- JSON-LD ---
    blocks = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html, re.S | re.I)
    types = []
    for b in blocks:
        try:
            d = json.loads(b)
            items = d.get("@graph", [d]) if isinstance(d, dict) else d
            for i in items:
                if isinstance(i, dict):
                    t = i.get("@type")
                    types.append(t if isinstance(t, str) else str(t))
        except Exception:
            types.append("PARSE_ERROR")
    r["jsonld_block_count"] = len(blocks)
    r["jsonld_types"] = types

    # --- 이미지 ---
    imgs = re.findall(r"<img[^>]*>", html, re.I)
    r["img_total"] = len(imgs)
    # alt 속성만 센다: 앞 글자가 낱말 글자나 '-'이면(data-alt 등) 제외, '=' 앞뒤 공백 허용
    r["img_with_alt_attr"] = sum(1 for i in imgs if re.search(r"(?<![\w-])alt\s*=", i, re.I))
    r["img_empty_alt"] = sum(1 for i in imgs if re.search(r'(?<![\w-])alt\s*=\s*["\']\s*["\']', i, re.I))
    r["img_meaningful_alt"] = r["img_with_alt_attr"] - r["img_empty_alt"]
    r["img_lazy"] = sum(1 for i in imgs if re.search(r'loading=["\']lazy', i, re.I))
    r["img_srcset"] = sum(1 for i in imgs if "srcset" in i.lower())
    r["webp_references"] = html.lower().count(".webp")
    r["avif_references"] = html.lower().count(".avif")  # P-01 PASS는 "WebP(또는 AVIF)"

    # --- 리소스 ---
    r["css_files"] = len(re.findall(r"<link[^>]*stylesheet", html, re.I))
    r["js_files"] = len(re.findall(r"<script[^>]*src=", html, re.I))

    # --- 본문 텍스트 ---
    body = re.sub(r"<script.*?</script>", "", html, flags=re.S | re.I)
    body = re.sub(r"<style.*?</style>", "", body, flags=re.S | re.I)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
    r["text_length"] = len(text)
    r["text_preview"] = text[:300]

    # --- 내부 링크 / 원페이지(앵커) 감지 ---
    hrefs = re.findall(r'<a[^>]*href=["\']([^"\']*)["\']', html, re.I)
    # 자기 도메인 추출 (canonical > og:url 순)
    own = r["canonical"] or r["og_url"]
    m = re.match(r"https?://([^/]+)", own)
    own_host = m.group(1).replace("www.", "") if m else ""
    internal = []
    for h in hrefs:
        if h.startswith("/") and not h.startswith("//"):
            internal.append(h)
        elif own_host and re.match(r"https?://(www\.)?%s" % re.escape(own_host), h):
            internal.append(re.sub(r"https?://[^/]+", "", h) or "/")
    anchors = [h for h in hrefs if h.startswith("#") and len(h) > 1]
    r["internal_link_count"] = len(internal)
    r["internal_link_unique"] = len(set(internal))
    r["anchor_link_count"] = len(anchors)
    # 콘텐츠 페이지 링크 = 내부링크 - 정적자산 - 유틸리티(로그인/약관 등)
    page_links = [h for h in internal
                  if not re.search(r"\.(css|js|ico|png|jpg|jpeg|gif|svg|json|xml|webp)(\?|$)", h, re.I)
                  and not re.search(r"login|join|register|logout|mypage|privacy|agree|terms|policy|cart|search|/main/?$|^/$",
                                    h, re.I)]
    r["page_link_unique"] = len(set(page_links))
    # 원페이지 의심: 앵커 내비 5개 이상 + 콘텐츠 페이지 링크 5개 이하
    r["onepage_suspect"] = len(anchors) >= 5 and len(set(page_links)) <= 5
    r["sample_page_links"] = sorted(set(page_links))[:20]

    return r


def main():
    if len(sys.argv) < 2:
        print("사용법: python3 parse.py <html파일>", file=sys.stderr)
        sys.exit(1)
    path = sys.argv[1]
    with open(path, encoding="utf-8", errors="replace") as f:
        html = f.read()
    result = extract(html)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
