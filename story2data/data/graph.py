"""Mapa datasetu: uzly (regiony, prodejny, kategorie, produkty, dodavatelé) a vazby mezi nimi s tržbami.

Čte jen dataset.sqlite (nikdy `_truth/`). Tržby = SUM(sold * unit_price) z inventory_daily.
"""
from __future__ import annotations

import sqlite3

# jediný průchod velkou tabulkou; všechny ostatní součty se z něj odvodí
_SALES = """SELECT i.store_id, i.product_id, SUM(i.sold * p.unit_price)
FROM inventory_daily i JOIN products p ON p.product_id = i.product_id
GROUP BY i.store_id, i.product_id"""


def build_graph(conn: sqlite3.Connection) -> dict:
    """-> {"nodes": [{id, type, name, category, revenue}], "links": [{source, target, type, revenue}]}.

    Typy vazeb: store_region (prodejna leží v regionu), product_category, product_supplier
    a store_category (co prodejna v kategorii prodala). `category` má jen produkt a kategorie.
    """
    products = {pid: (name, category, supplier) for pid, name, category, supplier
                in conn.execute("SELECT product_id, name, category_id, supplier_id FROM products")}
    stores = {sid: (name, region) for sid, name, region in conn.execute("SELECT store_id, name, region_id FROM stores")}

    by_node: dict[str, float] = {}
    by_store_category: dict[tuple[str, str], float] = {}
    for store_id, product_id, revenue in conn.execute(_SALES):
        revenue = revenue or 0.0
        _, category, supplier = products[product_id]
        for key in (store_id, product_id, category, supplier, stores[store_id][1]):
            by_node[key] = by_node.get(key, 0.0) + revenue
        by_store_category[store_id, category] = by_store_category.get((store_id, category), 0.0) + revenue

    def node(ident: str, kind: str, name: str, category: str | None = None) -> dict:
        return {"id": ident, "type": kind, "name": name, "category": category, "revenue": round(by_node.get(ident, 0.0))}

    def link(source: str, target: str, kind: str, revenue: float) -> dict:
        return {"source": source, "target": target, "type": kind, "revenue": round(revenue)}

    nodes = [node(rid, "region", name) for rid, name in conn.execute("SELECT region_id, name FROM regions ORDER BY region_id")]
    nodes += [node(sid, "store", name) for sid, (name, _) in sorted(stores.items())]
    nodes += [node(cid, "category", name, cid)
              for cid, name in conn.execute("SELECT category_id, name FROM categories ORDER BY category_id")]
    nodes += [node(sid, "supplier", name)
              for sid, name in conn.execute("SELECT supplier_id, name FROM suppliers ORDER BY supplier_id")]
    nodes += [node(pid, "product", name, category) for pid, (name, category, _) in sorted(products.items())]

    links = [link(sid, region, "store_region", by_node.get(sid, 0.0)) for sid, (_, region) in sorted(stores.items())]
    for pid, (_, category, supplier) in sorted(products.items()):
        links.append(link(pid, category, "product_category", by_node.get(pid, 0.0)))
        links.append(link(pid, supplier, "product_supplier", by_node.get(pid, 0.0)))
    links += [link(sid, cid, "store_category", revenue) for (sid, cid), revenue in sorted(by_store_category.items())]
    return {"nodes": nodes, "links": links}
