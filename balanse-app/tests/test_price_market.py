"""Price Market: recording prices, comparing them per stock unit, the facts per product, the CSV import,
and storage on both back ends (the local file, and the Supabase stand-in with its owner and staff rules)."""
import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

from balanse import price_market as pm
from balanse import services, validation
from balanse.repository import LocalRepository, StorageError, SupabaseRepository

from .cases import TODAY
from .fake_supabase import FakeBackend
from .test_auth import GOOD, device, owner_account

D = lambda n: TODAY - timedelta(days=n)  # noqa: E731


def price(product_id=1, where="Metro", value=480, unit="case", units=24, when=None, kind="supplier", source="DR-1", id=None):
    return {"id": id, "product_id": product_id, "price_kind": kind, "market_or_supplier": where, "recorded_price": value,
            "price_unit": unit, "units_per_price_unit": units, "date_recorded": when or D(1), "data_source": source}


# ---------------------------------------------------------------- one price
def test_a_price_is_compared_per_stock_unit():
    assert pm.per_stock_unit(price(value=480, units=24)) == 20
    assert pm.per_stock_unit(price(value=21, unit="piece", units=1)) == 21


def test_a_price_needs_its_unit_size_date_and_source():
    clean, problems = pm.validate_price({"product_id": 1, "price_kind": "supplier", "market_or_supplier": "Metro", "recorded_price": "480",
                                         "price_unit": "Case", "units_per_price_unit": "24", "date_recorded": D(0), "data_source": "DR-1"}, today=TODAY)
    assert problems == [] and clean["price_unit"] == "case" and clean["recorded_price"] == 480
    _, problems = pm.validate_price({"product_id": 1, "market_or_supplier": "Metro", "recorded_price": "0", "price_unit": "",
                                     "units_per_price_unit": None, "date_recorded": TODAY + timedelta(days=1), "data_source": " "}, today=TODAY)
    text = " ".join(problems)
    for expected in ("Price must be more than 0", "unit the price is for", "Stock units in that unit is required", "future", "where the price came from"):
        assert expected in text
    _, problems = pm.validate_price({"product_id": 1, "price_kind": "guess", "market_or_supplier": "x", "recorded_price": 1, "price_unit": "kg",
                                     "units_per_price_unit": 1, "date_recorded": TODAY, "data_source": "y"}, today=TODAY)
    assert problems == ["Kind must be supplier or market."]


# ---------------------------------------------------------------- facts per product
def test_the_change_is_only_against_the_same_supplier():
    product = {"id": 1, "name": "Cola", "unit_cost": 19, "current_stock": 50}
    prices = [price(where="Metro", value=456, when=D(30), id=1), price(where="Other", value=300, units=12, when=D(20), id=2),
              price(where="Metro", value=480, when=D(2), id=3), price(where="Palengke", value=23, unit="piece", units=1, kind="market", when=D(1), id=4)]
    s = pm.product_summary(product, prices)
    assert pm.per_stock_unit(s["latest"]) == 20 and s["latest"]["market_or_supplier"] == "Metro"
    assert s["previous"]["id"] == 1                                     # Metro's own previous price, not Other's
    assert s["change"] == pytest.approx(1) and s["change_pct"] == pytest.approx(1 / 19 * 100)
    assert s["cheapest"]["market_or_supplier"] == "Metro" and s["suppliers"] == 2   # 20 a piece beats Other's 25
    assert s["market"]["id"] == 4                                       # the market price stays a reference beside it


def test_a_first_price_has_no_change_and_market_prices_are_not_supplier_prices():
    product = {"id": 1, "name": "Cola", "unit_cost": 19, "current_stock": 50}
    s = pm.product_summary(product, [price(id=1), price(kind="market", value=10, units=1, id=2)])
    assert s["previous"] is None and s["change"] is None
    only_market = pm.product_summary(product, [price(kind="market", id=2)])
    assert only_market["latest"] is None and only_market["cheapest"] is None


def test_money_in_stock_counts_only_priced_products():
    rows = [pm.product_summary({"id": 1, "name": "A", "unit_cost": 19, "current_stock": 50}, [price(product_id=1)]),
            pm.product_summary({"id": 2, "name": "B", "unit_cost": 5, "current_stock": 100}, [])]
    money = pm.money_in_stock(rows)
    assert money == {"at_latest": 1000, "at_cost": 950, "priced": 1, "products": 2}


