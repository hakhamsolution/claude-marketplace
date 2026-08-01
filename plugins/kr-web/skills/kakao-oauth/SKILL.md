---
name: kakao-oauth
description: |
  Kakao OAuth 2.0 로그인 구현 가이드. 카카오 소셜 로그인, 카카오 인증, Kakao login 구현 시 사용.
  Nuxt 3/4 (Nitro/H3), Next.js (App Router), FastAPI 프레임워크별 구현 패턴과 치명적 함정 포함.
  Use when: (1) 카카오 로그인 구현, (2) 카카오 OAuth 콜백 처리, (3) 카카오 로그인 디버깅,
  (4) "kakao", "카카오 로그인", "카카오 인증", "소셜 로그인" 키워드가 포함된 요청.
---

# Kakao OAuth 2.0 구현 가이드

## OAuth 플로우

```
[사용자] → GET /api/auth/kakao → 302 → kauth.kakao.com/oauth/authorize
                                                    ↓
[사용자] ← 302 ← /api/auth/kakao/callback?code=xxx ←
                        ↓
              POST kauth.kakao.com/oauth/token (code → access_token)
                        ↓
              GET kapi.kakao.com/v2/user/me (프로필 조회)
                        ↓
              세션/JWT 생성 → 302 → / (홈)
```

## 치명적 함정 (반드시 숙지)

### 1. Nitro/H3 API 라우트에서 sendRedirect JSON 직렬화 버그

**증상**: 리다이렉트 대신 `{"body":"<html>...meta refresh...</html>"}` JSON 응답 (HTTP 200)

**원인**: `server/api/` 경로의 Nitro 핸들러에서 `sendRedirect()`가 정상 302를 반환하지 못함.
- `return sendRedirect()` → HTML이 JSON으로 직렬화 (HTTP 200)
- `await sendRedirect()` → 204 No Content
- `setResponseStatus(302)` + `setResponseHeader('Location')` → Nitro가 200으로 덮어씀

**확실한 수정**:

**H3 v2 (Nuxt 4)** — `redirect()` 사용 (권장):
```ts
import { redirect } from 'h3'

// redirect()는 HTTPResponse 객체를 반환. 반드시 return과 함께 사용.
return redirect('/target-url', 302)
```

**H3 v1 (Nuxt 3)** — `writeHead()` 직접 사용:
```ts
// WRONG - 전부 실패
return sendRedirect(event, url, 302)    // → 200 + JSON
await sendRedirect(event, url, 302)     // → 204
setResponseStatus(event, 302)           // → 200 (Nitro가 덮어씀)

// CORRECT - writeHead로 직접 제어
event.node.res.writeHead(302, { Location: url })
event.node.res.end()
```

> **H3 버전 확인**: `node_modules/h3/package.json`에서 버전 확인. v2+이면 `redirect()` 사용, v1이면 `writeHead()` 사용.

### 2. Redirect URI 불일치

카카오 개발자 콘솔의 Redirect URI와 코드의 redirect_uri가 정확히 일치해야 함.
- 프로토콜 (http vs https)
- 포트 번호
- 경로 (trailing slash 포함)

### 3. 카카오 앱 설정 필수 항목

1. **카카오 개발자 콘솔** → 앱 설정 → 플랫폼 → Web → 사이트 도메인 등록
2. **카카오 로그인** → 활성화 설정 ON
3. **카카오 로그인** → Redirect URI 등록
4. **동의항목** → `account_email` 선택 (이메일 수집 시)
5. **보안** → Client Secret 발급 (선택이지만 권장)

### 4. Nitro/H3 콜백에서 getQuery() Invalid URL 에러 (H3 v1 한정)

**증상**: 콜백 라우트에서 500 에러, `TypeError: Invalid URL`

**원인**: H3 v1의 `getQuery()`가 `writeHead()` 방식과 함께 사용 시 상대 경로만 전달되어 실패.

**H3 v2 수정**: `redirect()` 사용 시 `getQuery()`가 정상 동작하므로 문제 없음:
```ts
import { getQuery, redirect } from 'h3'
const query = getQuery(event)
const code = query.code as string | undefined
```

**H3 v1 수정**: `event.node.req.url`에서 직접 파싱:
```ts
const url = new URL(event.node.req.url ?? '/', 'http://localhost')
const code = url.searchParams.get('code')
const error = url.searchParams.get('error')
```

### 5. 프론트엔드 링크는 `<a>` 태그 사용

SPA 라우터(`<router-link>`, `<Link>`)가 아닌 일반 `<a>` 태그로 서버 API 직접 호출:
```html
<a href="/api/auth/kakao">카카오 로그인</a>
```

### 6. 환경변수 trailing newline → KOE101 (echo 함정)

**증상**: `KOE101 앱 관리자 설정 오류`. 카카오 콘솔 설정은 정상인데 로그인 실패.

**원인**: `echo "value" | vercel env add` 또는 `echo "value" | wrangler secret put` 등에서 `echo`가 자동으로 `\n`(개행)을 추가하여 환경변수 값 끝에 보이지 않는 `\n`이 포함됨.

