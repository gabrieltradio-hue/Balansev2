"""The Price Market page: record supplier and market prices, compare them per stock unit, see each product's
price history, and the money in stock at the latest prices. The figures come from balanse/price_market.py;
nothing here changes a product, a stock quantity or a status."""
from __future__ import annotations

import io
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import price_market as pm
from . import clock, session, ui
from .repository import StorageError
from .validation import read_csv

LINE_COLORS = ["#0F1B2D", "#2F6FE0", "#62769A", "#5B7A86", "#A9B6C9"]
TEMPLATE = ("product_name,price,unit,units_per_unit,supplier_or_market,kind,date,source,note\n"
            "Cooking Oil 1 L,1200,case,12,Metro Wholesale,supplier,2026-11-20,DR-2290,\n")


def _per_unit(p) -> str:
    return f"{ui.money(pm.per_stock_unit(p))}"


def _quoted(p) -> str:
    """How the price was written: ₱480.00 per case of 24."""
    units = p["units_per_price_unit"]
    of = "" if units == 1 else f" of {ui.units(units)}"
    return f"{ui.money(p['recorded_price'])} per {p['price_unit']}{of}"


def _change(s) -> str:
    if s["latest"] is None:
        return ""
    if s["previous"] is None:
        return '<small>First price</small>'
    sign = "+" if s["change"] > 0 else "−" if s["change"] < 0 else ""
    return (f'{sign}{ui.money(abs(s["change"]))}<small>{sign}{abs(s["change_pct"]):.1f}% since '
            f'{s["previous"]["date_recorded"]:%b %d}</small>')


def _price_cell(p, show_quote: bool = True) -> str:
    """The price per stock unit, who and when, and how it was quoted when that differs."""
    quote = f'<small>{escape(_quoted(p))}</small>' if show_quote and p["units_per_price_unit"] != 1 else ""
    return f'{_per_unit(p)}<small>{escape(p["market_or_supplier"])} · {p["date_recorded"]:%b %d}</small>{quote}'


def _prices() -> list[dict] | None:
    try:
        return ui.repo().list_prices()
    except StorageError:
        st.error("The prices could not be read. If BALANSE runs online, the owner runs sql/price_market.sql once in "
                 "Supabase (SQL Editor) to add the price columns and rules, then opens this page again.")
        return None


def price_market() -> None:
    data = ui.page_header("Price Market")
    products = data["products"]
    if not products:
        ui.empty_state()
        return
    prices = _prices()
    if prices is None:
        return
    rows = pm.summaries(products, prices)
    money = pm.money_in_stock(rows)
    latest_day = max((p["date_recorded"] for p in prices), default=None)
    st.markdown(ui.figs([
        ("Products priced", f"{money['priced']} of {money['products']}", ""),
        ("Money in stock", ui.peso0(money["at_latest"]) if money["priced"] else "n/a",
         f"at latest supplier prices, {money['priced']} priced products" if money["priced"] else "No supplier prices yet"),
        ("Prices recorded", str(len(prices)), ""),
        ("Latest price", f"{latest_day:%b %d, %Y}" if latest_day else "n/a", ""),
    ]), unsafe_allow_html=True)

    _latest_table(rows)
    left, right = st.columns([1.15, 1], gap="medium")
    with left:
        _history(products, prices)
    with right:
        _record_form(products)
    _import(products)


