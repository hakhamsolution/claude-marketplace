#!/usr/bin/env python3
"""seo-audit 체크리스트 판정·점수 계산기. collect.sh의 summary.txt와 parse.py JSON으로 checklist.md 42개 항목을
판정하고 checklist.md 배점 규칙으로 점수·상한·등급을 낸다. 배점·심각도·상한·등급은 실행 때마다 checklist.md에서 읽는다.
항목별 판정 규칙(RULES, mode = auto·semi·manual)은 audit_rules.py에 있다.
checklist.md 문구가 정하지 않은 경우는 auto여도 UNSET. UNSET은 사람이 overrides.json에 적고 다시 돌린다.
종료 코드: 0 = 점수까지 냄, 3 = UNSET이 남음, 2 = 입력·체크리스트 오류. 표준 라이브러리만(Python 3.9 이상).
"""
import argparse
import json
import math
import os
import re
import sys
from collections import namedtuple
from fractions import Fraction

from audit_rules import (FAIL, INDUSTRY_TABLE, LOCATION_RE, NA, NM, PARTIAL, PASS, RULES, SEVERITY_CHANGES, UNSET, Ctx,
                         first, judge_item)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CHECKLIST = os.path.normpath(os.path.join(HERE, "..", "references", "checklist.md"))
EXPECTED_ITEMS = 42
EXIT_OK, EXIT_ERROR, EXIT_UNSET = 0, 2, 3
OVERRIDE_VERDICTS = (PASS, FAIL, PARTIAL, NA, NM)
LABEL = {PASS: "PASS", FAIL: "FAIL", PARTIAL: "부분 PASS", NA: "N/A", NM: "측정불가", UNSET: "미판정"}
CRITICAL = "치명"
DEDUCT_AREA = "S"  # 배점 규칙 2: "S 항목은 환산 후 점수에서 차감"

Item = namedtuple("Item", "id area name severity weight partial measure")
Checklist = namedtuple("Checklist", "items totals caps bands")


class InputError(Exception):
    """입력·체크리스트 오류. 종료 코드 2."""


def _read_text(path, what):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as e:
        raise InputError("%s 읽기 실패 (%s): %s" % (what, path, e))


# ---------------------------------------------------------------- checklist.md 파싱
_AREA_RE = re.compile(r"^## ([A-Z])\. ")
_ITEM_RE = re.compile(r"^\*\*([A-Z])-(\d{2}) (.+?)\*\* \[(치명|심각|주의|경미)\] \((-?\d+)점\)\s*$")
_PARTIAL_RE = re.compile(r"^- 부분(?: PASS)?\((\d+)점\)")
_MEASURE_RE = re.compile(r"^- 측정: (.+)$")
_TOTALS_RE = re.compile(r"총점 구성: (.+)$", re.M)
_CAP_ONE_RE = re.compile(r"치명 FAIL이 1개라도 있으면 최종 점수는 (\d+)점을 넘을 수 없다")
_CAP_MANY_RE = re.compile(r"치명 FAIL (\d+)개 이상이면 (\d+)점 상한")
_BAND_RE = re.compile(r"^\|\s*(\d+)~(\d+)\s*\|\s*(.+?)\s*\|\s*$")


def _parse_items(lines):
    items, area, cur = [], None, None
    for line in lines:
        if line.startswith("## "):
            m = _AREA_RE.match(line)
            area, cur = (m.group(1) if m else None), None
            continue
        m = _ITEM_RE.match(line)
        if m:
            cur = {"id": "%s-%s" % (m.group(1), m.group(2)), "letter": m.group(1), "area": area, "name": m.group(3),
                   "severity": m.group(4), "weight": int(m.group(5)), "partial": None, "measure": ""}
            items.append(cur)
        elif cur is not None and not line.strip():
            cur = None
        elif cur is not None:
            mp, mm = _PARTIAL_RE.match(line), _MEASURE_RE.match(line)
            if mp:
                cur["partial"] = int(mp.group(1))
            if mm:
                cur["measure"] = mm.group(1).strip()
    return items


def _parse_scoring(text):
    m = _TOTALS_RE.search(text)
    totals = {k: int(v) for k, v in re.findall(r"\b([A-Z])=(\d+)", m.group(1))} if m else {}
    m1, m2 = _CAP_ONE_RE.search(text), _CAP_MANY_RE.search(text)
    caps = ([(1, int(m1.group(1)))] if m1 else []) + ([(int(m2.group(1)), int(m2.group(2)))] if m2 else [])
    bands, in_grade = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            in_grade = line.startswith("## 등급")
        elif in_grade and _BAND_RE.match(line):
            mb = _BAND_RE.match(line)
            bands.append((int(mb.group(1)), int(mb.group(2)), mb.group(3)))
    return totals, caps, sorted(bands)


