# 플랫폼별 구현 가이드

## 목차
1. 서버별 301 리다이렉트 스니펫 (nginx / Apache / CloudFront)
2. WordPress
3. Nuxt / Next.js (SSR)
4. 호스팅형 빌더 (직접 수정 불가)
5. JSON-LD 업종 템플릿 (치과/병원/LocalBusiness/Organization)

---

## 1. 서버별 301 리다이렉트

### nginx (www 통합 + https 강제)
```nginx
server { listen 80; server_name example.com www.example.com;
  return 301 https://www.example.com$request_uri; }
server { listen 443 ssl; server_name example.com;
  return 301 https://www.example.com$request_uri; }
# HSTS (대표 server 블록에)
add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
```

### Apache (.htaccess)
```apache
RewriteEngine On
RewriteCond %{HTTPS} off [OR]
RewriteCond %{HTTP_HOST} !^www\. [NC]
RewriteRule ^(.*)$ https://www.example.com/$1 [L,R=301]
```

### CloudFront
- 뷰어 요청 CloudFront Function으로 host 검사 후 301 응답 생성, 또는 S3/ALB 오리진 레벨 처리
- 404: 커스텀 오류 응답에서 "응답 코드 404 유지" 설정 (200으로 덮지 말 것)

## 2. WordPress

- **canonical/title/description**: Rank Math 또는 Yoast 설치 → 페이지별 편집 화면에서 개별 설정. canonical 수동 입력란은 비워두면 자기참조 자동 생성 (T-02 해결)
- **noindex** (T-09): Rank Math → 해당 페이지 "Advanced" → No Index 체크 + Sitemap 설정에서 해당 포스트타입/페이지 제외
- **사이트맵** (T-04): Rank Math가 자동 생성 (`/sitemap_index.xml`), lastmod 자동
- **캐싱** (P-02): WP Rocket / LiteSpeed Cache / W3 Total Cache 중 1개
- **이미지** (P-01): Imagify, ShortPixel 등으로 WebP 일괄 변환, WP 5.5+는 lazy 기본
- **JSON-LD** (A-01): Rank Math Local SEO 모듈 또는 아래 5절 템플릿을 헤더 삽입 플러그인으로
- **주의**: Elementor 사용 시 P-03(리소스 비대)은 Element Pack 정리 + "Improved Asset Loading" 활성화

## 3. Nuxt / Next.js (SSR)

- **canonical** (T-02): 페이지별 동적 생성 — Nuxt: `useHead({ link: [{ rel: 'canonical', href: \`https://example.com${route.path}\` }] })` / Next: `metadata.alternates.canonical`
- **404** (T-03): catch-all 라우트에서 반드시 상태코드 설정 — Nuxt: `setResponseStatus(event, 404)` 또는 `createError({ statusCode: 404 })` / Next: `notFound()` 호출. SPA fallback이 200을 반환하는 설정(CloudFront 커스텀 오류 200 매핑) 제거
- **title/description** (O-01/02): 라우트별 meta 정의를 필수 필드로 강제 (기본값 fallback이 홈 메타를 복사하는 패턴 금지 — 기본값은 빈 값 + 빌드 경고)
- **페이로드 축소** (P-03): 페이지 데이터에서 렌더에 불필요한 필드 제거, `payloadExtraction` 활용
- **h3 v2 redirect 주의** (Nuxt): `sendRedirect()`가 200으로 처리되는 사례 있음 — `event.node.res.statusCode = 301; event.node.res.setHeader('location', url); event.node.res.end()` 패턴 사용

## 4. 호스팅형 빌더 (아이엠웹, 병원 전문 빌더, modoo 등)

직접 수정 불가 항목이 많다. 처방을 **제작사 요청서**로 변환한다. 요청서 필수 구성:

```
[홈페이지 수정 요청서 — <업체명>]
아래 항목의 수정을 요청합니다. 각 항목에 "가능/불가/대안"으로 회신 부탁드립니다.

1. (T-02) 모든 하위 페이지의 canonical 태그를 각 페이지 자신의 URL로 변경
   - 현재: 전 페이지가 <link rel="canonical" href="홈URL">
   - 요청: 페이지별 <link rel="canonical" href="해당 페이지 URL">
2. (O-01) 페이지별 title 개별 설정 기능 활성화 (목록 첨부)
3. ... (FAIL 항목별로 현재값→요청값 형식)
```

- 제작사가 수정 불가 회신 시: 플랫폼 이전을 P2 과제로 등재 (WordPress 권장)
- 빌더에서도 보통 가능한 것: title/description 입력, 이미지 alt, 텍스트 콘텐츠, 게시판 글 발행 → 이것부터 실행

## 5. JSON-LD 업종 템플릿

값만 교체해서 `<head>`에 삽입. 여러 블록은 `@graph`로 묶어도 된다.

### 치과/병원 (Dentist ↔ Hospital/MedicalClinic로 @type 교체)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": ["Dentist", "LocalBusiness"],
  "name": "<병원명>",
  "url": "https://<도메인>/",
  "telephone": "+82-2-000-0000",
  "address": { "@type": "PostalAddress", "streetAddress": "<도로명주소>",
    "addressLocality": "<시/구>", "addressRegion": "<시/도>",
    "postalCode": "<우편번호>", "addressCountry": "KR" },
  "geo": { "@type": "GeoCoordinates", "latitude": 37.0, "longitude": 127.0 },
  "openingHoursSpecification": [
    { "@type": "OpeningHoursSpecification",
      "dayOfWeek": ["Monday","Tuesday","Wednesday","Thursday","Friday"],
      "opens": "09:30", "closes": "18:30" },
    { "@type": "OpeningHoursSpecification", "dayOfWeek": "Saturday",
      "opens": "09:00", "closes": "14:00" } ],
  "image": "https://<도메인>/<대표이미지>.jpg",
  "priceRange": "₩₩",
  "sameAs": ["<네이버플레이스URL>", "<인스타그램URL>"]
}
</script>
```

### 의료진 (Person — 의료진 수만큼 반복)
```json
{ "@context": "https://schema.org", "@type": "Person",
  "name": "<이름>", "jobTitle": "<대표원장/전문의>",
  "worksFor": { "@type": "Dentist", "name": "<병원명>" },
  "description": "<약력 1문장>", "image": "<프로필사진URL>" }
```

### FAQPage
```json
{ "@context": "https://schema.org", "@type": "FAQPage",
  "mainEntity": [
    { "@type": "Question", "name": "<질문 그대로>",
      "acceptedAnswer": { "@type": "Answer", "text": "<답변 — 페이지 본문과 동일해야 함>" } }
  ] }
```

### 커머스/일반 기업 (Organization + WebSite)
```json
{ "@context": "https://schema.org", "@graph": [
  { "@type": "Organization", "@id": "https://<도메인>/#org",
    "name": "<회사명>", "url": "https://<도메인>/",
    "logo": "<로고URL>", "sameAs": ["<SNS URL들>"] },
  { "@type": "WebSite", "@id": "https://<도메인>/#website",
    "name": "<사이트명>", "url": "https://<도메인>/",
    "publisher": { "@id": "https://<도메인>/#org" } } ] }
```

### 리뷰 집계 (리뷰 보유 사이트 — 실제 데이터만 사용, 조작 금지)
```json
{ "@type": "Product", "name": "<상품/서비스명>",
  "aggregateRating": { "@type": "AggregateRating",
    "ratingValue": "4.8", "reviewCount": "1234" } }
```

검증: 구글 리치 결과 테스트(https://search.google.com/test/rich-results) 또는 schema.org validator에 URL 입력.