# ---------------------------------------------------------------- latest prices
def _latest_table(rows: list[dict]) -> None:
    priced = [r for r in rows if r["records"]]
    with ui.card("prices-latest", "Latest prices"):
        if not priced:
            st.markdown('<div class="bal-note">No prices yet. Record one below, import a prices CSV file, or add a '
                        '<code>supplier_price</code> column when you import products in Data Input.</div>', unsafe_allow_html=True)
            return
        body = []
        for r in sorted(priced, key=lambda r: r["name"].lower()):
            latest, cheap, market = r["latest"], r["cheapest"], r["market"]
            latest_cell = _price_cell(latest) if latest else '<small>No supplier price</small>'
            cheap_cell = (_price_cell(cheap, show_quote=False) if cheap and r["suppliers"] > 1 else '<small>One supplier</small>' if cheap else "")
            market_cell = _price_cell(market, show_quote=False) if market else ""
            body.append(f'<tr><td>{escape(r["name"])}</td><td class="r">{latest_cell}</td><td class="r">{_change(r)}</td>'
                        f'<td class="r">{cheap_cell}</td><td class="r">{market_cell}</td><td class="r">{ui.money(r["unit_cost"])}</td></tr>')
        st.markdown('<style>table.bal-prices td small { white-space:nowrap; }</style>'
                    '<div class="bal-tablewrap"><table class="bal bal-prices"><thead><tr><th>Product</th><th class="r">Latest supplier price</th>'
                    '<th class="r">Change</th><th class="r">Cheapest supplier</th><th class="r">Market price</th>'
                    f'<th class="r">Unit cost in BALANSE</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>',
                    unsafe_allow_html=True)
        unpriced = len(rows) - len(priced)
        st.markdown(f'<div class="bal-note">Every price is per stock unit. {unpriced} product{"s have" if unpriced != 1 else " has"} no price yet.'
                    if unpriced else '<div class="bal-note">Every price is per stock unit.', unsafe_allow_html=True)


# ---------------------------------------------------------------- history of one product
def _history(products: list[dict], prices: list[dict]) -> None:
    priced_ids = {p["product_id"] for p in prices}
    choices = [p for p in products if p["id"] in priced_ids]
    with ui.card("prices-history", "Price history"):
        if not choices:
            st.markdown('<div class="bal-note">A product\'s prices over time appear here once it has a price.</div>', unsafe_allow_html=True)
            return
        names = {p["id"]: p["name"] for p in choices}
        chosen = st.selectbox("Product", list(names), format_func=names.get, key="price-history-product", label_visibility="collapsed")
        records = pm.history(chosen, prices)
        figure = go.Figure()
        lines = {}
        for r in records:
            lines.setdefault((r["price_kind"], r["market_or_supplier"]), []).append(r)
        for i, ((kind, where), points) in enumerate(sorted(lines.items(), key=lambda kv: (kv[0][0] != "supplier", kv[0][1].lower()))):
            figure.add_trace(go.Scatter(
                x=[p["date_recorded"] for p in points], y=[p["per_unit"] for p in points], name=f"{where}{' (market)' if kind == 'market' else ''}",
                mode="lines+markers", line=dict(color=LINE_COLORS[i % len(LINE_COLORS)], width=2, dash="dot" if kind == "market" else "solid"),
                marker=dict(size=7), hovertemplate=f"{escape(where)}<br>%{{x|%b %d, %Y}}<br>{ui.currency()}%{{y:,.2f}} per stock unit<extra></extra>"))
        ui.chart_style(figure, 240, margin=dict(l=0, r=0, t=6, b=0), showlegend=True,
                       legend=dict(orientation="h", y=-0.22, x=0, font=dict(size=11)))
        figure.update_yaxes(tickprefix=ui.currency())
        st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})
        owner = session.is_owner()
        for r in reversed(records):
            columns = st.columns([3.2, 1.3, .9] if owner else [3.2, 1.3], vertical_alignment="center", gap="small")
            columns[0].markdown(f'<div class="bal-nm">{escape(r["market_or_supplier"])}'
                                f'{" · market" if r["price_kind"] == "market" else ""}</div>'
                                f'<div class="bal-why">{r["date_recorded"]:%b %d, %Y} · {escape(_quoted(r))} · {escape(r["data_source"])}'
                                f'{" · " + escape(r["note"]) if r.get("note") else ""}</div>', unsafe_allow_html=True)
            columns[1].markdown(f'<div class="bal-mono" style="text-align:right">{_per_unit(r)}</div>', unsafe_allow_html=True)
            if owner:
                with columns[2].popover("Delete", use_container_width=True):
                    st.write(f"Delete this {r['market_or_supplier']} price from {r['date_recorded']:%b %d, %Y}? This cannot be undone.")
                    if st.button("Delete price", key=f"price-del-{r['id']}", type="primary"):
                        try:
                            ui.repo().delete_price(r["id"])
                            ui.flash("Price deleted.")
                        except StorageError as problem:
                            ui.flash(f"The price could not be deleted. {problem}", "error")
                        st.rerun()


