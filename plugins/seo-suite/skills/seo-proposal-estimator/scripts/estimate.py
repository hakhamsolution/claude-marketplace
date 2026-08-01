#!/usr/bin/env python3
"""SEO/GEO 수임 제안 금액 산정기.

이 스크립트가 유일한 계산 경로다. LLM이 암산해서 숫자를 만들지 않는다.
표준 라이브러리만 사용한다.

계산식:
  ① 월 예상 오가닉 트래픽 = 월 검색 볼륨 x 목표 순위 CTR
  ② 전환율               = 월 문의 건수 / 월 오가닉 방문자
  ③ 월 기대 매출         = (1) x (2) x 평균 단가
  ④ 연간 기대 매출       = (3) x 12
  ⑤ 제안 금액            = (4) x (3/12) 또는 (4) x (1/12)

사용 예:
  python3 estimate.py --purpose inquiry \\
      --volume 12000 --ctr 4.0 --ctr-source "고객사 서치콘솔 2026-07 평균(A)" \\
      --inquiries 4 --organic-sessions 800 \\
      --unit-price 200000 --competition weak \\
      --volume-grade B --baseline-grade C --price-grade C \\
      --cpc 1800 --cpc-source "키워드플래너 2026-07-27 조회"
"""

import argparse
import json
import sys

MONTHS_PER_YEAR = 12
# 경쟁 강도별로 연간 기대매출에서 잘라 낼 개월 수.
# 근거: 오픈스키마5 [00:01:59] "1년치 중에 3개월치 정도를 제안",
#       [00:02:06] "1년치 중에 1개월치 정도만 제안"
COMPETITION_MONTHS = {"weak": 3, "strong": 1}

GRADE_MEANING = {
    "A": "측정값 (GA4·서치콘솔·CRM)",
    "B": "장부 (상담 노트·예약 대장)",
    "C": "자가보고 (담당자 기억)",
    "X": "미확인 — 출처 없음",
}

PURPOSE_LABEL = {
    "traffic": "오가닉 트래픽",
    "inquiry": "문의 증가",
}


def won(value):
    """원 단위 정수를 사람이 읽는 문자열로."""
    value = int(round(value))
    if abs(value) >= 100_000_000:
        return f"{value:,}원 (약 {value / 100_000_000:.2f}억원)"
    if abs(value) >= 10_000:
        return f"{value:,}원 (약 {value / 10_000:,.0f}만원)"
    return f"{value:,}원"


def build_parser():
    p = argparse.ArgumentParser(
        description="SEO/GEO 제안 금액 산정 (계산 전용, 단일 경로)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--purpose",
        choices=sorted(PURPOSE_LABEL),
        required=True,
        help="이번 수임의 목적. 확정 전에는 산정하지 않는다 (계약서 제5조① 대상)",
    )
    p.add_argument("--volume", type=float, required=True, help="대상 키워드군 월 검색 볼륨 합계")
    p.add_argument("--ctr", type=float, required=True, help="목표 순위 CTR (%%). 기본값 없음 — 반드시 근거와 함께 지정")
    p.add_argument("--ctr-source", required=True, help="CTR 값의 출처와 조회일. 비워 둘 수 없다")
    p.add_argument("--ctr-low", type=float, help="민감도 하한 CTR (%%). 생략하면 기본값의 절반을 임의 적용")
    p.add_argument("--ctr-high", type=float, help="민감도 상한 CTR (%%). 생략하면 기본값의 1.5배를 임의 적용")

    conv = p.add_argument_group("전환율 (둘 중 하나)")
    conv.add_argument("--inquiries", type=float, help="월 문의 건수 (광고 제외)")
    conv.add_argument("--organic-sessions", type=float, help="월 오가닉 방문자")
    conv.add_argument("--conversion-rate", type=float, help="전환율 (%%)을 직접 지정")

    p.add_argument("--unit-price", type=float, required=True, help="주력 시술·상품 평균 단가 (원)")
    p.add_argument(
        "--competition",
        choices=sorted(COMPETITION_MONTHS),
        required=True,
        help="경쟁 강도. weak=연간의 3개월치, strong=연간의 1개월치",
    )

    grades = p.add_argument_group("입력 신뢰도 등급 (A/B/C/X)")
    grades.add_argument("--volume-grade", default="X", choices=sorted(GRADE_MEANING))
    grades.add_argument("--ctr-grade", default="X", choices=sorted(GRADE_MEANING))
    grades.add_argument("--baseline-grade", default="X", choices=sorted(GRADE_MEANING))
    grades.add_argument("--price-grade", default="X", choices=sorted(GRADE_MEANING))

    ad = p.add_argument_group("광고비 환산 (선택)")
    ad.add_argument("--cpc", type=float, help="대상 키워드군 평균 CPC (원)")
    ad.add_argument("--cpc-source", help="CPC 출처와 조회일")

    p.add_argument("--client", default="(고객사)", help="고객사 표기명")
    p.add_argument("--json", action="store_true", help="사람이 읽는 리포트 대신 JSON으로 출력")
    return p


