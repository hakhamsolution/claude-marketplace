# Kakao OAuth - Nuxt 3/4 (Nitro/H3)

## 환경변수

```env
KAKAO_CLIENT_ID=your_rest_api_key
KAKAO_CLIENT_SECRET=your_client_secret
APP_BASE_URL=https://your-domain.com
```

## 1. 인증 시작 라우트

`server/api/auth/kakao.get.ts` (또는 원하는 경로)

### H3 v2 (Nuxt 4) — 권장

```ts
import { createError, redirect } from 'h3'

export default defineEventHandler(() => {
  const config = useRuntimeConfig()
  const clientId = config.kakaoClientId

  if (!clientId) {
    throw createError({ statusCode: 503, statusMessage: 'Kakao login not configured' })
  }

  const redirectUri = `${config.public.appBaseUrl}/api/auth/kakao/callback`
  const authUrl = new URL('https://kauth.kakao.com/oauth/authorize')
  authUrl.searchParams.set('client_id', clientId)
  authUrl.searchParams.set('redirect_uri', redirectUri)
  authUrl.searchParams.set('response_type', 'code')

  return redirect(authUrl.toString(), 302)
})
```

### H3 v1 (Nuxt 3)

```ts
import { createError } from 'h3'

export default defineEventHandler((event) => {
  const config = useRuntimeConfig()
  const clientId = config.kakaoClientId

  if (!clientId) {
    throw createError({ statusCode: 503, statusMessage: 'Kakao login not configured' })
  }

  const redirectUri = `${config.public.appBaseUrl}/api/auth/kakao/callback`
  const authUrl = new URL('https://kauth.kakao.com/oauth/authorize')
  authUrl.searchParams.set('client_id', clientId)
  authUrl.searchParams.set('redirect_uri', redirectUri)
  authUrl.searchParams.set('response_type', 'code')

  // CRITICAL: writeHead 직접 사용. sendRedirect()는 API 라우트에서 실패함.
  event.node.res.writeHead(302, { Location: authUrl.toString() })
  event.node.res.end()
})
```

## 2. 콜백 라우트

`server/api/auth/kakao/callback.get.ts`

### H3 v2 (Nuxt 4) — 권장

```ts
import { getQuery, redirect } from 'h3'

export default defineEventHandler(async (event) => {
  const config = useRuntimeConfig()
  const query = getQuery(event)
  const code = query.code as string | undefined
  const error = query.error as string | undefined

  if (error || !code) {
    return redirect(`/?auth_error=${encodeURIComponent(error ?? 'cancelled')}`, 302)
  }

  const redirectUri = `${config.public.appBaseUrl}/api/auth/kakao/callback`

  // 1. Exchange code for token
  const tokenRes = await fetch('https://kauth.kakao.com/oauth/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code',
      client_id: config.kakaoClientId,
      client_secret: config.kakaoClientSecret,
      redirect_uri: redirectUri,
      code
    })
  })

  if (!tokenRes.ok) {
    return redirect('/?auth_error=kakao_token_failed', 302)
  }

  const { access_token } = (await tokenRes.json()) as { access_token: string }

  // 2. Fetch user profile
  const profileRes = await fetch('https://kapi.kakao.com/v2/user/me', {
    headers: { Authorization: `Bearer ${access_token}` }
  })

  if (!profileRes.ok) {
    return redirect('/?auth_error=kakao_profile_failed', 302)
  }

  const profile = (await profileRes.json()) as {
    id: number
    kakao_account?: {
      email?: string
      profile?: { nickname?: string; profile_image_url?: string }
    }
  }

  const email = profile.kakao_account?.email
  if (!email) {
    return redirect('/?auth_error=email_not_provided', 302)
  }

  // 3. Create session or JWT (project-specific logic here)
  return redirect('/', 302)
})
```

### H3 v1 (Nuxt 3)

```ts
export default defineEventHandler(async (event) => {
  const config = useRuntimeConfig()

  // CRITICAL: getQuery()는 writeHead 방식과 함께 사용 시 Invalid URL 에러 발생
  const reqUrl = new URL(event.node.req.url ?? '/', 'http://localhost')
  const code = reqUrl.searchParams.get('code')
  const error = reqUrl.searchParams.get('error')

  function redirectTo(url: string) {
    event.node.res.writeHead(302, { Location: url })
    event.node.res.end()
  }

  if (error || !code) {
    redirectTo(`/?auth_error=${encodeURIComponent(error ?? 'cancelled')}`)
    return
  }

  // ... 이하 동일 (token 교환, 프로필 조회)
  // redirectTo() 대신 event.node.res.writeHead(302) 사용
})
```

## 3. 프론트엔드 링크

```vue
<!-- <a> 태그로 직접 네비게이션 (SPA 라우터 아님) -->
<a href="/api/auth/kakao">카카오 로그인</a>
```

## 4. nuxt-auth-utils OIDC 방식 (대안)

`server/routes/auth/kakao.get.ts` (routes/ 디렉토리 사용)

```ts
import { defineOAuthOidcEventHandler } from 'nuxt-auth-utils/runtime/server'

export default defineOAuthOidcEventHandler({
  config: {
    scope: ['openid', 'profile', 'account_email']
  },
  async onSuccess(event, { user }) {
    // user: { sub, email, email_verified, name, nickname, picture }
    // session 설정 로직
    await sendRedirect(event, '/', 302)
  },
  onError(event, error) {
    void sendRedirect(event, `/login?error=${encodeURIComponent(String(error))}`, 302)
  }
})
```

`nuxt.config.ts`:
```ts
export default defineNuxtConfig({
  modules: ['nuxt-auth-utils'],
  runtimeConfig: {
    oauth: {
      oidc: {
        clientId: process.env.KAKAO_CLIENT_ID,
        clientSecret: process.env.KAKAO_CLIENT_SECRET,
        redirectURL: `${process.env.APP_BASE_URL}/auth/kakao`,
        authorizationURL: 'https://kauth.kakao.com/oauth/authorize',
        tokenURL: 'https://kauth.kakao.com/oauth/token',
        userinfoURL: 'https://kapi.kakao.com/v2/user/me'
      }
    }
  }
})
```