# ---------------------------------------------------------------- CSV import
def test_prices_csv_matches_products_and_lists_rejected_rows():
    frame = pd.DataFrame([
        {"product_name": "cola 1.5 l", "price": "₱480", "unit": "case", "units_per_unit": "24", "supplier_or_market": "Metro",
         "kind": "", "date": "2026-11-05", "source": "DR-1", "note": ""},
        {"product_name": "Cola 1.5 L", "price": "23", "unit": "piece", "units_per_unit": "1", "supplier_or_market": "Palengke",
         "kind": "market", "date": "11/06/2026", "source": "own survey", "note": "store across the street"},
        {"product_name": "Unknown", "price": "1", "unit": "kg", "units_per_unit": "1", "supplier_or_market": "x",
         "kind": "", "date": "2026-11-05", "source": "y", "note": ""},
        {"product_name": "Cola 1.5 L", "price": "10", "unit": "case", "units_per_unit": "", "supplier_or_market": "Metro",
         "kind": "", "date": "2026-11-05", "source": "", "note": ""}], dtype=str)
    valid, rejected, problems = pm.check_prices_csv(frame, products_by_name={"cola 1.5 l": {"id": 7, "name": "Cola 1.5 L"}}, today=TODAY)
    assert problems == []
    assert [(v["product_id"], v["price_kind"], v["recorded_price"]) for v in valid] == [(7, "supplier", 480), (7, "market", 23)]
    assert valid[1]["note"] == "store across the street"
    assert [r["row"] for r in rejected] == [4, 5]
    assert "not in your product list" in rejected[0]["problem"]
    assert "Stock units" in rejected[1]["problem"] and "came from" in rejected[1]["problem"]
    _, _, problems = pm.check_prices_csv(pd.DataFrame([{"product": "Cola", "price": "1"}]), products_by_name={})
    assert any("supplier" in p for p in problems)


# ---------------------------------------------------------------- storage
def _round_trip(repo, product_id):
    saved = repo.insert_prices([dict(price(product_id=product_id, when=D(3)), note="first"), price(product_id=product_id, value=500, when=D(1))])
    assert saved == 2
    rows = repo.list_prices()
    assert [(r["recorded_price"], r["units_per_price_unit"], r["price_kind"], r["date_recorded"]) for r in rows] == \
        [(480, 24, "supplier", D(3)), (500, 24, "supplier", D(1))]
    assert rows[0]["note"] == "first" and repo.list_prices(product_id)[1]["data_source"] == "DR-1"
    return rows


def test_prices_are_stored_in_the_local_file(tmp_path):
    repo = LocalRepository(str(tmp_path / "prices.db"))
    product = services.add_products(repo, [validation.validate_product(GOOD)[0]], TODAY)[0]
    rows = _round_trip(repo, product["id"])
    repo.delete_price(rows[0]["id"])
    assert len(repo.list_prices()) == 1
    repo.delete_product(product["id"])                                  # a product's prices go with it
    assert repo.list_prices() == []


def test_a_file_with_the_old_placeholder_table_is_upgraded(tmp_path):
    path = str(tmp_path / "old.db")
    db = sqlite3.connect(path)
    db.execute("create table price_records (id integer primary key autoincrement, product_id integer, market_or_supplier text, "
               "recorded_price real, price_unit text, date_recorded text, data_source text)")
    db.commit(); db.close()
    repo = LocalRepository(path)
    product = services.add_products(repo, [validation.validate_product(GOOD)[0]], TODAY)[0]
    _round_trip(repo, product["id"])


def test_staff_record_prices_and_only_the_owner_deletes_them():
    backend = FakeBackend()
    owner, me = owner_account(backend)
    owner_repo = SupabaseRepository(owner.client)
    product = services.add_products(owner_repo, [validation.validate_product(GOOD)[0]], TODAY)[0]
    staff = device(backend)
    staff.sign_up("staff@shop.ph", "staff password")
    staff.confirm_email("staff@shop.ph", backend.outbox["staff@shop.ph"])
    staff.join_business(me.join_code, "Ana")
    staff_repo = SupabaseRepository(staff.client)
    rows = _round_trip(staff_repo, product["id"])
    with pytest.raises(StorageError):
        staff_repo.delete_price(rows[0]["id"])
    owner_repo.delete_price(rows[0]["id"])
    assert len(owner_repo.list_prices()) == 1
    # another business never sees them
    other, _ = owner_account(backend, email="other@shop.ph", business="Other Store")
    assert SupabaseRepository(other.client).list_prices() == []


# ---------------------------------------------------------------- a supplier price that comes with a product
PRODUCT_ROW = {"product_name": "Cola 1.5 L", "category": "Beverages", "current_stock": "40", "unit_cost": "19", "lead_time_days": "3"}


