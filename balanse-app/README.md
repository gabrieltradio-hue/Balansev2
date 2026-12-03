# BALANSE

A web-based inventory risk and decision-support prototype for small and medium suppliers.
It works out each product's average daily sales and days of supply, compares them with the
replenishment lead time and the user's limits, and shows a risk status, the reason for it and a
suggested action.

**BALANSE supports a decision. It never places orders or changes stock by itself.**

Built for the research paper *BALANSE: A Web-Based Inventory Risk and Decision-Support System for
Identifying Overstocking and Understocking Risks Among Small and Medium Suppliers*, with the stack
the paper names: Python, Streamlit, Supabase, Pandas and Plotly.

## Run it on your computer

You need Python 3.10 or newer.

```bash
pip install -r requirements.txt
```

```bash
streamlit run app.py
```

The app opens in your browser at http://localhost:8501. With no Supabase details set, data is
kept in a file called `balanse_local.db` in this folder. It starts empty: add products or import CSV files
in **Data Input**. Sample CSV files to try the import with are in `sample_data/`.

## Connect Supabase

1. Create a free project at https://supabase.com.
2. Open **SQL Editor → New query**, paste everything from `sql/schema.sql`, and press **Run**.
3. Open **Project Settings → API**. Copy the **Project URL** and the **service_role** key.
4. Copy `.env.example` to `.env` and fill in:

   ```
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_KEY=your-service-role-key
   ```

5. Start the app again, add a product, and check that it appears in the `products` table in Supabase's **Table Editor**.

