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
from typing import Optional

import streamlit as st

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


def set_member(signed_in: Optional[Member]) -> None:
    st.session_state["member"] = signed_in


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
