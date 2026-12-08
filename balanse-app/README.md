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

The app opens in your browser at http://localhost:8501. It needs the Supabase details in `.env` (see below);
without them it says what is missing. Once you sign in, the business starts empty: add products or import CSV files
in **Data Input**. Sample CSV files to try the import with are in `sample_data/`. For development only,
`BALANSE_MODE=local` keeps data in a file called `balanse_local.db` in this folder, with no sign-in.

## Connect Supabase

1. Create a free project at https://supabase.com.
2. Open **SQL Editor → New query**, paste everything from `sql/schema.sql`, and press **Run**.
3. Open **Project Settings → API**. Copy the **Project URL** and the public **anon** (or **publishable**) key.
4. Copy `.env.example` to `.env` and fill in:

   ```
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_ANON_KEY=your-anon-or-publishable-key
   ```

   Optional settings, in the same file:

   - `BALANSE_EMAIL=on` (or `off`). Use `off` while the Supabase project sends no email: new accounts then open
     straight away, and "Forgot password?" is hidden.
   - `CURRENCY_SYMBOL=₱` for the money symbol.
   - `BALANSE_TZ=Asia/Manila` for the time zone that sets "today" (this is the default).

5. Start the app again. An owner creates a business; staff then join it with a join code. Add a product, and
   check that it appears in the `products` table in Supabase's **Table Editor**.

The anon key is public, so it is safe inside the app. The data is protected by the Row Level Security rules
in `sql/schema.sql`, which let each signed-in person reach only their own business's data. The service_role
(secret) key is different: it bypasses those rules, so the app refuses it. Do not use it, do not put any key
in code, do not commit `.env`, and do not share it.

Free Supabase projects pause after a period without use. Open the Supabase dashboard and restore
the project if the app reports that it cannot read the data.

## Put it online with Streamlit Community Cloud

1. Put the code in a GitHub repository. The app is in the `balanse-app` folder of `gabrieltradio-hue/Balansev2`
   (branch `main`). `.gitignore` already keeps `.env` and the local data file out.
2. Go to https://share.streamlit.io, sign in with GitHub, and choose **Create app**.
3. Pick the repository and branch, and set **Main file path** to `balanse-app/app.py`. Open **Advanced settings**
   and choose Python 3.12.
4. In **Advanced settings → Secrets**, paste (see `.streamlit/secrets.toml.example`):

   ```toml
   SUPABASE_URL = "https://your-project.supabase.co"
   SUPABASE_ANON_KEY = "your-anon-or-publishable-key"
   BALANSE_EMAIL = "on"
   ```

5. Press **Deploy**.

Things to know:

- **Use Supabase online.** Without it the app saves to a local file, and Streamlit Cloud wipes that file whenever the app restarts.
- **Free apps are public.** Anyone can load the page, but the data is protected by Supabase sign-in. In Supabase,
  open **Authentication → URL Configuration** and set the **Site URL** to the app's `*.streamlit.app` address.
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
| Barcode Scan | Scan a product's barcode label with the camera to record a sale or added stock; a second tab prints barcode labels |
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

Automated tests: the calculations and classification against a hand-worked answer key, boundary values,
input checks, CSV imports, both storage back ends, alerts and the sign-in rules. One barcode-label test is
skipped unless `reportlab` is installed.

```bash
python scripts/make_test_log.py
```

Writes `docs/TEST_LOG.md`: test case, input, expected result, actual result, pass or fail.

`tests/browser_check.js` drives the running app in a real browser (it needs Node.js and
Playwright, and a fresh, empty database). It is optional.

## Project layout

```
app.py                          start here: navigation, sign-in screens and the pages
run_balanse.py                  starts the packaged desktop version (Balanse.exe) in its own window
balanse/__init__.py             package marker with a one-line summary
balanse/auth.py                 accounts: sign in, create an account, join a business, reset a password (Supabase Auth)
balanse/session.py              which mode runs (online, preview, local or unconfigured) and who is signed in
balanse/views_auth.py           the sign-in, account creation, email code and password reset screens
balanse/loading.py              the loading screen shown while the app starts
balanse/clock.py                "today", in the time zone named by BALANSE_TZ (default Asia/Manila)
balanse/engine.py               all formulas and classification rules (no Streamlit, no database)
balanse/validation.py           checks for forms, settings and CSV files
balanse/repository.py           storage: Supabase, or a local SQLite file in BALANSE_MODE=local
balanse/services.py             load and analyze, save, import, alerts
balanse/ui.py                   shared screen pieces (status labels, formats, styles)
balanse/views_overview.py       Dashboard, Inventory, Stock Alerts, Reorder Recommendations
balanse/views_products.py       Product Details, Sales History, Data Input
balanse/views_misc.py           Settings (limits, stores, team, importing data from this computer)
balanse/views_prices.py         Price Market page
balanse/price_market.py         Price Market figures (per stock unit, changes, money in stock, CSV check)
balanse/barcode_logic.py        barcode scanning and label logic that needs no Streamlit (Code 128 encoder)
balanse/views_barcode.py        Barcode Scan page: scan to record a sale or stock, and print labels
balanse/barcode_scanner_component/   the camera scanner component (index.html)
sql/schema.sql                  database tables and Row Level Security rules for Supabase
sql/price_market.sql            Price Market table, for a project made before it was built
sample_data/                    sample CSV files
scripts/                        make_sample_csv.py, make_test_log.py, make_icon.py, make_build_env.py
tests/                          automated tests and the answer key (cases.py)
tests/demo_fixture.py           made-up test products and their answer key (tests only, not in the app)
tests/fake_supabase.py          in-memory stand-in for Supabase, used by the tests and preview mode
docs/                           FORMULAS.md, TEST_LOG.md, CODE_WALKTHROUGH.md, BARCODE_SCANNING.md, PRICE_MARKET_PROMPT.md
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
- Supabase storage, per-person sign-in with one business per owner and staff join codes, sample CSV files, automated tests and a test log

## Not complete, and why

- **The automated tests use a stand-in for Supabase.** The live app runs on Streamlit Community Cloud with a real Supabase project, but the tests run against a small stand-in (`tests/fake_supabase.py`). The security rules in `sql/schema.sql` are only enforced, and so only really tested, by Supabase itself.
- **Default limits are provisional.** The paper sets them after the interviews, and the interview answers in Appendix B give no numbers.
- **The product category is not final.** The paper chooses it from the interviews.
- **Usability, ease of understanding and usefulness (Table 8)** need real users and the SUS questionnaire. They cannot be tested by code.
- **Price Market** records and compares prices only (Stage 1 in docs/PRICE_MARKET_PROMPT.md). It predicts nothing and changes no status. An online project made before it needs sql/price_market.sql run once.
- **Phones:** the layout was checked at phone width in a desktop browser only, not on a real phone.

## Future improvements

- Price Market Stages 2 and 3 (holding-cost and shortage-cost estimates, public price sources, demand forecasting), after the team's decisions
- Count units already on order in the suggested quantity (the paper notes the formula does not yet)
- Set the default limits and the category from the interview findings
- Export the alerts and suggestions as a printable report
- Per-product limits (for example a different maximum for slow sellers), if the interviews support it

## The earlier JavaScript prototype

An earlier browser-only version of Balanse (HTML, CSS and JavaScript, data in the browser) exists
separately. It is not part of this project and was not changed. This Python/Streamlit version
follows the research paper's stack and rules; the two use different formulas in places (the
earlier one used reorder points and safety stock, which the paper does not).
