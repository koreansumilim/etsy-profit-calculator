# Etsy Fee, Profit & Reverse-Pricing Calculator — "Maker's Ledger"

Free English web tool for Etsy sellers: exact 2026 Etsy fees, true net profit, profit margin, break-even listing price, and reverse target pricing (work backwards from a desired net profit or margin).
100% static HTML/CSS/JS — no build step, no server, no external requests, no tracking.

- **Live:** https://koreansumilim.github.io/etsy-profit-calculator/ (GitHub Pages · `main` / root)
- **Repo:** `koreansumilim/etsy-profit-calculator` (Public)
- **Fee rates checked:** 2026-12-20 against Etsy's official Help Center / Payments Policy
- **Monetization slots:** `ListingPull Pro` ($9.99) seller-research banner directly below the result card → https://standby76.gumroad.com/l/listingpull-pro · **plus a one-line "Editor's tip" inset at the end of the 2026 fee guide** → EverBee affiliate (Friends of EverBee, `https://www.everbee.io/?via=sumi`, 30% recurring for 12 months, joined 2026-12-22)
- **Status (2026-12-22):** local Playwright suite 128/128 passed · EverBee tip added and redeployed · Google Search Console property verified (HTML tag), sitemap submitted, indexing requested (2026-12-20)

---

## 1. What it does

| Area | Detail |
|---|---|
| **Mode 1 — Profit & margin** | Enter selling price → net profit ($), profit margin (%), total Etsy fees ($ & % of order total), break-even listing price, itemized fee table |
| **Mode 2 — Reverse target price** | Enter a target net profit ($) or target margin (%) → recommended listing price (before discount); tells you the maximum achievable margin when the target is unreachable |
| **Etsy fees modelled** | $0.20 listing fee (toggle + "listings charged" for multi-quantity auto-renew sold) · 6.5% transaction fee on order total · Etsy Payments processing fee by shop bank country (US, UK, CA, EU, AU, JP, KR/Other, Custom) · Offsite Ads 0% / 15% / 12% with the $100-per-order cap |
| **Costs** | Product cost (COGS), packaging, actual shipping label, discount %, shipping charged to buyer, gift wrap charged |
| **Visual breakdown bar** | Stacked bar: product + packaging + shipping (pale sage) · Etsy fees (terracotta) · net profit (deep sage); loss state switches to a shortfall caption |
| **Extras** | Reset to example · Copy summary (clipboard) · live recalculation on every keystroke · keyboard-accessible mode tabs |
| **Seller research banner** | `ListingPull Pro` ($9.99, Gumroad) — exact brief copy, CTA `Get ListingPull Pro ($9.99)`, 5 feature chips, Chrome Web Store (Seoul Local Lab) pending note that flips into a link when `config.js` → `listingPull.cws.live = true` |
| **Editor's tip inset** | One small line at the end of the `#fees` guide: "Wondering what top Etsy shops charge for similar items? EverBee shows real prices, sales estimates and keywords in your browser." + `Try EverBee free →` (`rel="sponsored noopener"`) with an 11px grey "Affiliate link · we may earn a commission at no extra cost to you." caption. Text-only — no external image or script. `config.js` → `everBeeTip.enabled = false` hides it |
| **SEO** | `<title>`, meta description/keywords, canonical, OpenGraph (1200×630 `previews/og.png`), Twitter card, JSON-LD `FAQPage` (10 Q&A matching the on-page FAQ) + `WebApplication`, `google-site-verification` meta tag, `robots.txt`, `sitemap.xml`, `.nojekyll` |
| **Design** | Warm editorial Etsy-seller look: cream `#FAF7F2`, terracotta `#C85A32`, sage `#3D6B5E`, serif display + sans body, mobile-first (390px → 1280px) |

### The math

```
orderTotal     = price × (1 − discount%) + shippingCharged + giftWrap
transactionFee = 6.5% × orderTotal
processingFee  = processingPct% × orderTotal + processingFixed
offsiteFee     = min(offsitePct% × orderTotal, $100)
listingFee     = includeListing ? $0.20 × listingsCharged : 0
totalFees      = transactionFee + processingFee + offsiteFee + listingFee
costsTotal     = cogs + packaging + shippingCost
netProfit      = orderTotal − totalFees − costsTotal
profitMargin   = netProfit ÷ orderTotal × 100
breakEvenPrice = smallest listing price with netProfit ≥ 0  (bisection, rounded up to the cent)
reversePrice   = smallest listing price with netProfit ≥ target (or netProfit/orderTotal ≥ targetMargin%)
```

Rounding: money is rounded half-up to cents for display and `data-value` attributes; internal calculations keep full precision. The break-even and reverse prices are solved numerically because the Offsite Ads $100 cap makes the fee function piecewise linear.

### Assumptions (shown on the page)

