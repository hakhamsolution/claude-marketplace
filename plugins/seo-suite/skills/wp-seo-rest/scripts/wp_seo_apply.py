#!/usr/bin/env python3
"""WordPress + Rank Math SEO REST 자동화 도구 (앱 비밀번호, stdlib only).

example-edu.co.kr·example-client.com 두 프로젝트의 실전 스크립트를 통합·일반화했다.
requests 라이브러리에 의존하지 않는다(호출 환경에 미설치일 수 있음 — 실측).

.env (실행 디렉토리 또는 --env-file로 지정, 아래 키 중 하나씩):
    WP_BASE 또는 WP_SITE_URL      예: https://example.com
    WP_USER 또는 WP_USERNAME
    WP_APP_PASSWORD               앱 비밀번호(공백 포함 그대로 또는 붙여서)

사용 예:
    python3 wp_seo_apply.py check
    python3 wp_seo_apply.py backup --type post --ids 12,34 --out backup.json
    python3 wp_seo_apply.py meta --file final_copy.json           # dry-run
    python3 wp_seo_apply.py meta --file final_copy.json --apply
    python3 wp_seo_apply.py alt --file curated_alt.json --apply
    python3 wp_seo_apply.py trash --type post --ids 12,34 --apply
    python3 wp_seo_apply.py restore 12 post
    python3 wp_seo_apply.py noindex --type post --ids 56,57 --apply
    python3 wp_seo_apply.py redirect --file redirects.json --apply
    python3 wp_seo_apply.py verify-redirect /old-path/ example.com/new-path/
    python3 wp_seo_apply.py comment --file comments.json --apply

입력 파일 형식:
    meta:     [{"id": 12, "type": "post", "title": "...", "description": "..."}]
    alt:      [{"media_id": 34, "alt": "..."}]
    redirect: [{"object_id": 12, "source_path": "old-slug", "dest_url": "https://.../new/"}]
    comment:  [{"post_id": 12, "content": "..."}]

안전 규칙:
    - 삭제는 항상 휴지통(force 미사용). 영구삭제 명령 없음.
    - meta/alt/noindex/redirect는 --apply 없으면 dry-run만 출력.
    - redirect는 적용 후 자동으로 HEAD 검증(301 + Location 확인)까지 수행.
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CTX = ssl.create_default_context()  # TLS 검증 항상 활성 (자격증명 보호)
TIMEOUT = 30


# ── 설정 로드 ──────────────────────────────────────────────────────
def load_env(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"[에러] .env 파일이 없습니다: {path}")
    env = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        # 값 뒤 인라인 주석(공백 2개 이상 또는 탭 + #) 제거 — 실측 함정
        v = re.split(r"\s{2,}#|\t#", v)[0].strip().strip('"').strip("'")
        env[k.strip()] = v
    return env


class Config:
    def __init__(self, env: dict):
        self.base = (env.get("WP_BASE") or env.get("WP_SITE_URL") or "").rstrip("/")
        self.user = env.get("WP_USER") or env.get("WP_USERNAME") or ""
        self.app_password = (env.get("WP_APP_PASSWORD") or "").strip()
        missing = [k for k, v in (("WP_BASE/WP_SITE_URL", self.base),
                                   ("WP_USER/WP_USERNAME", self.user),
                                   ("WP_APP_PASSWORD", self.app_password)) if not v]
        if missing:
            raise SystemExit(f"[에러] .env에 값이 비어 있습니다: {', '.join(missing)}")

    @property
    def auth_header(self) -> str:
        import base64
        return "Basic " + base64.b64encode(f"{self.user}:{self.app_password}".encode()).decode()


# ── HTTP 헬퍼 ──────────────────────────────────────────────────────
def api(cfg: Config, path: str, method: str = "GET", data: dict | None = None,
        form: bool = False, timeout: int = TIMEOUT):
    url = path if path.startswith("http") else cfg.base + "/wp-json" + path
    headers = {"Authorization": cfg.auth_header, "User-Agent": "wp-seo-apply"}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data, doseq=True).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=CTX)
        return r.status, json.loads(r.read().decode("utf-8", "ignore") or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:400]
    except Exception as e:  # noqa: BLE001
        return None, str(e)


def head_request(url: str, timeout: int = 20):
    """리다이렉트를 따라가지 않고 첫 응답의 status·Location만 본다."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=CTX))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}, method="HEAD")
    try:
        r = opener.open(req, timeout=timeout)
        return r.status, r.headers.get("Location", "")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "")
    except Exception as e:  # noqa: BLE001
        return None, str(e)


