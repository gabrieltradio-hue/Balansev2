"""Accounts: signing up, signing in on another device, staff limits, keeping businesses apart, password reset.

Runs against tests/fake_supabase.py. The real security rules are SQL (sql/schema.sql) and only Supabase
runs them, so these tests check the app's side and a stand-in of the main rules, not the SQL itself.
"""
import base64
import json

import pytest

from balanse import auth, services, validation
from balanse.auth import Accounts, AuthError
from balanse.repository import StorageError, SupabaseRepository

from .cases import TODAY
from .fake_supabase import FakeBackend, FakeSupabase

GOOD = {"name": "Cola 1.5 L", "category": "Beverages", "current_stock": "40", "unit_cost": "420", "lead_time_days": "5"}


def device(backend):
    """A new device (a new app window) connected to the same online project."""
    return Accounts(FakeSupabase(backend))


def owner_account(backend, email="owner@shop.ph", password="correct horse", business="Hife Store"):
    a = device(backend)
    assert a.sign_up(email, password, "Gabriel") is True                    # an emailed code is needed first
    a.confirm_email(email, backend.outbox[email])
    return a, a.create_business(business, "Gabriel")


def test_owner_signs_up_confirms_email_and_gets_a_business_and_first_store():
    backend = FakeBackend()
    a, me = owner_account(backend)
    assert me.is_owner and me.business_name == "Hife Store" and len(me.join_code) == 8
    assert [s["name"] for s in SupabaseRepository(a.client).list_stores()] == ["Main store"]


def test_the_same_account_works_on_another_device():
    backend = FakeBackend()
    a, _ = owner_account(backend)
    repo = SupabaseRepository(a.client)
    services.add_products(repo, [validation.validate_product(GOOD)[0]], TODAY)
    phone = device(backend)
    me = phone.sign_in("OWNER@shop.ph ", "correct horse")
    assert me.business_name == "Hife Store"
    assert [p["name"] for p in SupabaseRepository(phone.client).list_products()] == ["Cola 1.5 L"]


def test_wrong_password_and_unconfirmed_email_are_explained():
    backend = FakeBackend()
    owner_account(backend)
    with pytest.raises(AuthError, match="do not match an account"):
        device(backend).sign_in("owner@shop.ph", "wrong password")
    b = device(backend)
    b.sign_up("new@shop.ph", "a good password")
    with pytest.raises(AuthError, match="not confirmed"):
        device(backend).sign_in("new@shop.ph", "a good password")
    with pytest.raises(AuthError, match="code is not right|expired"):
        b.confirm_email("new@shop.ph", "000000")


def test_an_unconfirmed_sign_in_can_get_a_new_code_and_confirm():
    backend = FakeBackend()
    device(backend).sign_up("new@shop.ph", "a good password")
    first = backend.outbox["new@shop.ph"]
    later = device(backend)                                                 # another device, or a refreshed page
    with pytest.raises(auth.EmailNotConfirmed):
        later.sign_in("new@shop.ph", "a good password")
    later.resend_confirm_code(" NEW@shop.ph ")
    assert backend.outbox["new@shop.ph"] != first
    later.confirm_email("new@shop.ph", backend.outbox["new@shop.ph"])
    assert later.membership() is None                                       # next screen: set up the business


def test_a_wrong_password_is_not_treated_as_unconfirmed():
    backend = FakeBackend()
    device(backend).sign_up("new@shop.ph", "a good password")
    with pytest.raises(AuthError) as caught:
        device(backend).sign_in("new@shop.ph", "wrong password")
    assert not isinstance(caught.value, auth.EmailNotConfirmed)


def test_sign_up_checks_email_password_and_existing_accounts():
    backend = FakeBackend()
    owner_account(backend)
    with pytest.raises(AuthError, match="valid email"):
        device(backend).sign_up("not-an-email", "a good password")
    with pytest.raises(AuthError, match="at least 8"):
        device(backend).sign_up("x@shop.ph", "short")
    with pytest.raises(AuthError, match="already an account"):
        device(backend).sign_up("owner@shop.ph", "another password")


def test_staff_join_with_the_code_and_cannot_do_owner_only_things():
    backend = FakeBackend()
    owner, me = owner_account(backend)
    owner_repo = SupabaseRepository(owner.client)
    saved = services.add_products(owner_repo, [validation.validate_product(GOOD)[0]], TODAY)
    staff = device(backend)
    staff.sign_up("staff@shop.ph", "staff password")
    staff.confirm_email("staff@shop.ph", backend.outbox["staff@shop.ph"])
    with pytest.raises(AuthError, match="join code is not right"):
        staff.join_business("WRONG123")
    staff_me = staff.join_business(me.join_code.lower(), "Ana")
    assert staff_me.role == "staff" and staff_me.join_code is None            # staff never see the code
    repo = SupabaseRepository(staff.client)
    # day-to-day work is allowed
    product = repo.list_products()[0]
    repo.insert_sales([{"product_id": product["id"], "sale_date": TODAY, "quantity_sold": 3}])
    repo.update_product(product["id"], {"current_stock": 37})
    repo.upsert_inventory_records([{"product_id": product["id"], "record_date": TODAY, "stock_quantity": 37}])
    # owner-only things are refused by the rules
    for action in (lambda: repo.delete_product(product["id"]), lambda: repo.create_store("Branch 2"),
                   lambda: repo.save_settings({"sales_period_days": 30, "buffer_days": 3, "max_days_of_supply": 30, "target_days_of_supply": 14}),
                   lambda: repo.delete_sale(repo.list_sales()[0]["id"])):
        with pytest.raises(StorageError):
            action()
    with pytest.raises(AuthError, match="Only the owner"):
        staff.new_join_code()
    assert saved[0]["id"] == product["id"]


