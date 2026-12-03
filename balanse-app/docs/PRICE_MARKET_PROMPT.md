# Price Market: planning and build prompt

You are planning and building the Price Market page of BALANSE. Everything you need is below; you see
nothing else. Use only these facts. Never invent prices, sources, thresholds or quotes.

=== PROJECT ===

BALANSE is a web-based inventory risk and decision-support system for small and medium suppliers (Python,
Streamlit, Supabase). For each product it works out average daily sales and days of supply, compares them with
the lead time and the owner's limits, and shows one of five statuses (Stockout risk, Understock risk, Optimal,
Overstock risk, No recent sales) with the reason and a suggested action. It is rule-based arithmetic: no AI,
no machine learning, no forecasting. It never orders or changes stock by itself. Each business's data is
private to it (Supabase row rules). The owner can delete and change settings; staff record day-to-day data.

=== EVIDENCE: three sources, kept apart ===

A. Specialist interview, full transcript read (inventory and forecasting specialist):
1. Small companies do not know their **holding cost** or their **shortage cost**, so standard inventory models
   cannot be applied to them. "Most of the companies don't know what is that cost."
2. Holding cost is made of: storage space, people to look after the stock, monitoring, insurance, and above all
   the **opportunity cost** of money tied up in stock. Shortage cost is the **lost sale** when a customer finds
   nothing and goes elsewhere. Every inventory model balances these two, and the balance differs per company.
3. Price information is **very sensitive**: companies do not share prices or costs comfortably.
4. Every business sees price fluctuations, from competition (micro) and from shortages, inflation and other
   large events (macro). These are **very hard to predict**.
5. He called the prototype **"very reactive"**. He would record price information along with the sales history,
   forecast demand over the **lead time**, and use that forecast for the safety stock and the reorder point,
   made "as automatic as possible". Lead time can differ per product.

B. Earlier specialist, known only from a summary (not a transcript): suggested limiting the scope to
   non-perishable goods (spoilage and losses, fad items). Team decision, 2026-12-04: the Price Market is NOT
   limited to non-perishable goods; it takes prices for any product. They also suggested keeping price units flexible (kilo, crate, box, piece),
   connecting prices to the money tied up in storage, testing with the real records of one existing business,
   and (for demand, not price) a Monte Carlo simulation.

C. Public price sources a member collected, **not yet verified by the team**: AnoMura open data (palengke and
   grocery prices, CSV/JSON), Direct Dataset (price monitoring), LowPriceDito (store price comparison),
   Department of Agriculture Bantay Presyo, PSA retail price survey, "Philippines: monthly food price estimates
   by product and market", DTI price monitoring. Before any is used, check and write down for each: who
   publishes it, download format, terms of use, which goods (fresh food or packaged goods), the unit of each
   price, how often it updates and how far back it goes. These are **retail or market prices**: use them only
   as a reference beside a product, never in place of what the business pays its supplier.

=== OPEN QUESTIONS (ask the team; do not assume) ===

* "Record price information with the sales history" (A5): the business's own **selling** price, the
  **supplier** price, or both?
* Forecasting (A5) goes against the project's current rule-based scope. Adding it is a team decision, and
  B's Monte Carlo suggestion belongs to that same decision.
* Neither specialist gave a rule for when a price change is **significant**. Show the change; label nothing.
* Who sees supplier prices (A3): every member of the business, or the owner only?

=== WHAT TO BUILD ===

Stage 1 (build now):
1. **Record a price**: product, kind (supplier price, or market price for reference), supplier or market name,
   price in pesos, the unit it is quoted per (piece, pack, box, case, crate, sack, kg, ...), **how many of the
   product's stock units that unit holds** (required, no default: a case may be 12 or 24), the date, and the
   source (delivery receipt number, invoice, DTI bulletin, ...). An optional note.
2. **Per stock unit**: every price is also shown per the unit the product's stock is counted in, so prices
   quoted per case and per piece can be compared.
3. **Plain facts per product**: latest supplier price, the previous price from the **same supplier**, and the
   change in pesos and percent; the cheapest latest supplier price; the latest market price beside it. No
   colours for up or down, no labels such as "significant", no predictions.
4. **History** per product: a line per supplier over time, per stock unit, and the list of records.
5. **Money in stock** at the latest supplier prices (A2's opportunity cost made visible), saying how many of
   the products have a price. The product's recorded unit cost is not changed and the status rules are not
   touched.
6. **Import** prices from a CSV file (exact product names; the date and source are required; rejected rows are
   listed with the reason). No live connection to any outside website.
7. Staff may record prices; only the owner deletes them (as with sales records). Prices stay inside the business.

Stage 2 (after the team decides):
* A **holding-cost worksheet** for the owner, built from A2's parts (space, people, insurance, money tied up):
  the owner's own estimate, shown as an estimate, then the monthly cost of overstock at that rate.
* A **shortage-cost** view (A1, A2): profit lost per unit short, from the selling price and the cost.
* Importers for the public sources in C that pass the checks above.
* Prices from purchase invoices through the Data Conversion Assistant.

Stage 3 (only if the team approves forecasting):
* Demand over the lead time, safety stock and reorder point (A5), as its own feature, explainable step by step,
  never changing the five statuses without approval.

=== RULES ===

* Every price has a date, a unit, a stock-unit quantity and a source. Market prices are references only.
* Say "estimate" for anything worked out. Never "buy now", never a price forecast.
* Do not change engine.py or the five statuses.
* Look like the rest of BALANSE: cards, figure tiles, the plain table style, the dashboard chart style.
* Test both storage back ends and the CSV import. The real Supabase rules can only be checked on Supabase.
