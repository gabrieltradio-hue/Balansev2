"""Settings (limits, stores, team, bringing in data from this computer). The Price Market page is in views_prices.py."""
from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import streamlit as st

from . import services, session, ui
from .auth import AuthError
from .repository import LocalRepository, StorageError
from html import escape

from .engine import OPTIMAL, NO_SALES, OVERSTOCK, STOCKOUT, UNDERSTOCK


# ====================================================================== Settings
def settings_page() -> None:
    data = ui.page_header("Settings")
    current = data["settings"]
    owner = session.is_owner()
    if not owner:
        st.info("Only the business owner can change these limits. They are shown here so you know what the statuses are based on.")

    with st.form("settings"):
        a, b = st.columns(2)
        period = a.number_input("Sales period (days)", min_value=1, max_value=365, step=1, value=current.sales_period_days, disabled=not owner,
                                help="How many days of sales are used for average daily sales, ending today. "
                                     "A longer period smooths out single large orders; a shorter one reacts faster to change.")
        buffer_days = b.number_input("Buffer days", min_value=0, max_value=365, step=1, value=current.buffer_days, disabled=not owner,
                                     help="Extra days of stock you want on top of the lead time, as a simple safety margin. "
                                          "Below lead time + buffer days, a product is Understock risk.")
        maximum = a.number_input("Maximum days of supply", min_value=1, max_value=3650, step=1, value=current.max_days_of_supply, disabled=not owner,
                                 help="The most days of stock you want to hold. Above this, a product is Overstock risk.")
        target = b.number_input("Target days of supply", min_value=1, max_value=3650, step=1, value=current.target_days_of_supply, disabled=not owner,
                                help="How many days of sales you want stock to cover after reordering. Used for the suggested reorder quantity.")
        submitted = st.form_submit_button("Save settings", type="primary", disabled=not owner)
    if submitted:
        saved, errors, warnings = services.save_settings(ui.repo(), {
            "sales_period_days": period, "buffer_days": buffer_days,
            "max_days_of_supply": maximum, "target_days_of_supply": target})
        if errors:
            st.error("The settings were not saved:")
            for problem in errors:
                st.error(problem)
        else:
            ui.changed()
            for warning in warnings:
                ui.flash(warning, "warning")
            ui.flash("Settings saved. Every product has been recalculated.")
            st.rerun()

    if owner:
        _stores_card()
        if session.mode() != "local":
            _team_card()
            _bring_in_card()


def _stores_card() -> None:
    """Rename or delete the stores. Adding a store is done from the sidebar."""
    all_stores = ui.stores()
    here = ui.current_store()
    with ui.card("stores", "Stores"):
        for store in all_stores:
            sid = store["id"]
            cols = st.columns([4, 1.2, 1.2] if len(all_stores) > 1 else [4, 1.2], vertical_alignment="center", gap="small")
            new_name = cols[0].text_input("Store name", value=store["name"], key=f"store-name-{sid}", label_visibility="collapsed", max_chars=60)
            if cols[1].button("Rename", key=f"store-rename-{sid}", disabled=new_name.strip() == store["name"], use_container_width=True):
                try:
                    ui.repo().rename_store(sid, new_name)
                except StorageError as problem:
                    st.error(str(problem))
                else:
                    ui.stores_changed()
                    ui.flash(f"Store renamed to '{' '.join(new_name.split())}'.")
                    st.rerun()
            if len(all_stores) > 1:
                with cols[2].popover("Delete", use_container_width=True):
                    st.write(f"Delete **{store['name']}** with all its products, sales records, stock records and alerts? This cannot be undone.")
                    sure = st.checkbox("Yes, delete it", key=f"store-delete-sure-{sid}")
                    if st.button("Delete store", disabled=not sure, key=f"store-delete-go-{sid}", type="primary"):
                        try:
                            ui.repo().delete_store(sid)
                        except StorageError as problem:
                            st.error(str(problem))
                        else:
                            ui.stores_changed()
                            if sid == here["id"]:
                                st.session_state.pop("store_id", None)
                                st.session_state.pop("store_pick", None)
                                ui.changed()
                            ui.flash(f"Store '{store['name']}' deleted.")
                            st.rerun()


