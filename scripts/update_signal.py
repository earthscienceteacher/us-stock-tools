#!/usr/bin/env python3
"""Fetch QQQ (for QLD), SCHD, SCHG, ^VIX, and CNN Fear & Greed indicators
and generate data/signal.json.

Uses Python standard library + curl so it runs cleanly in GitHub Actions
with zero third-party packages.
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
        "role_ko": "공격형 레버리지 (QQQ 기초지수 기준)",
        "description_ko": "ProShares Ultra QQQ (나스닥100 일간 2배 추종) — 기초지수 QQQ 지표로 판정",
    },
    {
        "id": "SCHD",
        "name": "SCHD (미국 배당성장)",
        "short_name": "SCHD",
        "basis_ticker": "SCHD",
        "role_ko": "배당성장 코어 ETF",
        "description_ko": "Schwab U.S. Dividend Equity ETF — 우량 배당성장주 100종목",
    },
    {
        "id": "SCHG",
        "name": "SCHG (미국 대형성장)",
        "short_name": "SCHG",
        "basis_ticker": "SCHG",
        "role_ko": "대형 성장주 코어 ETF",
        "description_ko": "Schwab U.S. Large-Cap Growth ETF — 미국 대표 대형 성장주 분산",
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


def fetch_yahoo_chart(symbol: str, range_str: str, interval: str = "1d") -> Dict[str, Any]:
    encoded = symbol.replace("^", "%5E")
    hosts = ["query2.finance.yahoo.com", "query1.finance.yahoo.com"]
    curl_headers = [
        "User-Agent: Mozilla/5.0",
        "Accept: application/json,text/plain,*/*",
    ]
    last_err: Optional[Exception] = None
    for host in hosts:
        url = (
            f"https://{host}/v8/finance/chart/{encoded}"
            f"?range={range_str}&interval={interval}&includePrePost=false"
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


def extract_valid_series(chart_result: Dict[str, Any]) -> List[Tuple[int, float]]:
    timestamps = chart_result.get("timestamp") or []
    indicators = chart_result.get("indicators", {})
    quotes = indicators.get("quote") or []
    closes = (quotes[0].get("close") if quotes else None) or []

    series: List[Tuple[int, float]] = []
    for ts, close in zip(timestamps, closes):
        if ts is None or close is None:
            continue
        val = float(close)
        if math.isnan(val) or math.isinf(val) or val <= 0:
            continue
        series.append((int(ts), val))

    by_date: Dict[str, Tuple[int, float]] = {}
    for ts, val in series:
        date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        by_date[date_str] = (ts, val)

    return [by_date[d] for d in sorted(by_date.keys())]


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


def evaluate_signal(
    price: float,
    sma60: Optional[float],
    sma120: Optional[float],
    sma200: Optional[float],
    vix_value: float,
    fear_greed_score: Optional[float],
    rsi14: Optional[float],
    basis_ticker: str = "QQQ",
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
    if ma_met:
        ma_detail = f"{'/'.join(below_labels)} 이동평균선 하회 ({len(below_labels)}/3개)"
    else:
        ma_detail = "60/120/200일 이동평균선 모두 상회"

    vix_met = vix_value >= 20.0
    vix_detail = (
        f"VIX {vix_value:.2f} (변동성 확대 구간 ≥ 20)"
        if vix_met
        else f"VIX {vix_value:.2f} (안정 구간 < 20)"
    )

    if fear_greed_score is None:
        fg_met = False
        fg_detail = "CNN 공포·탐욕 지수 일시 조회 불가"
    else:
        fg_met = fear_greed_score <= 45.0
        fg_detail = (
            f"점수 {fear_greed_score:.1f} (Fear 구간 ≤ 45)"
            if fg_met
            else f"점수 {fear_greed_score:.1f} (45 초과)"
        )

    if rsi14 is None:
        rsi_met = False
        rsi_detail = "RSI(14) 데이터 부족"
    else:
        rsi_met = rsi14 <= 40.0
        rsi_detail = (
            f"RSI(14) {rsi14:.2f} (과매도 근접 ≤ 40)"
            if rsi_met
            else f"RSI(14) {rsi14:.2f} (40 초과)"
        )

    conditions = [
        {
            "id": "ma",
            "title": f"{basis_ticker} 이동평균선 하회",
            "rule": "60/120/200일선 중 1개 이상 하회",
            "current_value": f"{len(below_labels)}/3 하회",
            "met": ma_met,
            "detail": ma_detail,
        },
        {
            "id": "vix",
            "title": "VIX 공포지수 20 이상",
            "rule": "VIX ≥ 20",
            "current_value": f"{vix_value:.2f}",
            "met": vix_met,
            "detail": vix_detail,
        },
        {
            "id": "fear_greed",
            "title": "CNN 공포·탐욕 지수 Fear 구간",
            "rule": "Fear & Greed ≤ 45",
            "current_value": f"{fear_greed_score:.1f}" if fear_greed_score is not None else "N/A",
            "met": fg_met,
            "detail": fg_detail,
        },
        {
            "id": "rsi14",
            "title": f"{basis_ticker} RSI(14) 40 이하",
            "rule": "Wilder RSI(14) ≤ 40",
            "current_value": f"{rsi14:.2f}" if rsi14 is not None else "N/A",
            "met": rsi_met,
            "detail": rsi_detail,
        },
    ]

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

    return {
        "conditions": conditions,
        "met_count": met_count,
        "threshold": 2,
        "signal": is_buy,
        "signal_code": "BUY" if is_buy else "HOLD",
        "signal_level": signal_level,
        "signal_label_ko": signal_label_ko,
        "below_sma60": below_sma60,
        "below_sma120": below_sma120,
        "below_sma200": below_sma200,
        "below_ma_count": len(below_labels),
    }


def build_etf_entry(
    spec: Dict[str, str],
    vix_value: float,
    fear_greed_score: Optional[float],
) -> Dict[str, Any]:
    ticker = spec["basis_ticker"]
    result = fetch_yahoo_chart(ticker, range_str="2y", interval="1d")
    series = extract_valid_series(result)
    if len(series) < 200:
        raise RuntimeError(f"Expected >= 200 trading days for {ticker}, got {len(series)}")

    closes = [val for _, val in series]
    latest_ts, price = series[-1]
    prev_price = series[-2][1] if len(series) >= 2 else price
    change_pct = ((price - prev_price) / prev_price) * 100.0 if prev_price else 0.0
    trade_date = datetime.fromtimestamp(latest_ts, tz=timezone.utc).strftime("%Y-%m-%d")

    sma60 = calc_sma(closes, 60)
    sma120 = calc_sma(closes, 120)
    sma200 = calc_sma(closes, 200)
    rsi14 = calc_wilder_rsi(closes, 14)

    eval_result = evaluate_signal(
        price=price,
        sma60=sma60,
        sma120=sma120,
        sma200=sma200,
        vix_value=vix_value,
        fear_greed_score=fear_greed_score,
        rsi14=rsi14,
        basis_ticker=ticker,
    )

    return {
        "id": spec["id"],
        "name": spec["name"],
        "short_name": spec["short_name"],
        "basis_ticker": ticker,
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
    vix_series = extract_valid_series(vix_result)
    if not vix_series:
        raise RuntimeError("No valid ^VIX closes returned")

    latest_vix_ts, vix_value = vix_series[-1]
    prev_vix_value = vix_series[-2][1] if len(vix_series) >= 2 else vix_value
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
        # Top-level QQQ/QLD summary fields preserved for backward compatibility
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

    parts = [
        f"{eid}({etfs[eid]['basis_ticker']}=${etfs[eid]['price']}, RSI={etfs[eid]['rsi14']}, Met={etfs[eid]['met_count']}/4, signal={etfs[eid]['signal']})"
        for eid in etf_order
    ]
    print(
        f"Updated {DATA_PATH} | VIX={output['vix']['value']} F&G={output['fear_and_greed']['score']} | "
        + " | ".join(parts)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