The service_role key is a secret. It stays on the server (Streamlit runs your Python on the server,
not in the visitor's browser). Do not put it in code, do not commit `.env`, and do not share it.
The schema switches on Row Level Security with no policies, which blocks the public key.

Free Supabase projects pause after a period without use. Open the Supabase dashboard and restore
the project if the app reports that it cannot read the data.

## Put it online with Streamlit Community Cloud

1. Put this folder in a GitHub repository. `.gitignore` already keeps `.env` and the local data file out.
2. Go to https://share.streamlit.io, sign in with GitHub, and choose **Create app**.
3. Pick the repository and branch, and set **Main file path** to `app.py`.
4. Open **Advanced settings → Secrets** and paste (see `.streamlit/secrets.toml.example`):

   ```toml
   SUPABASE_URL = "https://your-project.supabase.co"
   SUPABASE_KEY = "your-service-role-key"
   APP_PASSWORD = "choose-a-password"
   ```

5. Press **Deploy**.

Things to know:

- **Use Supabase online.** Without it the app saves to a local file, and Streamlit Cloud wipes that file whenever the app restarts.
- **Free apps are public.** Set `APP_PASSWORD` so only people with the password can open it.
- To change a secret later: the app's **⋮ menu → Settings → Secrets**.

## Design (version 2)

Light theme with green and charcoal. Three ideas run through every page:

- **One status language.** Each status is a small coloured dot (a ring for No recent sales) plus its name. The strip at the top of the Dashboard and Inventory is the legend.
- **Coverage bar.** A thin bar with four zones (before delivery arrives, inside buffer days, optimal range, above maximum) and a marker for the product's days of supply. It shows why a product has its status.
- **Hairlines, not boxes.** Sections are separated by thin rules and small-caps headings.

The colours and layout live in `balanse/ui.py` (the CSS and the shared pieces) and `.streamlit/config.toml`. The calculations are not touched by the design.
Streamlit's own widgets and page frame are restyled, so a few details (such as link buttons beside section headings) will not match a hand-built website exactly.
Product Details has no menu entry: open it by clicking Details on any product.

## The screens

| Page | What it does |
|---|---|
| Dashboard | Number of products in each status, a Needs review list with reasons and suggested actions, products needing immediate attention, estimated money tied up in excess stock |
| Inventory | Every product in one table. Search, filter by status and category, sort, open a product |
| Stock Alerts | One card per warning, most urgent first, with the numbers behind it and a Mark as reviewed button |
| Reorder Recommendations | Target days setting, target stock and a suggested quantity to review, with the formula |
| Sales History | Saved sales by day, by product and date range, with a chart |
| Product Details | Why this status, the numbers used, suggested action, simple projection, excess estimate, stock and sales history chart, edit and delete |
| Data Input | Add a product, record a sale, import CSV files with a preview |
| Price Market | Supplier and market prices per stock unit, change from the same supplier, history, money in stock at the latest prices, CSV import |
| Settings | Sales period, buffer days, maximum and target days of supply |

## CSV files

Sample files are in `sample_data/`. Column headings can use spaces or underscores, in any letter case.

| File | Columns |
|---|---|
| Products | `product_name, category, current_stock, unit_cost, lead_time_days` |
| Sales records | `product_name, sale_date, quantity_sold` |
| Stock records | `product_name, record_date, stock_quantity` |

A products file may also carry a supplier price for the Price Market: `supplier_price` (what you pay for one
stock unit), and optionally `supplier`, `price_date` and `price_source`. For a price quoted per case or pack,
add `price_unit` and `units_per_unit` together (for example `case` and `12`). Without `supplier_price` these
columns are ignored, so older files import as before. Each price becomes one supplier price record; the
product's unit cost is not changed.

Dates are `YYYY-MM-DD`. Import products first, then sales and stock records. The preview shows the
valid rows and lists every rejected row with its reason; only valid rows are saved.
`products_with_errors.csv` has deliberate mistakes for showing the error messages.

The sample sales are dated up to the day the files were made. To get sample sales that fall inside
today's sales period, make them again:

```bash
python scripts/make_sample_csv.py
```

## No demonstration data

BALANSE is the official app, so it has no demonstration data: every store starts empty and holds only
the business's own records. A made-up set of fourteen products with a hand-worked answer key is kept for
the automated tests only (`tests/demo_fixture.py`); it is not part of the app. Products marked as
demonstration data in an older database file are removed when the app opens it.

## Formulas and rules

See `docs/FORMULAS.md`. It lists every formula, the five statuses with their order of precedence,
the boundary cases, and the nine places where the paper leaves a detail open and the prototype
had to choose.

## Tests

```bash
python -m pytest tests
```

138 automated tests: the calculations and classification against a hand-worked answer key,
boundary values, input checks, CSV imports, both storage back ends and alerts.

```bash
python scripts/make_test_log.py
```

Writes `docs/TEST_LOG.md`: test case, input, expected result, actual result, pass or fail.

`tests/browser_check.js` drives the running app in a real browser (it needs Node.js and
Playwright, and a fresh, empty database). It is optional.

## Project layout

```
app.py                      start here: navigation, optional password
balanse/engine.py           all formulas and classification rules (no Streamlit, no database)
balanse/validation.py       checks for forms, settings and CSV files
balanse/repository.py       storage: Supabase, or a local SQLite file when no credentials are set
balanse/services.py         load and analyze, save, import, alerts
tests/demo_fixture.py       made-up test products and their answer key (tests only, not in the app)
balanse/ui.py               shared screen pieces (status labels, formats, styles)
balanse/views_overview.py   Dashboard, Inventory, Stock Alerts, Reorder Recommendations
balanse/views_products.py   Product Details, Sales History, Data Input
balanse/views_misc.py       Settings
balanse/views_prices.py     Price Market page
balanse/price_market.py     Price Market figures (per stock unit, changes, money in stock, CSV check)
sql/schema.sql              database tables for Supabase
sample_data/                sample CSV files
scripts/                    make_sample_csv.py, make_test_log.py
tests/                      automated tests and the answer key (cases.py)
docs/                       FORMULAS.md, TEST_LOG.md
```

## Implemented

- Feature 1: product form, sale form, CSV import for products, sales and stock records, with a preview and checks for missing, negative, non-numeric, duplicate and conflicting values, bad dates and badly formed files
- Feature 2: average daily sales over in-stock days and days of supply, with an adjustable sales period and no division by zero
- Features 3 and 4: Stockout, Understock and Overstock detection by the Table 5 rules
- Feature 5: a plain-language reason for every status, with the numbers used and the rule that was met
- Feature 6: a suggested action for every status and a suggested reorder quantity to review
- Feature 7: dashboard, inventory table with search, sort and filters, Stock Alerts with Mark as reviewed
- Feature 8 (optional): stock and sales history chart per product
- Feature 9 (optional): estimated money tied up in excess stock
- Feature 10 (optional): simple projection of the run-out day against the lead time
- Supabase storage with a local fallback, optional password, sample CSV files, automated tests and a test log

## Not complete, and why

- **Supabase has not been tested against a real project.** No credentials were available. The Supabase code runs in the automated tests against a small stand-in that copies the calls it makes, which is not the same as the real service. Test it once with your project before a demonstration.
- **Streamlit Community Cloud deployment has not been tried.** The steps above follow Streamlit's process, but the app was only run locally.
- **Default limits are provisional.** The paper sets them after the interviews, and the interview answers in Appendix B give no numbers.
- **The product category is not final.** The paper chooses it from the interviews.
- **Usability, ease of understanding and usefulness (Table 8)** need real users and the SUS questionnaire. They cannot be tested by code.
- **Price Market** records and compares prices only (Stage 1 in docs/PRICE_MARKET_PROMPT.md). It predicts nothing and changes no status. An online project made before it needs sql/price_market.sql run once.
- **Sign-in is one shared password**, not separate user accounts.
- **Phones:** the layout was checked at phone width in a desktop browser only, not on a real phone.

## Future improvements

- Price Market Stages 2 and 3 (holding-cost and shortage-cost estimates, public price sources, demand forecasting), after the team's decisions
- Count units already on order in the suggested quantity (the paper notes the formula does not yet)
- Separate accounts and separate data per business
- Set the default limits and the category from the interview findings
- Export the alerts and suggestions as a printable report
- Per-product limits (for example a different maximum for slow sellers), if the interviews support it

## The earlier JavaScript prototype

An earlier browser-only version of Balanse (HTML, CSS and JavaScript, data in the browser) exists
separately. It is not part of this project and was not changed. This Python/Streamlit version
follows the research paper's stack and rules; the two use different formulas in places (the
earlier one used reorder points and safety stock, which the paper does not).
