"""Stale-snapshot stock writes, undo of a failed sale, rounding and the time zone helper."""
from datetime import date

import pytest

from balanse import clock, services
from balanse.repository import LocalRepository, StorageError, SupabaseRepository

from .fake_supabase import FakeSupabase


@pytest.fixture(params=["local", "supabase"])
def repo(request, tmp_path):
    if request.param == "local":
        return LocalRepository(str(tmp_path / "t.db"))
    r = SupabaseRepository(FakeSupabase())
    return r


def _product(repo, stock=10.0):
    return repo.insert_products([{"name": "Tea", "category": "Drinks", "current_stock": stock,
                                  "unit_cost": 2.0, "lead_time_days": 3}])[0]


def _sale(qty, day=date(2026, 1, 5)):
    return {"product_id": None, "sale_date": day, "quantity_sold": qty}


def test_stale_snapshot_does_not_undo_a_sale(repo):
    stale = _product(repo, 10)
    services.record_sale(repo, stale, dict(_sale(4), product_id=stale["id"]), deduct_from_stock=True)
    # a second screen still holds the old product dict (stock 10)
    services.record_sale(repo, stale, dict(_sale(3), product_id=stale["id"]), deduct_from_stock=True)
    assert repo.get_product(stale["id"])["current_stock"] == 3
    assert len(repo.list_sales()) == 2


def test_not_enough_stock_uses_fresh_value(repo):
    stale = _product(repo, 10)
    services.record_sale(repo, stale, dict(_sale(8), product_id=stale["id"]), deduct_from_stock=True)
    errors = services.record_sale(repo, stale, dict(_sale(5), product_id=stale["id"]), deduct_from_stock=True)
    assert errors and "Only 2 units" in errors[0]
    assert len(repo.list_sales()) == 1


def test_edit_without_stock_change_keeps_newer_stock(repo):
    stale = _product(repo, 10)
    services.record_sale(repo, stale, dict(_sale(4), product_id=stale["id"]), deduct_from_stock=True)
    clean = {"name": "Tea", "category": "Drinks", "current_stock": 10.0, "unit_cost": 3.0,
             "lead_time_days": 3, "on_order_units": 0}
    services.update_product(repo, stale, clean)
    now = repo.get_product(stale["id"])
    assert now["current_stock"] == 6 and now["unit_cost"] == 3.0


def test_edit_with_stock_change_writes_stock_and_record(repo):
    p = _product(repo, 10)
    services.update_product(repo, p, {"name": "Tea", "category": "Drinks", "current_stock": 25.0, "unit_cost": 2.0,
                                      "lead_time_days": 3, "on_order_units": 0}, as_of=date(2026, 1, 5))
    assert repo.get_product(p["id"])["current_stock"] == 25
    assert [r["stock_quantity"] for r in repo.list_inventory_records()] == [25]


def test_failed_stock_update_removes_the_sale(repo, monkeypatch):
    p = _product(repo, 10)

    def boom(*a, **k):
        raise StorageError("down")
    monkeypatch.setattr(repo, "update_product", boom)
    with pytest.raises(StorageError):
        services.record_sale(repo, p, dict(_sale(4), product_id=p["id"]), deduct_from_stock=True)
    assert repo.list_sales() == []
    assert repo.get_product(p["id"])["current_stock"] == 10


def test_stock_results_are_rounded(repo):
    p = _product(repo, 0.3)
    services.record_sale(repo, p, dict(_sale(0.1), product_id=p["id"]), deduct_from_stock=True)
    services.record_sale(repo, p, dict(_sale(0.2), product_id=p["id"]), deduct_from_stock=True)
    assert repo.get_product(p["id"])["current_stock"] == 0.0


def test_add_stock_uses_fresh_value(repo):
    stale = _product(repo, 10)
    services.record_sale(repo, stale, dict(_sale(4), product_id=stale["id"]), deduct_from_stock=True)
    assert services.add_stock(repo, stale, 5) == 11
    assert repo.get_product(stale["id"])["current_stock"] == 11


# ---------------------------------------------------------------- clock
def test_clock_honours_timezone(monkeypatch):
    pytest.importorskip("tzdata")
    monkeypatch.setenv("BALANSE_TZ", "Pacific/Kiritimati")      # UTC+14
    monkeypatch.setattr(clock, "datetime", _Fixed)
    assert clock.today() == date(2026, 3, 2)
    monkeypatch.setenv("BALANSE_TZ", "Pacific/Pago_Pago")       # UTC-11
    assert clock.today() == date(2026, 3, 1)


def test_clock_falls_back_for_a_bad_zone(monkeypatch):
    monkeypatch.setenv("BALANSE_TZ", "Not/AZone")
    assert clock.today() == date.today()


class _Fixed:
    """datetime stand-in: 2026-03-01 23:00 UTC."""
    @staticmethod
    def now(tz=None):
        from datetime import datetime, timezone
        return datetime(2026, 3, 1, 23, 0, tzinfo=timezone.utc).astimezone(tz)
