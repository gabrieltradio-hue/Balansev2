"""What the screens ask for: load and analyze the data, save products and sales,
import files, and keep the alerts list in step.

No Streamlit here, so every function can be tested without a browser.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .clock import today as _today
from .engine import OPTIMAL, Settings, analyze_all
from .repository import Repository, StorageError
from .validation import validate_settings


# ---------------------------------------------------------------- settings
def get_settings(repo: Repository) -> Settings:
    saved = repo.get_settings()
    return Settings(**saved) if saved else Settings()


def save_settings(repo: Repository, values: dict) -> tuple[Optional[Settings], list[str], list[str]]:
    settings, errors, warnings = validate_settings(values, repo.list_products())
    if settings is not None:
        repo.save_settings(settings.as_dict())
    return settings, errors, warnings


# ---------------------------------------------------------------- analysis
def load_everything(repo: Repository, as_of: Optional[date] = None) -> dict:
    """Read all saved data, run the analysis, and bring the alerts list up to date."""
    as_of = as_of or _today()
    with repo.one_load():
        settings = get_settings(repo)
        products = repo.list_products()
        sales = repo.list_sales()
        records = repo.list_inventory_records()
        results = analyze_all(products, sales, records, settings, as_of)
        alerts = sync_alerts(repo, results)
    return {"as_of": as_of, "settings": settings, "products": products, "sales": sales,
            "records": records, "results": results, "alerts": alerts}


def sync_alerts(repo: Repository, results: list[dict]) -> list[dict]:
    """One alert for every product that is not Optimal.

    * A new alert starts as not reviewed.
    * If the product's status changes, the alert is replaced and is not reviewed again.
    * If the status stays the same, the "reviewed" mark is kept (only the wording is refreshed).
    * When a product becomes Optimal, its alert is removed.
    Marking an alert as reviewed never changes a status or a stock quantity.
    """
    existing = {a["product_id"]: a for a in repo.list_alerts()}
    wanted = {r["product_id"]: r for r in results if r["status"] != OPTIMAL}
    gone = [product_id for product_id in existing if product_id not in wanted]
    for product_id in gone:
        repo.delete_alert(product_id)
    changed = []
    for product_id, result in wanted.items():
        old = existing.get(product_id)
        new = {"product_id": product_id, "classification": result["status"],
               "explanation": result["explanation"], "suggested_action": result["suggested_action"]}
        if old is None or old["classification"] != result["status"]:
            changed.append(dict(new, reviewed=False, reviewed_at=None))
        elif old["explanation"] != result["explanation"] or old["suggested_action"] != result["suggested_action"]:
            changed.append(dict(new, reviewed=old["reviewed"], reviewed_at=old.get("reviewed_at"),
                                created_at=old.get("created_at")))
    if changed:
        repo.upsert_alerts(changed)
    # read them again only when something was saved or removed
    by_product = {a["product_id"]: a for a in repo.list_alerts()} if changed or gone else existing
    return [dict(by_product[r["product_id"]], **{"result": r}) for r in results if r["product_id"] in by_product]


# ---------------------------------------------------------------- products
def add_products(repo: Repository, clean_rows: list[dict], as_of: Optional[date] = None) -> list[dict]:
    """Save new products and write today's stock quantity into the stock history."""
    as_of = as_of or _today()
    saved = repo.insert_products(clean_rows)
    repo.upsert_inventory_records(
        [{"product_id": p["id"], "record_date": as_of, "stock_quantity": p["current_stock"]} for p in saved])
    return saved


def save_product_prices(repo: Repository, clean_rows: list[dict], saved: list[dict]) -> tuple[int, Optional[str]]:
    """The supplier prices that came with new products, saved to the Price Market after the products.
    Returns (prices saved, problem). The products stay saved even if the prices cannot be."""
    ids = {p["name"].lower(): p["id"] for p in saved}
    prices = [dict(r["price"], product_id=ids[r["name"].lower()]) for r in clean_rows
              if r.get("price") and r["name"].lower() in ids]
    if not prices:
        return 0, None
    try:
        return repo.insert_prices(prices), None
    except StorageError as problem:
        return 0, str(problem)


def _fresh_stock(repo: Repository, product: dict) -> float:
    """The product's stock right now, read from storage (the dict on the screen may be out of date)."""
    current = repo.get_product(product["id"])
    if current is None:
        raise StorageError(f"'{product['name']}' is not in this store any more. Reload the page.")
    return float(current["current_stock"])


