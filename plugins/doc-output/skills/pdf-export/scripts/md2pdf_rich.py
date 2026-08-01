#!/usr/bin/env python3
"""AI-hub benchmarking md → PDF. pdf-export 스킬(md2pdf.py)의 CSS·Chrome 호출부를 재사용하고,
이 문서들에 필요한 문법(코드블록, 중첩 목록, 체크박스, 링크, \\| \\* 이스케이프)과
페이지 브레이크 UX 규칙(제목 고아 방지, 표·코드블록 분할 방지)을 추가한 변형.

사용법: python3 md2pdf_bench.py <입력.md> <출력.pdf> [--keep-html]
"""
import html as _html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

CHROME_CANDIDATES = [
    os.environ.get("CHROME_PATH", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    shutil.which("chrome") or "",
    shutil.which("chromium") or "",
]


def find_chrome():
    for c in CHROME_CANDIDATES:
        if c and Path(c).exists():
            return c
    raise SystemExit("[에러] Chrome/Chromium을 찾을 수 없습니다. CHROME_PATH로 지정하세요.")


ESC_STAR = "\x01"
ESC_PIPE = "\x00"


def inline(text):
    text = text.replace("\\*", ESC_STAR)
    text = _html.escape(text, quote=False)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    return text.replace(ESC_STAR, "*")


ITEM_RE = re.compile(r"^(\s*)([-*+]|\d+\.)\s+(.*)$")
BLOCK_START = re.compile(r"^(#{1,4}\s|---+\s*$|>|\||```)")


def split_row(line):
    s = line.strip().strip("|").replace("\\|", ESC_PIPE)
    return [c.strip().replace(ESC_PIPE, "|") for c in s.split("|")]


def render_item(text):
    if text.startswith("[ ] "):
        return "☐&nbsp; " + inline(text[4:])
    if text.startswith("[x] ") or text.startswith("[X] "):
        return "☑&nbsp; " + inline(text[4:])
    return inline(text)


def parse_list(lines, i):
    """중첩(들여쓰기) 목록 + 연속(continuation) 줄 지원. (html, next_i) 반환."""
    n = len(lines)
    items = []  # (indent, ordered, [content,...])
    while i < n:
        line = lines[i]
        if not line.strip():
            break
        m = ITEM_RE.match(line)
        if m:
            indent = len(m.group(1))
            ordered = m.group(2)[0].isdigit()
            items.append((indent, ordered, [m.group(3)]))
            i += 1
        elif items and line.startswith(" ") and not BLOCK_START.match(line.strip()):
            items[-1][2].append(line.strip())  # 이어지는 설명 줄
            i += 1
        else:
            break

    def build(pos, level_indent):
        ordered = items[pos][1]
        tag = "ol" if ordered else "ul"
        parts = [f"<{tag}>"]
        while pos < len(items):
            indent, _, contents = items[pos]
            if indent < level_indent:
                break
            if indent > level_indent:
                sub, pos = build(pos, indent)
                parts[-1] = parts[-1][:-5] + sub + "</li>"  # 직전 </li> 안에 중첩
                continue
            body = "<br>".join(render_item(c) if k == 0 else inline(c)
                               for k, c in enumerate(contents))
            parts.append(f"<li>{body}</li>")
            pos += 1
        parts.append(f"</{tag}>")
        return "".join(parts), pos

    html, _ = build(0, items[0][0])
    return html, i


def convert(md):
    lines = md.split("\n")
    out = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            i += 1
            code = []
            while i < n and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # 닫는 펜스
            out.append("<pre>" + _html.escape("\n".join(code)) + "</pre>")
            continue
        if s.startswith("|") and i + 1 < n and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            t = ["<table><thead><tr>"]
            t += [f"<th>{inline(h)}</th>" for h in header]
            t += ["</tr></thead><tbody>"]
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table>")
            out.append("".join(t))
            continue
        if re.match(r"^#{1,4}\s", s):
            lvl = len(s) - len(s.lstrip("#"))
            out.append(f"<h{lvl}>{inline(s.lstrip('#').strip())}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^---+\s*$", s):
            out.append("<hr>")
            i += 1
            continue
        if s.startswith(">"):
            quotes = []
            while i < n:
                cur = lines[i].strip()
                if cur.startswith(">"):
                    quotes.append(f"<p>{inline(cur.lstrip('>').strip())}</p>")
                    i += 1
                elif not cur:  # 빈 줄 다음도 인용이면 한 박스로 합침
                    j = i
                    while j < n and not lines[j].strip():
                        j += 1
                    if j < n and lines[j].strip().startswith(">"):
                        i = j
                    else:
                        break
                else:
                    break
            out.append("<blockquote>" + "".join(quotes) + "</blockquote>")
            continue
        if ITEM_RE.match(line):
            html, i = parse_list(lines, i)
            out.append(html)
            continue
        if not s:
            i += 1
            continue
        # 문단: 연속된 일반 줄을 하나로 합침
        para = [s]
        i += 1
        while i < n and lines[i].strip() and not BLOCK_START.match(lines[i].strip()) \
                and not ITEM_RE.match(lines[i]):
            para.append(lines[i].strip())
            i += 1
        text = " ".join(para)
        # 다음 블록을 이끄는 라벨/도입부는 페이지 끝에 홀로 남기지 않음
        cls = ' class="lead"' if (re.fullmatch(r"\*\*.+\*\*:?", text) or text.endswith(":")) else ""
        out.append(f"<p{cls}>{inline(text)}</p>")
    return "\n".join(out)


CSS = """
@page { size: A4; margin: 20mm 18mm; }
* { box-sizing: border-box; }
body { font-family: "Apple SD Gothic Neo","Pretendard",-apple-system,"Noto Sans KR",sans-serif;
  color: #1f2933; line-height: 1.65; font-size: 10.5pt; margin: 0; -webkit-print-color-adjust: exact; }
h1 { font-size: 20pt; font-weight: 800; color: #0f2b46; margin: 0 0 4px; letter-spacing: -0.02em; line-height: 1.3; }
h2 { font-size: 14pt; font-weight: 700; color: #0f2b46; margin: 26px 0 10px; padding-bottom: 6px;
  border-bottom: 2px solid #14b8a6; }
h3 { font-size: 11.5pt; font-weight: 700; color: #16556b; margin: 18px 0 6px; }
h4 { font-size: 10.5pt; font-weight: 700; color: #16556b; margin: 14px 0 5px; }
p { margin: 7px 0; orphans: 3; widows: 3; }
strong { color: #0f2b46; font-weight: 700; }
em { color: #0b7285; font-style: normal; font-weight: 600; }
code { background: #eef2f5; padding: 1px 5px; border-radius: 3px; font-size: 9.5pt;
  font-family: "SF Mono",Menlo,monospace; color: #b03a2e; }
a { color: #0b7285; text-decoration: none; }
hr { border: none; border-top: 1px solid #dce3e8; margin: 20px 0; }
ul, ol { margin: 7px 0 7px 4px; padding-left: 20px; }
li { margin: 4px 0; }
ul ul, ol ol, ul ol, ol ul { margin: 3px 0 3px 2px; padding-left: 18px; }
blockquote { margin: 12px 0; padding: 10px 16px; background: #f0fdfa; border-left: 4px solid #14b8a6;
  color: #134e4a; border-radius: 0 4px 4px 0; }
blockquote p { margin: 2px 0; }
pre { background: #f5f7fa; border: 1px solid #e3e9ee; border-left: 3px solid #14b8a6; border-radius: 4px;
  padding: 10px 14px; margin: 10px 0; font-family: "SF Mono",Menlo,monospace; font-size: 8.8pt;
  line-height: 1.55; color: #334155; white-space: pre-wrap; word-break: keep-all; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 9.8pt; }
thead { display: table-header-group; }
th { background: #0f2b46; color: #fff; text-align: left; padding: 8px 10px; font-weight: 600; }
td { padding: 7px 10px; border-bottom: 1px solid #e3e9ee; vertical-align: top; }
tbody tr:nth-child(even) { background: #f7fafb; }
h1 + p { color: #52606d; font-size: 10pt; margin-top: 8px; }

/* ---- 페이지 브레이크 UX ---- */
/* 제목이 페이지 끝에 홀로 남지 않게: 다음 블록과 묶어서 넘김 */
h1, h2, h3, h4 { break-after: avoid-page; page-break-after: avoid; break-inside: avoid; }
/* 섹션 구분선(hr)도 뒤따르는 제목과 함께 이동 */
hr { break-after: avoid-page; page-break-after: avoid; }
/* 표·코드블록·인용 박스는 페이지 경계에서 자르지 않고 통째로 넘김 */
table, pre, blockquote { break-inside: avoid-page; page-break-inside: avoid; }
tr, li { break-inside: avoid; page-break-inside: avoid; }
/* 리스트/코드블록을 이끄는 라벨 문단은 첫 항목과 묶음 */
p.lead { break-after: avoid-page; page-break-after: avoid; }
"""


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    src = Path(sys.argv[1]).resolve()
    dst = Path(sys.argv[2]).resolve()
    keep_html = "--keep-html" in sys.argv[3:]
    if not src.exists():
        raise SystemExit(f"[에러] 입력 파일이 없습니다: {src}")
    chrome = find_chrome()

    body = convert(src.read_text(encoding="utf-8"))
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<style>{CSS}</style></head><body>{body}</body></html>"""
    tmp_html = dst.with_suffix(".html")
    tmp_html.write_text(doc, encoding="utf-8")
    try:
        subprocess.run(
            [chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
             f"--print-to-pdf={dst}", "--no-margins", tmp_html.as_uri()],
            check=True, capture_output=True, timeout=90,
        )
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"[에러] Chrome 렌더 실패: {exc.stderr.decode('utf-8', 'ignore')[:500]}")
    finally:
        if not keep_html:
            tmp_html.unlink(missing_ok=True)
    print(f"OK: {dst} ({dst.stat().st_size:,}B)")


if __name__ == "__main__":
    main()
