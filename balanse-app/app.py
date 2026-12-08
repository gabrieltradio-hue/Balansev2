"""BALANSE: start here:  streamlit run app.py

Inventory risk and decision-support prototype for small and medium suppliers.
This file only wires things together: settings from .env, the sign-in screen,
the navigation and the pages. Calculations are in balanse/engine.py.
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()                      # reads .env when running on your own computer

# The app icon (the sidebar's balance scale); scripts/make_icon.py draws it
st.set_page_config(page_title="BALANSE", page_icon=str(Path(__file__).parent / "assets" / "balanse.png"), layout="wide")

from balanse import loading  # noqa: E402

# Made on every run, so the elements after it keep their positions. Filled before the slow
# imports below on the first run only, not on every click.
loader = st.empty()
if "_booted" not in st.session_state:
    loading.show(loader, first_open=True)

# On Streamlit Community Cloud, credentials come from the app's Secrets box instead of .env
try:
    for _key in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_KEY", "CURRENCY_SYMBOL", "BALANSE_EMAIL", "BALANSE_TZ"):
        if _key in st.secrets and not os.environ.get(_key):
            os.environ[_key] = str(st.secrets[_key])
except Exception:                  # no secrets file: nothing to copy
    pass

from balanse import session, ui, views_auth, views_misc, views_overview, views_prices, views_products, views_barcode  # noqa: E402
from balanse.repository import StorageError  # noqa: E402

st.session_state["_booted"] = True


def main() -> None:
    # Staying signed in is a convenience: if anything in it fails, the app carries on as if there were no saved login
    try:
        session.restore_from_cookie()      # a refreshed page signs in again from the saved login, before the sign-in screen is chosen
    except Exception:
        pass
    try:
        _run()
    finally:
        try:
            session.sync_cookies()         # keeps the saved login current (and deletes it after sign-out)
        except Exception:
            pass


def _run() -> None:
    # Nobody reaches a page before signing in: until then the app is only the sign-in screens
    if session.member() is None:
        loading.hide(loader)
    if views_auth.gate() is None:
        return

    pages = {
        "dashboard": st.Page(views_overview.dashboard, title="Dashboard", icon=":material/dashboard:", default=True),
        "inventory": st.Page(views_overview.inventory, title="Inventory", icon=":material/inventory_2:", url_path="inventory"),
        "stock_alerts": st.Page(views_overview.stock_alerts, title="Stock Alerts", icon=":material/notification_important:", url_path="stock-alerts"),
        "reorder": st.Page(views_overview.reorder_recommendations, title="Reorder", icon=":material/shopping_cart:", url_path="reorder"),
        "sales_history": st.Page(views_products.sales_history, title="Sales History", icon=":material/receipt_long:", url_path="sales-history"),
        "product_details": st.Page(views_products.product_details, title="Product Details", icon=":material/search:", url_path="product"),
        "data_input": st.Page(views_products.data_input, title="Data Input", icon=":material/upload_file:", url_path="data-input"),
        "barcode_scan": st.Page(views_barcode.barcode_page, title="Barcode Scan", icon=":material/barcode_scanner:", url_path="barcode-scan"),
        "price_market": st.Page(views_prices.price_market, title="Price Market", icon=":material/sell:", url_path="price-market"),
        "settings": st.Page(views_misc.settings_page, title="Settings", icon=":material/settings:", url_path="settings"),
    }
    st.session_state["_pages"] = pages
    navigation = st.navigation({
        # Product Details is opened from a product, so CSS hides its menu link
        "Monitor": [pages["dashboard"], pages["inventory"], pages["stock_alerts"], pages["reorder"], pages["sales_history"], pages["product_details"]],
        "System": [pages["data_input"], pages["barcode_scan"], pages["price_market"], pages["settings"]],
    })

    try:
        # The first load after opening the app or signing in (signing out clears the flag)
        if "_ready" not in st.session_state:
            loading.show(loader)
            ui.load()
            st.session_state["_ready"] = True
        loading.hide(loader)
        ui.sidebar()
        navigation.run()
    except StorageError as problem:
        loading.hide(loader, hold=False)
        st.error(f"The data could not be read or saved. {problem}")
        st.caption("Check your internet connection and the Supabase settings in .env, then use the button below.")
        if st.button("Try again"):
            ui.changed()
            ui.repo.clear()
            st.rerun()


main()
