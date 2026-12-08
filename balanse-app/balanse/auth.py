"""Accounts: signing in, creating an account, joining a business and resetting a password.

Balanse keeps its data online in Supabase so the same account works on any device. Each person signs in
with Supabase Auth (email and password). The app connects with the project's public key (the "anon" or
"publishable" key) and the signed-in person's session; the database's rules (sql/schema.sql) then let
that person reach only their own business's data. The secret service_role key is never used here and
is refused if it is configured, because anyone could take it out of an installed app.

No Streamlit here, so everything can be tested with tests/fake_supabase.py.
"""
from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass
from typing import Optional

MIN_PASSWORD = 8
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """A problem to show the person, in plain words."""


class EmailNotConfirmed(AuthError):
    """The password is right, but the emailed code has not been entered yet."""


@dataclass
class Member:
    user_id: str
    email: str
    display_name: str
    role: str                 # "owner" or "staff"
    business_id: int
    business_name: str
    join_code: Optional[str] = None     # owners only

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


# ---------------------------------------------------------------- configuration
def is_secret_key(key: str) -> bool:
    """True for keys that bypass the database rules: service_role JWTs and sb_secret_ keys."""
    key = (key or "").strip()
    if key.startswith("sb_secret_"):
        return True
    parts = key.split(".")
    if len(parts) == 3:
        try:
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
            return payload.get("role") == "service_role"
        except (ValueError, json.JSONDecodeError):
            return False
    return False


def online_settings(env: Optional[dict] = None) -> tuple[str, str]:
    """The Supabase project address and public key. Raises AuthError when missing or when the key is secret."""
    env = os.environ if env is None else env
    url = (env.get("SUPABASE_URL") or "").strip()
    key = (env.get("SUPABASE_ANON_KEY") or env.get("SUPABASE_KEY") or "").strip()
    if not url or not key:
        raise AuthError("Balanse is not connected to its online database yet. Add SUPABASE_URL and SUPABASE_ANON_KEY to the .env file.")
    if is_secret_key(key):
        raise AuthError("The key in .env is the secret service_role key. Balanse must use the public anon key instead, "
                        "because the secret key bypasses every security rule. Replace it in .env.")
    return url, key


def connect(env: Optional[dict] = None):
    """A new Supabase client for one person's session."""
    url, key = online_settings(env)
    try:
        from supabase import create_client
        return create_client(url, key)
    except Exception as exc:   # bad address, no internet
        raise AuthError(f"Could not reach the online database. Check the internet connection. ({exc})") from exc


# ---------------------------------------------------------------- messages
def _plain(exc: Exception) -> str:
    """Supabase and database errors in words a shop owner understands."""
    text = getattr(exc, "message", None) or str(exc)
    low = text.lower()
    if "invalid login credentials" in low:
        return "That email and password do not match an account."
    if "email not confirmed" in low:
        return "This email address is not confirmed yet. Enter the code from the email Balanse sent you."
    if "already registered" in low or "already been registered" in low or "user already exists" in low:
        return "There is already an account with this email. Sign in instead, or reset the password."
    if "token has expired" in low or "otp" in low and "expired" in low:
        return "That code has expired. Send a new one."
    if "invalid" in low and ("token" in low or "otp" in low):
        return "That code is not right. Check the latest email from Balanse."
    if "error sending" in low and "email" in low:
        return ("Balanse could not send the email with your code. The online database's email settings need checking "
                "(Supabase: Logs, then Auth, shows the reason). Try again once they are fixed.")
    if "rate limit" in low or "too many" in low or "security purposes" in low:
        return "Too many attempts. Wait a minute, then try again."
    if "password" in low and ("weak" in low or "at least" in low or "short" in low):
        return f"Choose a longer password: at least {MIN_PASSWORD} characters."
    if any(word in low for word in ("network", "connection", "timed out", "getaddrinfo", "resolve")):
        return "Could not reach the online database. Check the internet connection and try again."
    # messages raised by the database functions in sql/schema.sql, passed on as written
    for sentence in DATABASE_MESSAGES:
        if sentence.lower() in low:
            return sentence
    return f"Something went wrong ({text}). Try again."


DATABASE_MESSAGES = (
    "Sign in first.",
    "This account already belongs to a business.",
    "That join code is not right. Ask the owner for the current code.",
    "Too many wrong join codes. Wait an hour, or ask the owner to check the code.",
    "Enter the business name.",
    "Only the owner can change the join code.",
    "Only the owner can remove people.",
    "The owner cannot remove their own account.",
)


def _check_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    return email


def _check_password(password: str) -> str:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Choose a longer password: at least {MIN_PASSWORD} characters.")
    return password


