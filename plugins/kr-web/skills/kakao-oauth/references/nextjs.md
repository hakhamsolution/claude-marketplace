# Kakao OAuth - Next.js (App Router)

## 환경변수

```env
KAKAO_CLIENT_ID=your_rest_api_key
KAKAO_CLIENT_SECRET=your_client_secret
NEXT_PUBLIC_APP_URL=https://your-domain.com
```

## 1. 인증 시작 라우트

`app/api/auth/kakao/route.ts`

```ts
import { redirect } from 'next/navigation'

export async function GET() {
  const clientId = process.env.KAKAO_CLIENT_ID
  if (!clientId) throw new Error('KAKAO_CLIENT_ID not set')

  const redirectUri = `${process.env.NEXT_PUBLIC_APP_URL}/api/auth/kakao/callback`
  const authUrl = new URL('https://kauth.kakao.com/oauth/authorize')
  authUrl.searchParams.set('client_id', clientId)
  authUrl.searchParams.set('redirect_uri', redirectUri)
  authUrl.searchParams.set('response_type', 'code')

  redirect(authUrl.toString())
}
```

## 2. 콜백 라우트

`app/api/auth/kakao/callback/route.ts`

```ts
import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { NextRequest } from 'next/server'

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get('code')
  const error = request.nextUrl.searchParams.get('error')

  if (error || !code) {
    redirect(`/?auth_error=${encodeURIComponent(error ?? 'cancelled')}`)
  }

  const redirectUri = `${process.env.NEXT_PUBLIC_APP_URL}/api/auth/kakao/callback`

  // 1. Exchange code for token
  const tokenRes = await fetch('https://kauth.kakao.com/oauth/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code',
      client_id: process.env.KAKAO_CLIENT_ID!,
      client_secret: process.env.KAKAO_CLIENT_SECRET!,
      redirect_uri: redirectUri,
      code
    })
  })

  if (!tokenRes.ok) {
    redirect('/?auth_error=kakao_token_failed')
  }

  const { access_token } = (await tokenRes.json()) as { access_token: string }

  // 2. Fetch user profile
  const profileRes = await fetch('https://kapi.kakao.com/v2/user/me', {
    headers: { Authorization: `Bearer ${access_token}` }
  })

  if (!profileRes.ok) {
    redirect('/?auth_error=kakao_profile_failed')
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
    redirect('/?auth_error=email_not_provided')
  }

  // 3. Create session (project-specific)
  const cookieStore = await cookies()
  cookieStore.set('session', 'your-session-token', {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    maxAge: 60 * 60 * 8 // 8 hours
  })

  redirect('/')
}
```

## 3. NextAuth.js 방식 (대안)

`app/api/auth/[...nextauth]/route.ts`

```ts
import NextAuth from 'next-auth'
import KakaoProvider from 'next-auth/providers/kakao'

const handler = NextAuth({
  providers: [
    KakaoProvider({
      clientId: process.env.KAKAO_CLIENT_ID!,
      clientSecret: process.env.KAKAO_CLIENT_SECRET!
    })
  ]
})

export { handler as GET, handler as POST }
```

## 4. 프론트엔드

```tsx
// Direct link (not SPA navigation)
<a href="/api/auth/kakao">카카오 로그인</a>

// Or with NextAuth
import { signIn } from 'next-auth/react'
<button onClick={() => signIn('kakao')}>카카오 로그인</button>
```
