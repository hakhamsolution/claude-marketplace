#!/usr/bin/env python3
"""마크다운 → 스타일 HTML → PDF (Chrome 헤드리스). 한글 대응, 클라이언트 보고용 디자인.

사용법:
    python3 md2pdf.py <입력.md> <출력.pdf> [--keep-html]

지원 문법: h1-h4, 표, 순서/비순서 목록, 인용(>), 굵게/기울임/코드, 수평선.
지원하지 않는 것: 이미지, 중첩 목록, 코드블록(```), 링크. 필요하면 스킬 확장 섹션 참고.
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
    raise SystemExit(
        "[에러] Chrome/Chromium을 찾을 수 없습니다. CHROME_PATH 환경변수로 바이너리 경로를 지정하세요."
    )


def inline(text):
    text = _html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    return text


def convert(md):
    lines = md.split("\n")
    out = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.strip().startswith("|") and i + 1 < n and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            t = ["<table>", "<thead><tr>"]
            t += [f"<th>{inline(h)}</th>" for h in header]
            t += ["</tr></thead>", "<tbody>"]
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t += ["</tbody></table>"]
            out.append("".join(t))
            continue
        if re.match(r"^#{1,4}\s", line):
            lvl = len(line) - len(line.lstrip("#"))
            out.append(f"<h{lvl}>{inline(line.lstrip('#').strip())}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^---+\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        if line.strip().startswith(("- ", "* ")):
            items = []
            while i < n and lines[i].strip().startswith(("- ", "* ")):
                items.append(f"<li>{inline(lines[i].strip()[2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\d+\.\s", line.strip()):
            items = []
            while i < n and re.match(r"^\d+\.\s", lines[i].strip()):
                content = re.sub(r"^\d+\.\s", "", lines[i].strip())
                items.append("<li>" + inline(content) + "</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        if line.strip().startswith(">"):
            out.append(f"<blockquote>{inline(line.strip().lstrip('>').strip())}</blockquote>")
            i += 1
            continue
        if line.strip() == "":
            i += 1
            continue
        out.append(f"<p>{inline(line)}</p>")
        i += 1
    return "\n".join(out)


CSS = """
@page { size: A4; margin: 20mm 18mm; }
* { box-sizing: border-box; }
body { font-family: "Apple SD Gothic Neo","Pretendard",-apple-system,"Noto Sans KR",sans-serif;
  color: #1f2933; line-height: 1.65; font-size: 10.5pt; margin: 0; -webkit-print-color-adjust: exact; }
h1 { font-size: 21pt; font-weight: 800; color: #0f2b46; margin: 0 0 4px; letter-spacing: -0.02em; line-height: 1.25; }
h2 { font-size: 14pt; font-weight: 700; color: #0f2b46; margin: 26px 0 10px; padding-bottom: 6px;
  border-bottom: 2px solid #14b8a6; }
h3 { font-size: 11.5pt; font-weight: 700; color: #16556b; margin: 18px 0 6px; }
p { margin: 7px 0; }
strong { color: #0f2b46; font-weight: 700; }
em { color: #0b7285; font-style: normal; font-weight: 600; }
code { background: #eef2f5; padding: 1px 5px; border-radius: 3px; font-size: 9.5pt;
  font-family: "SF Mono",Menlo,monospace; color: #b03a2e; }
hr { border: none; border-top: 1px solid #dce3e8; margin: 20px 0; }
ul, ol { margin: 7px 0 7px 4px; padding-left: 20px; }
li { margin: 4px 0; }
blockquote { margin: 12px 0; padding: 10px 16px; background: #f0fdfa; border-left: 4px solid #14b8a6;
  color: #134e4a; border-radius: 0 4px 4px 0; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 9.8pt; }
th { background: #0f2b46; color: #fff; text-align: left; padding: 8px 10px; font-weight: 600; }
td { padding: 7px 10px; border-bottom: 1px solid #e3e9ee; vertical-align: top; }
tbody tr:nth-child(even) { background: #f7fafb; }
h1 + p { color: #52606d; font-size: 10pt; margin-top: 8px; }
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

    md = src.read_text(encoding="utf-8")
    body = convert(md)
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
