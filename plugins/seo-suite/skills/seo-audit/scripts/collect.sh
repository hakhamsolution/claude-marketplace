#!/bin/bash
# SEO 진단용 데이터 수집 스크립트 (결정론적)
# 사용법: bash collect.sh <URL> <출력디렉터리>
# 예시:   bash collect.sh https://example.com /tmp/seo-example
# 출력:   출력디렉터리에 main.html, headers.txt, robots.txt, sitemap.xml,
#         redirects.txt, notfound.txt, mobile.txt, perf.txt, summary.txt 생성

set -u
URL="${1:?URL을 입력하세요}"
OUT="${2:?출력 디렉터리를 입력하세요}"
mkdir -p "$OUT"

UA="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
T=20

# URL 정규화: scheme 제거해서 host 추출
HOST=$(echo "$URL" | sed -E 's#^https?://##; s#/.*$##')
BARE=$(echo "$HOST" | sed 's/^www\.//')
BASE=$(echo "$URL" | sed -E 's#/+$##')

echo "== SEO 수집 시작: $BASE (host=$HOST, bare=$BARE) ==" | tee "$OUT/summary.txt"

# 1. 메인 HTML + 응답 헤더 (Googlebot UA)
curl -sL -A "$UA" -D "$OUT/headers.txt" -o "$OUT/main.html" --max-time 30 "$BASE/"
echo "[main] size_bytes=$(wc -c < "$OUT/main.html" | tr -d ' ')" >> "$OUT/summary.txt"

# 2. robots.txt
curl -s -A "$UA" --max-time $T "https://$HOST/robots.txt" -o "$OUT/robots.txt"
RBYTES=$(wc -c < "$OUT/robots.txt" | tr -d ' ')
RLINES=$(wc -l < "$OUT/robots.txt" | tr -d ' ')
RDIS=$(grep -ci "^disallow" "$OUT/robots.txt" 2>/dev/null || true)
RSITEMAP=$(grep -i "^sitemap" "$OUT/robots.txt" | head -3 | tr '\n' ' ')
echo "[robots] bytes=$RBYTES lines=$RLINES disallow_count=$RDIS sitemap_directive=$RSITEMAP" >> "$OUT/summary.txt"
# 구글 한도 500KB 초과 여부
if [ "$RBYTES" -gt 512000 ]; then echo "[robots] WARN: 500KB 초과 - 구글이 초과분 무시" >> "$OUT/summary.txt"; fi

# 3. 사이트맵 (robots 지시어 우선, 없으면 /sitemap.xml, /sitemap_index.xml 시도)
SMURL=$(grep -i "^sitemap" "$OUT/robots.txt" | head -1 | sed -E 's/^[Ss]itemap:[[:space:]]*//' | tr -d '\r')
if [ -z "$SMURL" ]; then SMURL="https://$HOST/sitemap.xml"; fi
curl -s --compressed -A "$UA" --max-time $T "$SMURL" -o "$OUT/sitemap.xml" -w "[sitemap] url=$SMURL status=%{http_code}\n" >> "$OUT/summary.txt"
if ! grep -q "<loc>" "$OUT/sitemap.xml" 2>/dev/null; then
  curl -s --compressed -A "$UA" --max-time $T "https://$HOST/sitemap_index.xml" -o "$OUT/sitemap.xml" -w "[sitemap-retry] url=https://$HOST/sitemap_index.xml status=%{http_code}\n" >> "$OUT/summary.txt"