# ── check ──────────────────────────────────────────────────────────
def cmd_check(cfg: Config, _args):
    st, me = api(cfg, "/wp/v2/users/me?_fields=id,name,roles")
    print(f"인증: HTTP={st} {me}")
    st, rm = api(cfg, "/rankmath/v1")
    routes = list(rm.get("routes", {}).keys()) if isinstance(rm, dict) else []
    print(f"rankmath/v1: HTTP={st}  라우트 {len(routes)}개"
          + (f" (updateRedirection 포함: {'/rankmath/v1/updateRedirection' in routes})" if routes else ""))


# ── backup ─────────────────────────────────────────────────────────
def cmd_backup(cfg: Config, args):
    ids = [int(x) for x in args.ids.split(",") if x.strip()]
    endpoint = "pages" if args.type == "page" else f"{args.type}s" if not args.type.endswith("s") else args.type
    snapshot = {}
    for oid in ids:
        st, obj = api(cfg, f"/wp/v2/{endpoint}/{oid}?context=edit")
        if st != 200:
            snapshot[str(oid)] = {"error": f"HTTP {st}", "detail": obj}
            continue
        snapshot[str(oid)] = {
            "slug": obj.get("slug"), "status": obj.get("status"),
            "title": (obj.get("title") or {}).get("raw", ""),
            "content": (obj.get("content") or {}).get("raw", ""),
            "link": obj.get("link"),
        }
    out = Path(args.out)
    out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"백업 저장: {out} ({len(snapshot)}건)")


# ── meta (title/description) ──────────────────────────────────────
def cmd_meta(cfg: Config, args):
    items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    for it in items:
        oid, otype = it["id"], it.get("type", "post")
        title, desc = it.get("title", ""), it.get("description", "")
        if not args.apply:
            print(f"  [dry-run] {otype}#{oid}\n    title({len(title)}자): {title}\n    desc({len(desc)}자): {desc}")
            continue
        data = {"objectType": otype, "objectID": oid}
        if title:
            data["meta[rank_math_title]"] = title
        if desc:
            data["meta[rank_math_description]"] = desc
        st, res = api(cfg, "/rankmath/v1/updateMeta", method="POST", form=True, data=data)
        print(f"  [{'OK' if st == 200 else 'FAIL'}] {otype}#{oid} HTTP={st} {str(res)[:100]}")


# ── alt ────────────────────────────────────────────────────────────
def cmd_alt(cfg: Config, args):
    items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    for it in items:
        mid, alt = it["media_id"], (it.get("alt") or "").strip()
        if not alt:
            continue
        if not args.apply:
            print(f"  [dry-run] media#{mid} alt ← '{alt}'")
            continue
        st, res = api(cfg, f"/wp/v2/media/{mid}", method="POST", data={"alt_text": alt})
        print(f"  [{'OK' if st == 200 else 'FAIL'}] media#{mid} HTTP={st}")


