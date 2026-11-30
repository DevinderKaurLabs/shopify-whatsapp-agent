"""
The store's product catalog.

Every public Shopify store serves its published products at  https://STORE/products.json
(no API key needed). We load them once, keep them in memory, and refresh in the background.
For offline demos you can point CATALOG_FILE at a saved products.json instead.
"""

import html
import json
import re
import threading
import time

import requests

PAGE_SIZE = 250   # Shopify's maximum per page
MAX_PAGES = 40    # safety cap: 10,000 products

WORD = re.compile(r"[a-z0-9]+")
STOP_WORDS = {
    "a", "an", "the", "for", "with", "and", "or", "in", "on", "of", "to", "my", "me", "i",
    "want", "need", "looking", "show", "find", "any", "some", "do", "you", "have", "is",
    "are", "under", "below", "less", "than", "over", "above", "cheap", "please", "hi",
}


def _words(text: str) -> set:
    """Lowercase words with a very light singular/plural fix (dresses -> dress, shoes -> shoe)."""
    out = set()
    for w in WORD.findall((text or "").lower()):
        if w in STOP_WORDS:
            continue
        if len(w) > 4 and w.endswith("es") and w[:-2].endswith(("ss", "sh", "ch", "x")):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def _clean_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _num(value):
    """249.0 -> 249, 19.99 stays 19.99 (so replies don't say $249.0)."""
    value = round(float(value), 2)
    return int(value) if value.is_integer() else value


def _normalise(p: dict, store_url: str) -> dict:
    """Turn one raw Shopify product into the small record the agent needs."""
    variants = p.get("variants") or [{}]
    prices = [float(v.get("price") or 0) for v in variants]
    compare = [float(v.get("compare_at_price") or 0) for v in variants]
    tags = p.get("tags") or []
    if isinstance(tags, str):  # some stores return a comma-separated string
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    options = {o.get("name"): o.get("values", []) for o in (p.get("options") or [])
               if o.get("name") and o.get("name") != "Title"}
    images = p.get("images") or []
    description = _clean_html(p.get("body_html"))

    in_stock = [v.get("title") for v in variants if v.get("available", True) and v.get("title")]
    sold_out = [v.get("title") for v in variants if not v.get("available", True) and v.get("title")]

    record = {
        "title": p.get("title", ""),
        "handle": p.get("handle", ""),
        "price": _num(min(prices)),
        "compare_at_price": _num(max(compare)) if any(compare) else None,
        "on_sale": any(c > pr for c, pr in zip(compare, prices)),
        "available": any(v.get("available", True) for v in variants),
        "url": f"{store_url}/products/{p.get('handle', '')}",
        "image": images[0].get("src") if images else None,
        "product_type": p.get("product_type", ""),
        "vendor": p.get("vendor", ""),
        "tags": tags,
        "options": options,
        # Which sizes/colours can be bought right now ("Default Title" = no variants).
        "in_stock": [t for t in in_stock if t != "Default Title"][:20],
        "sold_out": [t for t in sold_out if t != "Default Title"][:20],
        "description": description[:200],
    }
    # Pre-computed word sets make searching fast.
    record["_title"] = _words(record["title"])
    record["_type"] = _words(record["product_type"]) | _words(" ".join(tags))
    record["_other"] = (_words(record["vendor"]) | _words(description)
                        | _words(" ".join(v for vals in options.values() for v in vals)))
    return record


class Catalog:
    def __init__(self, store_url: str = "", catalog_file: str = "", refresh_minutes: int = 30):
        self.store_url = store_url.rstrip("/")
        self.catalog_file = catalog_file
        self.refresh_minutes = refresh_minutes
        self.products: list = []
        self.loaded_at = 0.0

    # ---------- loading ----------
    def load(self) -> int:
        if self.catalog_file:
            with open(self.catalog_file, encoding="utf-8") as f:
                raw = json.load(f).get("products", [])
        else:
            raw = self._fetch_from_shopify()
        self.products = [_normalise(p, self.store_url) for p in raw]
        self.loaded_at = time.time()
        return len(self.products)

    def _fetch_from_shopify(self) -> list:
        raw = []
        for page in range(1, MAX_PAGES + 1):
            r = requests.get(
                f"{self.store_url}/products.json",
                params={"limit": PAGE_SIZE, "page": page},
                headers={"User-Agent": "Mozilla/5.0 (WhatsApp shopping assistant)"},
                timeout=20,
            )
            r.raise_for_status()
            batch = r.json().get("products", [])
            raw.extend(batch)
            if len(batch) < PAGE_SIZE:  # a short page means we reached the end
                break
        return raw

    def start_auto_refresh(self):
        """Reload the catalog every few minutes so prices and stock stay current."""
        if self.catalog_file or self.refresh_minutes <= 0:
            return

        def loop():
            while True:
                time.sleep(self.refresh_minutes * 60)
                try:
                    print(f"Catalog refreshed: {self.load()} products")
                except Exception as error:  # keep the old catalog if a refresh fails
                    print("Catalog refresh failed:", error)

        threading.Thread(target=loop, daemon=True).start()

    # ---------- searching ----------
    def search(self, query: str = "", max_price: float = 0, min_price: float = 0,
               on_sale_only: bool = False, limit: int = 5) -> list:
        wanted = _words(query)
        results = []
        for p in self.products:
            if not p["available"]:
                continue
            if max_price and p["price"] > max_price:
                continue
            if min_price and p["price"] < min_price:
                continue
            if on_sale_only and not p["on_sale"]:
                continue
            if wanted:
                score = (3 * len(wanted & p["_title"]) + 2 * len(wanted & p["_type"])
                         + len(wanted & p["_other"]))
                if score == 0:
                    continue
            else:
                score = 0
            results.append((score, p))

        # Best match first; cheaper first when scores tie.
        results.sort(key=lambda item: (-item[0], item[1]["price"]))
        return [{k: v for k, v in p.items() if not k.startswith("_")} for _, p in results[:limit]]

    def get(self, handle: str):
        """One product by its handle (the last part of its link), including sold-out ones."""
        for p in self.products:
            if p["handle"] == handle:
                return {k: v for k, v in p.items() if not k.startswith("_")}
        return None

    def summary(self) -> str:
        """A one-line overview of what the store sells, for the agent's instructions."""
        types = sorted({p["product_type"] for p in self.products if p["product_type"]})
        return f"{len(self.products)} products. Categories: {', '.join(types[:25]) or 'not labelled'}."
