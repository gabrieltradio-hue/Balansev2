"""Price Market: recorded supplier and market prices, and plain facts about them. No Streamlit here.

What it does, and why (docs/PRICE_MARKET_PROMPT.md has the evidence behind each point):
  * every price is saved with its unit, how many of the product's stock units that unit holds, the date and
    where it came from, so prices quoted per case and per piece can be compared per stock unit;
  * per product: the latest supplier price, the previous price from the SAME supplier and the change, the
    cheapest latest supplier price, and the latest market price as a reference beside it;
  * the money in stock at the latest supplier prices (the specialist: money tied up in stock is the main
    holding cost).
What it does not do: predict prices, call a change "significant" (no rule was given), tell anyone to buy,
or touch the inventory statuses in engine.py.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Mapping, Optional

import pandas as pd

from .validation import map_columns, parse_date, parse_number
from . import clock

KINDS = {"supplier": "Supplier price", "market": "Market price"}
#: suggestions for the unit a price is quoted per; any short word is accepted
UNITS = ["piece", "pack", "box", "case", "crate", "sack", "tray", "bottle", "can", "kg", "liter", "dozen"]
MAX_NAME, MAX_SOURCE, MAX_NOTE, MAX_UNIT = 80, 120, 200, 20

CSV_COLUMNS = {
    "name": ["productname", "product", "name", "item", "itemname"],
    "price": ["price", "recordedprice", "unitprice", "pricephp"],
    "unit": ["unit", "priceunit", "per", "priceper", "uom"],
    "units": ["unitsperunit", "stockunits", "contains", "qtyperunit", "packsize", "unitsinunit"],
    "where": ["supplierormarket", "supplier", "market", "seller", "marketorsupplier"],
    "date": ["date", "daterecorded", "pricedate", "asof"],
    "source": ["source", "datasource", "reference", "document"],
}
OPTIONAL_COLUMNS = {"kind": ["kind", "type", "pricetype", "pricekind"], "note": ["note", "notes", "remarks"]}


def per_stock_unit(record: Mapping) -> float:
    """The price of one stock unit: a case of 24 at ₱480 is ₱20 a piece when stock is counted in pieces."""
    return float(record["recorded_price"]) / float(record["units_per_price_unit"])


def _kind(value) -> Optional[str]:
    text = str(value or "").strip().lower()
    if text in ("", "supplier", "supplier price", "purchase", "buying"):
        return "supplier"
    if text in ("market", "market price", "reference", "retail", "srp", "competitor"):
        return "market"
    return None


def validate_price(entry: Mapping, *, today: Optional[date] = None) -> tuple[dict, list[str]]:
    """One price as typed or imported. Returns (clean record, problems)."""
    problems, clean = [], {"product_id": entry.get("product_id")}
    if clean["product_id"] in (None, ""):
        problems.append("Choose the product.")
    kind = _kind(entry.get("price_kind"))
    if kind is None:
        problems.append("Kind must be supplier or market.")
    clean["price_kind"] = kind or "supplier"
    where = " ".join(str(entry.get("market_or_supplier") or "").split())
    if not where:
        problems.append("Enter the supplier or market.")
    elif len(where) > MAX_NAME:
        problems.append(f"The supplier or market name can be at most {MAX_NAME} characters.")
    clean["market_or_supplier"] = where
    price, problem = parse_number(str(entry.get("recorded_price") or "").replace("₱", "").replace("PHP", ""), "Price", allow_zero=False)
    if problem:
        problems.append(problem)
    clean["recorded_price"] = price
    unit = " ".join(str(entry.get("price_unit") or "").split()).lower()
    if not unit:
        problems.append("Enter the unit the price is for (piece, case, kg …).")
    elif len(unit) > MAX_UNIT:
        problems.append(f"The unit can be at most {MAX_UNIT} characters.")
    clean["price_unit"] = unit
    units, problem = parse_number(entry.get("units_per_price_unit"), "Stock units in that unit", allow_zero=False)
    if problem:
        problems.append(problem)
    clean["units_per_price_unit"] = units
    when, problem = parse_date(entry.get("date_recorded"), "Date", today=today)
    if problem:
        problems.append(problem)
    clean["date_recorded"] = when
    source = " ".join(str(entry.get("data_source") or "").split())
    if not source:
        problems.append("Enter where the price came from (a receipt number, invoice, price list …).")
    elif len(source) > MAX_SOURCE:
        problems.append(f"The source can be at most {MAX_SOURCE} characters.")
    clean["data_source"] = source
    note = " ".join(str(entry.get("note") or "").split())
    if len(note) > MAX_NOTE:
        problems.append(f"The note can be at most {MAX_NOTE} characters.")
    clean["note"] = note or None
    return clean, problems


def check_prices_csv(frame: pd.DataFrame, *, products_by_name: Mapping[str, Mapping],
                     today: Optional[date] = None) -> tuple[list[dict], list[dict], list[str]]:
    """Rows of a prices CSV. Product names must match a product exactly (case aside). Returns
    (valid records, rejected rows with the reason, problems with the file itself)."""
    columns, problems = map_columns(frame, CSV_COLUMNS)
    if problems:
        return [], [], problems
    extra = {}
    for field, aliases in OPTIONAL_COLUMNS.items():
        found, _ = map_columns(frame, {field: aliases})
        if found:
            extra[field] = found[field]
    valid, rejected = [], []
    for position, row in enumerate(frame.to_dict("records"), start=2):
        name = " ".join(str(row[columns["name"]]).split())
        product = products_by_name.get(name.lower())
        entry = {"product_id": product["id"] if product else None, "price_kind": row[extra["kind"]] if "kind" in extra else "",
                 "market_or_supplier": row[columns["where"]], "recorded_price": row[columns["price"]], "price_unit": row[columns["unit"]],
                 "units_per_price_unit": row[columns["units"]], "date_recorded": row[columns["date"]],
                 "data_source": row[columns["source"]], "note": row[extra["note"]] if "note" in extra else ""}
        clean, errors = validate_price(entry, today=today)
        if product is None:
            errors = [p for p in errors if p != "Choose the product."]
            errors.insert(0, f"Product '{name}' is not in your product list." if name else "Product name is required.")
        if errors:
            rejected.append({"row": position, "product": name, "problem": " ".join(errors)})
        else:
            valid.append(dict(clean, name=product["name"]))
    return valid, rejected, []


# ---------------------------------------------------------------- a price that comes with a product
#: optional columns of a PRODUCTS file. Without supplier_price the others are ignored, so older files import as before.
PRODUCT_PRICE_COLUMNS = {
    "price": ["supplierprice", "buyingprice", "purchaseprice", "price"],
    "supplier": ["supplier", "suppliername", "supplierormarket"],
    "unit": ["priceunit", "priceper"],
    "units": ["unitsperunit", "stockunitsperunit", "qtyperunit", "packsize"],
    "date": ["pricedate", "pricedaterecorded"],
    "source": ["pricesource"],
}
NO_SUPPLIER = "Supplier not given"
PER_STOCK_UNIT = "stock unit"


def _blank(value) -> bool:
    return value is None or str(value).strip() == "" or str(value).strip().lower() == "nan"


def product_price(price, *, supplier=None, unit=None, units=None, when=None, source="", today: Optional[date] = None
                  ) -> tuple[Optional[dict], list[str]]:
    """The supplier price given together with a product (Add a product, or a products file).
    No price: (None, []). Without a unit the price is for one stock unit, like the unit cost."""
    if _blank(price):
        return None, []
    if _blank(unit) and _blank(units):
        unit, units = PER_STOCK_UNIT, 1
    clean, problems = validate_price({
        "product_id": 0, "price_kind": "supplier", "market_or_supplier": NO_SUPPLIER if _blank(supplier) else supplier,
        "recorded_price": price, "price_unit": "" if _blank(unit) else unit, "units_per_price_unit": units,
        "date_recorded": (today or clock.today()) if _blank(when) else when, "data_source": source}, today=today)
    clean.pop("product_id")
    problems = [f"Supplier price: {p}" for p in problems]
    return (None if problems else clean), problems


def product_price_columns(frame: pd.DataFrame) -> tuple[dict, list[str]]:
    """The optional price columns a products file has. Returns (field -> column, problems)."""
    found = {}
    for field, aliases in PRODUCT_PRICE_COLUMNS.items():
        match, _ = map_columns(frame, {field: aliases})
        if match:
            found[field] = match[field]
    if "price" not in found:
        return {}, []
    if ("unit" in found) != ("units" in found):
        return found, ["Give price_unit and units_per_unit together (for example: case and 12), or leave both out "
                       "so supplier_price is the price of one stock unit."]
    return found, []


def price_for_product_row(row: Mapping, columns: Mapping, *, default_source: str, today: Optional[date] = None
                          ) -> tuple[Optional[dict], list[str]]:
    if "price" not in columns:
        return None, []
    get = lambda field: row[columns[field]] if field in columns else None  # noqa: E731
    source = get("source")
    return product_price(get("price"), supplier=get("supplier"), unit=get("unit"), units=get("units"), when=get("date"),
                         source=default_source if _blank(source) else source, today=today)


def _order(records: Iterable[Mapping]) -> list[Mapping]:
    return sorted(records, key=lambda r: (r["date_recorded"], r.get("id") or 0))


def product_summary(product: Mapping, prices: Iterable[Mapping]) -> dict:
    """Plain facts about one product's prices. Every figure is per stock unit."""
    mine = [p for p in prices if p["product_id"] == product["id"]]
    supplier = _order(p for p in mine if p["price_kind"] == "supplier")
    market = _order(p for p in mine if p["price_kind"] == "market")
    out = {"product_id": product["id"], "name": product["name"], "records": len(mine), "latest": None, "previous": None,
           "change": None, "change_pct": None, "cheapest": None, "market": market[-1] if market else None, "suppliers": 0,
           "unit_cost": product.get("unit_cost"), "current_stock": product.get("current_stock")}
    if supplier:
        latest = supplier[-1]
        out["latest"] = latest
        same = [p for p in supplier[:-1] if p["market_or_supplier"].lower() == latest["market_or_supplier"].lower()]
        if same:
            out["previous"] = same[-1]
            out["change"] = per_stock_unit(latest) - per_stock_unit(same[-1])
            out["change_pct"] = out["change"] / per_stock_unit(same[-1]) * 100
        newest = {}
        for p in supplier:                       # the latest price of each supplier
            newest[p["market_or_supplier"].lower()] = p
        out["cheapest"] = min(newest.values(), key=lambda p: (per_stock_unit(p), p["market_or_supplier"].lower()))
        out["suppliers"] = len(newest)
    return out


def summaries(products: Iterable[Mapping], prices: list[Mapping]) -> list[dict]:
    return [product_summary(p, prices) for p in products]


def money_in_stock(rows: Iterable[Mapping]) -> dict:
    """The current stock valued at each product's latest supplier price (an estimate of the money tied up in
    it), for the products that have one, beside the same products at their recorded unit cost."""
    rows = list(rows)
    priced = [r for r in rows if r["latest"] is not None]
    at_latest = sum(float(r["current_stock"] or 0) * per_stock_unit(r["latest"]) for r in priced)
    at_cost = sum(float(r["current_stock"] or 0) * float(r["unit_cost"] or 0) for r in priced)
    return {"at_latest": at_latest, "at_cost": at_cost, "priced": len(priced), "products": len(rows)}


def history(product_id, prices: Iterable[Mapping]) -> list[dict]:
    """A product's prices, oldest first, each with its price per stock unit."""
    return [dict(p, per_unit=per_stock_unit(p)) for p in _order(p for p in prices if p["product_id"] == product_id)]