def _validate(items, totals, caps, bands):
    errs = [] if len(items) == EXPECTED_ITEMS else ["항목 수 %d개 (기대 %d개)" % (len(items), EXPECTED_ITEMS)]
    ids = [i["id"] for i in items]
    errs += ["중복 ID: %s" % x for x in sorted({x for x in ids if ids.count(x) > 1})]
    sums = {}
    for it in items:
        if it["area"] != it["letter"]:
            errs.append("%s가 '## %s.' 절 아래에 있음" % (it["id"], it["area"]))
        if (it["weight"] < 0) != (it["area"] == DEDUCT_AREA):
            errs.append("%s 배점 부호가 영역과 맞지 않음 (%d점)" % (it["id"], it["weight"]))
        if it["partial"] is not None and not 0 < it["partial"] < it["weight"]:
            errs.append("%s 부분 점수 %d점이 배점 범위 밖" % (it["id"], it["partial"]))
        if it["area"] != DEDUCT_AREA:
            sums[it["area"]] = sums.get(it["area"], 0) + it["weight"]
    if not totals:
        errs.append("배점 규칙의 '총점 구성' 줄을 찾지 못함")
    for area in sorted(set(sums) | set(totals)):
        if sums.get(area) != totals.get(area):
            errs.append("영역 %s 항목 배점 합 %s점 ≠ 총점 구성에 적힌 %s점" % (area, sums.get(area), totals.get(area)))
    if len(caps) != 2:
        errs.append("상한 규칙 문장(치명 FAIL 1개·N개 이상)을 찾지 못함")
    if not bands or bands[0][0] != 0 or bands[-1][1] != 100 or any(b[0] != a[1] + 1 for a, b in zip(bands, bands[1:])):
        errs.append("등급표가 0~100을 빈틈없이 덮지 않음: %s" % [(lo, hi) for lo, hi, _ in bands])
    return errs


def load_checklist(path):
    text = _read_text(path, "checklist.md")
    raw = _parse_items(text.splitlines())
    totals, caps, bands = _parse_scoring(text)
    errs = _validate(raw, totals, caps, bands)
    if errs:
        raise InputError("checklist.md 파싱 결과가 기대와 다름:\n  - " + "\n  - ".join(errs))
    items = [Item(i["id"], i["area"], i["name"], i["severity"], i["weight"], i["partial"], i["measure"]) for i in raw]
    return Checklist(items, totals, caps, bands)


# ---------------------------------------------------------------- summary.txt 파싱 (collect.sh 출력 형식)
_SUMMARY_LINES = tuple((re.compile(p), keys) for p, keys in (
    (r"^== SEO 수집 시작: (\S+) \(host=([^,]*), bare=([^)]*)\) ==$", ("base", "host", "bare")),
    (r"^\[main\] size_bytes=(\d+)$", ("main_size_bytes",)),
    (r"^\[robots\] bytes=(\d+) lines=(\d+) disallow_count=(\d*) sitemap_directive=(.*)$",
     ("robots_bytes", "robots_lines", "robots_disallow_count", "robots_sitemap_directive")),
    (r"^\[sitemap\] url=(\S*) status=(\d{3})$", ("sitemap_url", "sitemap_status")),
    (r"^\[sitemap-retry\] url=(\S*) status=(\d{3})$", ("sitemap_retry_url", "sitemap_retry_status")),
    (r"^\[sitemap\] loc_count=(\d+) is_index=(\d+) lastmod_unique_values=(\d+)$",
     ("sitemap_loc_count", "sitemap_is_index", "sitemap_lastmod_unique")),
    (r"^\[404test\] status=(\d{3}) location=(.*)$", ("notfound_status", "notfound_location")),
    (r"^\[m-subdomain\] https=(\d{3}) http=(\d{3}) ->\s?(.*)$", ("m_https", "m_http", "m_http_redirect")),
    (r"^\[perf\] gzip_transfer_bytes=(\d+) http_version=(\S*)$", ("gzip_transfer_bytes", "http_version")),
    (r"^\[perf\] hsts=(.*)$", ("hsts",)),
    (r"^\[perf\] cache_control=(.*)$", ("cache_control",)),
    (r"^\[aeo\] llms\.txt_status=(\d{3})$", ("llms_status",)),
))
_INT_KEYS = {"main_size_bytes", "robots_bytes", "robots_lines", "robots_disallow_count",
             "sitemap_loc_count", "sitemap_is_index", "sitemap_lastmod_unique", "gzip_transfer_bytes"}
