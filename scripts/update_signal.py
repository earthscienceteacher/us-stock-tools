#!/usr/bin/env python3
"""Fetch QQQ (for QLD), SCHD (with dividends), SCHG, ^VIX, and CNN Fear & Greed
indicators and generate ETF-specific buy signals in data/signal.json.

Tailored 4-condition criteria per ETF (signal=True when met_count >= 2):
- QLD  (QQQ basis, 변동성 역발상): QQQ < SMA60/120/200, VIX >= 20, F&G <= 45, RSI(14) <= 40
- SCHD (SCHD basis, 배당·가치 저평가): TTM Yield >= 3.7%, SCHD < SMA200, 52W DD <= -7%, RSI(14) <= 40
- SCHG (SCHG basis, 성장주 눌림목): SCHG < SMA60/120, 52W DD <= -10%, F&G <= 45, RSI(14) <= 42
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT_DIR / "data" / "signal.json"

KST = timezone(timedelta(hours=9))

YAHOO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

CNN_FEAR_GREED_URL = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"

RATING_KO_MAP = {
    "extreme fear": "극단적 공포",
    "fear": "공포",
    "neutral": "중립",
    "greed": "탐욕",
    "extreme greed": "극단적 탐욕",
}

ETF_SPECS = [
    {
        "id": "QLD",
        "name": "QLD (나스닥100 2배)",
        "short_name": "QLD",
        "basis_ticker": "QQQ",
        "strategy_tag": "변동성 역발상",
        "strategy_title": "변동성·공포 역발상 전략",
        "role_ko": "나스닥100 2배 레버리지 (QQQ 기준)",
        "description_ko": "2배 레버리지 변동성 끌림을 피하기 위해 기초지수 QQQ 이평선·RSI와 시장 공포 지표(VIX·공포탐욕)를 결합해 패닉 조정장을 포착합니다.",
        "fetch_dividends": False,
    },
    {
        "id": "SCHD",
        "name": "SCHD (미국 배당성장)",
        "short_name": "SCHD",
        "basis_ticker": "SCHD",
        "strategy_tag": "배당·가치 저평가",
        "strategy_title": "배당수익률·저평가 가치 전략",
        "role_ko": "미국 우량 배당성장 100종목",
        "description_ko": "방어적 배당성장 ETF 특성에 맞춰 TTM 배당수익률 상단(3.7%+), 200일 장기 이평선 하회, 52주 고점 대비 -7% 조정, RSI 과매도를 종합 평가합니다.",
        "fetch_dividends": True,
    },
    {
        "id": "SCHG",
        "name": "SCHG (미국 대형성장)",
        "short_name": "SCHG",
        "basis_ticker": "SCHG",
        "strategy_tag": "성장주 눌림목",
        "strategy_title": "대형 성장주 추세 눌림목 전략",
        "role_ko": "미국 대형 성장주 1배 코어",
        "description_ko": "장기 우상향 성장주 1배 ETF 특성에 맞춰 60/120일 중기 이평선 눌림, 52주 고점 대비 -10% 조정, 시장 공포 구간, RSI 42 이하 진입을 포착합니다.",
        "fetch_dividends": False,
    },
]


def fetch_json_curl(url: str, headers: List[str], timeout: int = 20) -> Dict[str, Any]:
    cmd = ["curl", "-fsSL", "--max-time", str(timeout)]
    for h in headers:
        cmd.extend(["-H", h])
    cmd.append(url)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def fetch_json_urllib(url: str, timeout: int = 20) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers=YAHOO_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def fetch_yahoo_chart(
    symbol: str,
    range_str: str,
    interval: str = "1d",
    events: Optional[str] = None,
) -> Dict[str, Any]:
    encoded = symbol.replace("^", "%5E")
    hosts = ["query2.finance.yahoo.com", "query1.finance.yahoo.com"]
    curl_headers = [
        "User-Agent: Mozilla/5.0",
        "Accept: application/json,text/plain,*/*",
    ]
    events_q = f"&events={events}" if events else ""
    last_err: Optional[Exception] = None
    for host in hosts:
        url = (
            f"https://{host}/v8/finance/chart/{encoded}"
            f"?range={range_str}&interval={interval}&includePrePost=false{events_q}"
        )
        for fetcher in (
            lambda u=url: fetch_json_curl(u, curl_headers),
            lambda u=url: fetch_json_urllib(u),
        ):
            try:
                payload = fetcher()
                chart = payload.get("chart", {})
                if chart.get("error"):
                    raise RuntimeError(f"Yahoo chart error for {symbol}: {chart['error']}")
                results = chart.get("result") or []
                if not results:
                    raise RuntimeError(f"Yahoo chart returned empty result for {symbol}")
                return results[0]
            except Exception as exc:  # noqa: BLE001
                last_err = exc
    raise RuntimeError(f"Failed to fetch Yahoo Finance data for {symbol}: {last_err}")


def extract_valid_bars(chart_result: Dict[str, Any]) -> List[Tuple[int, float, float]]:
    """Return deduplicated sorted list of (timestamp, close, high)."""
    timestamps = chart_result.get("timestamp") or []
    indicators = chart_result.get("indicators", {})
    quotes = indicators.get("quote") or []
    closes = (quotes[0].get("close") if quotes else None) or []
    highs = (quotes[0].get("high") if quotes else None) or []

    by_date: Dict[str, Tuple[int, float, float]] = {}
    for idx, (ts, close) in enumerate(zip(timestamps, closes)):
        if ts is None or close is None:
            continue
        c_val = float(close)
        if math.isnan(c_val) or math.isinf(c_val) or c_val <= 0:
            continue
        raw_h = highs[idx] if idx < len(highs) else None
        h_val = float(raw_h) if raw_h is not None and not math.isnan(float(raw_h)) and float(raw_h) > 0 else c_val
        h_val = max(h_val, c_val)
        date_str = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
        by_date[date_str] = (int(ts), c_val, h_val)

    return [by_date[d] for d in sorted(by_date.keys())]


def extract_ttm_dividends(
    chart_result: Dict[str, Any],
    latest_ts: int,
) -> Tuple[Optional[float], int]:
    """Compute trailing 365-day split-adjusted dividend sum from Yahoo events.dividends."""
    events = chart_result.get("events") or {}
    divs_map = events.get("dividends") or {}
    if not divs_map:
        return None, 0

    div_items: List[Tuple[int, float]] = []
    for k, v in divs_map.items():
        if not isinstance(v, dict) or v.get("amount") is None:
            continue
        ts = int(v.get("date") or k)
        amt = float(v["amount"])
        if amt > 0 and not math.isnan(amt):
            div_items.append((ts, amt))

    div_items.sort(key=lambda x: x[0])
    cutoff = latest_ts - 365 * 86400
    ttm = [(ts, amt) for ts, amt in div_items if cutoff < ts <= latest_ts]

    # Guard against calendar boundary double-counting for quarterly ETFs (5 payouts in 365d)
    if len(ttm) == 5:
        gaps = [ttm[i][0] - ttm[i - 1][0] for i in range(1, len(ttm))]
        if min(gaps) >= 60 * 86400:
            ttm = ttm[-4:]

    if not ttm:
        return None, 0
    return sum(amt for _, amt in ttm), len(ttm)


def calc_sma(values: List[float], period: int) -> Optional[float]:
    if len(values) < period:
        return None
    window = values[-period:]
    return sum(window) / period


def calc_wilder_rsi(values: List[float], period: int = 14) -> Optional[float]:
    if len(values) < period + 1:
        return None

    deltas = [values[i] - values[i - 1] for i in range(1, len(values))]
    initial_gains = [max(d, 0.0) for d in deltas[:period]]
    initial_losses = [max(-d, 0.0) for d in deltas[:period]]

    avg_gain = sum(initial_gains) / period
    avg_loss = sum(initial_losses) / period

    for delta in deltas[period:]:
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def calc_52w_drawdown(price: float, highs: List[float], window: int = 252) -> Tuple[Optional[float], Optional[float]]:
    if not highs or price <= 0:
        return None, None
    recent = highs[-window:] if len(highs) >= window else highs
    high_52w = max(recent)
    if high_52w <= 0:
        return None, None
    dd_pct = ((price - high_52w) / high_52w) * 100.0
    return high_52w, min(0.0, dd_pct)


def translate_rating(rating: Optional[str]) -> str:
    if not rating:
        return "정보 없음"
    return RATING_KO_MAP.get(rating.strip().lower(), rating)


def fetch_cnn_fear_and_greed(existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cmd = [
        "curl",
        "-fsSL",
        "--max-time",
        "20",
        "-H",
        (
            "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "-H",
        "Accept: application/json, text/plain, */*",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        "Referer: https://edition.cnn.com/markets/fear-and-greed",
        "-H",
        "Origin: https://edition.cnn.com",
        CNN_FEAR_GREED_URL,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        payload = json.loads(proc.stdout)
        fg = payload.get("fear_and_greed") or {}
        score_raw = fg.get("score")
        if score_raw is None:
            raise ValueError("Missing fear_and_greed.score in CNN payload")
        score = round(float(score_raw), 2)
        rating = str(fg.get("rating") or "").strip()
        prev_close = fg.get("previous_close")
        return {
            "score": score,
            "rating": rating or "unknown",
            "rating_ko": translate_rating(rating),
            "previous_close": round(float(prev_close), 2) if prev_close is not None else None,
            "timestamp": fg.get("timestamp"),
            "source_status": "live",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] CNN Fear & Greed fetch failed: {exc}", file=sys.stderr)
        if existing and existing.get("score") is not None:
            cached = dict(existing)
            cached["source_status"] = "cached"
            return cached
        return {
            "score": None,
            "rating": "unavailable",
            "rating_ko": "조회 불가",
            "previous_close": None,
            "timestamp": None,
            "source_status": "unavailable",
        }


def _finalize_signal(conditions: List[Dict[str, Any]], extra: Dict[str, Any]) -> Dict[str, Any]:
    met_count = sum(1 for c in conditions if c["met"])
    is_buy = met_count >= 2
    if met_count >= 3:
        signal_level = "strong_buy"
        signal_label_ko = "강력 추가매수 시그널"
    elif met_count == 2:
        signal_level = "buy"
        signal_label_ko = "추가매수 시그널"
    elif met_count == 1:
        signal_level = "watch"
        signal_label_ko = "관망 · 주의 구간"
    else:
        signal_level = "neutral"
        signal_label_ko = "관망 · 중립 구간"

    out = {
        "conditions": conditions,
        "met_count": met_count,
        "threshold": 2,
        "signal": is_buy,
        "signal_code": "BUY" if is_buy else "HOLD",
        "signal_level": signal_level,
        "signal_label_ko": signal_label_ko,
    }
    out.update(extra)
    return out


def evaluate_qld_signal(
    price: float,
    sma60: Optional[float],
    sma120: Optional[float],
    sma200: Optional[float],
    vix_value: float,
    fear_greed_score: Optional[float],
    rsi14: Optional[float],
) -> Dict[str, Any]:
    below_sma60 = sma60 is not None and price < sma60
    below_sma120 = sma120 is not None and price < sma120
    below_sma200 = sma200 is not None and price < sma200

    below_labels: List[str] = []
    if below_sma60:
        below_labels.append("60일")
    if below_sma120:
        below_labels.append("120일")
    if below_sma200:
        below_labels.append("200일")

    ma_met = len(below_labels) > 0
    vix_met = vix_value >= 20.0
    fg_met = fear_greed_score is not None and fear_greed_score <= 45.0
    rsi_met = rsi14 is not None and rsi14 <= 40.0

    conditions = [
        {
            "id": "ma",
            "chip_label": "이평선",
            "title": "QQQ 이동평균선 하회",
            "rule": "60/120/200일선 중 1개 이상 하회",
            "current_value": f"{len(below_labels)}/3 하회",
            "met": ma_met,
            "detail": (
                f"{'/'.join(below_labels)} 이동평균선 하회 ({len(below_labels)}/3개)"
                if ma_met
                else "60/120/200일 이동평균선 모두 상회"
            ),
        },
        {
            "id": "vix",
            "chip_label": "VIX",
            "title": "VIX 공포지수 20 이상",
            "rule": "VIX ≥ 20",
            "current_value": f"{vix_value:.2f}",
            "met": vix_met,
            "detail": (
                f"VIX {vix_value:.2f} (변동성 확대 구간 ≥ 20)"
                if vix_met
                else f"VIX {vix_value:.2f} (안정 구간 < 20)"
            ),
        },
        {
            "id": "fear_greed",
            "chip_label": "공탐",
            "title": "CNN 공포·탐욕 지수 Fear 구간",
            "rule": "Fear & Greed ≤ 45",
            "current_value": f"{fear_greed_score:.1f}" if fear_greed_score is not None else "N/A",
            "met": fg_met,
            "detail": (
                "CNN 공포·탐욕 지수 일시 조회 불가"
                if fear_greed_score is None
                else (
                    f"점수 {fear_greed_score:.1f} (Fear 구간 ≤ 45)"
                    if fg_met
                    else f"점수 {fear_greed_score:.1f} (45 초과)"
                )
            ),
        },
        {
            "id": "rsi14",
            "chip_label": "RSI",
            "title": "QQQ RSI(14) 40 이하",
            "rule": "Wilder RSI(14) ≤ 40",
            "current_value": f"{rsi14:.2f}" if rsi14 is not None else "N/A",
            "met": rsi_met,
            "detail": (
                "RSI(14) 데이터 부족"
                if rsi14 is None
                else (
                    f"RSI(14) {rsi14:.2f} (과매도 근접 ≤ 40)"
                    if rsi_met
                    else f"RSI(14) {rsi14:.2f} (40 초과)"
                )
            ),
        },
    ]

    return _finalize_signal(
        conditions,
        {
            "below_sma60": below_sma60,
            "below_sma120": below_sma120,
            "below_sma200": below_sma200,
            "below_ma_count": len(below_labels),
        },
    )


def evaluate_schd_signal(
    price: float,
    sma60: Optional[float],
    sma120: Optional[float],
    sma200: Optional[float],
    ttm_yield_pct: Optional[float],
    drawdown_52w_pct: Optional[float],
    rsi14: Optional[float],
) -> Dict[str, Any]:
    below_sma60 = sma60 is not None and price < sma60
    below_sma120 = sma120 is not None and price < sma120
    below_sma200 = sma200 is not None and price < sma200

    yield_met = ttm_yield_pct is not None and ttm_yield_pct >= 3.7
    dd_met = drawdown_52w_pct is not None and drawdown_52w_pct <= -7.0
    rsi_met = rsi14 is not None and rsi14 <= 40.0

    sma200_diff = ((price - sma200) / sma200) * 100.0 if sma200 else None

    conditions = [
        {
            "id": "ttm_yield",
            "chip_label": "배당률",
            "title": "TTM 배당수익률 3.7% 이상",
            "rule": "최근 1년 배당수익률 ≥ 3.7%",
            "current_value": f"{ttm_yield_pct:.2f}%" if ttm_yield_pct is not None else "N/A",
            "met": yield_met,
            "detail": (
                "배당 데이터 부족"
                if ttm_yield_pct is None
                else (
                    f"TTM 배당률 {ttm_yield_pct:.2f}% (고배당 매력 구간 ≥ 3.7%)"
                    if yield_met
                    else f"TTM 배당률 {ttm_yield_pct:.2f}% (3.7% 미만)"
                )
            ),
        },
        {
            "id": "sma200",
            "chip_label": "200일선",
            "title": "SCHD 200일 이동평균선 하회",
            "rule": "종가 < 200일선 (장기 평균 저평가)",
            "current_value": f"{sma200_diff:+.2f}%" if sma200_diff is not None else "N/A",
            "met": below_sma200,
            "detail": (
                "200일 이동평균선 데이터 부족"
                if sma200 is None or sma200_diff is None
                else (
                    f"200일선(${sma200:.2f}) 대비 {sma200_diff:+.2f}% 하회"
                    if below_sma200
                    else f"200일선(${sma200:.2f}) 대비 {sma200_diff:+.2f}% 상회"
                )
            ),
        },
        {
            "id": "drawdown_52w",
            "chip_label": "고점낙폭",
            "title": "52주 고점 대비 -7% 이상 조정",
            "rule": "52주 고점 대비 낙폭 ≤ -7.0%",
            "current_value": f"{drawdown_52w_pct:.2f}%" if drawdown_52w_pct is not None else "N/A",
            "met": dd_met,
            "detail": (
                "52주 고점 데이터 부족"
                if drawdown_52w_pct is None
                else (
                    f"52주 고점 대비 {drawdown_52w_pct:.2f}% (유의미한 눌림목 ≤ -7%)"
                    if dd_met
                    else f"52주 고점 대비 {drawdown_52w_pct:.2f}% (-7% 미달)"
                )
            ),
        },
        {
            "id": "rsi14",
            "chip_label": "RSI",
            "title": "SCHD RSI(14) 40 이하",
            "rule": "Wilder RSI(14) ≤ 40",
            "current_value": f"{rsi14:.2f}" if rsi14 is not None else "N/A",
            "met": rsi_met,
            "detail": (
                "RSI(14) 데이터 부족"
                if rsi14 is None
                else (
                    f"RSI(14) {rsi14:.2f} (단기 과매도 ≤ 40)"
                    if rsi_met
                    else f"RSI(14) {rsi14:.2f} (40 초과)"
                )
            ),
        },
    ]

    return _finalize_signal(
        conditions,
        {
            "below_sma60": below_sma60,
            "below_sma120": below_sma120,
            "below_sma200": below_sma200,
            "below_ma_count": int(below_sma60) + int(below_sma120) + int(below_sma200),
        },
    )


def evaluate_schg_signal(
    price: float,
    sma60: Optional[float],
    sma120: Optional[float],
    sma200: Optional[float],
    drawdown_52w_pct: Optional[float],
    fear_greed_score: Optional[float],
    rsi14: Optional[float],
) -> Dict[str, Any]:
    below_sma60 = sma60 is not None and price < sma60
    below_sma120 = sma120 is not None and price < sma120
    below_sma200 = sma200 is not None and price < sma200

    mid_labels: List[str] = []
    if below_sma60:
        mid_labels.append("60일")
    if below_sma120:
        mid_labels.append("120일")

    ma_mid_met = len(mid_labels) > 0
    dd_met = drawdown_52w_pct is not None and drawdown_52w_pct <= -10.0
    fg_met = fear_greed_score is not None and fear_greed_score <= 45.0
    rsi_met = rsi14 is not None and rsi14 <= 42.0

    conditions = [
        {
            "id": "ma_mid",
            "chip_label": "60/120선",
            "title": "SCHG 60/120일 이동평균선 하회",
            "rule": "60일 또는 120일선 하회 (중기 추세 눌림)",
            "current_value": f"{len(mid_labels)}/2 하회",
            "met": ma_mid_met,
            "detail": (
                f"{'/'.join(mid_labels)} 이동평균선 하회 ({len(mid_labels)}/2개)"
                if ma_mid_met
                else "60일·120일 이동평균선 모두 상회"
            ),
        },
        {
            "id": "drawdown_52w",
            "chip_label": "고점낙폭",
            "title": "52주 고점 대비 -10% 이상 조정",
            "rule": "52주 고점 대비 낙폭 ≤ -10.0%",
            "current_value": f"{drawdown_52w_pct:.2f}%" if drawdown_52w_pct is not None else "N/A",
            "met": dd_met,
            "detail": (
                "52주 고점 데이터 부족"
                if drawdown_52w_pct is None
                else (
                    f"52주 고점 대비 {drawdown_52w_pct:.2f}% (조정장 진입 ≤ -10%)"
                    if dd_met
                    else f"52주 고점 대비 {drawdown_52w_pct:.2f}% (-10% 미달)"
                )
            ),
        },
        {
            "id": "fear_greed",
            "chip_label": "공탐",
            "title": "CNN 공포·탐욕 지수 Fear 구간",
            "rule": "Fear & Greed ≤ 45",
            "current_value": f"{fear_greed_score:.1f}" if fear_greed_score is not None else "N/A",
            "met": fg_met,
            "detail": (
                "CNN 공포·탐욕 지수 일시 조회 불가"
                if fear_greed_score is None
                else (
                    f"점수 {fear_greed_score:.1f} (Fear 구간 ≤ 45)"
                    if fg_met
                    else f"점수 {fear_greed_score:.1f} (45 초과)"
                )
            ),
        },
        {
            "id": "rsi14",
            "chip_label": "RSI",
            "title": "SCHG RSI(14) 42 이하",
            "rule": "Wilder RSI(14) ≤ 42",
            "current_value": f"{rsi14:.2f}" if rsi14 is not None else "N/A",
            "met": rsi_met,
            "detail": (
                "RSI(14) 데이터 부족"
                if rsi14 is None
                else (
                    f"RSI(14) {rsi14:.2f} (1배 성장주 과매도 ≤ 42)"
                    if rsi_met
                    else f"RSI(14) {rsi14:.2f} (42 초과)"
                )
            ),
        },
    ]

    return _finalize_signal(
        conditions,
        {
            "below_sma60": below_sma60,
            "below_sma120": below_sma120,
            "below_sma200": below_sma200,
            "below_ma_count": int(below_sma60) + int(below_sma120) + int(below_sma200),
        },
    )


def evaluate_signal(
    etf_id: str,
    price: float,
    sma60: Optional[float] = None,
    sma120: Optional[float] = None,
    sma200: Optional[float] = None,
    vix_value: float = 0.0,
    fear_greed_score: Optional[float] = None,
    rsi14: Optional[float] = None,
    ttm_yield_pct: Optional[float] = None,
    drawdown_52w_pct: Optional[float] = None,
) -> Dict[str, Any]:
    key = etf_id.upper()
    if key == "SCHD":
        return evaluate_schd_signal(
            price=price,
            sma60=sma60,
            sma120=sma120,
            sma200=sma200,
            ttm_yield_pct=ttm_yield_pct,
            drawdown_52w_pct=drawdown_52w_pct,
            rsi14=rsi14,
        )
    if key == "SCHG":
        return evaluate_schg_signal(
            price=price,
            sma60=sma60,
            sma120=sma120,
            sma200=sma200,
            drawdown_52w_pct=drawdown_52w_pct,
            fear_greed_score=fear_greed_score,
            rsi14=rsi14,
        )
    return evaluate_qld_signal(
        price=price,
        sma60=sma60,
        sma120=sma120,
        sma200=sma200,
        vix_value=vix_value,
        fear_greed_score=fear_greed_score,
        rsi14=rsi14,
    )


def build_etf_entry(
    spec: Dict[str, Any],
    vix_value: float,
    fear_greed_score: Optional[float],
) -> Dict[str, Any]:
    ticker = spec["basis_ticker"]
    events = "div,split" if spec.get("fetch_dividends") else None
    result = fetch_yahoo_chart(ticker, range_str="2y", interval="1d", events=events)
    bars = extract_valid_bars(result)
    if len(bars) < 200:
        raise RuntimeError(f"Expected >= 200 trading days for {ticker}, got {len(bars)}")

    closes = [b[1] for b in bars]
    highs = [b[2] for b in bars]
    latest_ts, price, _ = bars[-1]
    prev_price = bars[-2][1] if len(bars) >= 2 else price
    change_pct = ((price - prev_price) / prev_price) * 100.0 if prev_price else 0.0
    trade_date = datetime.fromtimestamp(latest_ts, tz=timezone.utc).strftime("%Y-%m-%d")

    sma60 = calc_sma(closes, 60)
    sma120 = calc_sma(closes, 120)
    sma200 = calc_sma(closes, 200)
    rsi14 = calc_wilder_rsi(closes, 14)
    high_52w, drawdown_52w_pct = calc_52w_drawdown(price, highs, window=252)

    ttm_div: Optional[float] = None
    ttm_div_count = 0
    ttm_yield_pct: Optional[float] = None
    if spec.get("fetch_dividends"):
        ttm_div, ttm_div_count = extract_ttm_dividends(result, latest_ts)
        if ttm_div is not None and price > 0:
            ttm_yield_pct = (ttm_div / price) * 100.0

    eval_result = evaluate_signal(
        etf_id=spec["id"],
        price=price,
        sma60=sma60,
        sma120=sma120,
        sma200=sma200,
        vix_value=vix_value,
        fear_greed_score=fear_greed_score,
        rsi14=rsi14,
        ttm_yield_pct=ttm_yield_pct,
        drawdown_52w_pct=drawdown_52w_pct,
    )

    entry: Dict[str, Any] = {
        "id": spec["id"],
        "name": spec["name"],
        "short_name": spec["short_name"],
        "basis_ticker": ticker,
        "strategy_tag": spec["strategy_tag"],
        "strategy_title": spec["strategy_title"],
        "role_ko": spec["role_ko"],
        "description_ko": spec["description_ko"],
        "price": round(price, 2),
        "previous_close": round(prev_price, 2),
        "change_pct": round(change_pct, 2),
        "date": trade_date,
        "sma60": round(sma60, 2) if sma60 is not None else None,
        "sma120": round(sma120, 2) if sma120 is not None else None,
        "sma200": round(sma200, 2) if sma200 is not None else None,
        "below_sma60": eval_result["below_sma60"],
        "below_sma120": eval_result["below_sma120"],
        "below_sma200": eval_result["below_sma200"],
        "below_ma_count": eval_result["below_ma_count"],
        "high_52w": round(high_52w, 2) if high_52w is not None else None,
        "drawdown_52w_pct": round(drawdown_52w_pct, 2) if drawdown_52w_pct is not None else None,
        "rsi14": round(rsi14, 2) if rsi14 is not None else None,
        "sample_days": len(closes),
        "conditions": eval_result["conditions"],
        "met_count": eval_result["met_count"],
        "threshold": eval_result["threshold"],
        "signal": eval_result["signal"],
        "signal_code": eval_result["signal_code"],
        "signal_level": eval_result["signal_level"],
        "signal_label_ko": eval_result["signal_label_ko"],
    }

    if spec.get("fetch_dividends"):
        entry["ttm_dividend"] = round(ttm_div, 4) if ttm_div is not None else None
        entry["ttm_dividend_count"] = ttm_div_count
        entry["ttm_yield_pct"] = round(ttm_yield_pct, 2) if ttm_yield_pct is not None else None

    return entry


def load_existing_signal() -> Optional[Dict[str, Any]]:
    if not DATA_PATH.exists():
        return None
    try:
        return json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    existing = load_existing_signal() or {}

    vix_result = fetch_yahoo_chart("^VIX", range_str="1mo", interval="1d")
    vix_bars = extract_valid_bars(vix_result)
    if not vix_bars:
        raise RuntimeError("No valid ^VIX closes returned")

    latest_vix_ts, vix_value, _ = vix_bars[-1]
    prev_vix_value = vix_bars[-2][1] if len(vix_bars) >= 2 else vix_value
    vix_change_pct = ((vix_value - prev_vix_value) / prev_vix_value) * 100.0 if prev_vix_value else 0.0
    vix_date = datetime.fromtimestamp(latest_vix_ts, tz=timezone.utc).strftime("%Y-%m-%d")

    fg_data = fetch_cnn_fear_and_greed(existing.get("fear_and_greed"))

    etfs: Dict[str, Dict[str, Any]] = {}
    etf_order: List[str] = []
    for spec in ETF_SPECS:
        entry = build_etf_entry(spec, vix_value=vix_value, fear_greed_score=fg_data.get("score"))
        etfs[spec["id"]] = entry
        etf_order.append(spec["id"])

    buy_etfs = [eid for eid in etf_order if etfs[eid]["signal"]]
    now_utc = datetime.now(timezone.utc)
    now_kst = now_utc.astimezone(KST)

    qld_entry = etfs["QLD"]

    output = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_kst": now_kst.strftime("%Y-%m-%d %H:%M KST"),
        "etf_order": etf_order,
        "summary": {
            "total_etfs": len(etf_order),
            "buy_count": len(buy_etfs),
            "buy_etfs": buy_etfs,
        },
        "vix": {
            "value": round(vix_value, 2),
            "previous_close": round(prev_vix_value, 2),
            "change_pct": round(vix_change_pct, 2),
            "date": vix_date,
        },
        "fear_and_greed": fg_data,
        "etfs": etfs,
        # Top-level QQQ/QLD summary preserved for compatibility
        "qqq": {
            "price": qld_entry["price"],
            "previous_close": qld_entry["previous_close"],
            "change_pct": qld_entry["change_pct"],
            "date": qld_entry["date"],
            "sma60": qld_entry["sma60"],
            "sma120": qld_entry["sma120"],
            "sma200": qld_entry["sma200"],
            "below_sma60": qld_entry["below_sma60"],
            "below_sma120": qld_entry["below_sma120"],
            "below_sma200": qld_entry["below_sma200"],
            "below_ma_count": qld_entry["below_ma_count"],
            "high_52w": qld_entry["high_52w"],
            "drawdown_52w_pct": qld_entry["drawdown_52w_pct"],
            "rsi14": qld_entry["rsi14"],
            "sample_days": qld_entry["sample_days"],
        },
        "conditions": qld_entry["conditions"],
        "met_count": qld_entry["met_count"],
        "threshold": qld_entry["threshold"],
        "signal": qld_entry["signal"],
        "signal_code": qld_entry["signal_code"],
        "signal_level": qld_entry["signal_level"],
        "signal_label_ko": qld_entry["signal_label_ko"],
    }

    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATA_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        f"Updated {DATA_PATH} | VIX={output['vix']['value']} F&G={output['fear_and_greed']['score']} | "
        f"QLD(QQQ=${etfs['QLD']['price']}, RSI={etfs['QLD']['rsi14']}, Met={etfs['QLD']['met_count']}/4) | "
        f"SCHD(${etfs['SCHD']['price']}, TTM={etfs['SCHD']['ttm_yield_pct']}%, DD={etfs['SCHD']['drawdown_52w_pct']}%, RSI={etfs['SCHD']['rsi14']}, Met={etfs['SCHD']['met_count']}/4) | "
        f"SCHG(${etfs['SCHG']['price']}, DD={etfs['SCHG']['drawdown_52w_pct']}%, RSI={etfs['SCHG']['rsi14']}, Met={etfs['SCHG']['met_count']}/4)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
