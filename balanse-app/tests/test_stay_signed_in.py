"""Staying signed in after a page refresh: the refresh token and selected store are kept in cookies.

Unit tests of the session.py functions (cookie reading injected) plus real page runs with AppTest. The online mode
is simulated: session.mode() says "online" and the Supabase client is the in-memory stand-in.
"""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from balanse import session
from balanse.auth import Accounts
from tests.fake_supabase import FakeBackend, FakeSupabase

APP = str(Path(__file__).resolve().parent.parent / "app.py")
EMAIL, PASSWORD = "owner@example.com", "correct-horse"


def make_project():
    """A project with one confirmed owner who has a business with two stores. Returns (backend, refresh token)."""
    backend = FakeBackend(confirm_email=False)
    accounts = Accounts(FakeSupabase(backend))
    accounts.client.auth.sign_up({"email": EMAIL, "password": PASSWORD})
    accounts.sign_in(EMAIL, PASSWORD)
    accounts.create_business("Hife Store", "Gabriel")
    backend.tables["stores"].append({"id": 900, "name": "Branch 2", "business_id": backend.tables["businesses"][0]["id"], "created_at": None})
    return backend, accounts.refresh_token()


class AccountsTokens(unittest.TestCase):
    def setUp(self):
        self.backend, self.token = make_project()

    def test_sign_in_gives_a_token_to_save(self):
        other = Accounts(FakeSupabase(self.backend))
        self.assertIsNone(other.refresh_token())
        other.sign_in(EMAIL, PASSWORD)
        self.assertTrue(other.refresh_token())

    def test_valid_token_restores_the_member(self):
        fresh = Accounts(FakeSupabase(self.backend))
        found = fresh.restore(self.token)
        self.assertEqual((found.email, found.role, found.business_name), (EMAIL, "owner", "Hife Store"))
        self.assertNotEqual(fresh.refresh_token(), self.token)          # rotated

    def test_used_or_unknown_token_is_refused(self):
        Accounts(FakeSupabase(self.backend)).restore(self.token)
        from balanse.auth import AuthError
        for bad in (self.token, "nonsense"):
            with self.assertRaises(AuthError):
                Accounts(FakeSupabase(self.backend)).restore(bad)

    def test_sign_out_revokes_the_token(self):
        signed_in = Accounts(FakeSupabase(self.backend))
        signed_in.restore(self.token)
        saved = signed_in.refresh_token()
        signed_in.sign_out()
        from balanse.auth import AuthError
        with self.assertRaises(AuthError):
            Accounts(FakeSupabase(self.backend)).restore(saved)