_CHILD_RE = re.compile(r"^\[sitemap-child\] (\S+) loc_count=(\d+)$")
_REDIRECT_RE = re.compile(r"^(https?://\S+) => \[(.*?)\] (.*?) ?=> 최종: (\S*) (\d{3})$")
_STATUS_RE = re.compile(r"HTTP/[\d.]+ (\d{3})")


def parse_summary(text):
    s, redirects = {"sitemap_children": []}, []
    for line in (raw.rstrip() for raw in text.splitlines()):
        m, c = _REDIRECT_RE.match(line), _CHILD_RE.match(line)
        if m:
            st, loc = _STATUS_RE.search(m.group(2)), LOCATION_RE.match(m.group(3).strip())
            redirects.append({"variant": m.group(1), "status": st.group(1) if st else "",
                              "location": loc.group(1) if loc else "", "final": m.group(4), "final_code": m.group(5)})
        elif c:
            s["sitemap_children"].append((c.group(1), int(c.group(2))))
        else:
            for pat, keys in _SUMMARY_LINES:
                hit = pat.match(line)
                if hit:
                    s.update((k, int(v) if k in _INT_KEYS and v.isdigit() else v.strip()) for k, v in zip(keys, hit.groups()))
                    break
    if len(redirects) == 4:  # collect.sh는 http/https × www/비www 4줄을 쓴다
        s["redirects"] = redirects
    return s


# ---------------------------------------------------------------- override·점수·출력
def _check_override(oid, o, rows, partial_ok, heading):
    v, ev = (o.get("verdict"), o.get("evidence")) if isinstance(o, dict) else (None, None)
    has_sev = isinstance(o, dict) and "severity" in o
    sev = o.get("severity") if has_sev else None
    sev_ok = tuple(SEVERITY_CHANGES.get(oid, ())) + (heading.get(oid),)  # 허용 표의 등급과 머리말 등급(기본값을 적어도 된다)
    return first((oid not in rows, "%s: 체크리스트에 없는 ID" % oid),
                 (not isinstance(o, dict), '%s: {"verdict", "evidence"} 객체가 아님' % oid),
                 (v not in OVERRIDE_VERDICTS, "%s: verdict는 %s 가운데 하나 (받은 값 %r)" % (oid, ", ".join(OVERRIDE_VERDICTS), v)),
                 (v == PARTIAL and oid not in partial_ok, "%s: 부분 점수가 없는 항목이라 PARTIAL을 쓸 수 없음" % oid),
                 (not isinstance(ev, str) or not ev.strip(), "%s: evidence가 비어 있음 — 판정 근거를 적는다" % oid),
                 (has_sev and oid not in SEVERITY_CHANGES,
                  "%s: severity를 줄 수 없는 항목 — 체크리스트가 FAIL 조건에서 등급 변경을 적은 %s만 받는다" % (oid, ", ".join(sorted(SEVERITY_CHANGES)))),
                 (has_sev and sev not in sev_ok, "%s: severity는 %s 가운데 하나 (받은 값 %r)" % (oid, ", ".join(map(str, sev_ok)), sev)),
                 (has_sev and v != FAIL, "%s: severity는 verdict가 FAIL일 때만 붙인다 (받은 판정 %s)" % (oid, v)), None)