def resolve_conversion(args):
    """전환율을 확정하고 (값, 산출 근거 문자열)을 돌려준다."""
    if args.conversion_rate is not None:
        if args.inquiries is not None or args.organic_sessions is not None:
            sys.exit("오류: --conversion-rate 와 --inquiries/--organic-sessions 를 함께 쓸 수 없다.")
        return args.conversion_rate / 100.0, f"직접 지정 {args.conversion_rate}%"
    if args.inquiries is None or args.organic_sessions is None:
        sys.exit(
            "오류: 전환율을 정할 수 없다. --inquiries 와 --organic-sessions 를 함께 주거나 "
            "--conversion-rate 를 지정한다.\n"
            "  고객사에는 전환율을 직접 묻지 않는다. 문의 건수와 오가닉 방문자를 따로 받아 이 스크립트가 나눈다."
        )
    if args.organic_sessions <= 0:
        sys.exit("오류: --organic-sessions 는 0보다 커야 한다.")
    rate = args.inquiries / args.organic_sessions
    basis = f"문의 {args.inquiries:g}건 / 오가닉 방문 {args.organic_sessions:g}명 = {rate * 100:.2f}%"
    return rate, basis


def scenario(volume, ctr_pct, conv_rate, unit_price, months):
    traffic = volume * (ctr_pct / 100.0)
    monthly_revenue = traffic * conv_rate * unit_price
    annual_revenue = monthly_revenue * MONTHS_PER_YEAR
    proposal = annual_revenue * (months / MONTHS_PER_YEAR)
    return {
        "ctr_pct": ctr_pct,
        "monthly_traffic": traffic,
        "monthly_inquiries": traffic * conv_rate,
        "monthly_revenue": monthly_revenue,
        "annual_revenue": annual_revenue,
        "proposal": proposal,
    }


def performance_clause(purpose, base, conv_basis):
    """계약서 제5조①에 옮겨 붙일 성과 지표 문장 초안."""
    if purpose == "traffic":
        return (
            "SEO 서비스의 성과는 계약 기간 중 대상 키워드군의 "
            "오가닉 유입(자연 검색 세션 수)과 색인 페이지 수의 변화로 측정하며, "
            "착수 시점의 기준선 대비 증감으로 판정한다. "
            "검색 순위·매출·예약 건수는 본 계약의 성과 지표가 아니다(제12조)."
        )
    return (
        "SEO 서비스의 성과는 계약 기간 중 자연 검색 경로로 유입된 방문자의 "
        "문의 건수(광고 유입 제외)로 측정하며, 착수 시점의 기준선 대비 증감으로 판정한다. "
        f"착수 시점 기준선은 {conv_basis} 이다. "
        "검색 순위·매출·예약 건수는 본 계약의 성과 지표가 아니다(제12조)."
    )


