"""The sign-in screens, run as a real Streamlit page in preview mode (no internet, no Supabase)."""
import os
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


class SignInScreens(unittest.TestCase):
    def setUp(self):
        self._mode = os.environ.get("BALANSE_MODE")
        os.environ["BALANSE_MODE"] = "preview"

    def tearDown(self):
        if self._mode is None:
            os.environ.pop("BALANSE_MODE", None)
        else:
            os.environ["BALANSE_MODE"] = self._mode

    def _open(self, step: str = "") -> AppTest:
        at = AppTest.from_file(APP, default_timeout=30)
        at.session_state["_booted"] = True          # skip the loading screen
        if step:
            at.query_params["step"] = step
        return at.run()

    def _labels(self, at: AppTest) -> list:
        return [box.label for box in at.text_input]

    def test_refresh_on_the_code_step_still_asks_for_the_code(self):
        at = self._open("confirm")                   # a fresh session, as after pressing refresh
        self.assertFalse(at.exception)
        self.assertEqual(self._labels(at), ["Email", "Code"])

    def test_refresh_on_the_reset_step_still_asks_for_the_code(self):
        at = self._open("reset")
        self.assertFalse(at.exception)
        self.assertIn("Email", self._labels(at))
        self.assertIn("Code", self._labels(at))

    def test_the_sign_in_screen_links_to_the_code_screen(self):
        at = self._open()
        self.assertEqual(self._labels(at), ["Email", "Password"])
        at.button(key="to-code").click().run()
        self.assertEqual(self._labels(at), ["Email", "Code"])
        self.assertEqual(at.query_params["step"], "confirm")

    def test_wrong_password_shows_a_message_not_a_crash(self):
        at = self._open()
        at.text_input(key="si-email").input("nobody@example.com")
        at.text_input(key="si-password").input("wrong-password")
        at.button[0].click().run()
        self.assertFalse(at.exception)
        self.assertTrue(at.session_state["auth_error"])

    def test_an_object_left_from_older_code_is_rebuilt(self):
        """After a deploy, a session may hold an Accounts made by the old module; its errors crashed the page."""
        at = self._open()

        class OldAccounts:                           # stands in for the class from before the reload
            def __init__(self, client):
                self.client = client

        from tests.fake_supabase import FakeBackend, FakeSupabase
        at.session_state["_accounts"] = OldAccounts(FakeSupabase(FakeBackend()))
        at.text_input(key="si-email").input("nobody@example.com")
        at.text_input(key="si-password").input("wrong-password")
        at.button[0].click().run()
        self.assertFalse(at.exception)
        self.assertTrue(at.session_state["auth_error"])


if __name__ == "__main__":
    unittest.main()
