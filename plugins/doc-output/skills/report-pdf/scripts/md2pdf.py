#!/usr/bin/env python3
"""마크다운 리포트 → 고정 디자인 PDF 변환기 (결정론적, 외부 의존성 없음).

사용법:
  python3 md2pdf.py <input.md> [-o output.pdf] [--brand "브랜드명"]
                    [--subtitle "부제"] [--doc-type "SEO AUDIT REPORT"]
                    [--date "2026년 7월 3일"] [--keep-html] [--html-only]

디자인은 assets/report-template.html에 고정되어 있다. 이 스크립트와 템플릿을
수정하지 않는 한, 어떤 환경·어떤 모델이 실행해도 동일한 PDF가 생성된다.
렌더러: Chrome/Edge/Chromium 헤드리스 (자동 탐색).
"""
import argparse
import datetime
import html
import os
import re
import subprocess
import sys

TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "..", "assets", "report-template.html")

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
]

SEV_BADGES = [
    (r"\[치명\]", '<span class="sev sev-critical">치명</span>'),
    (r"\[심각\]", '<span class="sev sev-major">심각</span>'),
    (r"\[주의\]", '<span class="sev sev-minor">주의</span>'),
    (r"\[경미\]", '<span class="sev sev-minor">경미</span>'),
    (r"\[긴급\]", '<span class="sev sev-critical">긴급</span>'),
]

CELL_BADGES = {
    "PASS": "sev-pass", "FAIL": "sev-critical", "부분 PASS": "sev-minor",
    "N/A": "sev-minor", "측정불가": "sev-minor",
    "P0": "sev-critical", "P1": "sev-major", "P2": "sev-minor",
}


def inline(text: str) -> str:
    """인라인 마크다운 → HTML (텍스트는 전부 이스케이프)."""
    s = html.escape(text, quote=False)
    # 코드 스팬 보호
    codes = []
    def _code(m):
        codes.append(m.group(1))
        return f"\x00{len(codes)-1}\x00"
    s = re.sub(r"`([^`]+)`", _code, s)
    # 이미지: 네트워크 의존 제거 — 링크 텍스트로 대체
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"<em>[이미지] \1</em>", s)
    # 링크
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*|#[^)\s]*)\)",
               r'<a href="\2">\1</a>', s)
    # 굵게 / 기울임
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)
    # 심각도 뱃지
    for pat, rep in SEV_BADGES:
        s = re.sub(pat, rep, s)
    # 코드 스팬 복원
    s = re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", s)
    return s


def cell_html(raw: str) -> str:
    stripped = raw.strip()
    if stripped in CELL_BADGES:
        return f'<span class="sev {CELL_BADGES[stripped]}">{html.escape(stripped)}</span>'
    return inline(raw.strip())


def split_row(line: str):
    s = line.strip()
    # 코드 스팬 내부의 파이프는 셀 구분자가 아니다 — 임시 치환으로 보호
    s = re.sub(r"`([^`]*)`",
               lambda m: "`" + m.group(1).replace("|", "\x01") + "`", s)
    s = s.strip("|")
    cells = re.split(r"(?<!\\)\|", s)
    # 보호 해제 + 이스케이프 파이프(\|)는 파이프 문자로 복원
    return [c.replace("\x01", "|").replace("\\|", "|") for c in cells]


