"""Screen helpers from the audit fixes: status wording, the barcode cart that survives a page change,
and bringing in an old data file without touching the original."""
import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from balanse import barcode_logic as bl
from balanse import ui, views_barcode, views_misc
from balanse.engine import ALL_STATUSES
from balanse.repository import LocalRepository


def _digest(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class StatusWording(unittest.TestCase):
    def test_every_status_shows_its_official_name_even_when_short_is_asked(self):
        for status in ALL_STATUSES:
            for short in (False, True):
                html = ui.status_html(status, short)
                self.assertIn(f"</span>{status}</span>", html)


class BarcodeCart(unittest.TestCase):
    def setUp(self):
        self.state = {}
        patcher = mock.patch.object(views_barcode, "st", SimpleNamespace(session_state=self.state))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.product = {"id": 7, "name": "Cola"}

    def test_scan_then_rescan_increments_the_stored_quantity(self):
        cart = []
        views_barcode._add_product(self.product, cart)
        self.assertEqual(self.state["bc-lines"]["7"], {"qty": 1.0, "action": bl.SALE})
        views_barcode._add_product(self.product, cart)
        self.assertEqual(cart, ["7"])
        self.assertEqual(self.state["bc-lines"]["7"]["qty"], 2.0)

    def test_quantity_typed_in_a_widget_is_kept_after_the_widget_is_dropped(self):
        cart = []
        views_barcode._add_product(self.product, cart)
        self.state["bc-qty-7"], self.state["bc-act-7"] = 5.0, bl.STOCK      # the user edits the line
        views_barcode._add_product(self.product, cart)                       # a rescan counts on from 5
        self.assertEqual(self.state["bc-lines"]["7"], {"qty": 6.0, "action": bl.STOCK})
        self.state.pop("bc-qty-7"), self.state.pop("bc-act-7")               # Streamlit drops widget keys on another page
        self.assertEqual(views_barcode._line("7"), {"qty": 6.0, "action": bl.STOCK})

    def test_forget_removes_the_line_and_its_widget_values(self):
        cart = self.state.setdefault("barcode_cart", [])
        views_barcode._add_product(self.product, cart)
        self.state["bc-qty-7"] = 3.0
        views_barcode._forget("7")
        self.assertEqual((cart, self.state["bc-lines"], "bc-qty-7" in self.state), ([], {}, False))


class BringInCopy(unittest.TestCase):
    def test_summary_and_copy_leave_the_original_file_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "old.db"
            repo = LocalRepository(str(original))
            repo._db.execute("insert into products (store_id, name, category, current_stock, unit_cost, lead_time_days, is_demo, created_at, updated_at) "
                             "select id, 'Demo item', 'x', 1, 1, 1, 1, '2026-01-01', '2026-01-01' from stores limit 1")
            repo._db.commit()
            repo._db.close()
            before = _digest(original)
            check = sqlite3.connect(str(original))
            self.assertEqual(check.execute("select name from products").fetchone()[0], "Demo item")
            check.close()

            views_misc._summary(original)
            with views_misc.open_copy(original) as copy:
                copied_path = copy.path
                self.assertNotEqual(Path(copied_path), original)
                self.assertEqual(copy.list_products(), [])          # the demo row is removed in the COPY only
            self.assertEqual(_digest(original), before)
            self.assertFalse(Path(copied_path).exists())             # the temporary copy is deleted
            self.assertFalse(Path(copied_path).parent.exists())

    def test_missing_file_is_a_storage_error_and_leaves_no_temp_folder(self):
        from balanse.repository import StorageError
        with self.assertRaises(StorageError):
            with views_misc.open_copy(Path(tempfile.gettempdir()) / "balanse-does-not-exist.db"):
                pass


if __name__ == "__main__":
    unittest.main()
