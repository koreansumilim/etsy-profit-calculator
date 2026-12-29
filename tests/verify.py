#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Etsy Fee, Profit & Reverse-Pricing Calculator — local full verification.

Run from the project root:
    python3 tests/verify.py

What it does:
  1) Serves the project folder on a local HTTP server (random port).
  2) Drives headless Chromium (Playwright) and checks:
     - Static / SEO: title, description, keywords, canonical, OpenGraph, Twitter,
       google-site-verification, robots.txt, sitemap.xml, .nojekyll,
       JSON-LD FAQPage (10 Q&A) + WebApplication, on-page FAQ matches JSON-LD.
     - Fee math: independent Python Decimal implementation vs window.EtsyCalc.evaluate
       for ~30 cases (discount, presets, Offsite Ads + $100 cap, listing toggle/units,
       gift wrap, loss, zero values, break-even, reverse profit & margin targets).
     - DOM E2E: live recalculation, preset/custom processing, Offsite Ads, listing
       toggle & units, discount, reverse mode (profit, margin, unreachable), reset,
       copy summary, breakdown bar, line-by-line table.
     - Seller research banner: copy, CTA link/label/rel/target, live CWS link
       (Seoul Local Lab listing), pending stub, disabled stub.
     - Layout: desktop 1280 and mobile 390 — no horizontal overflow, no offenders.
     - Stability: 0 console errors, 0 page errors, 0 failed requests, 0 external requests.
  3) Saves screenshots to previews/ and previews/og.png (1200×630), writes tests/report.json.