def test_a_products_file_without_prices_imports_as_before():
    frame = pd.DataFrame([dict(PRODUCT_ROW, source="old column")], dtype=str)
    valid, rejected, problems = validation.check_products_csv(frame, today=TODAY)
    assert problems == [] and rejected == [] and "price" not in valid[0]


def test_a_products_file_can_carry_a_supplier_price():
    frame = pd.DataFrame([
        dict(PRODUCT_ROW, supplier_price="20", supplier="", price_unit="", units_per_unit="", price_date="", price_source=""),
        dict(PRODUCT_ROW, product_name="Oil 1 L", supplier_price="₱1,140", supplier="Metro", price_unit="Case",
             units_per_unit="12", price_date=D(3).isoformat(), price_source="DR-2290"),
        dict(PRODUCT_ROW, product_name="No price", supplier_price=""),
        dict(PRODUCT_ROW, product_name="Bad price", supplier_price="0"),
        dict(PRODUCT_ROW, product_name="Half unit", supplier_price="5", price_unit="case", units_per_unit="")], dtype=str).fillna("")
    valid, rejected, problems = validation.check_products_csv(frame, today=TODAY, price_source="Product import: p.csv")
    assert problems == []
    first, oil, plain = valid
    assert first["price"] == {"price_kind": "supplier", "market_or_supplier": pm.NO_SUPPLIER, "recorded_price": 20,
                              "price_unit": pm.PER_STOCK_UNIT, "units_per_price_unit": 1, "date_recorded": TODAY,
                              "data_source": "Product import: p.csv", "note": None}
    assert (oil["price"]["recorded_price"], oil["price"]["price_unit"], oil["price"]["units_per_price_unit"],
            oil["price"]["market_or_supplier"], oil["price"]["data_source"]) == (1140, "case", 12, "Metro", "DR-2290")
    assert pm.per_stock_unit(oil["price"]) == 95
    assert "price" not in plain                                           # a blank price adds no record
    assert [r["row"] for r in rejected] == [5, 6]
    assert all(r["problem"].startswith("Supplier price:") for r in rejected)


def test_a_unit_without_its_size_is_refused_for_the_whole_file():
    frame = pd.DataFrame([dict(PRODUCT_ROW, supplier_price="20", price_unit="case")], dtype=str)
    _, _, problems = validation.check_products_csv(frame, today=TODAY)
    assert any("units_per_unit" in p for p in problems)


@pytest.mark.parametrize("backend", ["local", "online"])
def test_imported_products_bring_their_prices_to_the_price_market(backend, tmp_path):
    if backend == "local":
        repo = LocalRepository(str(tmp_path / "p.db"))
    else:
        owner, _ = owner_account(FakeBackend())
        repo = SupabaseRepository(owner.client)
    frame = pd.DataFrame([dict(PRODUCT_ROW, supplier_price="20", supplier="Metro"),
                          dict(PRODUCT_ROW, product_name="No price", supplier_price="", supplier="")], dtype=str)
    valid, _, _ = validation.check_products_csv(frame, today=TODAY)
    saved = services.add_products(repo, valid, TODAY)
    assert services.save_product_prices(repo, valid, saved) == (1, None)
    prices = repo.list_prices()
    assert [(p["product_id"], p["recorded_price"], p["market_or_supplier"]) for p in prices] == [(saved[0]["id"], 20, "Metro")]
    rows = pm.summaries(repo.list_products(), prices)
    assert pm.money_in_stock(rows)["priced"] == 1


def test_products_stay_saved_when_their_prices_cannot_be(tmp_path):
    repo = LocalRepository(str(tmp_path / "p.db"))
    valid, _, _ = validation.check_products_csv(pd.DataFrame([dict(PRODUCT_ROW, supplier_price="20")], dtype=str), today=TODAY)
    saved = services.add_products(repo, valid, TODAY)

    def broken(_prices):
        raise StorageError("no price table")
    repo.insert_prices = broken
    assert services.save_product_prices(repo, valid, saved) == (0, "no price table")
    assert [p["name"] for p in repo.list_products()] == ["Cola 1.5 L"]


def test_a_price_typed_with_a_new_product():
    assert pm.product_price(None) == (None, [])
    clean, problems = pm.product_price(25, supplier="", source="Entered with the product", today=TODAY)
    assert problems == [] and clean["market_or_supplier"] == pm.NO_SUPPLIER and pm.per_stock_unit(clean) == 25
