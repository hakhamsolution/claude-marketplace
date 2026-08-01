#!/bin/bash
# 클라우드 환경 setup script 예시.
# claude.ai/code > 환경 선택기 > 환경 설정 > Setup script 에 붙여 넣는다.
#
# 제약 세 가지를 지켜야 한다.
#   - 비제로 종료하면 세션이 시작되지 않는다. 실패해도 무방한 명령엔 || true 를 붙인다.
#   - 총 5분 안에 끝나야 환경 캐시가 만들어진다.
#   - 설치는 네트워크 등급이 Trusted 이상이어야 레지스트리에 닿는다.
#
# 첫 세션에서 한 번 실행되고, 그 뒤 파일시스템 스냅샷이 재사용된다.
# 스크립트나 허용 도메인을 바꾸거나 약 7일이 지나면 다시 실행된다.

# doc-output(report-pdf, pdf-export)은 헤드리스 Chrome 으로 렌더링한다.
# 기본 이미지에 Chrome 이 없으므로 직접 설치한다.
apt-get update -qq || true
apt-get install -y -qq wget gnupg fonts-nanum fonts-noto-cjk || true

wget -q -O /tmp/chrome.deb \
  https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb || true
apt-get install -y -qq /tmp/chrome.deb || true
rm -f /tmp/chrome.deb || true

# 한글 PDF 는 폰트가 없으면 네모로 렌더링된다. 위 fonts-nanum/noto-cjk 가 그것을 막는다.
fc-cache -f >/dev/null 2>&1 || true

echo "setup 완료: $(google-chrome --version 2>/dev/null || echo 'Chrome 미설치')"
exit 0