def _same(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return a == b


def update_product(repo: Repository, product: dict, clean: dict, as_of: Optional[date] = None) -> None:
    """Save only what the user changed, so an old copy of the form cannot overwrite newer stock."""
    as_of = as_of or _today()
    changed = {k: v for k, v in clean.items() if k not in product or not _same(v, product[k])}
    if not changed:
        return
    if "current_stock" in changed:
        changed["current_stock"] = round(float(changed["current_stock"]), 6)
    repo.update_product(product["id"], changed)
    if "current_stock" in changed:
        repo.upsert_inventory_records(
            [{"product_id": product["id"], "record_date": as_of, "stock_quantity": changed["current_stock"]}])


def delete_product(repo: Repository, product_id) -> None:
    repo.delete_product(product_id)     # its sales, stock records and alert go with it


# ---------------------------------------------------------------- sales
def record_sale(repo: Repository, product: dict, clean: dict, *, deduct_from_stock: bool,
                as_of: Optional[date] = None) -> list[str]:
    """Save one sale. When `deduct_from_stock` is on, current stock goes down by the
    quantity (and is refused if there is not enough stock). Returns problems, empty when saved.

    The stock is read again from storage right before writing, so a sale recorded elsewhere in
    the meantime is not undone. If the stock cannot be updated, the sale is removed again."""
    as_of = as_of or _today()
    qty = float(clean["quantity_sold"])
    fresh = _fresh_stock(repo, product) if deduct_from_stock else None
    if deduct_from_stock and qty > fresh:
        return [f"Not enough stock. Only {fresh:g} units of '{product['name']}' are in stock. "
                "Correct the quantity, or untick 'Subtract from current stock' if the stock count already reflects this sale."]
    sale_id = repo.add_sale({"product_id": product["id"], "sale_date": clean["sale_date"], "quantity_sold": qty})
    if deduct_from_stock:
        new_stock = round(fresh - qty, 6)
        stock_written = False
        try:
            repo.update_product(product["id"], {"current_stock": new_stock})
            stock_written = True
            repo.upsert_inventory_records([{"product_id": product["id"], "record_date": as_of, "stock_quantity": new_stock}])
        except Exception:
            # undo, so that trying again does not count the sale twice
            if stock_written:
                try:
                    repo.update_product(product["id"], {"current_stock": round(fresh, 6)})
                except Exception:
                    pass
            if sale_id is not None:
                try:
                    repo.delete_sale(sale_id)
                except Exception:
                    pass
            raise
    return []


def add_stock(repo: Repository, product: dict, quantity: float, as_of: Optional[date] = None) -> float:
    """Add units to a product's stock, from the stock as it is in storage now. Returns the new stock."""
    as_of = as_of or _today()
    new_stock = round(_fresh_stock(repo, product) + float(quantity), 6)
    repo.upsert_inventory_records([{"product_id": product["id"], "record_date": as_of, "stock_quantity": new_stock}])
    repo.update_product(product["id"], {"current_stock": new_stock})
    return new_stock


def import_sales(repo: Repository, valid_rows: list[dict]) -> int:
    """Imported sales are history. They do not change the current stock quantity."""
    return repo.insert_sales(valid_rows)


def import_stock_records(repo: Repository, valid_rows: list[dict], as_of: Optional[date] = None) -> int:
    """Save stock records. A record dated today also becomes the product's current stock."""
    as_of = as_of or _today()
    count = repo.upsert_inventory_records(valid_rows)
    for row in valid_rows:
        if row["record_date"] == as_of:
            repo.update_product(row["product_id"], {"current_stock": row["stock_quantity"]})
    return count


def daily_sales_series(sales: list[dict], product_id, start: date, end: date) -> list[tuple[date, float]]:
    """Units sold per day for one product, with 0 for days without a sale (for charts)."""
    totals: dict[date, float] = {}
    for s in sales:
        if s["product_id"] == product_id and start <= s["sale_date"] <= end:
            totals[s["sale_date"]] = totals.get(s["sale_date"], 0.0) + s["quantity_sold"]
    days = (end - start).days + 1
    return [(start + timedelta(days=i), totals.get(start + timedelta(days=i), 0.0)) for i in range(days)]


# ---------------------------------------------------------------- bringing in data from this computer
def copy_into(source: Repository, target: Repository) -> dict:
    """The owner's one-time upload: copy every store's products, sales records, stock records and settings
    from one storage (the local file on this computer) into another (the business's online account).

    A store with the same name is filled in rather than created again. Products already in the target store
    (same name) are skipped with their history, so running it twice does not count anything twice.
    Returns how much was copied."""
    counts = {"stores": 0, "products": 0, "sales": 0, "stock": 0, "skipped": 0}
    all_target = target.list_stores()
    target_stores = {s["name"].lower(): s for s in all_target}
    # a brand-new account has one empty "Main store": the first store brought in takes it over (and its name)
    spare = None
    if len(all_target) == 1:
        target.use_store(all_target[0]["id"])
        if not target.list_products():
            spare = all_target[0]
    for store in source.list_stores():
        source.use_store(store["id"])
        products = source.list_products()
        if not products:
            continue
        dest = target_stores.get(store["name"].lower())
        if dest is None and spare is not None:
            if spare["name"].lower() != store["name"].lower():
                target.rename_store(spare["id"], store["name"])
            dest, spare = {"id": spare["id"], "name": store["name"]}, None
            target_stores[store["name"].lower()] = dest
        if dest is None:
            dest = target.create_store(store["name"])
            target_stores[dest["name"].lower()] = dest
            counts["stores"] += 1
        target.use_store(dest["id"])
        existing = {p["name"].lower() for p in target.list_products()}
        new = [p for p in products if p["name"].lower() not in existing]
        counts["skipped"] += len(products) - len(new)
        if not new:
            continue
        saved = target.insert_products([{"name": p["name"], "category": p["category"], "current_stock": p["current_stock"],
                                         "unit_cost": p["unit_cost"], "lead_time_days": p["lead_time_days"],
                                         "on_order_units": p.get("on_order_units") or 0, "created_at": p.get("created_at")} for p in new])
        new_id = {p["name"].lower(): p["id"] for p in saved}
        moved = {p["id"]: new_id[p["name"].lower()] for p in new if p["name"].lower() in new_id}
        sales = [{"product_id": moved[s["product_id"]], "sale_date": s["sale_date"], "quantity_sold": s["quantity_sold"]}
                 for s in source.list_sales() if s["product_id"] in moved]
        records = [{"product_id": moved[r["product_id"]], "record_date": r["record_date"], "stock_quantity": r["stock_quantity"]}
                   for r in source.list_inventory_records() if r["product_id"] in moved]
        if sales:
            target.insert_sales(sales)
        if records:
            target.upsert_inventory_records(records)
        settings = source.get_settings()
        if settings and not target.get_settings():
            target.save_settings(settings)
        counts["products"] += len(saved)
        counts["sales"] += len(sales)
        counts["stock"] += len(records)
    return counts