def apply_overrides(rows, overrides, items, allow_auto):
    by_id = {r["id"]: r for r in rows}
    partial_ok = {it.id for it in items if it.partial is not None}
    heading = {it.id: it.severity for it in items}
    errs, warns = [], []
    for oid in sorted(overrides):
        err = _check_override(oid, overrides[oid], by_id, partial_ok, heading)
        if err:
            errs.append(err)
            continue
        row, verdict, ev = by_id[oid], overrides[oid]["verdict"], overrides[oid]["evidence"].strip()
        sev = overrides[oid].get("severity", heading[oid])  # 안 주면 머리말 등급. 스크립트가 낮춘 등급(O-07·P-01)은 새 판정에 이어지지 않는다
        if row["verdict"] == UNSET:
            row.update(verdict=verdict, reason=ev, todo=None, source="override", severity=sev)
        elif row["verdict"] == verdict and ("severity" not in overrides[oid] or sev == row["severity"]):
            warns.append("%s: 스크립트 판정과 같은 override(%s)라 무시함" % (oid, LABEL[verdict]))
        elif allow_auto:
            row.update(machine_verdict=row["verdict"], machine_reason=row["reason"], machine_severity=row["severity"],
                       verdict=verdict, reason=ev, todo=None, source="override", overridden=True, severity=sev)
        elif row["verdict"] == verdict:
            errs.append("%s: 스크립트가 확정한 severity(%s)를 %s로 바꾸려 함 — 측정값을 다시 확인하거나 --allow-override-auto를 붙인다"
                        % (oid, row["severity"], sev))
        else:
            errs.append("%s: 스크립트가 %s로 확정한 판정을 %s로 바꾸려 함 — 측정값을 다시 확인하거나 --allow-override-auto를 붙인다"
                        % (oid, LABEL[row["verdict"]], LABEL[verdict]))
    if errs:
        raise InputError("overrides 오류:\n  - " + "\n  - ".join(errs))
    return warns


def round_half_up(x):
    """배점 규칙 5 "소수점은 반올림해 정수로". Fraction으로 정확히 계산한다(0.5는 올림)."""
    return math.floor(x + Fraction(1, 2)) if x >= 0 else -math.floor(-x + Fraction(1, 2))


def cap_for(critical_count, caps):
    return min((cap for threshold, cap in caps if critical_count >= threshold), default=None)


def grade_for(final, bands):
    return next((label for lo, hi, label in bands if lo <= final <= hi), None)


def compute_score(cl, rows, partial=False):
    verdicts = {r["id"]: r["verdict"] for r in rows}
    pending = UNSET in verdicts.values()
    if pending and not partial:
        return None
    earned, applicable, deduction, critical = 0, 0, 0, 0
    for it in cl.items:
        v = verdicts[it.id]
        critical += v == FAIL and it.severity == CRITICAL
        if it.area == DEDUCT_AREA:
            deduction += -it.weight if v == FAIL else 0
        elif v in (PASS, FAIL, PARTIAL):  # 규칙 4: N/A·측정불가(와 --partial의 UNSET)는 분모에서 제외
            applicable += it.weight
            earned += {PASS: it.weight, PARTIAL: it.partial or 0}.get(v, 0)
    if applicable == 0:
        raise InputError("적용 가능한 항목이 없어 점수를 낼 수 없음 (전부 N/A·측정불가·UNSET)")
    percent = Fraction(earned * 100, applicable)  # 규칙 1: 획득점 / 적용가능 총점 × 100
    cap = cap_for(critical, cl.caps)              # 규칙 3: 최종 점수 상한. S 차감(규칙 2) 뒤에 건다 — 순서는 문구로 정해지지 않음
    value = percent - deduction if cap is None else min(percent - deduction, Fraction(cap))
    final = round_half_up(value)                  # 규칙 5
    score = {"earned": earned, "applicable": applicable, "percent": round(float(percent), 2), "deduction": deduction,
             "cap": cap, "final": final, "grade": grade_for(final, cl.bands)}
    score.update({"provisional": pending} if partial else {})
    return score


def build_output(cl, rows, partial, warnings):
    score = compute_score(cl, rows, partial)
    if score and score["grade"] is None:
        warnings.append("최종 점수 %d가 등급표(0~100) 밖 — 규칙에 하한이 없어 그대로 둠" % score["final"])
    critical = {it.id for it in cl.items if it.severity == CRITICAL}
    fails = [r["id"] for r in rows if r["verdict"] == FAIL]
    return {"items": rows, "unset": [r["id"] for r in rows if r["verdict"] == UNSET], "score": score,
            "fail_ids": fails, "critical_fail_ids": [i for i in fails if i in critical], "warnings": warnings}


def render_md(out):
    """report-template.md 부록 A 표 (| ID | 항목 | 판정 | 측정값 요약 |)."""
    def cell(text):
        return re.sub(r"\s+", " ", str(text)).replace("|", "\\|").strip()
    lines = ["| ID | 항목 | 판정 | 측정값 요약 |", "|---|---|---|---|"]
    for r in out["items"]:
        text = (r["todo"] or [""])[0] if r["verdict"] == UNSET else r["reason"]
        lines.append("| %s | %s | %s | %s |" % (r["id"], cell(r["name"]), LABEL[r["verdict"]], cell(text)))
    return "\n".join(lines)


