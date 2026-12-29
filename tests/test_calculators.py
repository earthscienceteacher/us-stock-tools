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
        # 0/4 met -> False (HOLD)
        r0 = update_signal.evaluate_signal(700, 680, 670, 650, 14.0, 65.0, 58.0, basis_ticker="QQQ")
        self.assertEqual(r0["met_count"], 0)
        self.assertIs(r0["signal"], False)
        self.assertEqual(r0["signal_code"], "HOLD")

        # 1/4 met -> False (HOLD)
        r1 = update_signal.evaluate_signal(675, 680, 670, 650, 18.5, 50.0, 45.0, basis_ticker="SCHD")
        self.assertEqual(r1["met_count"], 1)
        self.assertIs(r1["signal"], False)
        self.assertIn("SCHD", r1["conditions"][0]["title"])

        # 2/4 met -> True (BUY)
        r2 = update_signal.evaluate_signal(675, 680, 670, 650, 20.0, 50.0, 45.0, basis_ticker="SCHG")
        self.assertEqual(r2["met_count"], 2)
        self.assertIs(r2["signal"], True)
        self.assertEqual(r2["signal_code"], "BUY")
        self.assertIn("SCHG", r2["conditions"][3]["title"])

        # 4/4 met -> True (strong_buy)
        r4 = update_signal.evaluate_signal(600, 680, 670, 650, 28.0, 30.0, 32.0, basis_ticker="QQQ")
        self.assertEqual(r4["met_count"], 4)
        self.assertIs(r4["signal"], True)
        self.assertEqual(r4["signal_level"], "strong_buy")

        # Fear & Greed unavailable (None) -> handled gracefully without crash
        r_none = update_signal.evaluate_signal(600, 680, 670, 650, 22.0, None, 38.0, basis_ticker="SCHD")
        self.assertEqual(r_none["met_count"], 3)
        self.assertIs(r_none["signal"], True)

    def test_generated_signal_json(self) -> None:
        data_path = ROOT_DIR / "data" / "signal.json"
        self.assertTrue(data_path.exists(), "data/signal.json must exist")
        data = json.loads(data_path.read_text(encoding="utf-8"))

        for key in ("updated_at", "etf_order", "summary", "vix", "fear_and_greed", "etfs"):
            self.assertIn(key, data)

        self.assertEqual(data["etf_order"], ["QLD", "SCHD", "SCHG"])
        self.assertGreater(data["vix"]["value"], 0)

        expected_basis = {"QLD": "QQQ", "SCHD": "SCHD", "SCHG": "SCHG"}
        actual_buy_etfs = []
        for etf_id, basis in expected_basis.items():
            self.assertIn(etf_id, data["etfs"])
            item = data["etfs"][etf_id]
            self.assertEqual(item["basis_ticker"], basis)
            self.assertGreater(item["price"], 0)
            self.assertGreater(item["sma60"], 0)
            self.assertGreater(item["sma120"], 0)
            self.assertGreater(item["sma200"], 0)
            self.assertTrue(0 <= item["rsi14"] <= 100)
            self.assertEqual(len(item["conditions"]), 4)
            recomputed_met = sum(1 for c in item["conditions"] if c["met"])
            self.assertEqual(item["met_count"], recomputed_met)
            self.assertIs(item["signal"], recomputed_met >= 2)
            self.assertEqual(item["signal_code"], "BUY" if recomputed_met >= 2 else "HOLD")
            if item["signal"]:
                actual_buy_etfs.append(etf_id)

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
        cases = []
        for etf_id in ("QLD", "SCHD", "SCHG"):
            item = live["etfs"][etf_id]
            cases.append(
                {
                    "basisTicker": item["basis_ticker"],
                    "price": item["price"],
                    "sma60": item["sma60"],
                    "sma120": item["sma120"],
                    "sma200": item["sma200"],
                    "vix": live["vix"]["value"],
                    "fearGreed": live["fear_and_greed"]["score"],
                    "rsi14": item["rsi14"],
                }
            )
        cases.extend(
            [
                {"basisTicker": "QQQ", "price": 580, "sma60": 650, "sma120": 670, "sma200": 640, "vix": 29, "fearGreed": 20, "rsi14": 31},
                {"basisTicker": "SCHD", "price": 36, "sma60": 34, "sma120": 33, "sma200": 32, "vix": 13, "fearGreed": 72, "rsi14": 64},
                {"basisTicker": "SCHG", "price": 31, "sma60": 33, "sma120": 32, "sma200": 30, "vix": 21, "fearGreed": None, "rsi14": 44},
            ]
        )
        for case in cases:
            js_res = self.run_calc(f"USStockCalc.evaluateEtfSignal({json.dumps(case)})")
            py_res = update_signal.evaluate_signal(
                price=case["price"],
                sma60=case["sma60"],
                sma120=case["sma120"],
                sma200=case["sma200"],
                vix_value=case["vix"],
                fear_greed_score=case["fearGreed"],
                rsi14=case["rsi14"],
                basis_ticker=case["basisTicker"],
            )
            self.assertEqual(js_res["met_count"], py_res["met_count"])
            self.assertIs(js_res["signal"], py_res["signal"])
            self.assertEqual(js_res["signal_code"], py_res["signal_code"])
            self.assertEqual(js_res["signal_level"], py_res["signal_level"])
            self.assertEqual(
                [c["met"] for c in js_res["conditions"]],
                [c["met"] for c in py_res["conditions"]],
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

            # Tool pages must include ADSENSE_SLOT marker
            if page in TOOL_PAGES:
                self.assertIn("ADSENSE_SLOT", html, f"Missing ADSENSE_SLOT on {page}")

        # Verify tax.html has rich guide & FAQ content (>= 400 chars)
        _, tax_html = self.fetch("tax.html")
        article_match = re.search(r"<article[^>]*>(.*?)</article>", tax_html, re.DOTALL)
        self.assertIsNotNone(article_match)
        plain_text = re.sub(r"<[^>]+>", "", article_match.group(1))
        plain_text = re.sub(r"\s+", " ", plain_text).strip()
        self.assertGreaterEqual(len(plain_text), 400, "tax.html guide/FAQ content too short")

    def test_seo_and_data_endpoints(self) -> None:
        for file_name in ("robots.txt", "sitemap.xml", "ads.txt", "data/signal.json"):
            st, body = self.fetch(file_name)
            self.assertEqual(st, 200, f"{file_name} did not return 200")
            self.assertTrue(len(body.strip()) > 0)

        _, sig_raw = self.fetch("data/signal.json")
        sig = json.loads(sig_raw)
        self.assertIn("qqq", sig)
        self.assertIn("conditions", sig)


if __name__ == "__main__":
    unittest.main(verbosity=2)