fi
SM_LOC=$(grep -c "<loc>" "$OUT/sitemap.xml" 2>/dev/null || true)
SM_IS_INDEX=$(grep -c "<sitemapindex" "$OUT/sitemap.xml" 2>/dev/null || true)
SM_LASTMOD_UNIQ=$(grep -oE "<lastmod>[^<]*" "$OUT/sitemap.xml" 2>/dev/null | sort -u | wc -l | tr -d ' ')
echo "[sitemap] loc_count=$SM_LOC is_index=$SM_IS_INDEX lastmod_unique_values=$SM_LASTMOD_UNIQ" >> "$OUT/summary.txt"
# 인덱스면 하위 사이트맵 각각의 URL 수 기록 (최대 15개)
if [ "$SM_IS_INDEX" -gt 0 ]; then
  grep -oE "<loc>[^<]*" "$OUT/sitemap.xml" | sed 's/<loc>//' | head -15 | while read -r child; do
    n=$(curl -s --compressed -A "$UA" --max-time $T "$child" | grep -c "<loc>")
    echo "[sitemap-child] $child loc_count=$n" >> "$OUT/summary.txt"
  done
fi

# 4. 리다이렉트 매트릭스 (4가지 변형 전부, 최종 목적지까지)
: > "$OUT/redirects.txt"
for variant in "http://$BARE/" "https://$BARE/" "http://www.$BARE/" "https://www.$BARE/"; do
  RES=$(curl -sI --max-time $T "$variant" 2>/dev/null | head -1 | tr -d '\r')
  LOC=$(curl -sI --max-time $T "$variant" 2>/dev/null | grep -i "^location" | head -1 | tr -d '\r')
  FINAL=$(curl -sIL --max-time $T -o /dev/null -w "%{url_effective} %{http_code}" "$variant" 2>/dev/null)
  echo "$variant => [$RES] $LOC => 최종: $FINAL" >> "$OUT/redirects.txt"
done
cat "$OUT/redirects.txt" >> "$OUT/summary.txt"

# 5. 404 처리 확인 (존재하지 않는 URL)
NF="https://$HOST/seo-audit-nonexistent-page-zz9x8y7"
NF_CODE=$(curl -s -o "$OUT/notfound.html" -w "%{http_code}" --max-time $T "$NF")
NF_LOC=$(curl -sI --max-time $T "$NF" | grep -i "^location" | head -1 | tr -d '\r')
echo "[404test] status=$NF_CODE location=$NF_LOC" | tee "$OUT/notfound.txt" >> "$OUT/summary.txt"

# 6. 모바일 서브도메인 (m.)
M_HTTPS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "https://m.$BARE/" 2>/dev/null)
M_HTTP=$(curl -s -o /dev/null -w "%{http_code} -> %{redirect_url}" --max-time 10 "http://m.$BARE/" 2>/dev/null)
echo "[m-subdomain] https=$M_HTTPS http=$M_HTTP" | tee "$OUT/mobile.txt" >> "$OUT/summary.txt"

# 7. 성능 지표: 압축 전송 크기, HSTS, 캐시 헤더, HTTP 버전
GZ=$(curl -s -o /dev/null -w "%{size_download}" -H "Accept-Encoding: gzip, br" --max-time $T "$BASE/")
HTTPV=$(curl -s -o /dev/null -w "%{http_version}" --max-time $T "$BASE/")
HSTS=$(grep -i "strict-transport-security" "$OUT/headers.txt" | head -1 | tr -d '\r')
CACHE=$(grep -i "^cache-control" "$OUT/headers.txt" | head -1 | tr -d '\r')
CDN=$(grep -iE "^(server|via|x-cache)" "$OUT/headers.txt" | head -3 | tr '\n' ' ' | tr -d '\r')
{
  echo "[perf] gzip_transfer_bytes=$GZ http_version=$HTTPV"
  echo "[perf] hsts=${HSTS:-없음}"
  echo "[perf] cache_control=${CACHE:-없음}"
  echo "[perf] server_headers=$CDN"
} | tee "$OUT/perf.txt" >> "$OUT/summary.txt"

# 8. llms.txt (AEO/GEO)
LLMS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "https://$HOST/llms.txt")
echo "[aeo] llms.txt_status=$LLMS" >> "$OUT/summary.txt"

echo "== 수집 완료: $OUT/summary.txt 및 개별 파일 확인 =="
echo "다음 단계: python3 parse.py $OUT/main.html"