# ---------------------------------------------------------------- 입출력
def _read_json(path, what):
    try:
        data = json.loads(_read_text(path, what))
    except ValueError as e:
        raise InputError("%s 읽기 실패 (%s): %s" % (what, path, e))
    if not isinstance(data, dict):
        raise InputError("%s가 JSON 객체가 아님: %s" % (what, path))
    return data


_SUB_FILE_RE = re.compile(r"^sub_(\d+)\.json$")


def sub_dir_files(path):
    """--sub-dir: 폴더 안의 sub_<번호>.json을 번호순(sub_2가 sub_10 앞)으로. 하나도 없으면 빈 목록, 폴더가 아니면 오류."""
    if not os.path.isdir(path):
        raise InputError("--sub-dir이 폴더가 아님: %s" % path)
    found = []
    for name in os.listdir(path):
        m = _SUB_FILE_RE.match(name)
        if m:
            found.append((int(m.group(1)), name))
    return [os.path.join(path, name) for _, name in sorted(found)]


def load_inputs(args):
    main = _read_json(args.parse, "--parse")
    paths = list(args.sub or []) + (sub_dir_files(args.sub_dir) if args.sub_dir else [])
    subs = [("하위%d(%s)" % (i, os.path.basename(p)), _read_json(p, "--sub")) for i, p in enumerate(paths, 1)]
    summary = parse_summary(_read_text(args.summary, "--summary"))
    if "base" not in summary:
        raise InputError("--summary에서 첫 줄(== SEO 수집 시작: …)을 찾지 못함 — collect.sh의 summary.txt인지 확인")
    return Ctx(main, subs, summary, args.industry)


def check_rules(cl):
    ids, rule_ids = {it.id for it in cl.items}, set(RULES)
    if ids != rule_ids:
        raise InputError("RULES와 checklist.md의 ID가 다름: 표에만 %s, 체크리스트에만 %s"
                         % (sorted(rule_ids - ids), sorted(ids - rule_ids)))


def build_parser():
    p = argparse.ArgumentParser(description="seo-audit 체크리스트 판정·점수 계산 (checklist.md 배점 규칙 적용)")
    p.add_argument("--parse", required=True, help="메인 페이지 parse.py 출력 JSON")
    p.add_argument("--summary", required=True, help="collect.sh의 summary.txt")
    p.add_argument("--sub", nargs="+", action="extend", metavar="SUB_JSON", help="하위 페이지 parse.py 출력 JSON들")
    p.add_argument("--sub-dir", metavar="DIR", help="DIR 안의 sub_<번호>.json을 번호순으로 읽어 --sub 뒤에 붙인다")
    p.add_argument("--industry", help="aeo-geo.md 업종표의 업종명: " + ", ".join(INDUSTRY_TABLE))
    p.add_argument("--overrides", help='직접 판정 JSON: {"T-07": {"verdict": "PASS", "evidence": "근거"}}. '
                   '선택 "severity"는 FAIL 판정의 %s에만(체크리스트가 FAIL 조건에서 등급 변경을 적은 항목)' % ", ".join(sorted(SEVERITY_CHANGES)))
    p.add_argument("--allow-override-auto", action="store_true", help="스크립트가 확정한 판정도 overrides로 바꾸게 허용 (출력에 overridden: true)")
    p.add_argument("--partial", action="store_true", help="UNSET을 분모에서 빼고 잠정 점수(provisional) 계산")
    p.add_argument("--format", choices=("json", "md"), default="json", help="md = 리포트 부록 A 판정표")
    p.add_argument("--checklist", default=DEFAULT_CHECKLIST, help="checklist.md 경로")
    return p


def run(args):
    cl = load_checklist(args.checklist)
    check_rules(cl)
    ctx = load_inputs(args)
    warnings = ["업종 '%s'이 업종표에 없음 — A-01·L 항목은 직접 판정" % args.industry] if args.industry and ctx.row is None else []
    rows = [judge_item(it, ctx) for it in cl.items]
    overrides = _read_json(args.overrides, "--overrides") if args.overrides else {}
    warnings += apply_overrides(rows, overrides, cl.items, args.allow_override_auto)
    return build_output(cl, rows, args.partial, warnings)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        out = run(args)
    except InputError as e:
        print("오류: %s" % e, file=sys.stderr)
        return EXIT_ERROR
    for w in out["warnings"]:
        print("경고: %s" % w, file=sys.stderr)
    print(render_md(out) if args.format == "md" else json.dumps(out, ensure_ascii=False, indent=2))
    return EXIT_UNSET if out["unset"] else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