- Sales tax collected and remitted by Etsy is treated as a pass-through and excluded from revenue and fees (Etsy's processing fee can be charged on the tax-inclusive amount).
- Regulatory operating fees (UK, Canada, etc.) and VAT on Etsy's own fees are not included — use the Custom processing preset to add them.
- Local-currency flat processing fees (UK £0.20, CA C$0.25, EU €0.30, AU A$0.25) are applied at face value in USD; a single USD display currency is used.
- "Profit margin" and "fees %" are relative to the **order total** (discounted item price + shipping charged + gift wrap).

### 2026 fee reference used (checked 2026-12-20)

- Listing fee: **$0.20** per listing (4-month duration; $0.20 on auto-renew and per extra quantity sold)
- Transaction fee: **6.5%** of the order total (item price + shipping + gift wrap)
- Etsy Payments processing (by bank-account country): US **3% + $0.25** · UK **4% + £0.20** · Canada **3% + C$0.25** (US/domestic) / 4% + C$0.25 (international) · most EU **4% + €0.30** · Australia **3% + A$0.25** domestic / 4% international · Japan **6% + $0.30** · South Korea **6.5% + $0.30** · Singapore 4.4% + S$0.35 · Hong Kong 4.4% + HK$2.00 · UAE 6.5% + $0.30 · New Zealand 3%/4% + NZ$0.30 · Switzerland 4% + CHF 0.50
- Offsite Ads: **15%** (< $10,000 in the past 365 days, optional) / **12%** (≥ $10,000, mandatory), capped at **$100 per order**
- Sources linked on the page: Etsy Help — Fees and Taxes for Selling on Etsy, Etsy Fee Basics, Payment Processing Fees, How Etsy's Offsite Ads Work

---

## 2. Files

```
projects/etsy-profit-calculator/
├── index.html          page markup, SEO meta, JSON-LD FAQPage + WebApplication, FAQ, guide, sources
├── styles.css          warm editorial theme, mobile-first responsive
├── app.js              fee engine (window.EtsyCalc) + UI, banner renderer, copy summary
├── config.js           siteUrl + ListingPull Pro banner + EverBee tip config (edit this to change them)
├── robots.txt          allow all + sitemap URL
├── sitemap.xml         deploy URL
├── .nojekyll           GitHub Pages as-is
├── README.md           this file
├── previews/           screenshots + og.png (1200×630)
└── tests/
    ├── verify.py       local HTTP server + Playwright full suite
    └── report.json     latest run result
```

### `config.js`

```js
window.ETSY_CALC_CONFIG = {
  siteUrl: 'https://koreansumilim.github.io/etsy-profit-calculator/',
  everBeeTip: {
    enabled: true,                 // false hides the tip
    tracked: true,                 // true → rel="sponsored noopener"
    url: 'https://www.everbee.io/?via=sumi',
    rel: 'sponsored noopener',
    text: 'Wondering what top Etsy shops charge for similar items? EverBee shows real prices, sales estimates and keywords in your browser.',
    linkLabel: 'Try EverBee free →',
    disclosure: 'Affiliate link · we may earn a commission at no extra cost to you.'
  },
  listingPull: {
    enabled: true,                 // false hides the banner
    url: 'https://standby76.gumroad.com/l/listingpull-pro',
    ctaLabel: 'Get ListingPull Pro ($9.99)',
    cws: { live: false, url: 'https://chromewebstore.google.com/detail/jgbldlbfefhgninaphkdkghalpfinbem', ... }
  }
};
```

When the Chrome Web Store approves ListingPull, set `listingPull.cws.live = true` and repush — the pending note turns into a link to the Seoul Local Lab listing.

---

## 3. Run & verify locally

```bash
cd projects/etsy-profit-calculator
python3 -m http.server 8000        # → http://127.0.0.1:8000/
python3 tests/verify.py            # → tests/report.json, previews/*.png
```

The suite covers 128 checks: static/SEO/structured data, independent Python Decimal cross-check of the fee engine (24 fee cases + 8 break-even states + 10 reverse-pricing cases + unreachable edge cases), DOM E2E for every control, reverse mode, reset & clipboard summary, the ListingPull banner (active/live-CWS/disabled stubs), the EverBee Editor's tip (config/placement/copy/link rel/disclosure/disabled toggle), desktop 1280 + mobile 390 overflow checks, and 0 console/page errors or external requests.

---

## 4. Deploy notes

1. Repo `koreansumilim/etsy-profit-calculator` (Public, Pages `main` / root) — pushed 2026-12-20 with a short-lived fine-grained PAT (deleted right after push; HTTP 401 confirmed; vault secret removed).
2. Root portal `koreansumilim/koreansumilim.github.io` updated: 11th card (wide) + `hasPart` JSON-LD + `sitemap.xml` (12 URLs) so Naver Search Advisor picks up the new URL via the root sitemap.
3. Google Search Console: URL-prefix property `https://koreansumilim.github.io/etsy-profit-calculator/` verified with the account HTML tag (`google-site-verification` already in `<head>`), `sitemap.xml` submitted, indexing requested.
