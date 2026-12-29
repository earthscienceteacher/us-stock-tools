#!/usr/bin/env python3
"""Automated verification suite for US Stock Tools.

Tests:
1. scripts/update_signal.py indicator math & signal rules
2. data/signal.json schema, values, and parity with JS evaluator
3. assets/calculators.js execution tests (tax, average/reverse, dividend/DRIP, QLD signal)
4. JS syntax checks for all asset scripts and inline HTML <script> blocks
5. Local HTTP server end-to-end verification (pages, links, SEO/JSON-LD, signal.json)
"""

from __future__ import annotations

import functools
import http.server
import json
import math
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))
import update_signal  # noqa: E402

HTML_PAGES = [
    "index.html",
    "tax.html",
    "average.html",
    "dividend.html",
    "qld-signal.html",
    "about.html",
    "privacy.html",
    "terms.html",
]

TOOL_PAGES = [
    "index.html",
    "tax.html",
    "average.html",
    "dividend.html",
    "qld-signal.html",
]

JSC_MACOS = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")


def find_js_runtime() -> Tuple[str, str]:
    node = shutil.which("node")
    if node:
        return ("node", node)
    if JSC_MACOS.exists():
        return ("jsc", str(JSC_MACOS))
    raise RuntimeError("Neither node nor macOS jsc was found for JS test execution")