- `client_id=ecd52582...c1d4%0A` ← `%0A`가 개행
- `redirect_uri=https://example.com%0A/api/...` ← URL 중간에 개행

카카오 API가 `client_id`를 인식하지 못하여 KOE101 반환.

**진단**: `curl -sI /api/auth/kakao | grep location` 으로 리다이렉트 URL을 확인하여 `%0A` 존재 여부 검사.

**수정**: 환경변수 설정 시 반드시 `printf '%s'` 사용 (개행 없음):
```bash
# WRONG — echo는 trailing newline 추가
echo "my-api-key" | vercel env add KAKAO_CLIENT_ID production

# CORRECT — printf '%s'는 개행 없음
printf '%s' "my-api-key" | vercel env add KAKAO_CLIENT_ID production
```

> **적용 범위**: Vercel, Cloudflare Workers, Fly.io 등 파이프로 환경변수를 설정하는 모든 플랫폼에 해당. `.env` 파일에서 직접 설정하면 이 문제 없음.

### 7. Next.js Route Handler에서 redirect() + cookies() 쿠키 유실

**증상**: 카카오 로그인 후 세션은 설정되지만 리다이렉트 실패. 또는 state 쿠키가 유실되어 `invalid_state` 에러.

**원인**: Next.js의 `redirect()` (from `next/navigation`)는 NEXT_REDIRECT 에러를 throw하여 리다이렉트를 구현. `cookies().set()` 이후 `redirect()`를 호출하면 쿠키 설정이 응답에 포함되지 않을 수 있음.

**수정**: Route Handler에서는 `NextResponse.redirect()` + `response.cookies.set()`으로 쿠키와 리다이렉트를 하나의 Response 객체에 통합:
```ts
// WRONG — 쿠키 유실 가능
const cookieStore = await cookies()
cookieStore.set("session", value, { ... })
redirect("/dashboard")  // throw → 쿠키 미포함 가능

// CORRECT — 하나의 Response에 통합
const response = NextResponse.redirect(new URL("/dashboard", origin))
response.cookies.set("session", value, { ... })
return response
```

### 8. 로그아웃 POST → 307 → 405 에러

**증상**: 로그아웃 버튼(form POST) 클릭 시 405 Method Not Allowed.

**원인**: `NextResponse.redirect()`의 기본 상태 코드는 307 (Temporary Redirect). 307은 원래 HTTP 메서드(POST)를 유지한 채 리다이렉트 → 로그인 페이지가 POST를 지원하지 않아 405.

**수정**: 303 (See Other) 사용 — 브라우저가 GET으로 전환:
```ts
// WRONG — 307은 POST 유지
return NextResponse.redirect(new URL("/login", origin))

// CORRECT — 303은 GET으로 전환
return NextResponse.redirect(new URL("/login", origin), 303)
```

### 9. "등록되지 않은 사용자" / 테스트 계정 미등록

**증상**: 카카오 로그인 시 "등록되지 않은 계정입니다. 운영자에게 문의하세요" 메시지

**원인**: 카카오 앱이 **개발 모드**일 때, 등록된 테스트 사용자만 로그인 가능.

**해결**:
- **개발 중**: 카카오 개발자 콘솔 → 앱 설정 → 팀 관리 → 테스트 사용자 추가 (카카오 계정 이메일)
- **프로덕션**: 카카오 개발자 콘솔 → 앱 설정 → 비즈 앱 전환 → 심사 요청 (사업자등록증 필요)

## 프레임워크별 구현

프레임워크를 감지한 후 해당 레퍼런스 참조:

- **Nuxt 3/4**: [references/nuxt.md](references/nuxt.md) - Nitro/H3 패턴, nuxt-auth-utils OIDC 대안
- **Next.js**: [references/nextjs.md](references/nextjs.md) - App Router, NextAuth.js 대안
- **FastAPI**: [references/fastapi.md](references/fastapi.md) - Python 비동기 패턴

## 검증 체크리스트

구현 후 반드시 확인:

- [ ] 인증 시작 라우트가 302 리다이렉트 반환 (200 + JSON이 아닌지)
- [ ] 콜백 라우트의 모든 에러 분기에서 리다이렉트 정상 동작
- [ ] 환경변수 (KAKAO_CLIENT_ID, KAKAO_CLIENT_SECRET, redirect_uri) 설정
- [ ] 카카오 개발자 콘솔에 Redirect URI 등록
- [ ] 프론트엔드에서 `<a>` 태그로 API 호출 (SPA 라우터 아님)
- [ ] `curl -sI /api/auth/kakao | grep location` 으로 `%0A` (개행) 없는지 확인
- [ ] 환경변수 설정 시 `printf '%s'` 사용 (`echo` 사용 금지)
- [ ] Route Handler에서 `NextResponse.redirect()` + `response.cookies.set()` 통합 사용
- [ ] 로그아웃 리다이렉트 시 303 상태 코드 사용
- [ ] `curl -v` 로 302 응답 확인: `curl -s -o /dev/null -w "%{http_code}" /api/auth/kakao`
