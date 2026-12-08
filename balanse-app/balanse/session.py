"""Who is signed in, and where their data is. One of these modes, chosen when the app starts:

  online        Supabase is set up in .env (SUPABASE_URL and SUPABASE_ANON_KEY): every person signs in,
                and the same account works on any device. This is how Balanse runs for real.
  preview       BALANSE_MODE=preview: the same sign-in screens and rules, on an in-memory stand-in for
                Supabase (tests/fake_supabase.py). For trying the screens before a project exists.
                Nothing is saved when the app stops. Never used in an installed app.
  local         BALANSE_MODE=local: the older single-computer mode, a local file and no sign-in.
                For development and the automated browser check only.
  unconfigured  none of the above: the app explains what is missing instead of opening.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import streamlit as st
import streamlit.components.v1 as components

from . import auth
from .auth import Accounts, AuthError, Member
from .repository import LocalRepository, Repository, SupabaseRepository

# the single-computer mode has no accounts; it behaves as the owner
LOCAL_OWNER = Member(user_id="local", email="", display_name="", role="owner", business_id=0, business_name="This computer")


def mode() -> str:
    chosen = (os.environ.get("BALANSE_MODE") or "").strip().lower()
    if chosen in ("local", "preview"):
        return chosen
    try:
        auth.online_settings()
        return "online"
    except AuthError:
        return "unconfigured"


def setup_problem() -> str:
    try:
        auth.online_settings()
        return ""
    except AuthError as problem:
        return str(problem)


@st.cache_resource(show_spinner=False)
def _preview_backend():
    """One shared stand-in project for the whole preview run (like one Supabase project)."""
    from tests.fake_supabase import FakeBackend    # development only: not part of an installed app
    return FakeBackend()


def preview_backend():
    return _preview_backend() if mode() == "preview" else None


def accounts() -> Accounts:
    """This session's connection to the online database (one per app window or browser tab)."""
    kept = st.session_state.get("_accounts")
    if kept is not None and type(kept) is not Accounts:
        # Streamlit reloaded balanse.auth after an update (a new deploy on Streamlit Cloud), but this
        # session still holds an object made from the old code. Its errors would be the old AuthError,
        # which the screens no longer recognise, so the app crashed. Rebuild it on the same connection,
        # so whoever is signed in stays signed in.
        st.session_state["_accounts"] = Accounts(kept.client)
    if "_accounts" not in st.session_state:
        if mode() == "preview":
            from tests.fake_supabase import FakeSupabase
            st.session_state["_accounts"] = Accounts(FakeSupabase(_preview_backend()))
        else:
            st.session_state["_accounts"] = Accounts(auth.connect())
    return st.session_state["_accounts"]


def member() -> Optional[Member]:
    if mode() == "local":
        return LOCAL_OWNER
    return st.session_state.get("member")


def sign_in_step() -> str:
    """The sign-in screen saved in the page address (?step=confirm or ?step=reset), so a refresh
    still shows the place to type an emailed code. Only the step is saved, never the email."""
    step = st.query_params.get("step", "")
    return step if step in ("confirm", "reset") else ""


def set_sign_in_step(view: str) -> None:
    if view in ("confirm", "reset"):
        st.query_params["step"] = view
    elif "step" in st.query_params:
        del st.query_params["step"]


def set_member(signed_in: Optional[Member]) -> None:
    st.session_state["member"] = signed_in
    if signed_in is not None:
        st.session_state.pop("_clear_cookies", None)


def is_owner() -> bool:
    signed_in = member()
    return bool(signed_in and signed_in.is_owner)


def repository() -> Repository:
    """The storage for this session: the signed-in person's business online, or the local file."""
    if mode() == "local":
        return LocalRepository((os.environ.get("BALANSE_LOCAL_DB") or "balanse_local.db").strip())
    return SupabaseRepository(accounts().client)


def sign_out() -> None:
    if "_accounts" in st.session_state:
        st.session_state["_accounts"].sign_out()
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state["_booted"] = True     # the app is already running: go straight to sign-in, no loading screen
    st.session_state["_restore_tried"] = True    # st.context.cookies still shows the old cookie until the page is reloaded
    st.session_state["_clear_cookies"] = True    # the next run deletes the saved login and store (see sync_cookies)


# ---------------------------------------------------------------- staying signed in after a refresh
# A refresh starts a new Streamlit session, so the Supabase login held in st.session_state is gone. To keep the person
# signed in, the browser keeps the Supabase REFRESH token (never the password or the access token) in a cookie on the
# app's own address, written by a tiny component (session_cookie_component/index.html). The server reads it back with
# st.context.cookies when the new session starts, before the sign-in screen is chosen.
COOKIE_TOKEN = "balanse_rt"          # the Supabase refresh token; it changes each time Supabase renews the login
COOKIE_STORE = "balanse_store"       # the id of the store selected in the sidebar
COOKIE_DAYS = 30                     # how long the browser keeps them

_cookie_component = components.declare_component("balanse_session_cookie", path=str(Path(__file__).parent / "session_cookie_component"))


def _read_cookie(name: str) -> str:
    """A cookie sent by the browser when this session started. Empty when missing or unavailable."""
    try:
        value = st.context.cookies.get(name)
        return value if isinstance(value, str) else ""
    except Exception:
        return ""


def _stays_signed_in() -> bool:
    return mode() == "online"        # preview and local modes are unchanged


def restore_from_cookie() -> None:
    """At the start of a new session, sign in again from the saved refresh token. Call it before the sign-in screen is
    chosen. Quiet on failure: the cookie is deleted and the normal sign-in screen shows."""
    if not _stays_signed_in() or member() is not None or st.session_state.get("_restore_tried"):
        return
    st.session_state["_restore_tried"] = True        # once per session: the cookie seen by the server never updates
    saved = _read_cookie(COOKIE_TOKEN)
    if not saved:
        return
    found = None
    try:
        found = accounts().restore(saved)
    except AuthError:
        pass
    if found is None:
        # expired, revoked or used-up token, no internet, or the account left its business: start clean
        kept = st.session_state.pop("_accounts", None)
        if kept is not None and hasattr(kept, "forget_login"):
            kept.forget_login()
        st.session_state["_clear_cookies"] = True
        return
    set_member(found)
    set_sign_in_step("")                             # a leftover ?step=confirm in the address no longer applies
    try:
        st.session_state["_restore_store"] = int(_read_cookie(COOKIE_STORE))
    except ValueError:
        pass


def restored_store() -> Optional[int]:
    """The store the person had selected before the refresh (used once; the caller checks it is still theirs)."""
    return st.session_state.pop("_restore_store", None)


def cookie_values() -> dict:
    """What the browser's cookies should hold now: {name: value}; "" deletes; a missing name is left alone."""
    if member() is not None:
        values = {}
        token = accounts().refresh_token()
        if token:
            values[COOKIE_TOKEN] = token
        if st.session_state.get("store_id") is not None:
            values[COOKIE_STORE] = str(st.session_state["store_id"])
        return values
    if st.session_state.get("_clear_cookies"):
        return {COOKIE_TOKEN: "", COOKIE_STORE: ""}
    return {}


def sync_cookies() -> None:
    """Draw the invisible component that keeps the cookies current. Call it at the end of every run (it writes only
    when a value changed, e.g. after Supabase rotated the refresh token, a sign-in, a store change or a sign-out)."""
    if not _stays_signed_in():
        return
    with st.container(key="session-cookies"):       # hidden by a rule in ui.CSS
        _cookie_component(cookies=cookie_values(), max_age_days=COOKIE_DAYS, key="balanse_session_cookie", default=None)
