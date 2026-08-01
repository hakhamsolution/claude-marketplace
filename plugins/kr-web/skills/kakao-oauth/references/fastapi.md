# Kakao OAuth - FastAPI (Python)

## 환경변수

```env
KAKAO_CLIENT_ID=your_rest_api_key
KAKAO_CLIENT_SECRET=your_client_secret
APP_BASE_URL=https://your-domain.com
JWT_SECRET=your-jwt-secret
```

## 1. 인증 시작 라우트

```python
from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from urllib.parse import urlencode
import os

router = APIRouter(prefix="/api/auth/kakao")

@router.get("")
async def kakao_login():
    client_id = os.environ["KAKAO_CLIENT_ID"]
    redirect_uri = f"{os.environ['APP_BASE_URL']}/api/auth/kakao/callback"

    params = urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
    })

    return RedirectResponse(
        url=f"https://kauth.kakao.com/oauth/authorize?{params}",
        status_code=302,
    )
```

## 2. 콜백 라우트

```python
import httpx

@router.get("/callback")
async def kakao_callback(code: str | None = None, error: str | None = None):
    if error or not code:
        return RedirectResponse(f"/?auth_error={error or 'cancelled'}")

    client_id = os.environ["KAKAO_CLIENT_ID"]
    client_secret = os.environ["KAKAO_CLIENT_SECRET"]
    redirect_uri = f"{os.environ['APP_BASE_URL']}/api/auth/kakao/callback"

    async with httpx.AsyncClient() as client:
        # 1. Exchange code for token
        token_res = await client.post(
            "https://kauth.kakao.com/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )

        if token_res.status_code != 200:
            return RedirectResponse("/?auth_error=kakao_token_failed")

        access_token = token_res.json()["access_token"]

        # 2. Fetch user profile
        profile_res = await client.get(
            "https://kapi.kakao.com/v2/user/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if profile_res.status_code != 200:
            return RedirectResponse("/?auth_error=kakao_profile_failed")

        profile = profile_res.json()
        email = profile.get("kakao_account", {}).get("email")

        if not email:
            return RedirectResponse("/?auth_error=email_not_provided")

    # 3. Create JWT or session (project-specific)
    # token = create_jwt(email=email, ...)
    # return RedirectResponse(f"/?token={token}")
    return RedirectResponse("/")
```

## 3. 프론트엔드

```html
<a href="/api/auth/kakao">카카오 로그인</a>
```
