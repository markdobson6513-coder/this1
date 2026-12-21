# Underpriced Item Finder 2.0

## What changed
- Retail discovery through Google Shopping results using SerpApi.
- Optional eBay newly listed fixed-price scan using the official Browse API.
- Resale valuation from completed-sale records imported as CSV.
- Candidate deals are hidden unless there are at least three reasonably similar completed-sale matches.
- Shows the matching completed-sale evidence for each candidate.

## Run
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Credentials
- SerpApi key: required for retail search. Google Shopping results aggregate retailer offers. See https://serpapi.com/google-shopping-api
- eBay Client ID and Secret: optional for eBay active listings. You need production API access from eBay.
- Completed-sale CSV: required for actual resale-value estimates. Download the sample template in the app and populate it with real completed transactions.

## Getting real sold prices
eBay's official Seller Hub Product Research (formerly Terapeak) exposes up to three years of sales research to eligible sellers. The official public Browse API returns active listings, not completed sales; eBay's Marketplace Insights sold-data API is a limited-release product, not generally available to new developers. This app therefore imports completed-sale records instead of pretending active asking prices are sold prices.

For the CSV, required columns are:
- `title`: exact product/listing title
- `sold_price`: actual transaction price (numeric, USD)

Optional columns:
- `condition`
- `sold_date`
- `source`
- `url`

Use actual sold transactions, not asking prices. Include enough detail to distinguish model, size, generation, variant, condition, and bundles. Avoid mixing new and used records. Include shipping consistently: ideally use item price plus buyer-paid shipping or keep a separate shipping field and normalize it before import.

## Accuracy limitations
- Google Shopping results are discovery leads; price/stock can change and retailer availability may vary.
- Title similarity is a first-pass matcher, not a reliable product-identity model. Verify exact model/UPC/MPN, condition, bundle contents, and authenticity.
- The app calculates a median from the uploaded sale records; the accuracy depends on sample quality and freshness.
- Fees and shipping are estimates and must be adjusted for category and sales channel.
- No automatic purchasing. Follow marketplace terms and use authorized APIs; avoid prohibited scraping.

## Next sensible upgrade
Add a dedicated sold-comps API provider once you choose one and confirm its pricing, coverage, and terms. Then automate sold-record collection rather than manually importing CSVs.