# ── trash / restore ───────────────────────────────────────────────
def cmd_trash(cfg: Config, args):
    ids = [int(x) for x in args.ids.split(",") if x.strip()]
    endpoint = "pages" if args.type == "page" else f"{args.type}s" if not args.type.endswith("s") else args.type
    for oid in ids:
        st, cur = api(cfg, f"/wp/v2/{endpoint}/{oid}?_fields=id,status,title,link")
        if st != 200:
            print(f"  [{endpoint}#{oid}] 조회 실패 {st} {cur}")
            continue
        title = (cur.get("title") or {}).get("rendered", "")
        if cur.get("status") == "trash":
            print(f"  [{endpoint}#{oid}] 이미 휴지통: {title}")
            continue
        if not args.apply:
            print(f"  [dry-run] {endpoint}#{oid} '{title}' → 휴지통 예정 ({cur.get('link')})")
            continue
        st2, res = api(cfg, f"/wp/v2/{endpoint}/{oid}", method="DELETE")  # force 없음 = 휴지통
        ok = st2 == 200
        print(f"  [{'OK' if ok else 'FAIL'}] {endpoint}#{oid} '{title}' → trash HTTP={st2}"
              + ("" if ok else f" {res}"))


def cmd_restore(cfg: Config, args):
    endpoint = "pages" if args.type == "page" else f"{args.type}s"
    st, res = api(cfg, f"/wp/v2/{endpoint}/{args.id}", method="POST", data={"status": "publish"})
    print(f"restore {endpoint}#{args.id}: HTTP={st} {str(res)[:200]}")


# ── noindex ────────────────────────────────────────────────────────
def cmd_noindex(cfg: Config, args):
    ids = [int(x) for x in args.ids.split(",") if x.strip()]
    for oid in ids:
        if not args.apply:
            print(f"  [dry-run] {args.type}#{oid} → rank_math_robots=noindex 예정")
            continue
        st, res = api(cfg, "/rankmath/v1/updateMeta", method="POST", form=True, data={
            "objectType": args.type, "objectID": oid, "meta[rank_math_robots][]": "noindex",
        })
        print(f"  [{'OK' if st == 200 else 'FAIL'}] {args.type}#{oid} noindex HTTP={st} {str(res)[:120]}")


# ── redirect (실측 정정 규칙 반영 + 자동 검증) ────────────────────
def cmd_redirect(cfg: Config, args):
    """
    실측 규칙 (example-edu·example-client 두 Rank Math 버전에서 공통 확인):
    - objectID는 반드시 "실존하는" post/page ID여야 한다. 0을 주면 일부 버전에서
      400 "유효하지 않은 파라미터: objectID"로 즉시 거부된다.
    - redirectionSources는 objectID의 permalink에서 자동 유도되지 않는다.
      명시적으로 넣지 않으면 일부 버전은 200 + "생성됨" 메시지를 주면서
      실제로는 빈 소스로 무효 저장한다(리다이렉트가 동작하지 않음).
      → 반드시 redirectionSources[]를 슬래시 없는 슬러그/패턴으로 명시할 것.
    - 적용 후 반드시 실제 HEAD 요청으로 301+Location을 재확인한다(무효 저장이
      조용히 성공한 것처럼 보이는 사고를 막기 위함).
    """
    items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    for it in items:
        oid = it["object_id"]
        src = it["source_path"].strip("/")
        dest = it["dest_url"]
        if not args.apply:
            print(f"  [dry-run] objectID={oid} /{src}/ → {dest}")
            continue
        st, res = api(cfg, "/rankmath/v1/updateRedirection", method="POST", form=True, data={
            "objectID": oid, "objectType": "post",
            "redirectionUrl": dest, "redirectionSources[]": src,
            "redirectionType": "301", "hasRedirect": "true",
        })
        ok = st == 200
        print(f"  [{'OK' if ok else 'FAIL'}] objectID={oid} /{src}/ → {dest} HTTP={st} {str(res)[:120]}")
        if ok:
            check_url = cfg.base.rstrip("/") + "/" + src + "/"
            vst, loc = head_request(check_url)
            verified = vst == 301 and dest.split("//", 1)[-1].split("/", 1)[0] in (loc or "")
            print(f"    검증: HTTP={vst} Location={loc[:80]}  {'✅ 확인됨' if verified else '⚠️  재확인 필요(빈 소스로 무효 저장됐을 수 있음)'}")