# ---------------------------------------------------------------- record one price
def _record_form(products: list[dict]) -> None:
    names = {p["id"]: p["name"] for p in products}
    n = st.session_state.get("price_form_n", 0)      # bumped after a successful save, which gives a fresh, empty form
    with ui.card("prices-add", "Record a price"):
        with st.form(f"price-add-{n}", border=False, clear_on_submit=False):
            product = st.selectbox("Product", list(names), format_func=names.get, index=None, placeholder="Choose a product", key=f"price-product-{n}")
            kind = st.segmented_control("Kind", list(pm.KINDS), format_func=pm.KINDS.get, default="supplier", key=f"price-kind-{n}")
            where = st.text_input("Supplier or market", placeholder="e.g. Metro Wholesale", max_chars=pm.MAX_NAME, key=f"price-where-{n}")
            a, b, c = st.columns(3)
            price = a.number_input(f"Price ({ui.currency()})", min_value=0.0, value=None, step=1.0, format="%.2f", placeholder="0.00", key=f"price-amount-{n}")
            unit = b.selectbox("Per", pm.UNITS, index=None, placeholder="unit", accept_new_options=True, key=f"price-unit-{n}")
            units = c.number_input("Stock units in it", min_value=0.0, value=None, step=1.0, format="%g", placeholder="e.g. 12",
                                   help="How many of the units you count this product's stock in. A case of 12 bottles, "
                                        "when stock is counted in bottles: 12. Stock counted in cases: 1.", key=f"price-units-{n}")
            d, e = st.columns([1, 1.6])
            when = d.date_input("Date", value=clock.today(), max_value=clock.today(), format="YYYY-MM-DD", key=f"price-date-{n}")
            source = e.text_input("Source", placeholder="e.g. DR-2290, invoice, price list", max_chars=pm.MAX_SOURCE, key=f"price-source-{n}")
            note = st.text_input("Note (optional)", max_chars=pm.MAX_NOTE, key=f"price-note-{n}")
            submitted = st.form_submit_button("Save price", type="primary", use_container_width=True)
        if submitted:
            clean, problems = pm.validate_price({"product_id": product, "price_kind": kind or "supplier", "market_or_supplier": where,
                                                 "recorded_price": price, "price_unit": unit, "units_per_price_unit": units,
                                                 "date_recorded": when, "data_source": source, "note": note})
            if problems:
                st.error(" ".join(problems))
                return
            try:
                ui.repo().insert_prices([clean])
            except StorageError as problem:
                st.error(f"The price could not be saved. {problem} If BALANSE runs online, the owner runs sql/price_market.sql "
                         "once in Supabase.")
                return
            st.session_state["price_form_n"] = n + 1
            ui.flash(f"Price saved for {names[product]}: {ui.money(pm.per_stock_unit(clean))} per stock unit.")
            st.rerun()


# ---------------------------------------------------------------- import a CSV of prices
def _import(products: list[dict]) -> None:
    with ui.card("prices-import", "Import prices"):
        top = st.columns([3, 1.2], vertical_alignment="bottom")
        uploaded = top[0].file_uploader("Prices CSV", type=["csv"], key="price-csv", label_visibility="collapsed")
        top[1].download_button("CSV template", TEMPLATE, file_name="balanse_prices_template.csv", mime="text/csv", use_container_width=True)
        if uploaded is None:
            return
        frame, problem = read_csv(io.BytesIO(uploaded.getvalue()))
        if problem:
            st.error(problem)
            return
        by_name = {p["name"].lower(): p for p in products}
        valid, rejected, problems = pm.check_prices_csv(frame, products_by_name=by_name)
        if problems:
            st.error(" ".join(problems))
            return
        st.markdown(f'<div class="bal-note">{len(valid)} price{"s" if len(valid) != 1 else ""} ready, '
                    f'{len(rejected)} row{"s" if len(rejected) != 1 else ""} with a problem.</div>', unsafe_allow_html=True)
        if rejected:
            st.dataframe(pd.DataFrame(rejected), hide_index=True, use_container_width=True)
        if valid and st.button(f"Save {len(valid)} price{'s' if len(valid) != 1 else ''}", type="primary", key="price-import-save"):
            try:
                ui.repo().insert_prices(valid)
            except StorageError as problem:
                st.error(f"The import stopped. Some rows may already have been saved. Check the price list before importing the file again. {problem}")
                return
            st.session_state.pop("price-csv", None)
            ui.flash(f"{len(valid)} price{'s' if len(valid) != 1 else ''} saved.")
            st.rerun()