def _team_card() -> None:
    """Owner only: the join code staff use to sign up, and the people in the business."""
    accounts, me = session.accounts(), session.member()
    with ui.card("team", "Team"):
        cols = st.columns([3, 1.4], vertical_alignment="center")
        cols[0].markdown(f'<div class="bal-joincode">Join code <b>{escape(me.join_code or "-")}</b></div>', unsafe_allow_html=True)
        with cols[1].popover("New code", use_container_width=True):
            st.write("Make a new join code? The current code stops working. People who already joined keep their access.")
            if st.button("Make a new code", key="new-code", type="primary"):
                try:
                    me.join_code = accounts.new_join_code()
                    ui.flash("New join code made. The old one no longer works.")
                    st.rerun()
                except AuthError as problem:
                    st.error(str(problem))
        try:
            people = accounts.team()
        except AuthError as problem:
            st.error(str(problem))
            return
        for person in people:
            label = person["display_name"] or person["email"]
            row = st.columns([3, 1.2, 1.4], vertical_alignment="center")
            row[0].markdown(f'<div class="bal-person"><b>{escape(label)}</b><span>{escape(person["email"])}</span></div>', unsafe_allow_html=True)
            row[1].markdown(f'<span class="bal-role">{"Owner" if person["role"] == "owner" else "Staff"}</span>', unsafe_allow_html=True)
            if person["role"] == "staff":
                with row[2].popover("Remove", use_container_width=True):
                    st.write(f"Remove {label}? They can no longer open this business. Their account stays, and the records they entered are kept.")
                    if st.button("Remove", key=f"remove-{person['user_id']}", type="primary"):
                        try:
                            accounts.remove_member(person["user_id"])
                            ui.flash(f"{label} removed.")
                            st.rerun()
                        except AuthError as problem:
                            st.error(str(problem))


def _local_files() -> list:
    """Places an older Balanse kept its data on this computer."""
    places = [os.environ.get("BALANSE_LOCAL_DB", ""), str(Path(os.environ.get("APPDATA", str(Path.home()))) / "Balanse" / "balanse_local.db")]
    found = []
    for place in places:
        if place and Path(place).is_file() and Path(place).resolve() not in [f.resolve() for f in found]:
            found.append(Path(place))
    return found


@contextmanager
def open_copy(path):
    """Open a COPY of a local data file as a LocalRepository. Opening a Balanse file upgrades its tables and removes
    old demonstration products, so the original is never opened: the copy is, and it is deleted afterwards."""
    folder = tempfile.mkdtemp(prefix="balanse-copy-")
    repo = None
    try:
        copy = Path(folder) / "balanse_local.db"
        try:
            shutil.copy2(str(path), str(copy))
        except OSError as problem:
            raise StorageError(f"The data file could not be read ({problem}).") from problem
        repo = LocalRepository(str(copy))
        yield repo
    finally:
        if repo is not None:
            try:
                repo._db.close()
            except Exception:
                pass
        shutil.rmtree(folder, ignore_errors=True)


def _summary(path) -> str:
    try:
        with open_copy(path) as repo:
            parts = []
            for store in repo.list_stores():
                repo.use_store(store["id"])
                n = len(repo.list_products())
                if n:
                    parts.append(f"{store['name']}: {n} products")
            return "; ".join(parts)
    except StorageError:
        return ""


def _bring_in_card() -> None:
    """Owner only: copy the stores, products, sales and stock history kept on this computer into the online account."""
    with ui.card("bring-in", "Bring in data from this computer"):
        st.markdown('<div class="bal-note" style="margin:0 0 6px">Copies the stores, products, sales records and stock records that an older '
                    'Balanse kept on this computer into your online account, so they appear on every device. Products already '
                    'in the account are skipped, so nothing is counted twice. The file on this computer is not changed.</div>',
                    unsafe_allow_html=True)
        options = {str(f): f"{f}  ({_summary(f) or 'no products'})" for f in _local_files()}
        choice = st.radio("Data file", list(options), format_func=lambda k: options[k], key="bring-in-file") if options else None
        uploaded = st.file_uploader("Or choose a Balanse data file (balanse_local.db)", type=["db"], key="bring-in-upload")
        upload_dir = None
        try:
            if uploaded is not None:
                upload_dir = tempfile.mkdtemp(prefix="balanse-upload-")
                temp = Path(upload_dir) / "uploaded.db"
                temp.write_bytes(uploaded.getvalue())
                choice = str(temp)
                st.caption(_summary(temp) or "This file has no products.")
            if choice and st.button("Bring in this data", key="bring-in-go", type="primary"):
                try:
                    with st.spinner("Copying to your online account..."):
                        with open_copy(choice) as source:
                            counts = services.copy_into(source, ui.repo())
                except StorageError as problem:
                    st.error(f"Nothing more was copied. {problem}")
                    return
                _bring_in_done(counts)
        finally:
            if upload_dir:
                shutil.rmtree(upload_dir, ignore_errors=True)


def _bring_in_done(counts: dict) -> None:
    ui.stores_changed()
    ui.changed()
    new_stores = counts["stores"]
    message = f"Brought in {counts['products']} products with {counts['sales']:,} sales records and {counts['stock']:,} stock records"
    if new_stores:
        message += f" ({new_stores} new store{'s' if new_stores != 1 else ''})"
    message += f". {counts['skipped']} products were already in the account and were skipped." if counts["skipped"] else "."
    ui.flash(message)
    st.rerun()