# ── comment ────────────────────────────────────────────────────────
def cmd_comment(cfg: Config, args):
    items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    for it in items:
        pid, content = it["post_id"], it["content"]
        if not args.apply:
            print(f"  [dry-run] post#{pid} 댓글({len(content)}자): {content[:80]}...")
            continue
        st, res = api(cfg, "/wp/v2/comments", method="POST", data={"post": pid, "content": content})
        cid = res.get("id") if isinstance(res, dict) else None
        status = res.get("status") if isinstance(res, dict) else None
        print(f"  [{'OK' if st == 201 else 'FAIL'}] post#{pid} → comment#{cid} status={status} HTTP={st}"
              + ("" if st == 201 else f" {str(res)[:150]}"))


def cmd_verify_redirect(_cfg: Config, args):
    url = args.url if args.url.startswith("http") else "https://" + args.url
    st, loc = head_request(url)
    ok = st == 301 and args.expect_substr in (loc or "")
    print(f"HTTP={st}  Location={loc}")
    print("✅ 검증 통과" if ok else "❌ 기대와 다름 — 리다이렉트 미적용 또는 목적지 불일치")


# ── 엔트리포인트 ───────────────────────────────────────────────────
def build_parser():
    p = argparse.ArgumentParser(description="WordPress + Rank Math SEO REST 자동화")
    p.add_argument("--env-file", default=".env", help="기본: 실행 디렉토리의 .env")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="인증·rankmath 라우트 확인")

    b = sub.add_parser("backup", help="변경 전 스냅샷 저장")
    b.add_argument("--type", required=True, choices=["post", "page"])
    b.add_argument("--ids", required=True)
    b.add_argument("--out", required=True)

    m = sub.add_parser("meta", help="title/description 적용")
    m.add_argument("--file", required=True)
    m.add_argument("--apply", action="store_true")

    a = sub.add_parser("alt", help="이미지 alt 적용")
    a.add_argument("--file", required=True)
    a.add_argument("--apply", action="store_true")

    tr = sub.add_parser("trash", help="휴지통 이동(영구삭제 아님)")
    tr.add_argument("--type", required=True)
    tr.add_argument("--ids", required=True)
    tr.add_argument("--apply", action="store_true")

    rs = sub.add_parser("restore", help="휴지통 복구")
    rs.add_argument("id", type=int)
    rs.add_argument("type")

    ni = sub.add_parser("noindex", help="rank_math_robots noindex 적용")
    ni.add_argument("--type", required=True)
    ni.add_argument("--ids", required=True)
    ni.add_argument("--apply", action="store_true")

    rd = sub.add_parser("redirect", help="301 리다이렉트 등록 + 자동 검증")
    rd.add_argument("--file", required=True)
    rd.add_argument("--apply", action="store_true")

    vr = sub.add_parser("verify-redirect", help="기존 리다이렉트 재검증")
    vr.add_argument("url")
    vr.add_argument("expect_substr", help="Location에 포함돼야 할 문자열(예: example.com/new/)")

    cm = sub.add_parser("comment", help="댓글 작성(관리자 계정, 보통 자동승인)")
    cm.add_argument("--file", required=True)
    cm.add_argument("--apply", action="store_true")

    return p


COMMANDS = {
    "check": cmd_check, "backup": cmd_backup, "meta": cmd_meta, "alt": cmd_alt,
    "trash": cmd_trash, "restore": cmd_restore, "noindex": cmd_noindex,
    "redirect": cmd_redirect, "verify-redirect": cmd_verify_redirect,
    "comment": cmd_comment,
}


def main():
    args = build_parser().parse_args()
    if args.cmd == "verify-redirect":
        cmd_verify_redirect(None, args)
        return 0
    cfg = Config(load_env(Path(args.env_file)))
    COMMANDS[args.cmd](cfg, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
