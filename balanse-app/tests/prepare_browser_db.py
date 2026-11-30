"""Write the made-up test products into a fresh database file for tests/browser_check.js.

    python tests/prepare_browser_db.py check.db
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from balanse.repository import LocalRepository  # noqa: E402
from tests import demo_fixture  # noqa: E402

path = Path(sys.argv[1] if len(sys.argv) > 1 else "check.db")
if path.exists():
    sys.exit(f"{path} already exists. Give the name of a new file.")
saved = demo_fixture.load_into(LocalRepository(str(path)))
print(f"{path}: {len(saved)} test products with their sales and stock records")
