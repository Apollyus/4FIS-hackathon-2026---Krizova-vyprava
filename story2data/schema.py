"""Exportovaný datový model (to, co vidí analytik, UI i MCP agent).  KONTRAKT.

Vrstvy:
  dim      – číselník (nepočítá se do "15 tabulek", říkáme "a k tomu číselníky")
  master   – kmenová data z baseline
  event    – události ze simulace (tady žije příběh)
  derived  – dopočítané z událostí

priority: MUST / SHOULD.  owner: kdo tabulku plní.
Latentní veličiny (skutečná poptávka, ztracené prodeje) sem NEPATŘÍ – jdou jen do _truth/.

Z této definice se generuje ER diagram v UI (David) a DDL pro SQLite (Michal).
"""
from __future__ import annotations

TABLES: dict[str, dict] = {
    # ---------------- číselníky ----------------
    "regions": {
        "layer": "dim", "priority": "MUST", "owner": "michal",
        "pk": ["region_id"],
        "columns": {"region_id": "TEXT", "name": "TEXT"},
        "fks": {},
    },
    "categories": {
        "layer": "dim", "priority": "MUST", "owner": "michal",
        "pk": ["category_id"],
        "columns": {"category_id": "TEXT", "name": "TEXT", "price_sensitivity": "TEXT"},  # low/medium/high
        "fks": {},
    },
    # ---------------- kmenová data ----------------
    "stores": {
        "layer": "master", "priority": "MUST", "owner": "michal",
        "pk": ["store_id"],
        "columns": {"store_id": "TEXT", "name": "TEXT", "region_id": "TEXT", "city": "TEXT",
                    "size_m2": "INTEGER", "opened_date": "DATE"},
        "fks": {"region_id": "regions.region_id"},
    },
    "suppliers": {
        "layer": "master", "priority": "MUST", "owner": "michal",
        "pk": ["supplier_id"],
        "columns": {"supplier_id": "TEXT", "name": "TEXT", "base_lead_time_days": "INTEGER",
                    "reliability_rating": "REAL"},
        "fks": {},
    },
    "products": {
        "layer": "master", "priority": "MUST", "owner": "michal",
        "pk": ["product_id"],
        "columns": {"product_id": "TEXT", "name": "TEXT", "category_id": "TEXT", "supplier_id": "TEXT",
                    "unit_price": "REAL", "unit_cost": "REAL"},
        "fks": {"category_id": "categories.category_id", "supplier_id": "suppliers.supplier_id"},
    },
    "customers": {
        "layer": "master", "priority": "MUST", "owner": "michal",
        "pk": ["customer_id"],
        "columns": {"customer_id": "TEXT", "home_store_id": "TEXT", "segment": "TEXT",
                    "joined_date": "DATE"},
        "fks": {"home_store_id": "stores.store_id"},
    },
    # ---------------- události ze simulace ----------------
    "store_visits_daily": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # data z engine.store_daily
        "pk": ["date", "store_id"],
        "columns": {"date": "DATE", "store_id": "TEXT", "visitors": "INTEGER"},
        "fks": {"store_id": "stores.store_id"},
    },
    "inventory_daily": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # data z engine.store_product_daily
        "pk": ["date", "store_id", "product_id"],
        "columns": {"date": "DATE", "store_id": "TEXT", "product_id": "TEXT",
                    "stock_open": "INTEGER", "received": "INTEGER", "sold": "INTEGER", "stock_close": "INTEGER"},
        "fks": {"store_id": "stores.store_id", "product_id": "products.product_id"},
    },
    "purchase_orders": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # data z engine.purchase_orders
        "pk": ["po_id"],
        "columns": {"po_id": "TEXT", "supplier_id": "TEXT", "store_id": "TEXT", "product_id": "TEXT",
                    "order_date": "DATE", "promised_date": "DATE", "qty_ordered": "INTEGER"},
        "fks": {"supplier_id": "suppliers.supplier_id", "store_id": "stores.store_id",
                "product_id": "products.product_id"},
    },
    "deliveries": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # data z engine.deliveries
        "pk": ["delivery_id"],
        "columns": {"delivery_id": "TEXT", "po_id": "TEXT", "delivered_date": "DATE", "qty_delivered": "INTEGER"},
        "fks": {"po_id": "purchase_orders.po_id"},
    },
    "transactions": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # rozpad z denních agregátů
        "pk": ["transaction_id"],
        "columns": {"transaction_id": "TEXT", "date": "DATE", "store_id": "TEXT", "customer_id": "TEXT",
                    "total_amount": "REAL", "n_items": "INTEGER"},
        "fks": {"store_id": "stores.store_id", "customer_id": "customers.customer_id"},
    },
    "transaction_items": {
        "layer": "event", "priority": "MUST", "owner": "michal",
        "pk": ["transaction_id", "line_no"],
        "columns": {"transaction_id": "TEXT", "line_no": "INTEGER", "product_id": "TEXT",
                    "qty": "INTEGER", "unit_price": "REAL", "line_amount": "REAL"},
        "fks": {"transaction_id": "transactions.transaction_id", "product_id": "products.product_id"},
    },
    "complaints": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # počty z engine.complaints_daily + texty
        "pk": ["complaint_id"],
        "columns": {"complaint_id": "TEXT", "date": "DATE", "store_id": "TEXT", "customer_id": "TEXT",
                    "product_id": "TEXT", "reason": "TEXT", "text": "TEXT"},
        "fks": {"store_id": "stores.store_id", "customer_id": "customers.customer_id",
                "product_id": "products.product_id"},
    },
    "competitor_price_checks": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # týdenní průzkum cen z engine.competitor_prices
        "pk": ["check_date", "region_id", "category_id"],
        "columns": {"check_date": "DATE", "region_id": "TEXT", "category_id": "TEXT",
                    "competitor_price_index": "REAL"},  # 1.00 = stejné ceny jako my
        "fks": {"region_id": "regions.region_id", "category_id": "categories.category_id"},
    },
    "marketing_campaigns": {
        "layer": "event", "priority": "MUST", "owner": "michal",  # z eventů typu marketing_campaign
        "pk": ["campaign_id"],
        "columns": {"campaign_id": "TEXT", "name": "TEXT", "region_id": "TEXT",
                    "start_date": "DATE", "end_date": "DATE", "channel": "TEXT", "budget_czk": "REAL"},
        "fks": {"region_id": "regions.region_id"},
    },
    "price_changes": {
        "layer": "event", "priority": "SHOULD", "owner": "michal",  # z eventů typu price_change (naše slevy/zdražení)
        "pk": ["price_change_id"],
        "columns": {"price_change_id": "TEXT", "name": "TEXT", "region_id": "TEXT", "category_id": "TEXT",
                    "start_date": "DATE", "end_date": "DATE", "change_pct": "REAL"},
        "fks": {"region_id": "regions.region_id", "category_id": "categories.category_id"},
    },
    # ---------------- odvozené ----------------
    "supplier_invoices": {
        "layer": "derived", "priority": "SHOULD", "owner": "michal",
        "pk": ["invoice_id"],
        "columns": {"invoice_id": "TEXT", "delivery_id": "TEXT", "supplier_id": "TEXT", "invoice_date": "DATE",
                    "amount": "REAL", "late_delivery_credit": "REAL"},  # dobropis za zpoždění
        "fks": {"delivery_id": "deliveries.delivery_id", "supplier_id": "suppliers.supplier_id"},
    },
    "nps_surveys": {
        "layer": "derived", "priority": "SHOULD", "owner": "michal",
        "pk": ["survey_id"],
        "columns": {"survey_id": "TEXT", "date": "DATE", "store_id": "TEXT", "customer_id": "TEXT",
                    "score": "INTEGER"},  # 0..10
        "fks": {"store_id": "stores.store_id", "customer_id": "customers.customer_id"},
    },
}


def tables(priority: str | None = None, layer: str | None = None) -> list[str]:
    return [n for n, t in TABLES.items()
            if (priority is None or t["priority"] == priority) and (layer is None or t["layer"] == layer)]


def ddl(name: str) -> str:
    """CREATE TABLE pro SQLite (cizí klíče jako REFERENCES)."""
    t = TABLES[name]
    cols = []
    for col, typ in t["columns"].items():
        ref = t["fks"].get(col)
        cols.append(f"  {col} {typ}" + (f" REFERENCES {ref.split('.')[0]}({ref.split('.')[1]})" if ref else ""))
    cols.append(f"  PRIMARY KEY ({', '.join(t['pk'])})")
    return f"CREATE TABLE {name} (\n" + ",\n".join(cols) + "\n);"