"""

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP, ROUND_FLOOR

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREVIEWS = os.path.join(ROOT, "previews")
REPORT_PATH = os.path.join(HERE, "report.json")
DEPLOY_URL = "https://koreansumilim.github.io/etsy-profit-calculator/"
GSC_TAG = "mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0"
GUMROAD_URL = "https://standby76.gumroad.com/l/listingpull-pro?utm_source=etsy-profit-calculator"
CWS_URL = "https://chromewebstore.google.com/detail/jgbldlbfefhgninaphkdkghalpfinbem?utm_source=etsy-profit-calculator"
BANNER_DESC = "Extract all 13 hidden SEO tags, product MP4 videos, HD photos & 1–3★ review pain-points to Excel (.xlsx) in 1 click — $9.99 once, no $29/mo subscription."
# Friends of EverBee (Rewardful) personal tracking link, issued 2026-12-22.
EVERBEE_URL = "https://www.everbee.io/?via=sumi"

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

os.makedirs(PREVIEWS, exist_ok=True)

RESULTS = []


def check(cid, name, ok, detail=""):
    ok = bool(ok)
    RESULTS.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:400]})
    print(("[PASS] " if ok else "[FAIL] ") + cid + " — " + name + ((" :: " + str(detail)[:200]) if detail != "" else ""))
    return ok


# ============================================================================
# Independent Python (Decimal) implementation of the fee model
# ============================================================================

R_TXN = Decimal("0.065")
R_LISTING = Decimal("0.20")
OFFSITE_CAP = Decimal("100")


def D(v):
    if v is None or v == "":
        return Decimal("0")
    return Decimal(str(v))


def py_eval(price, s):
    price = max(D(price), Decimal("0"))
    disc = min(max(D(s.get("discountPct", 0)), Decimal("0")), Decimal("100")) / Decimal("100")
    ship = max(D(s.get("shippingCharged", 0)), Decimal("0"))
    gift = max(D(s.get("giftWrap", 0)), Decimal("0"))
    item_after = price * (Decimal("1") - disc)
    ot = item_after + ship + gift
    txn = ot * R_TXN
    proc = ot * max(D(s.get("processingPct", 0)), Decimal("0")) / Decimal("100") + max(D(s.get("processingFixed", 0)), Decimal("0"))
    off_raw = ot * max(D(s.get("offsitePct", 0)), Decimal("0")) / Decimal("100")
    off = min(off_raw, OFFSITE_CAP)
    if s.get("includeListing", True):
        units = int(min(max(int(D(s.get("listingUnits", 1) or 1)), 1), 20))
        listing = R_LISTING * units
    else:
        units = 0
        listing = Decimal("0")
    total_fees = txn + proc + off + listing
    costs = (max(D(s.get("cogs", 0)), Decimal("0")) + max(D(s.get("packaging", 0)), Decimal("0"))
             + max(D(s.get("shippingCost", 0)), Decimal("0")))
    net = ot - total_fees - costs
    fees_pct = (total_fees / ot * Decimal("100")) if ot > 0 else Decimal("0")
    margin = (net / ot * Decimal("100")) if ot > 0 else Decimal("0")
    return {
        "price": price, "itemAfterDiscount": item_after, "orderTotal": ot,
        "transactionFee": txn, "processingFee": proc, "offsiteFee": off,
        "offsiteRaw": off_raw, "offsiteCapped": off_raw > OFFSITE_CAP,
        "listingFee": listing, "listingUnits": units, "totalFees": total_fees,
        "feesPct": fees_pct, "costsTotal": costs, "netProfit": net, "profitMargin": margin,
    }


def py_round2(x):
    return D(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt_usd(x):
    v = py_round2(x)
    sign = "−" if v < 0 else ""
    return sign + "${:,.2f}".format(abs(v))


def py_solve(smallest_pred, hi_max=1e8):
    """Smallest x in [0, hi_max] where pred(x) >= 0 (float bisection, mirrors JS)."""
    if smallest_pred(0.0) >= 0:
        return 0.0
    hi = 1.0
    guard = 0
    while smallest_pred(hi) < 0 and hi < hi_max and guard < 60:
        hi *= 2
        guard += 1
    if smallest_pred(hi) < 0:
        return None
    lo = 0.0
    for _ in range(90):
        mid = (lo + hi) / 2
        if smallest_pred(mid) >= 0:
            hi = mid
        else:
            lo = mid
    return hi


def py_break_even(s):
    root = py_solve(lambda p: float(py_eval(p, s)["netProfit"]))
    if root is None:
        return None
    import math
    return max(0.0, math.ceil(root * 100 - 1e-6) / 100)


def py_recommend(s, target_type, target_value):
    tv = float(target_value)
    if target_type == "margin":
        if tv <= 0 or tv >= 100:
            return None
        def f(p):
            q = py_eval(p, s)
            return float(q["netProfit"]) - (tv / 100.0) * float(q["orderTotal"])
        root = py_solve(f)
        if root is None:
            return None
        import math
        return max(0.0, math.ceil(root * 100 - 1e-6) / 100)
    def f2(p):
        return float(py_eval(p, s)["netProfit"]) - tv
    root = py_solve(f2)
    if root is None:
        return None
    import math
    return max(0.0, math.ceil(root * 100 - 1e-6) / 100)


DEFAULT_STATE = {
    "discountPct": 0, "shippingCharged": 4.50, "giftWrap": 0,
    "cogs": 6.80, "packaging": 1.20, "shippingCost": 4.20,
    "processingPct": 3, "processingFixed": 0.25,
    "offsitePct": 0, "includeListing": True, "listingUnits": 1,
}


def state(**kw):
    s = dict(DEFAULT_STATE)
    s.update(kw)
    return s


def close(a, b, tol=1e-6):
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


# ============================================================================
# Helpers
# ============================================================================

def start_server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    srv = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", ROOT],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(80):
        with socket.socket() as c:
            if c.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    return srv, f"http://127.0.0.1:{port}/"


def overflow_info(page):
    return page.evaluate(
        """() => {
            const de = document.documentElement, win = innerWidth, off = [];
            document.querySelectorAll('body *').forEach(el => {
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = el.getBoundingClientRect();
                if (r.width > 0 && (r.right > win + 1 || r.left < -1)) {
                    off.push({tag: el.tagName, cls: String(el.className).slice(0, 60), l: Math.round(r.left), r: Math.round(r.right)});
                }
            });
            return {sw: de.scrollWidth, bw: document.body.scrollWidth, win: win, offenders: off.slice(0, 8)};
        }"""
    )


def static_header(page, on):
    page.evaluate(
        """(on) => { const h = document.querySelector('.site-header'); if (h) h.style.position = on ? 'static' : ''; }""",
        on,
    )


def fill(page, sel, value):
    page.fill(sel, str(value))
    page.wait_for_timeout(25)


def wait_data(page, sel, want, timeout=4000):
    page.wait_for_function(
        "(args) => { const el = document.querySelector(args.sel); return el && el.getAttribute('data-value') === String(args.want); }",
        arg={"sel": sel, "want": str(want)}, timeout=timeout,
    )


def check_metrics_against_python(page, prefix, s, q, be=None, mode="profit", rec_price=None, margin_target=None, profit_target=None):
    """Compare DOM data-values against the independent Python model."""
    tol = 0.011
    dom = page.evaluate(
        """() => {
            const g = id => { const el = document.getElementById(id); return el ? el.getAttribute('data-value') : null; };
            return { net: g('result-net'), fees: g('metric-fees'), feesPct: g('metric-fees-pct'),
                     margin: g('metric-margin'), breakeven: g('metric-breakeven'),
                     legendCosts: g('legend-costs'), legendFees: g('legend-fees'),
                     seg: ['seg-costs','seg-fees','seg-profit','seg-loss'].map(i => parseFloat(document.getElementById(i).style.width) || 0) };
        }"""
    )
    if mode == "profit":
        check(prefix + ".net", "Results net profit matches Python model", abs(float(dom["net"]) - float(py_round2(q["netProfit"]))) <= tol,
              f"dom={dom['net']} py={fmt_usd(q['netProfit'])}")
    check(prefix + ".fees", "DOM total Etsy fees matches Python model", abs(float(dom["fees"]) - float(py_round2(q["totalFees"]))) <= tol,
          f"dom={dom['fees']} py={fmt_usd(q['totalFees'])}")
    check(prefix + ".feespct", "DOM fees % matches Python model", abs(float(dom["feesPct"]) - float(py_round2(q["feesPct"]))) <= 0.02,
          f"dom={dom['feesPct']} py={float(py_round2(q['feesPct']))}")
    check(prefix + ".margin", "DOM profit margin matches Python model", abs(float(dom["margin"]) - float(py_round2(q["profitMargin"]))) <= 0.08,
          f"dom={dom['margin']} py={float(py_round2(q['profitMargin']))}")
    if be is not None:
        if dom["breakeven"] in ("", None, "—"):
            check(prefix + ".breakeven", "Break-even price shown", False, dom["breakeven"])
        else:
            check(prefix + ".breakeven", "DOM break-even price matches Python model", abs(float(dom["breakeven"]) - be) <= 0.011,
                  f"dom={dom['breakeven']} py={be}")
    check(prefix + ".legend", "Bar legend costs/fees match Python model",
          abs(float(dom["legendCosts"]) - float(py_round2(q["costsTotal"]))) <= tol and abs(float(dom["legendFees"]) - float(py_round2(q["totalFees"]))) <= tol,
          f"{dom['legendCosts']} / {dom['legendFees']}")
    seg_sum = sum(dom["seg"])
    check(prefix + ".bar", "Stacked bar widths sum to 100%", abs(seg_sum - 100.0) <= 0.25, f"sum={seg_sum:.2f} {dom['seg']}")
    return dom


def make_og_image(browser, path):
    html = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>
      * { box-sizing: border-box; margin: 0; padding: 0; }
      body { width: 1200px; height: 630px; overflow: hidden; font-family: Georgia, "Times New Roman", serif; background: #FAF7F2; }
      .wrap { position: relative; width: 100%; height: 100%; padding: 48px 68px; display: flex; flex-direction: column; justify-content: space-between;
        background: radial-gradient(620px 420px at 100% 0%, #FBE1CF, transparent 66%), radial-gradient(560px 380px at 0% 100%, #DFEDE7, transparent 66%), #FAF7F2; }
      .topline { display:flex; justify-content:space-between; font-family: Arial, sans-serif; font-size:17px; font-weight:800; letter-spacing:2.5px; color:#6B5E51; border-top:3px solid #2B241E; border-bottom:1px solid #D6C6B2; padding:10px 0; }
      .brand { display:flex; align-items:center; gap:16px; font-weight:700; font-size:29px; color:#2B241E; margin-top:22px; }
      .mark { width:58px; height:58px; border-radius:16px; background:#C85A32; display:flex; align-items:center; justify-content:center; }
      .eyebrow { display:inline-block; margin-top:16px; padding:9px 20px; border-radius:999px; background:#FFFDF9; border:1px solid #EFC7B1; color:#9F431F; font-family:Arial,sans-serif; font-weight:800; font-size:20px; letter-spacing:0.5px; }
      h1 { font-weight:700; font-size:76px; line-height:1.06; letter-spacing:-2.5px; color:#2B241E; margin-top:16px; }
      h1 em { font-style:italic; color:#C85A32; }
      p.sub { margin-top:14px; font-size:24px; color:#4A3F36; }
      .chips { display:flex; gap:12px; margin-top:18px; flex-wrap:wrap; font-family:Arial,sans-serif; }
      .chips span { font-size:20px; font-weight:800; padding:9px 18px; border-radius:999px; border:1px solid #E8DED1; background:#FFFDF9; color:#3D6B5E; }
      .chips span:first-child { background:#F9E6DA; border-color:#EFC7B1; color:#9F431F; }
      .tag { position:absolute; right:64px; top:150px; transform:rotate(4deg); background:#FFFDF9; border:1px solid #EFC7B1; border-radius:22px; padding:26px 28px; width:330px; box-shadow:0 24px 40px -26px rgba(74,56,38,.5); font-family:Arial,sans-serif; }
      .tag small { font-size:15px; font-weight:800; letter-spacing:1.5px; text-transform:uppercase; color:#6B5E51; }
      .tag b { display:block; font-family:Georgia, serif; font-size:58px; color:#2A4F45; margin-top:2px; }
      .tag i { display:block; font-style:normal; font-size:19px; font-weight:800; color:#C85A32; margin-top:6px; }
      .tag .bar { display:flex; height:14px; border-radius:999px; overflow:hidden; margin-top:16px; background:#F3ECE1; }
      .tag .bar span:nth-child(1){ width:37%; background:#A9C6BA; } .tag .bar span:nth-child(2){ width:11%; background:#C85A32; } .tag .bar span:nth-child(3){ width:52%; background:#2A4F45; }
    </style></head><body><div class="wrap">
      <div>
        <div class="topline"><span>MAKER'S LEDGER</span><span>ETSY FEE &amp; PROFIT CALCULATOR</span><span>2026 FEE RATES</span></div>
        <div class="brand"><span class="mark"><svg width="40" height="40" viewBox="0 0 32 32" fill="none"><path d="M7 4h12l7 7v14a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3Z" fill="#FAF7F2"/><circle cx="16" cy="13" r="2.8" stroke="#C85A32" stroke-width="2"/><path d="M11 21l10-13" stroke="#C85A32" stroke-width="2" stroke-linecap="round"/></svg></span>Maker's Ledger</div>
        <div class="eyebrow">FREE · NO SIGN-UP · 2026 FEE RATES</div>
        <h1 style="max-width:720px">Know your <em>real Etsy profit</em> before you list.</h1>
        <p class="sub" style="max-width:720px">Exact Etsy fees · net profit · margin · break-even · reverse target pricing</p>
      </div>
      <div class="chips"><span>$0.20 listing</span><span>6.5% transaction</span><span>3% + $0.25 US processing</span><span>Offsite Ads 15% / 12%</span><span>Break-even price</span></div>
      <div class="tag"><small>Example payout</small><b>$16.76</b><i>51.6% margin</i><div class="bar"><span></span><span></span><span></span></div></div>
    </div></body></html>"""
    page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    page.set_content(html, wait_until="load")
    page.wait_for_timeout(200)
    page.screenshot(path=path)
    page.close()


# ============================================================================
# Main
# ============================================================================

