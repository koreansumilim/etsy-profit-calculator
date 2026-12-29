/* ==========================================================================
   Etsy Fee, Profit & Reverse-Pricing Calculator — site config
   Edit values here (no build step needed). Everything is static.
   ========================================================================== */
window.ETSY_CALC_CONFIG = {
  siteUrl: 'https://koreansumilim.github.io/etsy-profit-calculator/',
  updated: '2026-12-22',

  /* "Editor's tip" inset inside the 2026 fee guide — Friends of EverBee affiliate
     (Rewardful, 30% recurring for 12 months, joined 2026-12-22). Text-only:
     no external image or script, so the page stays 100% self-contained. */
  everBeeTip: {
    enabled: true,
    tracked: true,
    url: 'https://www.everbee.io/?via=sumi',
    rel: 'sponsored noopener',
    tag: "Editor's tip",
    text: 'Wondering what top Etsy shops charge for similar items? EverBee shows real prices, sales estimates and keywords in your browser.',
    linkLabel: 'Try EverBee free →',
    disclosure: 'Affiliate link · we may earn a commission at no extra cost to you.'
  },

  /* Seller-research banner shown directly below the result card */
  listingPull: {
    enabled: true,
    productName: 'ListingPull v2.0',
    badge: 'Seller research · ListingPull v2.0',
    title: 'Spying on top Etsy competitors before setting your price?',
    description: 'Extract all 13 hidden SEO tags, product MP4 videos, HD photos & 1–3★ review pain-points to Excel (.xlsx) in 1 click — $9.99 once, no $29/mo subscription.',
    priceLabel: '$9.99',
    priceNote: 'once',
    chips: ['13 hidden SEO tags', 'MP4 videos', 'HD photos', '1–3★ review pain-points', 'Excel (.xlsx)'],
    ctaLabel: 'Get ListingPull Pro ($9.99)',
    url: 'https://standby76.gumroad.com/l/listingpull-pro?utm_source=etsy-profit-calculator',
    note: 'One-time payment · Lifetime license · Works on Etsy & Shopify listings · 100% local in your browser',
    /* Seoul Local Lab Chrome Web Store listing — approved & published (live since 2026-12-28) */
    cws: {
      live: true,
      name: 'Seoul Local Lab · ListingPull on the Chrome Web Store',
      url: 'https://chromewebstore.google.com/detail/jgbldlbfefhgninaphkdkghalpfinbem?utm_source=etsy-profit-calculator',
      pendingText: 'Chrome Web Store listing (Seoul Local Lab) is in review — the link will appear here as soon as it goes live.'
    }
  }
};