def run_js_snippet(code: str, preload_files: Optional[List[Path]] = None) -> str:
    kind, binary = find_js_runtime()
    parts: List[str] = []
    if kind == "jsc":
        parts.append("var globalThis = this; var console = { log: print, error: print };")
    for p in preload_files or []:
        parts.append(p.read_text(encoding="utf-8"))
    parts.append(code)
    full_source = "\n;\n".join(parts)

    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(full_source)
        tmp_path = Path(tf.name)
    try:
        proc = subprocess.run([binary, str(tmp_path)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise AssertionError(
                f"JS execution failed ({kind}, rc={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout.strip()
    finally:
        tmp_path.unlink(missing_ok=True)


def check_js_syntax(source: str, label: str) -> None:
    kind, binary = find_js_runtime()
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        if kind == "node":
            tf.write(source)
            cmd = [binary, "--check", tf.name]
        else:
            # Wrap in Function() to syntax-check without executing DOM calls
            escaped = json.dumps(source)
            tf.write(f"new Function({escaped}); print('OK');")
            cmd = [binary, tf.name]
        tmp_path = Path(tf.name)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise AssertionError(
                f"JS syntax error in {label}:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
            )
    finally:
        tmp_path.unlink(missing_ok=True)


class LinkAndScriptParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: List[str] = []
        self.assets: List[str] = []
        self.inline_scripts: List[str] = []
        self.json_ld_blocks: List[str] = []
        self.title: str = ""
        self.description: str = ""
        self.og_title: str = ""
        self._in_title = False
        self._in_script = False
        self._script_type = ""
        self._script_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        if tag == "a" and attr_map.get("href"):
            self.links.append(attr_map["href"] or "")
        elif tag == "link" and attr_map.get("href"):
            self.assets.append(attr_map["href"] or "")
        elif tag == "img" and attr_map.get("src"):
            self.assets.append(attr_map["src"] or "")
        elif tag == "script":
            if attr_map.get("src"):
                self.assets.append(attr_map["src"] or "")
            else:
                self._in_script = True
                self._script_type = (attr_map.get("type") or "").strip().lower()
                self._script_buf = []
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = (attr_map.get("name") or "").lower()
            prop = (attr_map.get("property") or "").lower()
            content = attr_map.get("content") or ""
            if name == "description":
                self.description = content
            elif prop == "og:title":
                self.og_title = content

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_script:
            body = "".join(self._script_buf).strip()
            if body:
                if self._script_type == "application/ld+json":
                    self.json_ld_blocks.append(body)
                else:
                    self.inline_scripts.append(body)
            self._in_script = False
            self._script_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_script:
            self._script_buf.append(data)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class TestSignalPipeline(unittest.TestCase):
    def test_sma_and_wilder_rsi(self) -> None:
        self.assertAlmostEqual(update_signal.calc_sma([10, 20, 30, 40], 4), 25.0)
        self.assertIsNone(update_signal.calc_sma([10, 20], 3))

        # Monotonically increasing -> RSI 100
        up_series = [100.0 + i for i in range(30)]
        self.assertAlmostEqual(update_signal.calc_wilder_rsi(up_series, 14), 100.0)

        # Monotonically decreasing -> RSI 0
        down_series = [100.0 - i for i in range(30)]
        self.assertAlmostEqual(update_signal.calc_wilder_rsi(down_series, 14), 0.0)

        # Alternating equal +2 / -2 -> close to 50
        osc = [100.0 + (2.0 if i % 2 == 0 else 0.0) for i in range(60)]
        rsi_osc = update_signal.calc_wilder_rsi(osc, 14)
        self.assertIsNotNone(rsi_osc)
        self.assertTrue(45.0 <= rsi_osc <= 55.0)

    def test_evaluate_signal_thresholds(self) -> None:
        # --- QLD (변동성·공포 역발상) ---
        q0 = update_signal.evaluate_signal("QLD", price=700, sma60=680, sma120=670, sma200=650, vix_value=14.0, fear_greed_score=65.0, rsi14=58.0)
        self.assertEqual(q0["met_count"], 0)
        self.assertIs(q0["signal"], False)

        q2 = update_signal.evaluate_signal("QLD", price=675, sma60=680, sma120=670, sma200=650, vix_value=20.0, fear_greed_score=50.0, rsi14=41.5)
        self.assertEqual(q2["met_count"], 2)
        self.assertIs(q2["signal"], True)
        self.assertEqual([c["id"] for c in q2["conditions"]], ["ma", "vix", "fear_greed", "rsi14"])

        # --- SCHD (배당수익률·저평가 가치) ---
        s0 = update_signal.evaluate_signal("SCHD", price=35.0, sma200=33.0, ttm_yield_pct=3.10, drawdown_52w_pct=-3.5, rsi14=52.0)
        self.assertEqual(s0["met_count"], 0)
        self.assertIs(s0["signal"], False)

        s2 = update_signal.evaluate_signal("SCHD", price=31.0, sma200=33.0, ttm_yield_pct=3.70, drawdown_52w_pct=-6.9, rsi14=45.0)
        self.assertEqual(s2["met_count"], 2)
        self.assertIs(s2["signal"], True)
        self.assertEqual([c["id"] for c in s2["conditions"]], ["ttm_yield", "sma200", "drawdown_52w", "rsi14"])

        s4 = update_signal.evaluate_signal("SCHD", price=28.0, sma200=32.0, ttm_yield_pct=3.95, drawdown_52w_pct=-10.0, rsi14=35.0)
        self.assertEqual(s4["met_count"], 4)
        self.assertIs(s4["signal"], True)
        self.assertEqual(s4["signal_level"], "strong_buy")

        # --- SCHG (대형 성장주 추세 눌림목) ---
        g0 = update_signal.evaluate_signal("SCHG", price=36.0, sma60=34.0, sma120=33.0, drawdown_52w_pct=-2.0, fear_greed_score=60.0, rsi14=55.0)
        self.assertEqual(g0["met_count"], 0)
        self.assertIs(g0["signal"], False)

        # RSI 41.5 triggers SCHG (<= 42), drawdown -10.0% triggers SCHG (<= -10%)
        g2 = update_signal.evaluate_signal("SCHG", price=35.0, sma60=34.0, sma120=33.0, drawdown_52w_pct=-10.0, fear_greed_score=50.0, rsi14=41.5)
        self.assertEqual(g2["met_count"], 2)
        self.assertIs(g2["signal"], True)
        self.assertEqual([c["id"] for c in g2["conditions"]], ["ma_mid", "drawdown_52w", "fear_greed", "rsi14"])

        # 52w drawdown helper & TTM dividend boundary guard
        h52, dd = update_signal.calc_52w_drawdown(90.0, [80.0, 100.0, 95.0], window=252)
        self.assertAlmostEqual(h52, 100.0)
        self.assertAlmostEqual(dd, -10.0)

        # 5 quarterly payouts inside 365d -> capped to most recent 4
        base_ts = 1798500000
        fake_chart = {
            "events": {
                "dividends": {
                    str(base_ts - 364 * 86400): {"date": base_ts - 364 * 86400, "amount": 0.25},
                    str(base_ts - 274 * 86400): {"date": base_ts - 274 * 86400, "amount": 0.26},
                    str(base_ts - 184 * 86400): {"date": base_ts - 184 * 86400, "amount": 0.26},
                    str(base_ts - 94 * 86400): {"date": base_ts - 94 * 86400, "amount": 0.27},
                    str(base_ts - 4 * 86400): {"date": base_ts - 4 * 86400, "amount": 0.28},
                }
            }
        }
        ttm_sum, ttm_cnt = update_signal.extract_ttm_dividends(fake_chart, base_ts)
        self.assertEqual(ttm_cnt, 4)
        self.assertAlmostEqual(ttm_sum, 0.26 + 0.26 + 0.27 + 0.28, places=4)

    def test_generated_signal_json(self) -> None:
        data_path = ROOT_DIR / "data" / "signal.json"
        self.assertTrue(data_path.exists(), "data/signal.json must exist")
        data = json.loads(data_path.read_text(encoding="utf-8"))

        for key in ("updated_at", "etf_order", "summary", "vix", "fear_and_greed", "etfs"):
            self.assertIn(key, data)

        self.assertEqual(data["etf_order"], ["QLD", "SCHD", "SCHG"])
        self.assertGreater(data["vix"]["value"], 0)

        expected_specs = {
            "QLD": ("QQQ", ["ma", "vix", "fear_greed", "rsi14"]),
            "SCHD": ("SCHD", ["ttm_yield", "sma200", "drawdown_52w", "rsi14"]),
            "SCHG": ("SCHG", ["ma_mid", "drawdown_52w", "fear_greed", "rsi14"]),
        }
        actual_buy_etfs = []
        for etf_id, (basis, cond_ids) in expected_specs.items():
            self.assertIn(etf_id, data["etfs"])
            item = data["etfs"][etf_id]
            self.assertEqual(item["basis_ticker"], basis)
            self.assertTrue(item.get("strategy_tag"))
            self.assertGreater(item["price"], 0)
            self.assertGreater(item["sma60"], 0)
            self.assertGreater(item["sma120"], 0)
            self.assertGreater(item["sma200"], 0)
            self.assertGreaterEqual(item["high_52w"], item["price"] - 0.01)
            self.assertLessEqual(item["drawdown_52w_pct"], 0.0)
            self.assertTrue(0 <= item["rsi14"] <= 100)
            self.assertEqual([c["id"] for c in item["conditions"]], cond_ids)
            for c in item["conditions"]:
                self.assertTrue(c.get("chip_label"), f"Missing chip_label on {etf_id}:{c['id']}")
            recomputed_met = sum(1 for c in item["conditions"] if c["met"])
            self.assertEqual(item["met_count"], recomputed_met)
            self.assertIs(item["signal"], recomputed_met >= 2)
            self.assertEqual(item["signal_code"], "BUY" if recomputed_met >= 2 else "HOLD")
            if item["signal"]:
                actual_buy_etfs.append(etf_id)

        # SCHD split-adjusted TTM dividend sanity check
        schd = data["etfs"]["SCHD"]
        self.assertEqual(schd["ttm_dividend_count"], 4)
        self.assertGreater(schd["ttm_dividend"], 0.5)
        self.assertTrue(2.0 <= schd["ttm_yield_pct"] <= 8.0, f"Unexpected SCHD TTM yield: {schd['ttm_yield_pct']}")

        self.assertEqual(data["summary"]["total_etfs"], 3)
        self.assertEqual(data["summary"]["buy_count"], len(actual_buy_etfs))
        self.assertEqual(data["summary"]["buy_etfs"], actual_buy_etfs)


class TestJavaScriptCalculators(unittest.TestCase):
    def run_calc(self, expr: str) -> Any:
        out = run_js_snippet(
            f"console.log(JSON.stringify({expr}));",
            preload_files=[ROOT_DIR / "assets" / "calculators.js"],
        )
        return json.loads(out)

    def test_overseas_stock_tax(self) -> None:
        # KRW: 10M gain - 2M loss = 8M net -> 5.5M taxable -> 1.1M + 110k = 1.21M tax
        r1 = self.run_calc(
            "USStockCalc.calculateOverseasStockTax({mode:'krw', gainKrw:10000000, otherLossKrw:2000000, feesKrw:0})"
        )
        self.assertEqual(r1["netGainKrw"], 8000000)
        self.assertEqual(r1["taxableBase"], 5500000)
        self.assertEqual(r1["incomeTax"], 1100000)
        self.assertEqual(r1["localTax"], 110000)
        self.assertEqual(r1["totalTax"], 1210000)
        self.assertEqual(r1["netAfterTax"], 6790000)
        self.assertEqual(r1["lossNeededForZeroTax"], 5500000)

        # Exactly 2.5M -> 0 tax
        r2 = self.run_calc(
            "USStockCalc.calculateOverseasStockTax({mode:'krw', gainKrw:2500000, otherLossKrw:0})"
        )
        self.assertEqual(r2["totalTax"], 0)
        self.assertTrue(r2["isTaxFree"])
        self.assertEqual(r2["remainingDeductionRoom"], 0)

        # Under 2.5M -> 0 tax + remaining deduction room
        r3 = self.run_calc(
            "USStockCalc.calculateOverseasStockTax({mode:'krw', gainKrw:1000000, otherLossKrw:0})"
        )
        self.assertEqual(r3["totalTax"], 0)
        self.assertEqual(r3["remainingDeductionRoom"], 1500000)

        # USD mode: $10,000 gain, $2,000 loss @ 1,400 -> 11.2M net -> 8.7M taxable -> 1,914,000 tax
        r4 = self.run_calc(
            "USStockCalc.calculateOverseasStockTax({mode:'usd', gainUsd:10000, lossUsd:2000, exchangeRate:1400})"
        )
        self.assertEqual(r4["grossGainKrw"], 14000000)
        self.assertEqual(r4["netGainKrw"], 11200000)
        self.assertEqual(r4["taxableBase"], 8700000)
        self.assertEqual(r4["totalTax"], 1914000)

    def test_average_down_and_reverse(self) -> None:
        # 50 @ $120 + 50 @ $90 -> 100 @ $105, breakeven rise = (105-90)/90 * 100 = 16.6667%
        r_qty = self.run_calc(
            "USStockCalc.calculateAverageDown({currentQty:50, currentAvg:120, addPrice:90, inputMode:'qty', addQty:50})"
        )
        self.assertAlmostEqual(r_qty["newAvg"], 105.0)
        self.assertAlmostEqual(r_qty["totalQty"], 100.0)
        self.assertAlmostEqual(r_qty["totalCost"], 10500.0)
        self.assertAlmostEqual(r_qty["breakevenRisePct"], (15.0 / 90.0) * 100.0, places=6)

        # Amount mode: $4,500 @ $90 = 50 shares -> identical
        r_amt = self.run_calc(
            "USStockCalc.calculateAverageDown({currentQty:50, currentAvg:120, addPrice:90, inputMode:'amount', addAmount:4500})"
        )
        self.assertAlmostEqual(r_amt["addQty"], 50.0)
        self.assertAlmostEqual(r_amt["newAvg"], 105.0)

        # Reverse: 50 @ $120, currentPrice $90, targetAvg $100 -> need 100 shares ($9,000)
        rev = self.run_calc(
            "USStockCalc.calculateTargetAverageReverse({currentQty:50, currentAvg:120, currentPrice:90, targetAvg:100})"
        )
        self.assertTrue(rev["feasible"])
        self.assertAlmostEqual(rev["requiredQty"], 100.0)
        self.assertAlmostEqual(rev["requiredAmount"], 9000.0)
        self.assertAlmostEqual(rev["totalQtyAfter"], 150.0)
        self.assertAlmostEqual(rev["totalCostAfter"], 15000.0)

        # Impossible targetAvg <= currentPrice
        rev_bad = self.run_calc(
            "USStockCalc.calculateTargetAverageReverse({currentQty:50, currentAvg:120, currentPrice:90, targetAvg:88})"
        )
        self.assertFalse(rev_bad["feasible"])

        # Averaging up reverse: 10 @ $100, currentPrice $150, targetAvg $125 -> need 10 shares
        rev_up = self.run_calc(
            "USStockCalc.calculateTargetAverageReverse({currentQty:10, currentAvg:100, currentPrice:150, targetAvg:125})"
        )
        self.assertTrue(rev_up["feasible"])
        self.assertAlmostEqual(rev_up["requiredQty"], 10.0)

    def test_dividend_compounding_and_drip(self) -> None:
        # Pure price growth 10% for 1 year, 0 contribution, 0 dividend -> exact 11,000,000
        r_pure = self.run_calc(
            "USStockCalc.calculateDividendCompounding({initialAmount:10000000, monthlyContribution:0, annualDividendYield:0, annualPriceGrowth:10, years:1, taxRate:15, drip:true})"
        )
        self.assertAlmostEqual(r_pure["dripOn"]["finalRow"]["totalAsset"], 11000000.0, delta=1.0)
        self.assertAlmostEqual(r_pure["assetAdvantageWithDrip"], 0.0, delta=0.01)

        # 20 years SCHD-style with DRIP ON vs OFF
        r_schd = self.run_calc(
            "USStockCalc.calculateDividendCompounding({initialAmount:10000000, monthlyContribution:500000, annualDividendYield:3.5, annualPriceGrowth:7.0, years:20, taxRate:15, drip:true})"
        )
        self.assertEqual(len(r_schd["rows"]), 20)
        self.assertAlmostEqual(r_schd["dripOn"]["finalRow"]["principal"], 130000000.0, delta=0.01)
        self.assertGreater(
            r_schd["dripOn"]["finalRow"]["totalAsset"],
            r_schd["dripOff"]["finalRow"]["totalAsset"],
        )
        self.assertGreater(
            r_schd["dripOn"]["finalRow"]["monthlyNetDividend"],
            r_schd["dripOff"]["finalRow"]["monthlyNetDividend"],
        )

        # 0% tax vs 15% tax check
        r_notax = self.run_calc(
            "USStockCalc.calculateDividendCompounding({initialAmount:10000000, monthlyContribution:500000, annualDividendYield:4.0, annualPriceGrowth:6.0, years:15, taxRate:0, drip:true})"
        )
        r_tax15 = self.run_calc(
            "USStockCalc.calculateDividendCompounding({initialAmount:10000000, monthlyContribution:500000, annualDividendYield:4.0, annualPriceGrowth:6.0, years:15, taxRate:15, drip:true})"
        )
        self.assertGreater(
            r_notax["dripOn"]["finalRow"]["totalAsset"],
            r_tax15["dripOn"]["finalRow"]["totalAsset"],
        )

    def test_etf_signal_js_python_parity(self) -> None:
        live = json.loads((ROOT_DIR / "data" / "signal.json").read_text(encoding="utf-8"))
        cases = [
            {
                "etfId": "QLD",
                "price": live["etfs"]["QLD"]["price"],
                "sma60": live["etfs"]["QLD"]["sma60"],
                "sma120": live["etfs"]["QLD"]["sma120"],
                "sma200": live["etfs"]["QLD"]["sma200"],
                "vix": live["vix"]["value"],
                "fearGreed": live["fear_and_greed"]["score"],
                "rsi14": live["etfs"]["QLD"]["rsi14"],
            },
            {
                "etfId": "SCHD",
                "price": live["etfs"]["SCHD"]["price"],
                "sma200": live["etfs"]["SCHD"]["sma200"],
                "ttmYieldPct": live["etfs"]["SCHD"]["ttm_yield_pct"],
                "drawdown52wPct": live["etfs"]["SCHD"]["drawdown_52w_pct"],
                "rsi14": live["etfs"]["SCHD"]["rsi14"],
            },
            {
                "etfId": "SCHG",
                "price": live["etfs"]["SCHG"]["price"],
                "sma60": live["etfs"]["SCHG"]["sma60"],
                "sma120": live["etfs"]["SCHG"]["sma120"],
                "drawdown52wPct": live["etfs"]["SCHG"]["drawdown_52w_pct"],
                "fearGreed": live["fear_and_greed"]["score"],
                "rsi14": live["etfs"]["SCHG"]["rsi14"],
            },
            {"etfId": "QLD", "price": 580, "sma60": 650, "sma120": 670, "sma200": 640, "vix": 29, "fearGreed": 20, "rsi14": 31},
            {"etfId": "SCHD", "price": 27.5, "sma200": 31.2, "ttmYieldPct": 3.85, "drawdown52wPct": -9.5, "rsi14": 36},
            {"etfId": "SCHG", "price": 31.0, "sma60": 33.0, "sma120": 34.0, "drawdown52wPct": -12.0, "fearGreed": None, "rsi14": 41.8},
        ]
        for case in cases:
            js_res = self.run_calc(f"USStockCalc.evaluateEtfSignal({json.dumps(case)})")
            py_res = update_signal.evaluate_signal(
                etf_id=case["etfId"],
                price=case["price"],
                sma60=case.get("sma60"),
                sma120=case.get("sma120"),
                sma200=case.get("sma200"),
                vix_value=case.get("vix", 0.0),
                fear_greed_score=case.get("fearGreed"),
                rsi14=case.get("rsi14"),
                ttm_yield_pct=case.get("ttmYieldPct"),
                drawdown_52w_pct=case.get("drawdown52wPct"),
            )
            self.assertEqual(js_res["met_count"], py_res["met_count"], f"Mismatch on {case}")
            self.assertIs(js_res["signal"], py_res["signal"])
            self.assertEqual(js_res["signal_code"], py_res["signal_code"])
            self.assertEqual(js_res["signal_level"], py_res["signal_level"])
            self.assertEqual(
                [(c["id"], c["met"]) for c in js_res["conditions"]],
                [(c["id"], c["met"]) for c in py_res["conditions"]],
            )


class TestStaticSiteEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        handler = functools.partial(QuietHandler, directory=str(ROOT_DIR))
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def fetch(self, rel_path: str) -> Tuple[int, str]:
        url = f"{self.base_url}/{rel_path.lstrip('/')}"
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")

    def test_all_asset_js_syntax(self) -> None:
        for js_file in sorted((ROOT_DIR / "assets").glob("*.js")):
            check_js_syntax(js_file.read_text(encoding="utf-8"), str(js_file.name))

    def test_pages_links_seo_and_inline_scripts(self) -> None:
        titles = set()
        descriptions = set()

        for page in HTML_PAGES:
            status, html = self.fetch(page)
            self.assertEqual(status, 200, f"Failed to fetch {page}")

            parser = LinkAndScriptParser()
            parser.feed(html)

            # Unique title & description, Open Graph, valid JSON-LD
            self.assertTrue(parser.title.strip(), f"Missing <title> in {page}")
            self.assertTrue(parser.description.strip(), f"Missing meta description in {page}")
            self.assertTrue(parser.og_title.strip(), f"Missing og:title in {page}")
            self.assertNotIn(parser.title, titles, f"Duplicate <title> in {page}")
            self.assertNotIn(parser.description, descriptions, f"Duplicate description in {page}")
            titles.add(parser.title)
            descriptions.add(parser.description)

            self.assertGreaterEqual(len(parser.json_ld_blocks), 1, f"Missing JSON-LD in {page}")
            for block in parser.json_ld_blocks:
                parsed_ld = json.loads(block)
                self.assertIn("@context", parsed_ld)

            # Validate every relative link and local asset returns HTTP 200
            for target in parser.links + parser.assets:
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                clean = target.split("#")[0].split("?")[0]
                if not clean:
                    continue
                st, _ = self.fetch(clean)
                self.assertEqual(st, 200, f"Broken relative link '{target}' on {page}")

            # Syntax-check inline scripts
            for idx, script in enumerate(parser.inline_scripts):
                check_js_syntax(script, f"{page}#script-{idx}")

            # Tool pages must include ADSENSE_SLOT marker and affiliate slot container
            if page in TOOL_PAGES:
                self.assertIn("ADSENSE_SLOT", html, f"Missing ADSENSE_SLOT on {page}")
                self.assertIn(
                    'data-affiliate-slot="inline"',
                    html,
                    f"Missing data-affiliate-slot on {page}",
                )

        # Verify tax.html has rich guide & FAQ content (>= 400 chars)
        _, tax_html = self.fetch("tax.html")
        article_match = re.search(r"<article[^>]*>(.*?)</article>", tax_html, re.DOTALL)
        self.assertIsNotNone(article_match)
        plain_text = re.sub(r"<[^>]+>", "", article_match.group(1))
        plain_text = re.sub(r"\s+", " ", plain_text).strip()
        self.assertGreaterEqual(len(plain_text), 400, "tax.html guide/FAQ content too short")

    def test_seo_and_data_endpoints(self) -> None:
        for file_name in (
            "robots.txt",
            "sitemap.xml",
            "ads.txt",
            "data/signal.json",
            "data/affiliates.json",
        ):
            st, body = self.fetch(file_name)
            self.assertEqual(st, 200, f"{file_name} did not return 200")
            self.assertTrue(len(body.strip()) > 0)

        _, sig_raw = self.fetch("data/signal.json")
        sig = json.loads(sig_raw)
        self.assertIn("qqq", sig)
        self.assertIn("conditions", sig)

    def test_affiliates_schema_and_js_renderer(self) -> None:
        _, raw = self.fetch("data/affiliates.json")
        cfg = json.loads(raw)

        self.assertIsInstance(cfg.get("enabled"), bool)
        self.assertFalse(cfg["enabled"], "Default affiliates.json should start disabled")
        self.assertIn("쿠팡 파트너스", cfg.get("disclosure", ""))

        banner = cfg.get("dynamicBanner")
        self.assertIsInstance(banner, dict)
        for key in ("enabled", "iframeSrc", "width", "height", "title"):
            self.assertIn(key, banner, f"Missing dynamicBanner.{key}")
        self.assertIsInstance(banner["enabled"], bool)
        self.assertIsInstance(banner["height"], (int, float))

        cards = cfg.get("cards")
        self.assertIsInstance(cards, list)
        self.assertEqual(len(cards), 3, "Expected 3 affiliate card templates")
        for card in cards:
            for key in ("tag", "title", "desc", "url", "cta"):
                self.assertIn(key, card, f"Missing card.{key}")
                self.assertIsInstance(card[key], str)

        # Verify assets/common.js URL allowlist and renderer behavior
        js_code = """
        var window = { location: { pathname: '/us-stock-tools/' } };
        var document = {
          readyState: 'complete',
          getElementById: function () { return null; },
          querySelectorAll: function () { return []; },
          addEventListener: function () {}
        };
        """ + (ROOT_DIR / "assets" / "common.js").read_text(encoding="utf-8") + """
        var UI = window.USStockUI;
        var out = {
          allowAds: UI.isAllowedAffiliateIframeUrl('https://ads-partners.coupang.com/widgets.html?id=123'),
          allowCoupa: UI.isAllowedAffiliateIframeUrl('https://coupa.ng/abc123'),
          rejectHttp: UI.isAllowedAffiliateIframeUrl('http://ads-partners.coupang.com/widgets.html'),
          rejectEvil: UI.isAllowedAffiliateIframeUrl('https://evil.example.com/banner'),
          rejectJs: UI.isAllowedAffiliateIframeUrl('javascript:alert(1)'),
          disabledHtml: UI.buildAffiliateHtml({ enabled: false, disclosure: 'test', cards: [{ title: 'A', url: 'https://coupa.ng/x' }] }),
          emptyEnabledHtml: UI.buildAffiliateHtml({ enabled: true, disclosure: 'test', dynamicBanner: { enabled: true, iframeSrc: '' }, cards: [{ title: 'A', url: '' }] }),
          activeHtml: UI.buildAffiliateHtml({
            enabled: true,
            disclosure: '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.',
            dynamicBanner: { enabled: true, iframeSrc: 'https://ads-partners.coupang.com/widgets.html?id=99', width: '100%', height: 140, title: '추천 상품' },
            cards: [{ tag: '도서', title: '미국 ETF 입문', desc: '설명', url: 'https://coupa.ng/sample', cta: '보러가기' }]
          })
        };
        console.log(JSON.stringify(out));
        """
        res = json.loads(run_js_snippet(js_code))
        self.assertTrue(res["allowAds"])
        self.assertTrue(res["allowCoupa"])
        self.assertFalse(res["rejectHttp"])
        self.assertFalse(res["rejectEvil"])
        self.assertFalse(res["rejectJs"])
        self.assertEqual(res["disabledHtml"], "")
        self.assertEqual(res["emptyEnabledHtml"], "")
        self.assertIn("https://ads-partners.coupang.com/widgets.html?id=99", res["activeHtml"])
        self.assertIn("https://coupa.ng/sample", res["activeHtml"])
        self.assertIn("쿠팡 파트너스", res["activeHtml"])
        self.assertIn('rel="noopener noreferrer sponsored"', res["activeHtml"])

    def test_krx_domestic_etf_comparison_section(self) -> None:
        _, html = self.fetch("qld-signal.html")
        self.assertIn('id="krx-etf-section"', html)
        self.assertIn("한국판 QLD·SCHD·SCHG", html)
        for token in (
            "TIGER 미국나스닥100레버리지(합성)",
            "418660",
            "KODEX 미국나스닥100레버리지(합성 H)",
            "409820",
            "KODEX 미국배당다우존스",
            "489250",
            "TIGER 미국배당다우존스",
            "458730",
            "SOL 미국배당다우존스",
            "446720",
            "ACE 미국배당다우존스",
            "402970",
            "KIWOOM 미국성장다우존스",
            "0174R0",
            "ACE 미국대형성장주액티브",
            "0127P0",
            "ISA 가능",
            "연금저축",
        ):
            self.assertIn(token, html, f"Missing KRX ETF token '{token}' in qld-signal.html")


if __name__ == "__main__":
    unittest.main(verbosity=2)