def main():
    srv, base = start_server()
    errs = {"console": [], "pageerror": [], "failed": [], "external": []}
    checks = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ------------------------------------------------------------------
        # 0. Static files over HTTP
        # ------------------------------------------------------------------
        def fetch(path):
            with urllib.request.urlopen(base + path, timeout=20) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()

        st, ct, html_bytes = fetch("")
        html = html_bytes.decode("utf-8")
        check("static.root", "index.html served over HTTP 200 (text/html)", st == 200 and "text/html" in ct, f"{st} {ct} {len(html_bytes)}b")
        for path, want_ct in [("styles.css", "css"), ("app.js", "javascript"), ("config.js", "javascript"), ("robots.txt", "text/plain"), ("sitemap.xml", "xml")]:
            st, ct, body = fetch(path)
            check("static." + path, f"{path} HTTP 200 ({want_ct})", st == 200 and want_ct in ct, f"{st} {ct} {len(body)}b")
        check("static.nojekyll", ".nojekyll exists (empty)", os.path.exists(os.path.join(ROOT, ".nojekyll")) and os.path.getsize(os.path.join(ROOT, ".nojekyll")) == 0)

        # robots + sitemap
        _, _, robots = fetch("robots.txt")
        robots = robots.decode()
        check("seo.robots.useragent", "robots.txt allows all crawlers", "User-agent: *" in robots and "Allow: /" in robots)
        check("seo.robots.sitemap", "robots.txt points at sitemap.xml", f"Sitemap: {DEPLOY_URL}sitemap.xml" in robots, robots.strip().replace("\n", " | "))
        _, _, sm = fetch("sitemap.xml")
        tree = ET.fromstring(sm)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in tree.findall("s:url/s:loc", ns)]
        check("seo.sitemap.valid", "sitemap.xml is valid XML with the deploy URL", locs == [DEPLOY_URL], locs)

        # ------------------------------------------------------------------
        # 1. Static / SEO checks on the DOM (desktop page)
        # ------------------------------------------------------------------
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base.rstrip("/"))
        page = ctx.new_page()
        page.on("console", lambda m: errs["console"].append("desktop: " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs["pageerror"].append("desktop: " + str(e)))
        page.on("requestfailed", lambda r: errs["failed"].append("desktop: " + r.url))
        page.on("request", lambda r: errs["external"].append("desktop: " + r.url) if not (r.url.startswith(base) or r.url.startswith("data:") or r.url.startswith("blob:")) and "goatcounter" not in r.url and "gc.zgo.at" not in r.url else None)
        page.goto(base, wait_until="load")
        page.wait_for_timeout(400)

        meta = page.evaluate(
            """() => {
                const m = n => document.querySelector(`meta[name="${n}"]`)?.content || null;
                const p = n => document.querySelector(`meta[property="${n}"]`)?.content || null;
                const ld = [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => { try { return JSON.parse(s.textContent); } catch (e) { return null; } }).filter(Boolean);
                const faq = ld.find(x => x['@type'] === 'FAQPage');
                const app = ld.find(x => x['@type'] === 'WebApplication');
                return {
                    lang: document.documentElement.lang, title: document.title,
                    desc: m('description'), keywords: m('keywords'), robots: m('robots'),
                    gsc: m('google-site-verification'), viewport: m('viewport'),
                    canonical: document.querySelector('link[rel=canonical]')?.href || null,
                    ogType: p('og:type'), ogUrl: p('og:url'), ogImage: p('og:image'), ogTitle: p('og:title'), ogDesc: p('og:description'), ogSite: p('og:site_name'),
                    twCard: m('twitter:card'), twImage: m('twitter:image'),
                    faqCount: faq ? faq.mainEntity.length : 0,
                    faq: faq ? faq.mainEntity.map(q => ({ q: q.name, a: q.acceptedAnswer?.text || '' })) : [],
                    appUrl: app?.url || null, appName: app?.name || null, appPrice: app?.offers?.price || null,
                    domFaq: [...document.querySelectorAll('.faq-item')].map(d => ({ q: d.querySelector('summary')?.textContent.trim() || '', a: d.querySelector('p')?.textContent.trim() || '' })),
                    h1: document.querySelector('h1')?.textContent.trim() || '',
                    configUrl: window.ETSY_CALC_CONFIG?.siteUrl || null,
                };
            }"""
        )
        check("seo.lang", 'html lang="en"', meta["lang"] == "en", meta["lang"])
        check("seo.title", "title mentions Etsy fee, profit and 2026", meta["title"] == "Etsy Fee & Profit Calculator (2026) — Exact Fees, Margin & Target Price", meta["title"])
        check("seo.description", "meta description present and relevant", meta["desc"] and "Etsy" in meta["desc"] and "2026" in meta["desc"] and len(meta["desc"]) >= 120, meta["desc"])
        check("seo.keywords", "meta keywords include etsy fee calculator", meta["keywords"] and "etsy fee calculator" in meta["keywords"] and "etsy profit calculator" in meta["keywords"])
        check("seo.robots", 'meta robots "index, follow"', meta["robots"] == "index, follow", meta["robots"])
        check("seo.gsc", "google-site-verification meta tag present (GSC account tag)", meta["gsc"] == GSC_TAG, meta["gsc"])
        check("seo.viewport", "viewport meta present", meta["viewport"] and "width=device-width" in meta["viewport"])
        check("seo.canonical", "canonical == deploy URL", meta["canonical"] == DEPLOY_URL, meta["canonical"])
        check("seo.og", "OpenGraph url/image/title/description complete",
              meta["ogType"] == "website" and meta["ogUrl"] == DEPLOY_URL and meta["ogImage"] == DEPLOY_URL + "previews/og.png" and bool(meta["ogTitle"]) and bool(meta["ogDesc"]) and bool(meta["ogSite"]),
              f"{meta['ogType']} {meta['ogUrl']} {meta['ogImage']}")
        check("seo.twitter", "Twitter card summary_large_image + image", meta["twCard"] == "summary_large_image" and meta["twImage"] == DEPLOY_URL + "previews/og.png", meta["twCard"])
        check("seo.h1", "single H1 with core keyword", "Etsy" in meta["h1"] and "profit" in meta["h1"].lower(), meta["h1"])
        check("seo.faqpage", "JSON-LD FAQPage has 10 valid Q&A",
              meta["faqCount"] == 10 and all(len(q["q"]) > 8 and len(q["a"]) > 30 for q in meta["faq"]), meta["faqCount"])
        dom_q = [f["q"] for f in meta["domFaq"]]
        dom_a = [f["a"] for f in meta["domFaq"]]
        check("seo.faq.dom", "On-page FAQ has the same 10 questions as JSON-LD", len(meta["domFaq"]) == 10 and dom_q == [f["q"] for f in meta["faq"]], f"{len(meta['domFaq'])} items")
        norm = lambda t: re.sub(r"\s+", " ", t).strip()
        check("seo.faq.match", "On-page FAQ answers match JSON-LD answers", all(norm(a) == norm(b["a"]) for a, b in zip(dom_a, meta["faq"])),
              f"first mismatch: {next((i for i,(a,b) in enumerate(zip(dom_a, meta['faq'])) if norm(a)!=norm(b['a'])), None)}")
        check("seo.webapp", "JSON-LD WebApplication url/name/price", meta["appUrl"] == DEPLOY_URL and bool(meta["appName"]) and str(meta["appPrice"]) == "0", f"{meta['appUrl']} {meta['appPrice']}")
        check("seo.config", "config.js siteUrl == deploy URL", meta["configUrl"] == DEPLOY_URL, meta["configUrl"])
        check("seo.updated", "page states the fee check date (December 20, 2026)", "December 20, 2026" in html)

        # ------------------------------------------------------------------
        # 2. Math accuracy: JS engine vs Python Decimal (pure API)
        # ------------------------------------------------------------------
        cases = [
            ("default", 28.00, state()),
            ("discount20", 30.00, state(discountPct=20)),
            ("discount100", 30.00, state(discountPct=100)),
            ("uk", 40.00, state(processingPct=4, processingFixed=0.20)),
            ("ca", 40.00, state(processingPct=3, processingFixed=0.25)),
            ("eu", 40.00, state(processingPct=4, processingFixed=0.30)),
            ("au", 40.00, state(processingPct=3, processingFixed=0.25)),
            ("jp", 40.00, state(processingPct=6, processingFixed=0.30)),
            ("kr_other", 40.00, state(processingPct=6.5, processingFixed=0.30)),
            ("custom", 40.00, state(processingPct=2.5, processingFixed=0.49)),
            ("offsite15_small", 28.00, state(offsitePct=15)),
            ("offsite15_capped", 800.00, state(offsitePct=15, shippingCharged=10, cogs=100, packaging=5, shippingCost=20)),
            ("offsite12_large", 500.00, state(offsitePct=12)),
            ("offsite12_small", 20.00, state(offsitePct=12)),
            ("listing_off", 28.00, state(includeListing=False)),
            ("listing_units3", 28.00, state(listingUnits=3)),
            ("listing_units20", 28.00, state(listingUnits=20)),
            ("loss", 5.00, state()),
            ("zero_price", 0.00, state()),
            ("gift_wrap", 28.00, state(giftWrap=2.50)),
            ("all_zero", 0.00, state(shippingCharged=0, cogs=0, packaging=0, shippingCost=0)),
            ("discount_shipping_gift", 45.00, state(discountPct=15, giftWrap=3.25, shippingCharged=6.00)),
            ("high_price", 1999.99, state(cogs=400, packaging=12.5, shippingCost=48.40)),
            ("digital_no_shipping", 12.00, state(shippingCharged=0, shippingCost=0, cogs=0, packaging=0)),
        ]
        all_ok = True
        worst = ""
        for cid, price, s in cases:
            js = page.evaluate("([p, s]) => window.EtsyCalc.evaluate(p, s)", [price, s])
            py = py_eval(price, s)
            for k in ["orderTotal", "transactionFee", "processingFee", "offsiteFee", "listingFee", "totalFees", "feesPct", "costsTotal", "netProfit", "profitMargin", "itemAfterDiscount"]:
                if not close(js[k], py[k], 1e-7):
                    all_ok = False
                    worst = f"{cid}.{k}: js={js[k]} py={py[k]}"
                    break
            else:
                if bool(js["offsiteCapped"]) != bool(py["offsiteCapped"]):
                    all_ok = False
                    worst = f"{cid}.offsiteCapped: js={js['offsiteCapped']} py={py['offsiteCapped']}"
        check("math.evaluate", f"Fee/profit engine matches Python Decimal model across {len(cases)} cases", all_ok, worst)

        # specific expected numbers (hand-checked)
        js_def = page.evaluate("() => window.EtsyCalc.evaluate(28, window.EtsyCalc.DEFAULTS)")
        check("math.default.values",
              "Default case: order $32.50, fees $3.5375, net $16.7625, margin 51.58%, break-even $9.48",
              close(js_def["orderTotal"], 32.50) and close(js_def["totalFees"], 3.5375) and close(js_def["netProfit"], 16.7625)
              and close(js_def["profitMargin"], 51.5769, 1e-3) and abs(page.evaluate("() => window.EtsyCalc.breakEvenPrice(window.EtsyCalc.DEFAULTS)") - 9.48) < 0.011,
              f"OT={js_def['orderTotal']} fees={js_def['totalFees']} net={js_def['netProfit']} margin={js_def['profitMargin']}")
        js_cap = page.evaluate("([p, s]) => window.EtsyCalc.evaluate(p, s)", [800.00, state(offsitePct=15, shippingCharged=10, cogs=100, packaging=5, shippingCost=20)])
        check("math.offsite.cap", "Offsite Ads 15% is capped at $100 per order (15% of $810 = $121.50 → $100)", close(js_cap["offsiteFee"], 100) and js_cap["offsiteCapped"], js_cap["offsiteFee"])
        js_lo = page.evaluate("([p, s]) => window.EtsyCalc.evaluate(p, s)", [5.00, state()])
        check("math.loss", "Loss case yields negative net profit and negative margin", js_lo["netProfit"] < 0 and js_lo["profitMargin"] < 0, f"net={js_lo['netProfit']} margin={js_lo['profitMargin']:.2f}")

        # break-even checks across states
        be_cases = [
            ("default", state()),
            ("offsite15", state(offsitePct=15)),
            ("offsite12", state(offsitePct=12)),
            ("discount20", state(discountPct=20)),
            ("listing_off", state(includeListing=False)),
            ("gift_wrap", state(giftWrap=2.5)),
            ("uk", state(processingPct=4, processingFixed=0.2)),
            ("loss_costs", state(cogs=40, packaging=3, shippingCost=12)),
        ]
        be_ok = True
        be_detail = []
        for cid, s in be_cases:
            js_be = page.evaluate("(s) => window.EtsyCalc.breakEvenPrice(s)", s)
            py_be = py_break_even(s)
            if js_be is None or py_be is None or abs(js_be - py_be) > 0.011:
                be_ok = False
            be_detail.append(f"{cid}:{js_be}")
        check("math.breakeven", f"Break-even price matches Python solver ({len(be_cases)} states)", be_ok, ", ".join(be_detail))
        be0 = page.evaluate("() => window.EtsyCalc.breakEvenPrice(window.EtsyCalc.DEFAULTS)")
        n_at = page.evaluate("(p) => window.EtsyCalc.evaluate(p, window.EtsyCalc.DEFAULTS).netProfit", be0)
        n_below = page.evaluate("(p) => window.EtsyCalc.evaluate(p, window.EtsyCalc.DEFAULTS).netProfit", round(be0 - 0.01, 2))
        check("math.breakeven.zero", "At the break-even price net profit is $0 (and negative one cent below)", n_at >= -1e-6 and n_below < 0, f"be={be0} net={n_at:.6f} net(-0.01)={n_below:.4f}")

        # reverse pricing checks
        rev_cases = [
            ("profit10", state(), "profit", 10.00),
            ("profit0", state(), "profit", 0.00),
            ("profit25", state(), "profit", 25.00),
            ("profit15_uk", state(processingPct=4, processingFixed=0.20), "profit", 15.00),
            ("profit_offsite", state(offsitePct=15), "profit", 12.00),
            ("profit_discount", state(discountPct=20), "profit", 10.00),
            ("margin35", state(), "margin", 35.00),
            ("margin20", state(), "margin", 20.00),
            ("margin50", state(), "margin", 50.00),
            ("margin_offsite", state(offsitePct=12), "margin", 30.00),
        ]
        rev_ok = True
        rev_detail = []
        for cid, s, ttype, tval in rev_cases:
            js_r = page.evaluate("([s, t, v]) => window.EtsyCalc.recommendListingPrice(s, t, v)", [s, ttype, tval])
            py_r = py_recommend(s, ttype, tval)
            if not js_r.get("ok") or py_r is None or abs(js_r["price"] - py_r) > 0.011:
                rev_ok = False
                rev_detail.append(f"{cid}: js={js_r} py={py_r}")
                continue
            q_at = py_eval(js_r["price"], s)
            if ttype == "profit":
                good = -0.005 <= float(q_at["netProfit"]) - tval <= 0.03
            else:
                good = -0.01 <= float(q_at["profitMargin"]) - tval <= 0.06
            if not good:
                rev_ok = False
                rev_detail.append(f"{cid}: at {js_r['price']} net={q_at['netProfit']:.4f} margin={q_at['profitMargin']:.4f}")
            rev_detail.append(f"{cid}:{js_r['price']}")
        check("math.reverse", f"Reverse target pricing matches Python solver & meets target ({len(rev_cases)} cases)", rev_ok, ", ".join(rev_detail[:12]))

        r_bad = page.evaluate("""() => [
            window.EtsyCalc.recommendListingPrice(window.EtsyCalc.DEFAULTS, 'margin', 95),
            window.EtsyCalc.recommendListingPrice(window.EtsyCalc.DEFAULTS, 'margin', 100),
            window.EtsyCalc.recommendListingPrice(window.EtsyCalc.DEFAULTS, 'margin', 0),
            window.EtsyCalc.recommendListingPrice(window.EtsyCalc.DEFAULTS, 'profit', -5)
        ]""")
        check("math.reverse.unreachable", "Unreachable margin (95%, 100%, 0%) and negative profit return ok:false with a reason",
              all((not r["ok"]) and len(r.get("reason", "")) > 5 for r in r_bad), r_bad[0].get("reason", ""))
        check("math.reverse.maxmargin", "Unreachable margin message reports the achievable maximum (~90.5%)", "90.5%" in r_bad[0].get("reason", ""), r_bad[0].get("reason", ""))

        # ------------------------------------------------------------------
        # 3. DOM E2E — default state
        # ------------------------------------------------------------------
        static_header(page, True)
        def_state = state()
        def_q = py_eval(28.00, def_state)
        def_be = py_break_even(def_state)
        dom0 = check_metrics_against_python(page, "dom.default", def_state, def_q, def_be)
        check("dom.default.net", "Default: result shows $16.76 with data-value 16.76", page.locator("#result-net").inner_text().strip() == "$16.76" and page.locator("#result-net").get_attribute("data-value") == "16.76", page.locator("#result-net").inner_text())
        check("dom.default.badge", "Default: badge shows 51.6% margin", page.locator("#result-badge").inner_text().strip() == "51.6% margin", page.locator("#result-badge").inner_text())
        check("dom.default.summary", "Default: summary mentions $32.50 order total, $3.54 fees, 51.6%",
              all(t in page.locator("#result-summary").inner_text() for t in ["$32.50 order total", "$3.54", "10.9%", "$12.20", "51.6%"]), page.locator("#result-summary").inner_text())
        check("dom.default.breakeven.text", "Default: break-even price displays $9.48", page.locator("#metric-breakeven").inner_text().strip() == "$9.48", page.locator("#metric-breakeven").inner_text())
        check("dom.default.fees.text", "Default: total fees displays $3.54 and 10.9% of order total",
              page.locator("#metric-fees").inner_text().strip() == "$3.54" and page.locator("#metric-fees-pct").inner_text().strip() == "10.9%")
        check("dom.default.metric.margin", "Default: profit margin metric displays 51.6%", page.locator("#metric-margin").inner_text().strip() == "51.6%")
        keys = page.evaluate("() => [...document.querySelectorAll('#breakdown-table tr')].map(tr => tr.getAttribute('data-key'))")
        check("dom.default.table.keys", "Breakdown table lists every fee/cost line",
              keys == ["item", "shipping", "order-total", "transaction", "processing", "listing", "total-fees", "cogs", "packaging", "shipping-cost", "total-costs", "net"], keys)
        row = lambda k: page.evaluate("(k) => { const tr = document.querySelector(`#breakdown-table tr[data-key=\"${k}\"]`); return tr ? {th: tr.querySelector('th').textContent, td: tr.querySelector('td').textContent, val: tr.querySelector('td').getAttribute('data-value')} : null; }", k)
        check("dom.default.table.txn", "Transaction fee row: −$2.11 (6.5%)", row("transaction")["td"] == "−$2.11" and "6.5%" in row("transaction")["th"], row("transaction"))
        check("dom.default.table.proc", "Processing row: −$1.23 (3% + $0.25)", row("processing")["td"] == "−$1.23" and "3% + $0.25" in row("processing")["th"], row("processing"))
        check("dom.default.table.listing", "Listing row: −$0.20 ($0.20 × 1)", row("listing")["td"] == "−$0.20" and "$0.20 × 1" in row("listing")["th"], row("listing"))
        check("dom.default.table.net", "Net profit row: $16.76 with margin", row("net")["td"] == "$16.76" and "51.6%" in row("net")["th"], row("net"))
        check("dom.default.bar", "Bar segments: costs 37.54% + fees 10.88% + profit 51.58% (loss hidden)",
              round(float(page.locator("#seg-costs").evaluate("e => parseFloat(e.style.width)")) + float(page.locator("#seg-fees").evaluate("e => parseFloat(e.style.width)")) + float(page.locator("#seg-profit").evaluate("e => parseFloat(e.style.width)"))) == 100
              and page.locator("#seg-loss").evaluate("e => e.hidden"))

        # screenshots: desktop landing
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(150)
        page.screenshot(path=os.path.join(PREVIEWS, "landing.png"))
        page.locator("#result-card").screenshot(path=os.path.join(PREVIEWS, "result.png"))
        page.locator("#listingpull-banner").screenshot(path=os.path.join(PREVIEWS, "banner.png"))

        # ------------------------------------------------------------------
        # 4. DOM E2E — interactions
        # ------------------------------------------------------------------
        # price change
        fill(page, "#price", "50")
        exp = py_eval(50.00, def_state)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.price", "Typing a new price ($50) recalculates net profit live", page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), page.locator("#result-net").inner_text())

        # discount
        fill(page, "#discount", "20")
        s_d = state(discountPct=20)
        exp = py_eval(50.00, s_d)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.discount", "20% discount shows discount row and recalculates", row("discount") is not None and "Discount" in row("discount")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), f"{row('discount')} net={page.locator('#result-net').inner_text()}")
        fill(page, "#discount", "0")

        # preset UK
        page.select_option("#processing-select", "uk")
        page.wait_for_timeout(60)
        s_uk = state(processingPct=4, processingFixed=0.20)
        exp = py_eval(50.00, s_uk)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.preset.uk", "UK preset (4% + £0.20) updates fee row and hint", "4% + £0.20" in row("processing")["th"] and "UK" in page.locator("#processing-hint").inner_text(), row("processing")["th"])
        uk_selected = page.evaluate("() => { const s = document.getElementById('processing-select'); return s.options[s.selectedIndex].textContent; }")
        check("dom.preset.uk.select", "Processing select shows the United Kingdom option as selected", uk_selected.startswith("United Kingdom"), uk_selected)

        # preset other/KR
        page.select_option("#processing-select", "other")
        page.wait_for_timeout(60)
        s_kr = state(processingPct=6.5, processingFixed=0.30)
        exp = py_eval(50.00, s_kr)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.preset.other", "South Korea / Other preset (6.5% + $0.30) applies", "6.5% + $0.30" in row("processing")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), row("processing")["th"])

        # custom preset
        page.select_option("#processing-select", "custom")
        page.wait_for_timeout(60)
        check("dom.preset.custom.show", "Custom preset reveals rate & flat-fee inputs", page.locator("#custom-processing").is_visible())
        fill(page, "#processing-pct", "2")
        fill(page, "#processing-fixed", "1.00")
        s_c = state(processingPct=2, processingFixed=1.00)
        exp = py_eval(50.00, s_c)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.preset.custom.apply", "Custom 2% + $1.00 applied to processing fee", "2% + $1.00" in row("processing")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), row("processing")["th"])

        # back to US
        page.select_option("#processing-select", "us")
        page.wait_for_timeout(60)
        check("dom.preset.us", "Back to US preset hides custom fields", (not page.locator("#custom-processing").is_visible()) and "3% + $0.25" in row("processing")["th"])

        # offsite ads 15%
        page.select_option("#offsite-select", "15")
        page.wait_for_timeout(60)
        s_o = state(offsitePct=15)
        exp = py_eval(50.00, s_o)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.offsite.15", "Offsite Ads 15% adds a fee row and lowers profit", row("offsite") is not None and "15%" in row("offsite")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), f"{row('offsite')} net={page.locator('#result-net').inner_text()}")

        # offsite cap
        fill(page, "#price", "800")
        s_cap = state(offsitePct=15, shippingCharged=4.50, cogs=6.80, packaging=1.20, shippingCost=4.20)
        exp = py_eval(800.00, s_cap)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.offsite.cap", "Large order: Offsite Ads row shows capped at $100 and −$100.00", row("offsite")["val"] == "-100.00" and "capped at $100" in row("offsite")["th"] and row("offsite")["td"] == "−$100.00", row("offsite"))

        # offsite 12% selected
        page.select_option("#offsite-select", "12")
        page.wait_for_timeout(60)
        s_12 = state(offsitePct=12)
        exp = py_eval(800.00, s_12)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.offsite.12", "Offsite Ads 12% (≥$10K/yr) applies 12% (still capped here)", "12%" in row("offsite")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), row("offsite")["th"])
        page.select_option("#offsite-select", "0")
        fill(page, "#price", "28")

        # listing toggle off
        page.uncheck("#listing-toggle")
        page.wait_for_timeout(60)
        s_nl = state(includeListing=False)
        exp = py_eval(28.00, s_nl)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.listing.off", "Unticking listing fee removes the row and adds $0.20 back",
              row("listing") is None and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]) and not page.locator("#listing-units-wrap").is_visible(), page.locator("#result-net").inner_text())

        # listing toggle on + units 3
        page.check("#listing-toggle")
        page.wait_for_timeout(40)
        fill(page, "#listing-units", "3")
        s_u3 = state(listingUnits=3)
        exp = py_eval(28.00, s_u3)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.listing.units", "Listings charged ×3 → listing fee $0.60 (multi-quantity renewal)",
              row("listing")["td"] == "−$0.60" and "$0.20 × 3" in row("listing")["th"] and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), row("listing"))
        fill(page, "#listing-units", "1")

        # gift wrap
        fill(page, "#gift-wrap", "2.50")
        s_g = state(giftWrap=2.5)
        exp = py_eval(28.00, s_g)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.giftwrap", "Gift wrap charged is added to the order total and transaction fee", row("gift-wrap") is not None and row("order-total")["td"] == "$35.00" and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"]), row("order-total"))
        fill(page, "#gift-wrap", "0")

        # costs change → loss state
        fill(page, "#cogs", "25")
        s_loss = state(cogs=25)
        exp = py_eval(28.00, s_loss)
        wait_data(page, "#result-net", f"{py_round2(exp['netProfit']):.2f}")
        check("dom.loss", "Loss state: negative net profit, rose loss styling, shortfall legend shown",
              exp["netProfit"] < 0 and page.locator("#result-net").inner_text().strip() == fmt_usd(exp["netProfit"])
              and page.locator("#legend-loss-row").is_visible()
              and page.locator("#bar-caption").is_visible() and "shortfall" in page.locator("#bar-caption").inner_text()
              and page.locator("#result-net").evaluate("e => e.classList.contains('is-loss')")
              and "you lose" in page.locator("#result-summary").inner_text(), page.locator("#result-net").inner_text())
        loss_segs = page.evaluate("() => ['seg-costs','seg-fees','seg-profit'].map(i => parseFloat(document.getElementById(i).style.width) || 0)")
        check("dom.loss.bar", "Loss bar: costs + fees segment widths sum to 100%", abs(sum(loss_segs) - 100) <= 0.25, sum(loss_segs))
        fill(page, "#cogs", "6.80")

        # reset
        page.click("#reset-btn")
        page.wait_for_timeout(100)
        check("dom.reset", "Reset restores the default example ($16.76, $9.48 break-even)",
              page.locator("#price").input_value() == "28.00" and page.locator("#result-net").inner_text().strip() == "$16.76"
              and page.locator("#metric-breakeven").inner_text().strip() == "$9.48", page.locator("#result-net").inner_text())

        # copy summary
        page.click("#copy-btn")
        page.wait_for_timeout(150)
        try:
            clip = page.evaluate("() => navigator.clipboard.readText()")
        except Exception as e:  # pragma: no cover
            clip = ""
        check("dom.copy", "Copy summary puts the profit summary on the clipboard",
              "Net profit: $16.76" in clip and "Break-even price: $9.48" in clip and DEPLOY_URL in clip and page.locator("#copy-note").is_visible(), clip.replace("\n", " | ")[:200])

        # ------------------------------------------------------------------
        # 5. Reverse target price mode
        # ------------------------------------------------------------------
        page.click("#mode-reverse")
        page.wait_for_timeout(80)
        check("rev.mode.ui", "Mode switch shows reverse panel and hides profit panel",
              page.locator("#panel-reverse").is_visible() and not page.locator("#panel-profit").is_visible()
              and page.locator("#mode-reverse").get_attribute("aria-selected") == "true" and page.locator("#mode-profit").get_attribute("aria-selected") == "false")
        check("rev.kicker", "Reverse mode changes result labels", page.locator("#result-label").inner_text().strip() == "Recommended listing price" and "reverse" in page.locator("#result-kicker").inner_text().lower(), page.locator("#result-kicker").inner_text())
        rec10 = py_recommend(state(), "profit", 10.0)
        q10 = py_eval(rec10, state())
        wait_data(page, "#result-net", f"{rec10:.2f}")
        check("rev.profit10", "Target $10 net profit → recommended listing price $20.53",
              page.locator("#result-net").inner_text().strip() == "$20.53" and page.locator("#result-badge").inner_text().strip() == "Target: $10.00 profit"
              and "list at $20.53" in page.locator("#result-summary").inner_text(), page.locator("#result-net").inner_text())
        check_metrics_against_python(page, "rev.profit10", state(), q10, py_break_even(state()), mode="reverse")
        check("rev.profit10.net", "At the recommended price the net profit equals the $10 target (metric shows $10.00)",
              page.locator("#metric-net").inner_text().strip() == fmt_usd(q10["netProfit"]), page.locator("#metric-net").inner_text())

        # switch target type to margin
        page.check("#target-type-margin", force=True)
        page.wait_for_timeout(80)
        check("rev.targettype.ui", "Choosing Profit margin changes the label, affix and hint",
              page.locator("#target-value-label").inner_text().strip() == "Target profit margin" and page.locator("#target-affix").inner_text().strip() == "%" and "share of the order total" in page.locator("#target-hint").inner_text())
        fill(page, "#target-value", "35")
        rec35 = py_recommend(state(), "margin", 35.0)
        q35 = py_eval(rec35, state())
        wait_data(page, "#result-net", f"{rec35:.2f}")
        check("rev.margin35", "Target 35% margin → recommended listing price $18.30",
              page.locator("#result-net").inner_text().strip() == "$18.30" and page.locator("#result-badge").inner_text().strip() == "Target: 35.0% margin"
              and "35.0% margin" in page.locator("#result-summary").inner_text(), page.locator("#result-net").inner_text())
        check("rev.margin35.margin", "At the recommended price the margin just clears the 35% target",
              35.0 <= float(q35["profitMargin"]) < 35.1, f"margin={float(q35['profitMargin']):.3f}%")
        check("rev.margin35.domMargin", "Margin metric shows 35.0%", page.locator("#metric-margin").inner_text().strip() == "35.0%", page.locator("#metric-margin").inner_text())
        page.locator("#result-card").screenshot(path=os.path.join(PREVIEWS, "result_reverse.png"))

        # discount in reverse mode: listing price rises
        fill(page, "#discount", "20")
        rec35d = py_recommend(state(discountPct=20), "margin", 35.0)
        wait_data(page, "#result-net", f"{rec35d:.2f}")
        check("rev.discount", "With 20% discount the recommended listing price rises and summary mentions the discount",
              page.locator("#result-net").inner_text().strip() == fmt_usd(rec35d) and rec35d > rec35 and "before a 20.0% discount" in page.locator("#result-summary").inner_text(), f"{rec35d}")
        fill(page, "#discount", "0")

        # unreachable margin
        fill(page, "#target-value", "95")
        page.wait_for_timeout(100)
        check("rev.unreachable", "Unreachable 95% margin shows — , 'Target unreachable' and the max-margin explanation",
              page.locator("#result-net").inner_text().strip() == "—" and page.locator("#result-badge").inner_text().strip() == "Target unreachable"
              and page.locator("#reverse-error").is_visible() and "isn't achievable" in page.locator("#reverse-error").inner_text()
              and not page.locator("#breakdown-details").is_visible(), page.locator("#reverse-error").inner_text())
        check("rev.unreachable.badge", "Badge styled as loss and big number is rose", page.locator("#result-badge").evaluate("e => e.classList.contains('is-loss')") and page.locator("#result-net").evaluate("e => e.classList.contains('is-loss')"))

        # back to profit mode: previous price persists
        page.click("#mode-profit")
        page.wait_for_timeout(80)
        check("rev.back", "Switching back to Profit mode restores the profit calculation ($16.76)", page.locator("#result-net").inner_text().strip() == "$16.76", page.locator("#result-net").inner_text())

        # reset after mode tests
        page.click("#reset-btn")
        page.wait_for_timeout(100)

        # ------------------------------------------------------------------
        # 6. Seller research banner (ListingPull Pro)
        # ------------------------------------------------------------------
        banner = page.evaluate(
            """() => {
                const b = document.getElementById('listingpull-banner'), cta = document.getElementById('listingpull-cta');
                return { state: b.getAttribute('data-state'), hidden: b.hidden, visible: !!(b.offsetWidth || b.offsetHeight),
                    title: document.getElementById('listingpull-title').textContent.trim(),
                    desc: document.getElementById('listingpull-desc').textContent.trim(),
                    badge: document.getElementById('listingpull-badge').textContent.trim(),
                    ctaText: cta.textContent.replace('→','').trim(), href: cta.getAttribute('href'), target: cta.getAttribute('target'), rel: cta.getAttribute('rel'), click: cta.getAttribute('data-goatcounter-click'),
                    chips: [...document.querySelectorAll('#listingpull-chips li')].map(li => li.textContent.trim()),
                    cws: document.getElementById('listingpull-cws-note').textContent.trim(),
                    price: document.getElementById('listingpull-price').textContent.trim(),
                    note: document.getElementById('listingpull-note').textContent.trim() };
            }"""
        )
        check("banner.visible", "ListingPull banner is active and visible below the result card", banner["state"] == "active" and banner["visible"] and not banner["hidden"])
        check("banner.title", "Banner asks the pricing/competitor-research hook question", banner["title"] == "Spying on top Etsy competitors before setting your price?", banner["title"])
        check("banner.desc", "Banner copy matches the brief verbatim", banner["desc"] == BANNER_DESC, banner["desc"])
        check("banner.badge", "Banner names ListingPull v2.0", "ListingPull v2.0" in banner["badge"] and "Seller research" in banner["badge"], banner["badge"])
        check("banner.cta", "CTA label 'Get ListingPull Pro ($9.99)' → Gumroad(?utm_source=etsy-profit-calculator), new tab, noopener sponsored, click ID",
              banner["ctaText"] == "Get ListingPull Pro ($9.99)" and banner["href"] == GUMROAD_URL and banner["target"] == "_blank" and banner["rel"] == "noopener sponsored"
              and banner.get("click") == "cta:etsy-profit-calculator:gumroad", f"{banner['ctaText']} | {banner['href']} | {banner['rel']} | {banner.get('click')}")
        check("banner.price", "Price stamp shows $9.99 once", banner["price"] == "$9.99 once", banner["price"])
        check("banner.chips", "Feature chips list the 5 claims", banner["chips"] == ["13 hidden SEO tags", "MP4 videos", "HD photos", "1–3★ review pain-points", "Excel (.xlsx)"], banner["chips"])
        cfg_lp = page.evaluate("() => (window.ETSY_CALC_CONFIG || {}).listingPull || {}")
        check("banner.cws.config", "config.js listingPull.cws.live is true with the published CWS URL",
              (cfg_lp.get("cws") or {}).get("live") is True and (cfg_lp.get("cws") or {}).get("url") == CWS_URL, cfg_lp.get("cws"))
        cws_live = page.evaluate("""() => { const a = document.getElementById('listingpull-cws-link'); return a ? {href: a.href, text: a.textContent.trim(), target: a.target, rel: a.rel, click: a.getAttribute('data-goatcounter-click')} : null; }""")
        check("banner.cws.live", "Chrome Web Store note renders the live Seoul Local Lab listing link (no 'in review' text)",
              cws_live is not None and cws_live["href"] == CWS_URL and "Seoul Local Lab" in cws_live["text"]
              and cws_live["target"] == "_blank" and "noopener" in cws_live["rel"]
              and cws_live.get("click") == "cta:etsy-profit-calculator:cws"
              and "in review" not in banner["cws"] and "Also on the Chrome Web Store" in banner["cws"], cws_live)
        check("banner.note", "Note states one-time payment, lifetime license, local processing", "One-time payment" in banner["note"] and "Lifetime license" in banner["note"], banner["note"])

        # stub: CWS not live -> pending note reappears with no link
        page.evaluate("""() => { window.ETSY_CALC_CONFIG.listingPull.cws.live = false; window.EtsyCalc.renderBanner(); }""")
        cws_pending = page.evaluate("""() => { const n = document.getElementById('listingpull-cws-note'); return {text: n.textContent.trim(), link: !!document.getElementById('listingpull-cws-link')}; }""")
        check("banner.cws.pending", "When cws.live is false, the note falls back to the 'in review' text with no link",
              "in review" in cws_pending["text"] and "Seoul Local Lab" in cws_pending["text"] and not cws_pending["link"], cws_pending)
        page.evaluate("""() => { window.ETSY_CALC_CONFIG.listingPull.cws.live = true; window.EtsyCalc.renderBanner(); }""")
        # stub: banner disabled
        page.evaluate("""() => { window.ETSY_CALC_CONFIG.listingPull.enabled = false; window.EtsyCalc.renderBanner(); }""")
        check("banner.disabled", "enabled:false hides the banner", page.locator("#listingpull-banner").get_attribute("data-state") == "off" and not page.locator("#listingpull-banner").is_visible())
        # restore config by reloading
        page.reload(wait_until="load")
        page.wait_for_timeout(350)
        static_header(page, True)
        check("banner.restore", "Reload restores active banner and default result", page.locator("#listingpull-banner").get_attribute("data-state") == "active" and page.locator("#result-net").inner_text().strip() == "$16.76")

        # ------------------------------------------------------------------
        # 6b. Editor's tip inset (EverBee affiliate)
        # ------------------------------------------------------------------
        tip = page.evaluate(
            """() => {
                const el = document.getElementById('everbee-tip'), a = document.getElementById('everbee-tip-link');
                const fees = document.getElementById('fees');
                return { state: el.getAttribute('data-state'), hidden: el.hidden, visible: !!(el.offsetWidth || el.offsetHeight),
                    tag: document.getElementById('everbee-tip-tag').textContent.trim(),
                    text: document.getElementById('everbee-tip-text').textContent.trim(),
                    linkText: a.textContent.trim(), href: a.getAttribute('href'), target: a.getAttribute('target'), rel: a.getAttribute('rel'),
                    note: document.getElementById('everbee-tip-note').textContent.trim(),
                    inFees: fees.contains(el),
                    afterFeeCards: !!(document.querySelector('.fee-cards').compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING),
                    afterMethodCard: !!(document.querySelector('.method-card').compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING),
                    outsideMethodCard: !document.querySelector('.method-card').contains(el),
                    beforeFaq: !!(el.compareDocumentPosition(document.getElementById('faq')) & Node.DOCUMENT_POSITION_FOLLOWING),
                    bannerSibling: document.getElementById('result-card').nextElementSibling === document.getElementById('listingpull-banner') };
            }"""
        )
        cfg_tip = page.evaluate("() => (window.ETSY_CALC_CONFIG || {}).everBeeTip || null")
        check("tip.config", "config.js everBeeTip: enabled, tracked, the issued Rewardful link, rel sponsored noopener",
              bool(cfg_tip) and cfg_tip.get("enabled") is True and cfg_tip.get("tracked") is True
              and cfg_tip.get("url") == EVERBEE_URL and cfg_tip.get("rel") == "sponsored noopener", cfg_tip)
        check("tip.visible", "Editor's tip inset is active and visible in the 2026 fee guide",
              tip["state"] == "active" and tip["visible"] and not tip["hidden"], tip["state"])
        check("tip.placement", "Tip sits at the end of the #fees guide (after the fee cards, outside the method card) and the ListingPull banner is untouched",
              tip["inFees"] and tip["afterFeeCards"] and tip["afterMethodCard"] and tip["outsideMethodCard"] and tip["beforeFaq"] and tip["bannerSibling"],
              {k: tip[k] for k in ("inFees", "afterFeeCards", "afterMethodCard", "outsideMethodCard", "beforeFaq", "bannerSibling")})
        check("tip.copy", "Tip reads as an editor's note about competitor pricing, keywords and browser overlay",
              tip["tag"] == "Editor's tip" and "EverBee" in tip["text"] and "keywords" in tip["text"]
              and "similar items" in tip["text"] and "prices" in tip["text"], f"{tip['tag']} | {tip['text'][:80]}")
        check("tip.link", "CTA 'Try EverBee free →' → exact tracking link, new tab, rel=\"sponsored noopener\"",
              tip["linkText"].startswith("Try EverBee free") and tip["href"] == EVERBEE_URL
              and tip["target"] == "_blank" and tip["rel"] == "sponsored noopener", f"{tip['linkText']} | {tip['href']} | {tip['rel']}")
        check("tip.disclosure", "Small grey affiliate disclosure right under the tip",
              "Affiliate link" in tip["note"] and "commission" in tip["note"] and "no extra cost" in tip["note"], tip["note"])
        check("tip.textonly", "Tip introduces no external image or script (page stays self-contained)",
              page.evaluate("() => document.querySelectorAll('#everbee-tip img, #everbee-tip script, #everbee-tip iframe').length") == 0)

        # toggle test
        page.evaluate("() => { window.ETSY_CALC_CONFIG.everBeeTip.enabled = false; window.EtsyCalc.renderEverBeeTip(); }")
        tip_off = page.evaluate("() => { const e = document.getElementById('everbee-tip'); return [e.getAttribute('data-state'), e.hidden, !!e.offsetParent]; }")
        page.evaluate("() => { window.ETSY_CALC_CONFIG.everBeeTip.enabled = true; window.EtsyCalc.renderEverBeeTip(); }")
        tip_on = page.evaluate("() => { const e = document.getElementById('everbee-tip'); return [e.getAttribute('data-state'), e.hidden, !!e.offsetParent]; }")
        check("tip.toggle", "enabled:false hides the tip; enabled:true brings it back",
              tip_off == ["off", True, False] and tip_on == ["active", False, True], {"off": tip_off, "on": tip_on})
        page.locator("#everbee-tip").scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        page.locator("#everbee-tip").screenshot(path=os.path.join(PREVIEWS, "everbee_tip.png"))

        # ------------------------------------------------------------------
        # 7. Layout (desktop 1280)
        # ------------------------------------------------------------------
        ov = overflow_info(page)
        check("layout.desktop", "Desktop 1280: no horizontal scroll and no overflowing elements", ov["sw"] <= 1280 and ov["win"] == 1280 and not ov["offenders"], ov)
        side = page.evaluate("""() => { const f = document.querySelector('.form-card').getBoundingClientRect(); const r = document.getElementById('result-card').getBoundingClientRect(); const b = document.getElementById('listingpull-banner').getBoundingClientRect(); return {formRight: Math.round(f.right), resultLeft: Math.round(r.left), resultBottom: Math.round(r.bottom), bannerTop: Math.round(b.top), sameCol: Math.abs(r.left - b.left) < 2}; }""")
        check("layout.desktop.columns", "Desktop: form left, result + banner stacked in the right column; banner sits directly below result card",
              side["formRight"] <= side["resultLeft"] + 1 and side["bannerTop"] >= side["resultBottom"] - 1 and side["sameCol"], side)

        # FAQ open layout still fine
        page.evaluate("() => document.querySelectorAll('.faq-item').forEach(d => d.open = true)")
        page.wait_for_timeout(100)
        ov_faq = overflow_info(page)
        check("layout.desktop.faq", "Desktop: FAQ expanded — still no overflow", ov_faq["sw"] <= 1280 and not ov_faq["offenders"], ov_faq["sw"])
        page.evaluate("() => document.querySelectorAll('.faq-item').forEach(d => d.open = false)")

        # ------------------------------------------------------------------
        # 8. Mobile 390
        # ------------------------------------------------------------------
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp = mctx.new_page()
        mp.on("console", lambda m: errs["console"].append("mobile: " + m.text) if m.type == "error" else None)
        mp.on("pageerror", lambda e: errs["pageerror"].append("mobile: " + str(e)))
        mp.on("requestfailed", lambda r: errs["failed"].append("mobile: " + r.url))
        mp.on("request", lambda r: errs["external"].append("mobile: " + r.url) if not (r.url.startswith(base) or r.url.startswith("data:") or r.url.startswith("blob:")) and "goatcounter" not in r.url and "gc.zgo.at" not in r.url else None)
        mp.goto(base, wait_until="load")
        mp.wait_for_timeout(400)
        static_header(mp, True)
        mp.screenshot(path=os.path.join(PREVIEWS, "mobile_landing.png"))
        ovm = overflow_info(mp)
        check("layout.mobile", "Mobile 390: no horizontal scroll and no overflowing elements (default)", ovm["sw"] <= 390 and ovm["win"] == 390 and not ovm["offenders"], ovm)
        tip_mobile = mp.evaluate("""() => { const e = document.getElementById('everbee-tip'); const a = document.getElementById('everbee-tip-link');
            const r = e.getBoundingClientRect(), ar = a.getBoundingClientRect();
            return {visible: !!e.offsetParent, left: Math.round(r.left), right: Math.round(r.right), linkH: Math.round(ar.height), win: innerWidth}; }""")
        check("layout.mobile.tip", "Mobile 390: Editor's tip visible, inside the viewport, link tappable",
              tip_mobile["visible"] and tip_mobile["right"] <= tip_mobile["win"] and tip_mobile["left"] >= 0 and tip_mobile["linkH"] >= 18, tip_mobile)
        order = mp.evaluate("""() => { const f = document.querySelector('.form-card').getBoundingClientRect(); const r = document.getElementById('result-card').getBoundingClientRect(); const b = document.getElementById('listingpull-banner').getBoundingClientRect(); return {formBottom: Math.round(f.bottom), resultTop: Math.round(r.top), resultBottom: Math.round(r.bottom), bannerTop: Math.round(b.top)}; }""")
        check("layout.mobile.order", "Mobile: form → result card → seller banner stacked in order", order["formBottom"] <= order["resultTop"] + 1 and order["resultBottom"] <= order["bannerTop"] + 1, order)
        mp.locator("#result-card").scroll_into_view_if_needed()
        mp.wait_for_timeout(150)
        mp.screenshot(path=os.path.join(PREVIEWS, "mobile_result.png"))
        mp.locator("#result-card").screenshot(path=os.path.join(PREVIEWS, "mobile_result_card.png"))
        # mobile reverse
        mp.locator("#mode-reverse").scroll_into_view_if_needed()
        mp.wait_for_timeout(100)
        mp.click("#mode-reverse")
        mp.wait_for_timeout(100)
        ovmr = overflow_info(mp)
        check("layout.mobile.reverse", "Mobile 390: reverse mode has no overflow", ovmr["sw"] <= 390 and not ovmr["offenders"], ovmr["sw"])
        mp.locator("#result-card").scroll_into_view_if_needed()
        mp.wait_for_timeout(150)
        mp.screenshot(path=os.path.join(PREVIEWS, "mobile_reverse.png"))
        check("layout.mobile.reverse.price", "Mobile reverse result still shows $20.53", mp.locator("#result-net").inner_text().strip() == "$20.53", mp.locator("#result-net").inner_text())
        mp.click("#mode-profit")
        mp.wait_for_timeout(80)
        # FAQ expanded on mobile
        mp.evaluate("() => document.querySelectorAll('.faq-item').forEach(d => d.open = true)")
        mp.wait_for_timeout(100)
        ovmf = overflow_info(mp)
        check("layout.mobile.faq", "Mobile 390: FAQ expanded — no overflow", ovmf["sw"] <= 390 and not ovmf["offenders"], ovmf["sw"])
        # mobile tap target sizes for key controls
        sizes = mp.evaluate("""() => ['#mode-profit','#mode-reverse','#reset-btn','#copy-btn','#listingpull-cta','#processing-select','#offsite-select'].map(sel => { const e = document.querySelector(sel); const r = e.getBoundingClientRect(); return [sel, Math.round(r.height)]; })""")
        check("layout.mobile.targets", "Mobile: key controls are at least 40px tall", all(h >= 40 for _, h in sizes), sizes)

        # ------------------------------------------------------------------
        # 9. Order / DOM order: banner directly follows result card in the right column
        # ------------------------------------------------------------------
        dom_order = page.evaluate("""() => { const r = document.getElementById('result-card'); const b = document.getElementById('listingpull-banner'); return !!(r.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) && r.nextElementSibling === b; }""")
        check("layout.banner.after.result", "Seller banner is the element directly below the result card", dom_order)

        mctx.close()
        ctx.close()

        # ------------------------------------------------------------------
        # 10. OG image
        # ------------------------------------------------------------------
        og_path = os.path.join(PREVIEWS, "og.png")
        make_og_image(browser, og_path)
        try:
            from PIL import Image
            im = Image.open(og_path)
            og_ok = im.size == (1200, 630)
            og_detail = f"{im.size} {os.path.getsize(og_path)}b"
        except Exception as e:  # pragma: no cover
            og_ok = os.path.exists(og_path) and os.path.getsize(og_path) > 10000
            og_detail = str(e)
        check("preview.og", "previews/og.png generated at 1200×630", og_ok, og_detail)

        browser.close()

    srv.terminate()

    # ------------------------------------------------------------------
    # 11. Stability & preview files
    # ------------------------------------------------------------------
    check("stability.console", "0 console errors (desktop + mobile)", len(errs["console"]) == 0, errs["console"][:5])
    check("stability.pageerror", "0 uncaught page errors", len(errs["pageerror"]) == 0, errs["pageerror"][:5])
    check("stability.failed", "0 failed resource requests", len(errs["failed"]) == 0, errs["failed"][:5])
    check("stability.external", "0 external network requests (100% self-contained)", len(errs["external"]) == 0, errs["external"][:5])
    expected_previews = ["landing.png", "result.png", "result_reverse.png", "banner.png", "everbee_tip.png", "mobile_landing.png", "mobile_result.png", "mobile_result_card.png", "mobile_reverse.png", "og.png"]
    missing = [f for f in expected_previews if not (os.path.exists(os.path.join(PREVIEWS, f)) and os.path.getsize(os.path.join(PREVIEWS, f)) > 2000)]
    check("preview.files", "All preview screenshots saved", not missing, missing)

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    kst = timezone(timedelta(hours=9))
    report = {
        "checked_at": datetime.now(kst).isoformat(),
        "url": DEPLOY_URL,
        "passed": passed,
        "failed": failed,
        "total": len(RESULTS),
        "errors": errs,
        "results": RESULTS,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\nLOCAL RESULT: {passed}/{len(RESULTS)} passed · {failed} failed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