def test_owner_manages_the_team():
    backend = FakeBackend()
    owner, me = owner_account(backend)
    staff = device(backend)
    staff.sign_up("staff@shop.ph", "staff password")
    staff.confirm_email("staff@shop.ph", backend.outbox["staff@shop.ph"])
    staff.join_business(me.join_code, "Ana")
    team = owner.team()
    assert [(m["email"], m["role"]) for m in team] == [("owner@shop.ph", "owner"), ("staff@shop.ph", "staff")]
    old = me.join_code
    assert owner.new_join_code() != old                                     # the old code stops working
    with pytest.raises(AuthError, match="cannot remove their own"):
        owner.remove_member(me.user_id)
    owner.remove_member(team[1]["user_id"])
    assert staff.membership() is None                                       # removed staff lose access


def test_two_businesses_never_see_each_other():
    backend = FakeBackend()
    a, _ = owner_account(backend, "a@one.ph", "password one", "Shop One")
    b, _ = owner_account(backend, "b@two.ph", "password two", "Shop Two")
    services.add_products(SupabaseRepository(a.client), [validation.validate_product(GOOD)[0]], TODAY)
    other = SupabaseRepository(b.client)
    assert [s["name"] for s in other.list_stores()] == ["Main store"]
    assert other.list_products() == []
    # both may call a store "Main store": names only need to be unique inside one business
    assert len(backend.tables["stores"]) == 2


def test_forgotten_password_is_reset_with_an_emailed_code():
    backend = FakeBackend()
    owner_account(backend)
    phone = device(backend)
    phone.send_reset_code("owner@shop.ph")
    with pytest.raises(AuthError, match="at least 8"):
        phone.reset_password("owner@shop.ph", backend.outbox["owner@shop.ph"], "short")
    me = phone.reset_password("owner@shop.ph", backend.outbox["owner@shop.ph"], "a brand new password")
    assert me.is_owner
    device(backend).sign_in("owner@shop.ph", "a brand new password")
    with pytest.raises(AuthError):
        device(backend).sign_in("owner@shop.ph", "correct horse")


def test_reset_for_an_unknown_email_says_nothing_about_who_has_an_account():
    device(FakeBackend()).send_reset_code("nobody@shop.ph")                 # no error, no hint


def _jwt(role):
    part = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{part}.signature"


def test_the_secret_service_role_key_is_refused():
    assert auth.is_secret_key(_jwt("service_role")) and auth.is_secret_key("sb_secret_abc123")
    assert not auth.is_secret_key(_jwt("anon")) and not auth.is_secret_key("sb_publishable_abc123")
    with pytest.raises(AuthError, match="service_role"):
        auth.online_settings({"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_ANON_KEY": _jwt("service_role")})
    with pytest.raises(AuthError, match="not connected"):
        auth.online_settings({})
    assert auth.online_settings({"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_KEY": _jwt("anon")})[0] == "https://x.supabase.co"


def test_bringing_in_local_data_fills_the_new_store_and_never_counts_twice(tmp_path):
    from balanse.repository import LocalRepository
    from . import demo_fixture
    local = LocalRepository(str(tmp_path / "old.db"))
    local.rename_store(local.list_stores()[0]["id"], "Hife store")
    demo_fixture.load_into(local, TODAY)
    backend = FakeBackend()
    owner, _ = owner_account(backend)
    online = SupabaseRepository(owner.client)
    counts = services.copy_into(local, online)
    assert counts["products"] == len(demo_fixture.PRODUCTS) and counts["sales"] > 0 and counts["stock"] > 0
    assert [s["name"] for s in online.list_stores()] == ["Hife store"]           # the empty first store was taken over
    again = services.copy_into(LocalRepository(str(tmp_path / "old.db")), online)
    assert again["products"] == 0 and again["skipped"] == len(demo_fixture.PRODUCTS)
    # the copy reaches every device of the business
    phone = device(backend)
    phone.sign_in("owner@shop.ph", "correct horse")
    assert len(SupabaseRepository(phone.client).list_products()) == len(demo_fixture.PRODUCTS)


def test_without_email_confirmation_a_new_owner_goes_straight_in():
    """With "Confirm email" switched off in Supabase, sign-up gives a session at once: no code screen."""
    backend = FakeBackend(confirm_email=False)
    a = device(backend)
    assert a.sign_up("owner@shop.ph", "correct horse", "Gabriel") is False      # no code needed
    me = a.create_business("Hife Store", "Gabriel")
    assert me.is_owner and me.business_name == "Hife Store"
    assert device(backend).sign_in("owner@shop.ph", "correct horse").business_name == "Hife Store"