def main():
    args = build_parser().parse_args()

    if args.ctr <= 0:
        sys.exit("오류: --ctr 는 0보다 커야 한다.")

    conv_rate, conv_basis = resolve_conversion(args)
    months = COMPETITION_MONTHS[args.competition]

    ctr_low = args.ctr_low
    ctr_high = args.ctr_high
    band_note = "지정값"
    if ctr_low is None or ctr_high is None:
        ctr_low = args.ctr * 0.5 if ctr_low is None else ctr_low
        ctr_high = args.ctr * 1.5 if ctr_high is None else ctr_high
        band_note = "자동 대역 — 기본값의 x0.5 / x1.5. 근거 없는 임의 폭이므로 제안서에 그대로 쓰지 말 것"

    rows = [
        ("보수", scenario(args.volume, ctr_low, conv_rate, args.unit_price, months)),
        ("기본", scenario(args.volume, args.ctr, conv_rate, args.unit_price, months)),
        ("낙관", scenario(args.volume, ctr_high, conv_rate, args.unit_price, months)),
    ]
    base = rows[1][1]

    ad_equiv = None
    if args.cpc is not None:
        ad_equiv = {
            "monthly": base["monthly_traffic"] * args.cpc,
            "annual": base["monthly_traffic"] * args.cpc * MONTHS_PER_YEAR,
            "source": args.cpc_source or "출처 미기재 — 반드시 채울 것",
        }

    grades = {
        "검색 볼륨": args.volume_grade,
        "CTR": args.ctr_grade,
        "전환율 기준선": args.baseline_grade,
        "평균 단가": args.price_grade,
    }
    # "ABCX" 순으로 뒤로 갈수록 약한 등급이므로 가장 큰 인덱스가 최약체다.
    weakest = max(grades.values(), key=lambda g: "ABCX".index(g))

    if args.json:
        print(json.dumps(
            {
                "purpose": args.purpose,
                "inputs": {
                    "volume": args.volume, "ctr_pct": args.ctr, "ctr_source": args.ctr_source,
                    "conversion_rate": conv_rate, "conversion_basis": conv_basis,
                    "unit_price": args.unit_price, "competition": args.competition,
                    "proposal_months": months, "grades": grades,
                },
                "scenarios": {name: s for name, s in rows},
                "band_note": band_note,
                "ad_equivalent": ad_equiv,
                "performance_clause": performance_clause(args.purpose, base, conv_basis),
            },
            ensure_ascii=False, indent=2,
        ))
        return

    out = []
    out.append(f"# {args.client} SEO/GEO 제안 금액 산정")
    out.append("")
    out.append(f"**확정된 수임 목적: {PURPOSE_LABEL[args.purpose]}**")
    out.append("")
    out.append("## 1. 입력값과 신뢰도")
    out.append("")
    out.append("| 입력 | 값 | 등급 | 등급의 뜻 |")
    out.append("|---|---:|:-:|---|")
    out.append(f"| 월 검색 볼륨 | {args.volume:,.0f} | {args.volume_grade} | {GRADE_MEANING[args.volume_grade]} |")
    out.append(f"| 목표 순위 CTR | {args.ctr:g}% | {args.ctr_grade} | {GRADE_MEANING[args.ctr_grade]} |")
    out.append(f"| 전환율 | {conv_rate * 100:.2f}% | {args.baseline_grade} | {GRADE_MEANING[args.baseline_grade]} |")
    out.append(f"| 평균 단가 | {args.unit_price:,.0f}원 | {args.price_grade} | {GRADE_MEANING[args.price_grade]} |")
    out.append("")
    out.append(f"- 전환율 산출: {conv_basis}")
    out.append(f"- CTR 출처: {args.ctr_source}")
    out.append(f"- 경쟁 강도: `{args.competition}` → 연간 기대매출의 **{months}개월치**를 제안 금액으로 사용")
    out.append(f"- **가장 약한 입력 등급: {weakest}** ({GRADE_MEANING[weakest]})")
    out.append("")
    out.append("## 2. 계산 (기본 시나리오)")
    out.append("")
    out.append(f"1. 월 예상 오가닉 트래픽 = {args.volume:,.0f} x {args.ctr:g}% = **{base['monthly_traffic']:,.0f}회**")
    out.append(f"2. 월 예상 문의 = {base['monthly_traffic']:,.0f} x {conv_rate * 100:.2f}% = **{base['monthly_inquiries']:,.1f}건**")
    out.append(f"3. 월 기대 매출 = {base['monthly_inquiries']:,.1f}건 x {args.unit_price:,.0f}원 = **{won(base['monthly_revenue'])}**")
    out.append(f"4. 연간 기대 매출 = x12 = **{won(base['annual_revenue'])}**")
    out.append(f"5. 제안 금액 = 연간 x ({months}/12) = **{won(base['proposal'])}**")
    out.append("")
    out.append("## 3. 민감도 — CTR을 흔들었을 때")
    out.append("")
    out.append(f"CTR 대역: {band_note}")
    out.append("")
    out.append("| 시나리오 | CTR | 월 트래픽 | 월 문의 | 연간 기대매출 | 제안 금액 |")
    out.append("|---|---:|---:|---:|---:|---:|")
    for name, s in rows:
        out.append(
            f"| {name} | {s['ctr_pct']:g}% | {s['monthly_traffic']:,.0f} | {s['monthly_inquiries']:,.1f} | "
            f"{s['annual_revenue']:,.0f}원 | {s['proposal']:,.0f}원 |"
        )
    out.append("")
    lo, hi = rows[0][1]["proposal"], rows[2][1]["proposal"]
    out.append(f"**제안 금액 범위: {won(lo)} ~ {won(hi)}**")
    out.append("")
    out.append("CTR은 곱셈의 맨 앞에 있어 오차가 최종 금액에 그대로 비례해 실린다. 단일 숫자로 제시하지 않는다.")
    out.append("")

    if ad_equiv:
        out.append("## 4. 광고비 환산 (하한 설명 장치)")
        out.append("")
        out.append(f"- 월 {base['monthly_traffic']:,.0f}회 x CPC {args.cpc:,.0f}원 = **{won(ad_equiv['monthly'])}/월**")
        out.append(f"- 연 환산 = **{won(ad_equiv['annual'])}**")
        out.append(f"- CPC 출처: {ad_equiv['source']}")
        out.append("")
        out.append("같은 트래픽을 광고로 사면 드는 금액이다. **절감액이 아니라 대체 가치**로 표현한다 — "
                   "실제로 그 광고를 집행할 계획이 있었을 때만 절감이 성립한다. "
                   "오가닉 클릭과 광고 클릭의 가치가 같다는 전제가 깔려 있고 실제로는 등가가 아니다. "
                   "이 값을 KPI로 승격시키지 않는다.")
        out.append("")

    out.append("## 5. 계약서 제5조① 삽입 문장 (초안)")
    out.append("")
    out.append("> " + performance_clause(args.purpose, base, conv_basis))
    out.append("")
    out.append("법무 검토 전 초안이다. 그대로 날인하지 않는다.")
    out.append("")
    out.append("## 6. 이 추정의 가정과 한계")
    out.append("")
    out.append("- 계산은 **상한**을 알려 줄 뿐이다. 목표 순위 도달 자체가 미보장이므로 기대 매출은 약속이 아니라 시나리오다.")
    out.append("- 순위별 CTR은 SERP 구성에 따라 달라진다. AI Overviews·지도팩·이미지팩·광고 슬롯이 붙으면 같은 순위라도 실제 클릭이 준다.")
    out.append("- 기기별·검색 의도별·브랜드 검색 여부에 따라서도 갈린다.")
    out.append("- **고객사 협조도**는 계산식에 없다. 자료 제공·개발자 배정·의사결정이 느리면 같은 금액에 더 많은 공수가 든다. 금액 확정 단계에서 사람이 보정한다.")
    out.append("- 최종 금액은 계산 결과가 아니라 **제안하는 쪽이 결정한다.** 리스크를 지는 주체가 정한다.")
    if weakest in ("C", "X"):
        out.append(f"- **입력 등급 {weakest}가 섞여 있다.** 착수 후 실측으로 교체하는 일정을 계약 범위에 넣는다.")
    out.append("- 의료 대상이면 이 산정은 참고용이며 세무·법무·의료광고 전문가 검토가 필요하다.")
    out.append("- 검색 순위·매출·예약·인지도를 보장하는 표현을 제안서에 쓰지 않는다(계약서 제12조와 충돌).")

    print("\n".join(out))


if __name__ == "__main__":
    main()
