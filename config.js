/* ==========================================================================
   Etsy Fee, Profit & Reverse-Pricing Calculator — site config
   Edit values here (no build step needed). Everything is static.
   ========================================================================== */
window.ETSY_CALC_CONFIG = {
  siteUrl: 'https://koreansumilim.github.io/etsy-profit-calculator/',
  updated: '2026-12-20',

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
    url: 'https://standby76.gumroad.com/l/listingpull-pro',
    note: 'One-time payment · Lifetime license · Works on Etsy & Shopify listings · 100% local in your browser',
    /* Seoul Local Lab Chrome Web Store listing — flip live to true once it is approved */
    cws: {
      live: false,
      name: 'Seoul Local Lab · ListingPull on the Chrome Web Store',
      url: 'https://chromewebstore.google.com/detail/jgbldlbfefhgninaphkdkghalpfinbem',
      pendingText: 'Chrome Web Store listing (Seoul Local Lab) is in review — the link will appear here as soon as it goes live.'
    }
  }
};
