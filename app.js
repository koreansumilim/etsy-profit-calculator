/* ==========================================================================
   Maker's Ledger — Etsy Fee, Profit & Reverse-Pricing Calculator
   100% client-side. No network requests, no storage, no tracking.
   ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------ Fee rates (checked 2026-12-20) ---------- */
  var RATES = {
    transaction: 0.065,   // 6.5% of the order total (item + shipping + gift wrap)
    listing: 0.20,        // $0.20 per listing / auto-renew sold
    offsiteCap: 100       // Offsite Ads fee is capped at $100 per order
  };

  /* Etsy Payments processing fee by the country of the seller's bank account.
     Flat fees in local currency are applied at face value in USD (see hint). */
  var PRESETS = {
    us:     { label: 'United States — 3% + $0.25',                        pct: 3,   fixed: 0.25, short: '3% + $0.25' },
    uk:     { label: 'United Kingdom — 4% + £0.20',                        pct: 4,   fixed: 0.20, short: '4% + £0.20' },
    ca:     { label: 'Canada (US & domestic orders) — 3% + C$0.25',        pct: 3,   fixed: 0.25, short: '3% + C$0.25' },
    eu:     { label: 'European Union — 4% + €0.30',                        pct: 4,   fixed: 0.30, short: '4% + €0.30' },
    au:     { label: 'Australia (domestic orders) — 3% + A$0.25',          pct: 3,   fixed: 0.25, short: '3% + A$0.25' },
    jp:     { label: 'Japan — 6% + $0.30',                                 pct: 6,   fixed: 0.30, short: '6% + $0.30' },
    other:  { label: 'South Korea / Other — 6.5% + $0.30',                 pct: 6.5, fixed: 0.30, short: '6.5% + $0.30' },
    custom: { label: 'Custom rate…',                                       pct: 0,   fixed: 0,    short: 'custom' }
  };

  var HINTS = {
    us: "US rate from Etsy's Payments Policy, charged on the order total.",
    uk: "UK rate: 4% + £0.20. The £0.20 flat fee is applied at face value in USD — pick Custom for an exact conversion.",
    ca: "Canada rate for US & domestic orders: 3% + C$0.25 (international orders are 4%). C$0.25 is applied at face value in USD.",
    eu: "Most EU countries: 4% + €0.30. The €0.30 flat fee is applied at face value in USD.",
    au: "Australia domestic orders: 3% + A$0.25 (international orders are 4%). A$0.25 is applied at face value in USD.",
    jp: "Japan: 6% + $0.30 per order.",
    other: "South Korea and many other countries: 6.5% + $0.30. Check Etsy's Payments Policy if your country's rate differs.",
    custom: "Enter your own percentage and flat fee per order (for example to add a regulatory operating fee)."
  };

  var DEFAULTS = {
    mode: 'profit',
    price: 28.00,
    discountPct: 0,
    shippingCharged: 4.50,
    giftWrap: 0,
    cogs: 6.80,
    packaging: 1.20,
    shippingCost: 4.20,
    processingPreset: 'us',
    processingPct: 3,
    processingFixed: 0.25,
    offsitePct: 0,
    includeListing: true,
    listingUnits: 1,
    targetType: 'profit',
    targetValue: 10.00
  };

  /* ------------------------------ Helpers --------------------------------- */
  function num(v) {
    if (v === null || v === undefined || v === '') return 0;
    var n = typeof v === 'number' ? v : parseFloat(String(v).replace(/[^0-9eE+\-.]/g, ''));
    return isFinite(n) ? n : 0;
  }
  function clamp(n, lo, hi) { return Math.min(hi, Math.max(lo, n)); }
  function round2(n) {
    if (!isFinite(n)) return 0;
    var sign = n < 0 ? -1 : 1;
    return sign * Math.round(Math.abs(n) * 100 + 1e-7) / 100;
  }
  var usdFmt = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function fmtUSD(n) {
    var v = round2(num(n));
    return (v < 0 ? '−' : '') + usdFmt.format(Math.abs(v));
  }
  function fmtPct(n) {
    var v = num(n);
    if (Math.abs(v) < 0.05) v = 0;
    return (v < 0 ? '−' : '') + Math.abs(v).toFixed(1) + '%';
  }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function $(id) { return document.getElementById(id); }
  function setText(id, text) { var el = $(id); if (el) el.textContent = text; }
  function setVal(id, text, value) {
    var el = $(id);
    if (!el) return;
    el.textContent = text;
    el.setAttribute('data-value', value == null ? '' : String(value));
  }

  /* ------------------------------ The math -------------------------------- */
  /* Evaluate one sale at a given listing (item) price.
     s: { discountPct, shippingCharged, giftWrap, cogs, packaging, shippingCost,
          processingPct, processingFixed, offsitePct, includeListing, listingUnits } */
  function evaluate(price, s) {
    s = s || {};
    var priceN = Math.max(0, num(price));
    var discountPct = clamp(num(s.discountPct), 0, 100);
    var d = discountPct / 100;
    var shipping = Math.max(0, num(s.shippingCharged));
    var gift = Math.max(0, num(s.giftWrap));
    var itemAfterDiscount = priceN * (1 - d);
    var discountAmount = priceN * d;
    var orderTotal = itemAfterDiscount + shipping + gift;

    var transactionFee = orderTotal * RATES.transaction;
    var procPct = Math.max(0, num(s.processingPct));
    var procFixed = Math.max(0, num(s.processingFixed));
    var processingFee = orderTotal * (procPct / 100) + procFixed;
    var offsitePct = Math.max(0, num(s.offsitePct));
    var offsiteRaw = orderTotal * (offsitePct / 100);
    var offsiteFee = Math.min(offsiteRaw, RATES.offsiteCap);

    var units = clamp(Math.floor(num(s.listingUnits) || 1), 1, 20);
    var listingFee = s.includeListing ? RATES.listing * units : 0;
    if (!s.includeListing) units = 0;

    var totalFees = transactionFee + processingFee + offsiteFee + listingFee;

    var cogs = Math.max(0, num(s.cogs));
    var packaging = Math.max(0, num(s.packaging));
    var shippingCost = Math.max(0, num(s.shippingCost));
    var costsTotal = cogs + packaging + shippingCost;

    var netProfit = orderTotal - totalFees - costsTotal;
    var feesPct = orderTotal > 0 ? (totalFees / orderTotal) * 100 : 0;
    var profitMargin = orderTotal > 0 ? (netProfit / orderTotal) * 100 : 0;

    return {
      price: priceN,
      discountPct: discountPct,
      discountAmount: discountAmount,
      itemAfterDiscount: itemAfterDiscount,
      shippingCharged: shipping,
      giftWrap: gift,
      orderTotal: orderTotal,
      transactionFee: transactionFee,
      processingPct: procPct,
      processingFixed: procFixed,
      processingFee: processingFee,
      offsitePct: offsitePct,
      offsiteRaw: offsiteRaw,
      offsiteFee: offsiteFee,
      offsiteCapped: offsiteRaw > RATES.offsiteCap,
      listingUnits: units,
      listingFee: listingFee,
      totalFees: totalFees,
      feesPct: feesPct,
      cogs: cogs,
      packaging: packaging,
      shippingCost: shippingCost,
      costsTotal: costsTotal,
      netProfit: netProfit,
      profitMargin: profitMargin
    };
  }

  /* Smallest x in [0, hiMax] with f(x) >= 0, or null if never reached. */
  function solveSmallest(f) {
    var hiMax = 1e8;
    if (f(0) >= 0) return 0;
    var hi = 1, guard = 0;
    while (f(hi) < 0 && hi < hiMax && guard < 60) { hi *= 2; guard++; }
    if (f(hi) < 0) return null;
    var lo = 0;
    for (var i = 0; i < 90; i++) {
      var mid = (lo + hi) / 2;
      if (f(mid) >= 0) hi = mid; else lo = mid;
    }
    return hi;
  }
  function ceilCent(x) { return Math.ceil(x * 100 - 1e-6) / 100; }

  /* Lowest listing price where net profit is exactly $0 (rounded up to the cent). */
  function breakEvenPrice(s) {
    var root = solveSmallest(function (p) { return evaluate(p, s).netProfit; });
    if (root === null) return null;
    return Math.max(0, ceilCent(root));
  }

  /* Reverse pricing: listing price that reaches a target net profit ($) or margin (%). */
  function recommendListingPrice(s, targetType, targetValue) {
    var tv = num(targetValue);
    if (targetType === 'margin') {
      if (tv <= 0) return { ok: false, reason: 'Enter a target margin greater than 0%.' };
      if (tv >= 100) return { ok: false, reason: 'A 100% margin is not possible — Etsy fees always take a share of the order total.' };
      var m = tv / 100;
      var fMargin = function (p) {
        var q = evaluate(p, s);
        return q.netProfit - m * q.orderTotal;
      };
      var rootM = solveSmallest(fMargin);
      if (rootM === null) {
        var far = evaluate(1e8, s);
        var maxMargin = far.orderTotal > 0 ? (far.netProfit / far.orderTotal) * 100 : 0;
        return {
          ok: false,
          reason: 'A ' + fmtPct(tv) + ' margin isn\'t achievable with these fees and costs. This setup can keep at most about ' + fmtPct(maxMargin) + '.',
          maxMarginPct: maxMargin
        };
      }
      return { ok: true, price: Math.max(0, ceilCent(rootM)), targetType: 'margin', targetValue: tv };
    }
    if (tv < 0) return { ok: false, reason: 'Enter a target profit of $0 or more.' };
    var fProfit = function (p) { return evaluate(p, s).netProfit - tv; };
    var rootP = solveSmallest(fProfit);
    if (rootP === null) return { ok: false, reason: 'That target profit is out of reach — try a smaller amount.' };
    return { ok: true, price: Math.max(0, ceilCent(rootP)), targetType: 'profit', targetValue: tv };
  }

  /* ------------------------------ UI state -------------------------------- */
  var currentMode = 'profit';

  function readNum(id) {
    var el = $(id);
    if (!el) return 0;
    var raw = String(el.value == null ? '' : el.value).trim();
    if (raw === '') return 0;
    return num(raw);
  }

  function processingFromDom() {
    var preset = $('processing-select').value;
    if (preset === 'custom') {
      return { preset: 'custom', pct: readNum('processing-pct'), fixed: readNum('processing-fixed') };
    }
    var p = PRESETS[preset] || PRESETS.us;
    return { preset: preset, pct: p.pct, fixed: p.fixed };
  }

  function readState() {
    var proc = processingFromDom();
    var checkedTarget = document.querySelector('input[name="target-type"]:checked');
    return {
      mode: currentMode,
      price: readNum('price'),
      discountPct: readNum('discount'),
      shippingCharged: readNum('shipping-charged'),
      giftWrap: readNum('gift-wrap'),
      cogs: readNum('cogs'),
      packaging: readNum('packaging'),
      shippingCost: readNum('shipping-cost'),
      processingPreset: proc.preset,
      processingPct: proc.pct,
      processingFixed: proc.fixed,
      offsitePct: Number($('offsite-select').value) || 0,
      includeListing: $('listing-toggle').checked,
      listingUnits: readNum('listing-units'),
      targetType: checkedTarget ? checkedTarget.value : 'profit',
      targetValue: readNum('target-value')
    };
  }

  /* ------------------------------ Rendering ------------------------------- */
  function renderTable(q, s) {
    var tbody = $('breakdown-table').querySelector('tbody');
    var rows = [];
    var procShort = 'processing';
    if (s.processingPreset === 'custom') {
      procShort = num(s.processingPct).toFixed(num(s.processingPct) % 1 === 0 ? 0 : 1) + '% + ' + fmtUSD(s.processingFixed);
    } else {
      procShort = (PRESETS[s.processingPreset] || PRESETS.us).short;
    }
    var offLabel = q.offsitePct > 0
      ? 'Offsite Ads (' + q.offsitePct + '%' + (q.offsiteCapped ? ', capped at $100' : '') + ')'
      : 'Offsite Ads (none)';

    rows.push(['item', 'Item price', fmtUSD(q.price), round2(q.price).toFixed(2), '']);
    if (q.discountPct > 0) {
      rows.push(['discount', 'Discount (' + fmtPct(q.discountPct) + ')', fmtUSD(-q.discountAmount), round2(-q.discountAmount).toFixed(2), '']);
    }
    if (q.shippingCharged > 0) rows.push(['shipping', 'Shipping charged', '+' + fmtUSD(q.shippingCharged), round2(q.shippingCharged).toFixed(2), '']);
    if (q.giftWrap > 0) rows.push(['gift-wrap', 'Gift wrap charged', '+' + fmtUSD(q.giftWrap), round2(q.giftWrap).toFixed(2), '']);
    rows.push(['order-total', 'Order total', fmtUSD(q.orderTotal), round2(q.orderTotal).toFixed(2), 'row-sub']);
    rows.push(['transaction', 'Transaction fee (6.5%)', fmtUSD(-q.transactionFee), round2(-q.transactionFee).toFixed(2), '']);
    rows.push(['processing', 'Payment processing (' + procShort + ')', fmtUSD(-q.processingFee), round2(-q.processingFee).toFixed(2), '']);
    if (q.offsitePct > 0) rows.push(['offsite', offLabel, fmtUSD(-q.offsiteFee), round2(-q.offsiteFee).toFixed(2), '']);
    if (s.includeListing) rows.push(['listing', 'Listing fee ($0.20 × ' + q.listingUnits + ')', fmtUSD(-q.listingFee), round2(-q.listingFee).toFixed(2), '']);
    rows.push(['total-fees', 'Total Etsy fees (' + fmtPct(q.feesPct) + ' of order)', fmtUSD(-q.totalFees), round2(-q.totalFees).toFixed(2), 'row-sub']);
    rows.push(['cogs', 'Product cost (COGS)', fmtUSD(-q.cogs), round2(-q.cogs).toFixed(2), '']);
    rows.push(['packaging', 'Packaging', fmtUSD(-q.packaging), round2(-q.packaging).toFixed(2), '']);
    rows.push(['shipping-cost', 'Actual shipping label', fmtUSD(-q.shippingCost), round2(-q.shippingCost).toFixed(2), '']);
    rows.push(['total-costs', 'Total costs', fmtUSD(-q.costsTotal), round2(-q.costsTotal).toFixed(2), 'row-sub']);
    rows.push(['net', 'Net profit (' + fmtPct(q.profitMargin) + ' margin)', fmtUSD(q.netProfit), round2(q.netProfit).toFixed(2), 'row-total']);

    var html = '';
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      html += '<tr data-key="' + r[0] + '"' + (r[4] ? ' class="' + r[4] + '"' : '') + '>' +
        '<th scope="row">' + esc(r[1]) + '</th>' +
        '<td data-value="' + r[3] + '">' + esc(r[2]) + '</td></tr>';
    }
    tbody.innerHTML = html;
  }

  function renderBreakdownBar(q) {
    var costs = q.costsTotal, fees = q.totalFees, net = q.netProfit;
    var isLoss = net < 0;
    var base = isLoss ? Math.max(costs + fees, 0.0001) : Math.max(q.orderTotal, 0.0001);
    var wCosts = costs / base * 100;
    var wFees = fees / base * 100;
    var wProfit = isLoss ? 0 : net / base * 100;

    $('seg-costs').style.width = wCosts.toFixed(2) + '%';
    $('seg-fees').style.width = wFees.toFixed(2) + '%';
    $('seg-profit').style.width = wProfit.toFixed(2) + '%';
    var lossSeg = $('seg-loss');
    lossSeg.hidden = true;
    lossSeg.style.width = '0%';
    $('breakdown-bar').classList.toggle('is-loss', isLoss);

    setVal('legend-costs', fmtUSD(costs), round2(costs).toFixed(2));
    setText('legend-costs-pct', fmtPct(wCosts));
    setVal('legend-fees', fmtUSD(fees), round2(fees).toFixed(2));
    setText('legend-fees-pct', fmtPct(wFees));

    var profitRow = $('legend-profit-row');
    var lossRow = $('legend-loss-row');
    var caption = $('bar-caption');
    if (!isLoss) {
      if (profitRow) profitRow.hidden = false;
      lossRow.hidden = true;
      if (caption) caption.hidden = true;
      setVal('legend-profit', fmtUSD(net), round2(net).toFixed(2));
      setText('legend-profit-pct', fmtPct(wProfit));
    } else {
      if (profitRow) profitRow.hidden = true;
      lossRow.hidden = false;
      setVal('legend-loss', fmtUSD(-net), round2(-net).toFixed(2));
      setText('legend-loss-pct', fmtPct(q.profitMargin));
      if (caption) {
        var covered = (costs + fees) > 0 ? (q.orderTotal / (costs + fees)) * 100 : 0;
        caption.textContent = 'The order total (' + fmtUSD(q.orderTotal) + ') covers only ' + fmtPct(covered) +
          ' of your ' + fmtUSD(costs + fees) + ' in costs and Etsy fees — shortfall ' + fmtUSD(-net) + '.';
        caption.hidden = false;
      }
    }

    $('breakdown-bar').setAttribute('aria-label',
      isLoss
        ? 'Shortfall ' + fmtUSD(-net) + ' — the order total does not cover ' + fmtUSD(costs) + ' of costs and ' + fmtUSD(fees) + ' of Etsy fees'
        : 'Costs ' + fmtUSD(costs) + ' (' + fmtPct(wCosts) + '), Etsy fees ' + fmtUSD(fees) + ' (' + fmtPct(wFees) + '), net profit ' + fmtUSD(net) + ' (' + fmtPct(wProfit) + ')');
  }

  function render() {
    var s = readState();
    var be = breakEvenPrice(s);
    var quote = null, rec = null, revErr = null;

    if (s.mode === 'reverse') {
      rec = recommendListingPrice(s, s.targetType, s.targetValue);
      if (rec.ok) quote = evaluate(rec.price, s);
      else revErr = rec.reason;
    } else {
      quote = evaluate(s.price, s);
    }

    /* --- mode labels --- */
    var kicker = $('result-kicker');
    var label = $('result-label');
    var badge = $('result-badge');
    var netEl = $('result-net');
    var summary = $('result-summary');
    var errBox = $('reverse-error');

    if (s.mode === 'profit') {
      kicker.textContent = 'Profit & margin · per sale';
      label.textContent = 'Net profit per sale';
      setVal('result-net', fmtUSD(quote.netProfit), round2(quote.netProfit).toFixed(2));
      netEl.classList.toggle('is-loss', quote.netProfit < 0);
      badge.textContent = fmtPct(quote.profitMargin) + ' margin';
      badge.classList.toggle('is-loss', quote.netProfit < 0);
      if (quote.netProfit >= 0) {
        summary.textContent = 'On a ' + fmtUSD(quote.orderTotal) + ' order total, Etsy keeps ' + fmtUSD(quote.totalFees) +
          ' (' + fmtPct(quote.feesPct) + '). After ' + fmtUSD(quote.costsTotal) + ' of product, packing and postage, you keep ' +
          fmtPct(quote.profitMargin) + '.';
      } else {
        summary.textContent = 'On a ' + fmtUSD(quote.orderTotal) + ' order total, Etsy keeps ' + fmtUSD(quote.totalFees) +
          ' (' + fmtPct(quote.feesPct) + ') and your costs are ' + fmtUSD(quote.costsTotal) + ' — you lose ' +
          fmtUSD(-quote.netProfit) + ' on this sale. Raise the price or cut costs.';
      }
      errBox.hidden = true;
      errBox.textContent = '';
    } else if (rec && rec.ok) {
      kicker.textContent = 'Reverse target price · per sale';
      label.textContent = 'Recommended listing price';
      setVal('result-net', fmtUSD(rec.price), round2(rec.price).toFixed(2));
      netEl.classList.remove('is-loss');
      badge.textContent = rec.targetType === 'margin'
        ? 'Target: ' + fmtPct(rec.targetValue) + ' margin'
        : 'Target: ' + fmtUSD(rec.targetValue) + ' profit';
      badge.classList.remove('is-loss');
      var targetText = rec.targetType === 'margin'
        ? 'a ' + fmtPct(rec.targetValue) + ' margin'
        : fmtUSD(rec.targetValue) + ' profit per sale';
      summary.textContent = 'To keep ' + targetText + ', list at ' + fmtUSD(rec.price) +
        (quote.discountPct > 0 ? ' before a ' + fmtPct(quote.discountPct) + ' discount' : '') +
        '. The buyer pays ' + fmtUSD(quote.orderTotal) + '; Etsy keeps ' + fmtUSD(quote.totalFees) + ' (' + fmtPct(quote.feesPct) +
        ') and you keep ' + fmtUSD(quote.netProfit) + ' (' + fmtPct(quote.profitMargin) + ').';
      errBox.hidden = true;
      errBox.textContent = '';
    } else {
      kicker.textContent = 'Reverse target price';
      label.textContent = 'Recommended listing price';
      setVal('result-net', '—', '');
      netEl.classList.add('is-loss');
      badge.textContent = 'Target unreachable';
      badge.classList.add('is-loss');
      summary.textContent = 'Adjust your target, costs or fee settings to see a recommended price.';
      errBox.hidden = false;
      errBox.textContent = (rec && rec.reason) || 'Enter a target value to see a recommended listing price.';
    }

    /* --- metrics --- */
    if (quote) {
      setVal('metric-fees', fmtUSD(quote.totalFees), round2(quote.totalFees).toFixed(2));
      setVal('metric-fees-pct', fmtPct(quote.feesPct), round2(quote.feesPct).toFixed(2));
      setVal('metric-net', fmtUSD(quote.netProfit), round2(quote.netProfit).toFixed(2));
      setVal('metric-margin', fmtPct(quote.profitMargin), round2(quote.profitMargin).toFixed(2));
      setVal('metric-breakeven', be === null ? '—' : fmtUSD(be), be === null ? '' : round2(be).toFixed(2));
      renderBreakdownBar(quote);
      renderTable(quote, s);
      $('breakdown-details').hidden = false;
    } else {
      setVal('metric-fees', '—', '');
      setVal('metric-fees-pct', '—', '');
      setVal('metric-net', '—', '');
      setVal('metric-margin', '—', '');
      setVal('metric-breakeven', be === null ? '—' : fmtUSD(be), be === null ? '' : round2(be).toFixed(2));
      renderBreakdownBar({ costsTotal: 0, totalFees: 0, netProfit: 0, orderTotal: 0 });
      $('breakdown-details').hidden = true;
    }

    /* --- conditional fields --- */
    $('custom-processing').hidden = (s.processingPreset !== 'custom');
    $('processing-hint').textContent = HINTS[s.processingPreset] || HINTS.us;
    $('listing-units-wrap').hidden = !s.includeListing;

    var isMargin = s.targetType === 'margin';
    $('target-value-label').textContent = isMargin ? 'Target profit margin' : 'Target net profit per sale';
    $('target-affix').textContent = isMargin ? '%' : '$';
    $('target-hint').textContent = isMargin
      ? 'We solve for the listing price whose net profit equals this share of the order total.'
      : 'We solve for the listing price that leaves this much profit after every Etsy fee and your costs.';

    window.__etsyLastState = { state: s, quote: quote, recommended: rec, error: revErr, breakeven: be };
  }

  function setMode(mode) {
    currentMode = (mode === 'reverse') ? 'reverse' : 'profit';
    var profitBtn = $('mode-profit'), reverseBtn = $('mode-reverse');
    var onProfit = currentMode === 'profit';
    profitBtn.classList.toggle('is-active', onProfit);
    reverseBtn.classList.toggle('is-active', !onProfit);
    profitBtn.setAttribute('aria-selected', onProfit ? 'true' : 'false');
    reverseBtn.setAttribute('aria-selected', onProfit ? 'false' : 'true');
    profitBtn.setAttribute('tabindex', onProfit ? '0' : '-1');
    reverseBtn.setAttribute('tabindex', onProfit ? '-1' : '0');
    $('panel-profit').hidden = !onProfit;
    $('panel-reverse').hidden = onProfit;
    render();
  }

  /* ------------------------------ Promo banner ---------------------------- */
  function renderBanner() {
    var cfg = (window.ETSY_CALC_CONFIG || {}).listingPull || {};
    var banner = $('listingpull-banner');
    if (!banner) return;
    if (cfg.enabled === false) {
      banner.hidden = true;
      banner.setAttribute('data-state', 'off');
      return;
    }
    banner.hidden = false;
    banner.setAttribute('data-state', 'active');
    if (cfg.badge) setText('listingpull-badge', cfg.badge);
    if (cfg.title) setText('listingpull-title', cfg.title);
    if (cfg.description) setText('listingpull-desc', cfg.description);
    if (cfg.priceLabel) $('listingpull-price').innerHTML = esc(cfg.priceLabel) + (cfg.priceNote ? ' <small>' + esc(cfg.priceNote) + '</small>' : '');
    if (cfg.note) setText('listingpull-note', cfg.note);
    if (Array.isArray(cfg.chips)) {
      $('listingpull-chips').innerHTML = cfg.chips.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('');
    }
    var cta = $('listingpull-cta');
    if (cfg.url) cta.href = cfg.url;
    cta.target = '_blank';
    cta.rel = 'noopener sponsored';
    cta.setAttribute('data-goatcounter-click', 'cta:etsy-profit-calculator:gumroad');
    cta.innerHTML = esc(cfg.ctaLabel || 'Get ListingPull Pro ($9.99)') + ' <span aria-hidden="true">→</span>';

    var cwsEl = $('listingpull-cws-note');
    var cws = cfg.cws || {};
    if (cws.live && cws.url) {
      cwsEl.innerHTML = 'Also on the Chrome Web Store: <a id="listingpull-cws-link" href="' + esc(cws.url) +
        '" target="_blank" rel="noopener" data-goatcounter-click="cta:etsy-profit-calculator:cws">' + esc(cws.name || 'Seoul Local Lab · ListingPull') + ' →</a>';
    } else {
      cwsEl.innerHTML = esc(cws.pendingText || 'Chrome Web Store listing (Seoul Local Lab) is in review — the link will appear here as soon as it goes live.');
    }
    if (window.goatcounter && typeof window.goatcounter.bind_events === 'function') window.goatcounter.bind_events();
  }

  /* ------------------------------ Editor's tip (EverBee) ------------------ */
  function renderEverBeeTip() {
    var cfg = (window.ETSY_CALC_CONFIG || {}).everBeeTip || {};
    var tip = $('everbee-tip');
    if (!tip) return;
    if (cfg.enabled === false) {
      tip.hidden = true;
      tip.setAttribute('data-state', 'off');
      return;
    }
    tip.hidden = false;
    tip.setAttribute('data-state', 'active');
    if (cfg.tag) setText('everbee-tip-tag', cfg.tag);
    if (cfg.text) setText('everbee-tip-text', cfg.text);
    if (cfg.disclosure) setText('everbee-tip-note', cfg.disclosure);
    var link = $('everbee-tip-link');
    if (link) {
      if (cfg.url) link.href = cfg.url;
      link.target = '_blank';
      link.rel = cfg.rel || (cfg.tracked ? 'sponsored noopener' : 'noopener');
      link.setAttribute('data-tracked', cfg.tracked ? 'true' : 'false');
      link.textContent = cfg.linkLabel || 'Try EverBee free →';
    }
  }

  /* ------------------------------ Summary copy ---------------------------- */
  function buildSummary() {
    var last = window.__etsyLastState;
    if (!last || !last.quote) return '';
    var s = last.state, q = last.quote, be = last.breakeven;
    var lines = [];
    lines.push('Etsy profit check — Maker\'s Ledger');
    if (s.mode === 'reverse' && last.recommended && last.recommended.ok) {
      lines.push('Recommended listing price: ' + fmtUSD(q.price) + (q.discountPct > 0 ? ' (before ' + fmtPct(q.discountPct) + ' discount)' : ''));
    } else {
      lines.push('Selling price: ' + fmtUSD(q.price) + (q.discountPct > 0 ? ' (' + fmtPct(q.discountPct) + ' off)' : '') + ' · Shipping charged: ' + fmtUSD(q.shippingCharged));
    }
    lines.push('Order total: ' + fmtUSD(q.orderTotal));
    lines.push('Etsy fees: ' + fmtUSD(q.totalFees) + ' (' + fmtPct(q.feesPct) + ') — transaction ' + fmtUSD(q.transactionFee) +
      ', processing ' + fmtUSD(q.processingFee) + ', Offsite Ads ' + fmtUSD(q.offsiteFee) + ', listing ' + fmtUSD(q.listingFee));
    lines.push('Your costs: ' + fmtUSD(q.costsTotal) + ' (COGS ' + fmtUSD(q.cogs) + ', packaging ' + fmtUSD(q.packaging) + ', shipping ' + fmtUSD(q.shippingCost) + ')');
    lines.push('Net profit: ' + fmtUSD(q.netProfit) + ' (' + fmtPct(q.profitMargin) + ' margin)');
    lines.push('Break-even price: ' + (be === null ? '—' : fmtUSD(be)));
    lines.push((window.ETSY_CALC_CONFIG && window.ETSY_CALC_CONFIG.siteUrl) || 'https://koreansumilim.github.io/etsy-profit-calculator/');
    return lines.join('\n');
  }

  function copySummary() {
    var text = buildSummary();
    var note = $('copy-note');
    function done(ok) {
      if (!note) return;
      note.hidden = false;
      note.textContent = ok ? 'Summary copied to clipboard' : 'Could not copy — select the text and copy manually';
      window.setTimeout(function () { note.hidden = true; }, 2400);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(fallbackCopy(text)); });
    } else {
      done(fallbackCopy(text));
    }
  }
  function fallbackCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  /* ------------------------------ Reset ----------------------------------- */
  function resetToDefaults() {
    $('price').value = DEFAULTS.price.toFixed(2);
    $('discount').value = String(DEFAULTS.discountPct);
    $('shipping-charged').value = DEFAULTS.shippingCharged.toFixed(2);
    $('gift-wrap').value = DEFAULTS.giftWrap.toFixed(2);
    $('cogs').value = DEFAULTS.cogs.toFixed(2);
    $('packaging').value = DEFAULTS.packaging.toFixed(2);
    $('shipping-cost').value = DEFAULTS.shippingCost.toFixed(2);
    $('processing-select').value = DEFAULTS.processingPreset;
    $('processing-pct').value = String(DEFAULTS.processingPct);
    $('processing-fixed').value = DEFAULTS.processingFixed.toFixed(2);
    $('offsite-select').value = String(DEFAULTS.offsitePct);
    $('listing-toggle').checked = DEFAULTS.includeListing;
    $('listing-units').value = String(DEFAULTS.listingUnits);
    $('target-type-profit').checked = DEFAULTS.targetType === 'profit';
    $('target-type-margin').checked = DEFAULTS.targetType === 'margin';
    $('target-value').value = DEFAULTS.targetValue.toFixed(2);
    setMode(DEFAULTS.mode);
  }

  /* ------------------------------ Init ------------------------------------ */
  function init() {
    renderBanner();
    renderEverBeeTip();

    var modeBtns = [$('mode-profit'), $('mode-reverse')];
    modeBtns.forEach(function (btn) {
      btn.addEventListener('click', function () { setMode(btn.getAttribute('data-mode')); });
    });
    var tablist = document.querySelector('.mode-switch');
    if (tablist) {
      tablist.addEventListener('keydown', function (ev) {
        if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
        ev.preventDefault();
        var next = currentMode === 'profit' ? 'reverse' : 'profit';
        setMode(next);
        (next === 'profit' ? $('mode-profit') : $('mode-reverse')).focus();
      });
    }

    var form = document.querySelector('.form-card');
    if (form) {
      form.addEventListener('input', render);
      form.addEventListener('change', render);
    }
    var resetBtn = $('reset-btn');
    if (resetBtn) resetBtn.addEventListener('click', resetToDefaults);
    var copyBtn = $('copy-btn');
    if (copyBtn) copyBtn.addEventListener('click', copySummary);

    /* Expose API for tests and debugging */
    window.EtsyCalc = {
      RATES: RATES,
      PRESETS: PRESETS,
      DEFAULTS: DEFAULTS,
      evaluate: evaluate,
      breakEvenPrice: breakEvenPrice,
      recommendListingPrice: recommendListingPrice,
      readState: readState,
      render: render,
      renderBanner: renderBanner,
      renderEverBeeTip: renderEverBeeTip,
      setMode: setMode,
      resetToDefaults: resetToDefaults,
      buildSummary: buildSummary
    };

    render();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