def md_to_html(md: str):
    """마크다운 본문 → (첫 H1 제목, 본문 HTML)."""
    lines = md.replace("\r\n", "\n").split("\n")
    out, i, n = [], 0, len(lines)
    title = ""
    first_h1_seen = False
    para: list = []
    list_stack: list = []  # [(indent, tag)]

    def flush_para():
        nonlocal para
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para = []

    def close_all_lists():
        while list_stack:
            _, tag = list_stack.pop()
            out.append(f"</{tag}>")

    while i < n:
        line = lines[i]

        # 펜스 코드 블록
        if line.strip().startswith("```"):
            flush_para(); close_all_lists()
            block = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                block.append(lines[i]); i += 1
            out.append("<pre><code>" + html.escape("\n".join(block)) + "</code></pre>")
            i += 1
            continue

        stripped = line.strip()

        # 빈 줄
        if not stripped:
            flush_para(); close_all_lists()
            i += 1
            continue

        # 헤딩
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            flush_para(); close_all_lists()
            level = len(m.group(1))
            text = m.group(2).strip()
            if level == 1 and not first_h1_seen:
                first_h1_seen = True
                title = re.sub(r"[*`#]", "", text).strip()
                i += 1
                continue  # 첫 H1은 표지 제목으로 사용, 본문에서 제거
            out.append(f"<h{level}>{inline(text)}</h{level}>")
            i += 1
            continue

        # 수평선
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            flush_para(); close_all_lists()
            out.append("<hr>")
            i += 1
            continue

        # 표: 현재 줄이 |로 시작하고 다음 줄이 구분선
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip()):
            flush_para(); close_all_lists()
            headers = split_row(stripped)
            out.append("<table><thead><tr>" +
                       "".join(f"<th>{inline(h.strip())}</th>" for h in headers) +
                       "</tr></thead><tbody>")
            i += 2
            while i < n and lines[i].strip().startswith("|"):
                cells = split_row(lines[i].strip())
                cells += [""] * (len(headers) - len(cells))
                if len(cells) > len(headers):  # 넘치는 셀은 버리지 않고 마지막 셀에 병합
                    cells = cells[:len(headers) - 1] + \
                            [" / ".join(c.strip() for c in cells[len(headers) - 1:] if c.strip())]
                out.append("<tr>" + "".join(f"<td>{cell_html(c)}</td>" for c in cells) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue

        # 인용
        if stripped.startswith(">"):
            flush_para(); close_all_lists()
            quote = []
            while i < n and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append("<blockquote><p>" + inline(" ".join(q for q in quote if q)) + "</p></blockquote>")
            continue

        # 목록 (체크박스 포함, 들여쓰기 중첩)
        m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", line)
        if m:
            flush_para()
            indent = len(m.group(1))
            tag = "ol" if m.group(2).rstrip(".").isdigit() else "ul"
            content = m.group(3)
            # 체크박스
            cls = ""
            cb = re.match(r"^\[( |x|X)\]\s+(.*)$", content)
            if cb:
                mark = "☑" if cb.group(1).lower() == "x" else "☐"
                content = f"{mark} {cb.group(2)}"
                cls = ' class="task"'
            # 스택 조정
            if not list_stack or indent > list_stack[-1][0]:
                list_stack.append((indent, tag))
                out.append(f"<{tag}>")
            else:
                while list_stack and indent < list_stack[-1][0]:
                    _, t = list_stack.pop()
                    out.append(f"</{t}>")
                if list_stack and list_stack[-1][1] != tag:
                    _, t = list_stack.pop()
                    out.append(f"</{t}><{tag}>")
                    list_stack.append((indent, tag))
                elif not list_stack:
                    list_stack.append((indent, tag))
                    out.append(f"<{tag}>")
            out.append(f"<li{cls}>{inline(content)}</li>")
            i += 1
            continue

        # 일반 문단 (연속 줄 병합)
        para.append(stripped)
        i += 1

    flush_para(); close_all_lists()
    return title, "\n".join(out)


def find_chrome():
    for p in CHROME_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output", default=None)
    ap.add_argument("--brand", default="SEO 진단 시스템")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--doc-type", default=None,
                    help="표지 상단 문서 유형 (미지정 시 제목에서 자동 추정)")
    ap.add_argument("--date", default=None)
    ap.add_argument("--keep-html", action="store_true")
    ap.add_argument("--html-only", action="store_true")
    args = ap.parse_args()

    try:
        with open(args.input, encoding="utf-8") as f:
            md = f.read()
    except OSError as e:
        print(f"오류: 입력 파일을 열 수 없습니다 — {args.input} ({e.strerror})", file=sys.stderr)
        return 1

    title, content = md_to_html(md)
    if not content.strip():
        content = '<p style="color:#5b6675">(본문 내용 없음 — 입력 마크다운을 확인하세요)</p>'
    if not title:
        title = os.path.splitext(os.path.basename(args.input))[0]

    # 문서 유형 자동 추정
    doc_type = args.doc_type
    if not doc_type:
        t = title + args.input
        if "진단" in t: doc_type = "SEO AUDIT REPORT"
        elif "솔루션" in t or "개선" in t: doc_type = "SEO SOLUTION"
        elif "전략" in t: doc_type = "SEO STRATEGY"
        elif "벤치마킹" in t: doc_type = "BENCHMARK REPORT"
        else: doc_type = "REPORT"

    date = args.date
    if not date:
        now = datetime.date.today()
        date = f"{now.year}년 {now.month}월 {now.day}일"

    with open(TEMPLATE_PATH, encoding="utf-8") as f:
        tpl = f.read()

    page = (tpl.replace("{{TITLE}}", html.escape(title))
               .replace("{{SUBTITLE}}", html.escape(args.subtitle))
               .replace("{{DOC_TYPE}}", html.escape(doc_type))
               .replace("{{DATE}}", html.escape(date))
               .replace("{{BRAND}}", html.escape(args.brand))
               .replace("{{COVER_EXTRA_ROWS}}", "")
               .replace("{{CONTENT}}", content))

    out_pdf = args.output or os.path.splitext(args.input)[0] + ".pdf"
    out_pdf = os.path.abspath(out_pdf)
    tmp_html = os.path.splitext(out_pdf)[0] + ".tmp.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(page)

    if args.html_only:
        print(f"HTML: {tmp_html}")
        return 0

    chrome = find_chrome()
    if not chrome:
        print("오류: Chrome/Edge/Chromium을 찾을 수 없습니다.", file=sys.stderr)
        print(f"디버그용 HTML은 생성됨: {tmp_html}", file=sys.stderr)
        return 2

    cmd = [chrome, "--headless", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", "--disable-extensions",
           "--no-pdf-header-footer", "--virtual-time-budget=2000",
           f"--print-to-pdf={out_pdf}", f"file://{tmp_html}"]
    try:
        subprocess.run(cmd, capture_output=True, timeout=90, check=False)
    except subprocess.TimeoutExpired:
        print("오류: 렌더링 시간 초과(90초)", file=sys.stderr)
        return 3

    if not os.path.exists(out_pdf) or os.path.getsize(out_pdf) < 1000:
        print("오류: PDF 생성 실패. 디버그용 HTML 유지:", tmp_html, file=sys.stderr)
        return 4

    if not args.keep_html:
        os.remove(tmp_html)

    size_kb = os.path.getsize(out_pdf) // 1024
    print(f"PDF 생성 완료: {out_pdf} ({size_kb} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