# ---------------------------------------------------------------- the account steps
class Accounts:
    """The sign-in steps for one session, on one Supabase client."""

    def __init__(self, client):
        self.client = client

    def _rpc(self, name: str, params: Optional[dict] = None):
        try:
            return self.client.rpc(name, params or {}).execute().data
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc

    def membership(self) -> Optional[Member]:
        """The signed-in person's business and role, or None when they have not joined one yet."""
        data = self._rpc("my_membership")
        if isinstance(data, list):
            data = data[0] if data else None
        if not data:
            return None
        user = self.current_user()
        return Member(user_id=user["id"], email=data.get("email") or user["email"], display_name=data.get("display_name") or "",
                      role=data["role"], business_id=int(data["business_id"]), business_name=data["business_name"],
                      join_code=data.get("join_code"))

    def current_user(self) -> dict:
        try:
            response = self.client.auth.get_user()
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc
        user = getattr(response, "user", None)
        if user is None:
            raise AuthError("Sign in first.")
        return {"id": str(user.id), "email": user.email or ""}

    def sign_in(self, email: str, password: str) -> Optional[Member]:
        email = _check_email(email)
        if not password:
            raise AuthError("Enter your password.")
        try:
            self.client.auth.sign_in_with_password({"email": email, "password": password})
        except Exception as exc:
            text = str(getattr(exc, "message", None) or exc).lower()
            kind = EmailNotConfirmed if "email not confirmed" in text else AuthError
            raise kind(_plain(exc)) from exc
        return self.membership()

    def sign_up(self, email: str, password: str, display_name: str = "") -> bool:
        """Create the login. Returns True when the email must be confirmed with a code first."""
        email, password = _check_email(email), _check_password(password)
        try:
            response = self.client.auth.sign_up({"email": email, "password": password,
                                                 "options": {"data": {"display_name": display_name.strip()}}})
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc
        user = getattr(response, "user", None)
        if user is not None and getattr(user, "identities", None) == []:
            raise AuthError("There is already an account with this email. Sign in instead, or reset the password.")
        return getattr(response, "session", None) is None

    def confirm_email(self, email: str, code: str) -> None:
        code = re.sub(r"\D", "", code or "")
        if not 6 <= len(code) <= 10:              # Supabase codes are 6 to 10 digits (8 in newer projects)
            raise AuthError("Enter the code from the email: all of its digits.")
        try:
            self.client.auth.verify_otp({"email": _check_email(email), "token": code, "type": "signup"})
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc

    def resend_confirm_code(self, email: str) -> None:
        try:
            self.client.auth.resend({"type": "signup", "email": _check_email(email)})
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc

    def create_business(self, business_name: str, display_name: str = "") -> Member:
        if not (business_name or "").strip():
            raise AuthError("Enter the business name.")
        self._rpc("create_business", {"business_name": business_name.strip()[:80], "display_name": display_name.strip()})
        return self.membership()

    def join_business(self, code: str, display_name: str = "") -> Member:
        code = re.sub(r"[^A-Za-z0-9]", "", code or "").upper()
        if not code:
            raise AuthError("Enter the join code from the business owner.")
        result = self._rpc("join_business", {"code": code, "display_name": display_name.strip()})
        # The database returns {"error": ...} for a wrong code (instead of raising) so that the
        # failed attempt is kept and counted by the join-code throttle in sql/schema.sql.
        if isinstance(result, list):
            result = result[0] if result else None
        if isinstance(result, dict) and result.get("error"):
            raise AuthError(_plain(Exception(result["error"])))
        return self.membership()

    def send_reset_code(self, email: str) -> None:
        try:
            self.client.auth.reset_password_for_email(_check_email(email))
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc

    def reset_password(self, email: str, code: str, new_password: str) -> Optional[Member]:
        """Check the emailed code, set the new password and stay signed in."""
        _check_password(new_password)
        code = re.sub(r"\D", "", code or "")
        if not 6 <= len(code) <= 10:              # Supabase codes are 6 to 10 digits (8 in newer projects)
            raise AuthError("Enter the code from the email: all of its digits.")
        try:
            self.client.auth.verify_otp({"email": _check_email(email), "token": code, "type": "recovery"})
            self.client.auth.update_user({"password": new_password})
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc
        return self.membership()

    def sign_out(self) -> None:
        try:
            self.client.auth.sign_out()
        except Exception:
            pass      # signing out locally is enough; the session is dropped either way

    # -- staying signed in after a page refresh (the token is kept in a cookie by balanse/session.py)
    def refresh_token(self) -> Optional[str]:
        """The current Supabase refresh token, or None when nobody is signed in. It changes whenever Supabase
        renews the session, so callers compare it with what they saved last."""
        try:
            current = self.client.auth.get_session()
        except Exception:
            return None
        return getattr(current, "refresh_token", None) or None

    def restore(self, refresh_token: str) -> Optional[Member]:
        """Sign in again from a saved refresh token (the password is never kept). Raises AuthError when the token is
        expired, used up or revoked, or the database cannot be reached. Returns None when the account has no business."""
        try:
            self.client.auth.refresh_session(refresh_token)
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc
        return self.membership()

    def forget_login(self) -> None:
        """Drop the login held by this client without revoking the person's other devices."""
        try:
            self.client.auth.sign_out({"scope": "local"})
        except Exception:
            pass

    # -- owner tools
    def new_join_code(self) -> str:
        return self._rpc("new_join_code")

    def team(self) -> list[dict]:
        try:
            rows = self.client.table("members").select("*").order("created_at").execute().data or []
        except Exception as exc:
            raise AuthError(_plain(exc)) from exc
        return [{"user_id": str(r["user_id"]), "email": r.get("email") or "", "display_name": r.get("display_name") or "",
                 "role": r["role"]} for r in rows]

    def remove_member(self, user_id: str) -> None:
        self._rpc("remove_member", {"member": user_id})