class Pages(unittest.TestCase):
    """Whole runs of app.py as a refreshed browser would start them: a new session that holds only the cookies."""

    def setUp(self):
        self.backend, self.token = make_project()
        self.cookies = {}
        patches = [mock.patch.object(session, "mode", lambda: "online"),
                   mock.patch.object(session, "_read_cookie", lambda name: self.cookies.get(name, ""))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def _open(self) -> AppTest:
        at = AppTest.from_file(APP, default_timeout=30)
        at.session_state["_booted"] = True
        at.session_state["_accounts"] = Accounts(FakeSupabase(self.backend))
        return at.run()

    def _written(self, at) -> dict:
        """The cookie values the page asked the browser to hold (the arguments of the invisible component)."""
        instances = at.get("component_instance")
        self.assertTrue(instances, "the invisible cookie component was not drawn")
        return json.loads(instances[-1].proto.json_args)["cookies"]

    def test_no_cookie_shows_sign_in(self):
        at = self._open()
        self.assertFalse(at.exception)
        self.assertEqual([t.label for t in at.text_input], ["Email", "Password"])
        self.assertEqual(self._written(at), {})            # nothing to save, nothing to delete

    def test_valid_cookie_opens_the_app_in_the_saved_store(self):
        self.cookies = {session.COOKIE_TOKEN: self.token, session.COOKIE_STORE: "900"}
        at = self._open()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["member"].business_name, "Hife Store")
        self.assertEqual(at.session_state["store_id"], 900)
        written = self._written(at)
        self.assertNotEqual(written[session.COOKIE_TOKEN], self.token)          # the rotated token is saved
        self.assertEqual(written[session.COOKIE_TOKEN], at.session_state["_accounts"].refresh_token())
        self.assertEqual(written[session.COOKIE_STORE], "900")

    def test_store_cookie_is_ignored_when_not_in_the_users_list(self):
        self.cookies = {session.COOKIE_TOKEN: self.token, session.COOKIE_STORE: "12345"}
        at = self._open()
        self.assertFalse(at.exception)
        self.assertIsNotNone(at.session_state["member"])
        self.assertNotEqual(at.session_state["store_id"], 12345)
        self.assertEqual(self._written(at)[session.COOKIE_STORE], str(at.session_state["store_id"]))

    def test_bad_cookie_shows_sign_in_quietly_and_deletes_it(self):
        self.cookies = {session.COOKIE_TOKEN: "revoked-token", session.COOKIE_STORE: "900"}
        at = self._open()
        self.assertFalse(at.exception)
        self.assertEqual([t.label for t in at.text_input], ["Email", "Password"])
        self.assertEqual(len(at.error), 0)
        self.assertEqual(self._written(at), {session.COOKIE_TOKEN: "", session.COOKIE_STORE: ""})

    def test_signing_in_saves_the_token(self):
        at = self._open()
        at.text_input(key="si-email").input(EMAIL)
        at.text_input(key="si-password").input(PASSWORD)
        at.button[0].click().run()
        self.assertFalse(at.exception)
        self.assertIsNotNone(at.session_state["member"])
        self.assertEqual(self._written(at)[session.COOKIE_TOKEN], at.session_state["_accounts"].refresh_token())

    def test_rotation_updates_the_saved_value(self):
        self.cookies = {session.COOKIE_TOKEN: self.token}
        at = self._open()
        first = self._written(at)[session.COOKIE_TOKEN]
        at.session_state["_accounts"].client.auth.refresh_session(first)       # Supabase renews the login
        at.run()
        second = self._written(at)[session.COOKIE_TOKEN]
        self.assertNotEqual(first, second)
        self.assertEqual(second, at.session_state["_accounts"].refresh_token())

    def test_sign_out_deletes_cookies_and_revokes_the_token(self):
        self.cookies = {session.COOKIE_TOKEN: self.token}
        at = self._open()
        saved = self._written(at)[session.COOKIE_TOKEN]
        at.button(key="sign-out").click().run()
        self.assertFalse(at.exception)
        self.assertIsNone(at.session_state["member"] if "member" in at.session_state else None)
        self.assertEqual(self._written(at), {session.COOKIE_TOKEN: "", session.COOKIE_STORE: ""})
        self.assertNotIn(saved, self.backend.refresh_tokens)
        # the cookie the server still sees from page load must not sign the person straight back in
        self.assertEqual([t.label for t in at.text_input], ["Email", "Password"])

    def test_a_step_in_the_address_does_not_stop_the_restore(self):
        self.cookies = {session.COOKIE_TOKEN: self.token}
        at = AppTest.from_file(APP, default_timeout=30)
        at.session_state["_booted"] = True
        at.session_state["_accounts"] = Accounts(FakeSupabase(self.backend))
        at.query_params["step"] = "confirm"
        at.run()
        self.assertFalse(at.exception)
        self.assertIsNotNone(at.session_state["member"])
        self.assertNotIn("step", at.query_params)

    def test_account_without_a_business_clears_the_cookie(self):
        self.backend.tables["members"].clear()
        self.cookies = {session.COOKIE_TOKEN: self.token}
        at = self._open()
        self.assertFalse(at.exception)
        self.assertEqual([t.label for t in at.text_input], ["Email", "Password"])
        self.assertEqual(self._written(at)[session.COOKIE_TOKEN], "")


class Unchanged(unittest.TestCase):
    def test_preview_mode_writes_no_cookies(self):
        old = os.environ.get("BALANSE_MODE")
        os.environ["BALANSE_MODE"] = "preview"
        try:
            at = AppTest.from_file(APP, default_timeout=30)
            at.session_state["_booted"] = True
            at.run()
            self.assertFalse(at.exception)
            self.assertEqual(len(at.get("component_instance")), 0)
        finally:
            if old is None:
                os.environ.pop("BALANSE_MODE", None)
            else:
                os.environ["BALANSE_MODE"] = old


if __name__ == "__main__":
    unittest.main()
