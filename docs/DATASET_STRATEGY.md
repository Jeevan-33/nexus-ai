# Dataset Strategy

Status: plan only. The generator is built in Phase 3.

## Synthetic data generator

A Python script that creates fictional retail businesses.

| Generates | Notes |
|---|---|
| Organizations | At least 3, for isolation tests, with different sizes and categories |
| Users | One per role, addresses at `example.com`, passwords set from the environment, never stored in the repository |
| Products | SKU, name, category, price in INR, lead time |
| Suppliers | Invented names, lead times |
| Customers | Codes such as `CUST-00042` only |
| Sales | 2 years of daily transactions |
| Inventory | Snapshots consistent with sales and deliveries |
| Reports and documents | Sample summaries, supplier contracts, return policies (for Phase 7) |

### Realism

- Weekly pattern, festival-season peaks, trend, random noise.
- New, seasonal and slow products.
- Stock-outs, so the forecasting limitation can be studied.
- Known "ground truth" totals, so analytics tests can compare exact values.

### Test cases

- A dirty-data mode: missing values, bad dates, duplicates, negative quantities, formula-like text.
- A unique marker string per organization to detect leaks.
- Harmless prompt-injection documents.

### Safety rules

- A fixed random seed gives the same data every time.
- No real people, companies, phone numbers, tax IDs or bank details.
- Every record belongs to exactly one organization.
- Dates use Asia/Kolkata business days. Files show `DD/MM/YYYY`, amounts are plain numbers in INR.
- The script is committed. Large generated files are not: only a small sample.

**Honest limit:** a model tested only on generated data mostly learns the rules we wrote. Good scores there do not show it works on real shops.

## Public datasets (to evaluate later)

| Candidate | Use | Licence | Caveats |
|---|---|---|---|
| [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) | Sales analytics and forecasting | CC BY 4.0 (attribution required) | UK online retailer in GBP, 2009 to 2011, no inventory |
| Kaggle M5 (Walmart sales) | Forecasting benchmark | **Not verified.** Competition rules may restrict use and redistribution | Do not commit |
| Other Kaggle retail sets | As needed | Check each one | Uploader may not own the data |

Before using any dataset record: source URL, licence, date downloaded, required attribution, whether it contains personal data, and any changes made. Downloads stay out of the repository unless the licence clearly allows redistribution. Public data is never presented as a real customer's data.
