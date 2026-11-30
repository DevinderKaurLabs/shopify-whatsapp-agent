"""
A tiny demo storefront, for pitching without access to the client's Shopify admin.

  /shop                 -> product grid
  /products/<handle>    -> product page, same link shape as Shopify

Both pages load static/whatsapp-widget.js exactly as a real Shopify theme would,
so you can show the floating button and the "Ask about this product" button live.
"""

from html import escape

from flask import Blueprint, abort, url_for

shop = Blueprint("shop", __name__)
settings = {}  # filled in by app.py: catalog, store name, currency, widget options

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>{meta}
<style>
 body{{margin:0;font:16px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#1f2328;background:#fafafa}}
 header{{background:#fff;border-bottom:1px solid #e5e7eb;padding:16px 24px;display:flex;justify-content:space-between;align-items:center}}
 header a{{color:inherit;text-decoration:none;font-weight:700;font-size:20px}}
 .tag{{font-size:12px;color:#57606a;border:1px solid #d0d7de;border-radius:999px;padding:2px 10px}}
 main{{max-width:1040px;margin:0 auto;padding:24px}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:20px}}
 .card{{background:#fff;border:1px solid #e5e7eb;border-radius:12px;overflow:hidden;color:inherit;text-decoration:none}}
 .img{{aspect-ratio:4/5;background:#eceff3 center/cover no-repeat;display:flex;align-items:center;justify-content:center;color:#8c959f;font-size:13px}}
 .card div.info{{padding:12px 14px}}
 .name{{font-weight:600}}
 .price{{font-weight:700}} .was{{color:#8c959f;text-decoration:line-through;font-weight:400;margin-left:6px}}
 .sale{{color:#b42318;font-size:12px;font-weight:700;margin-left:6px}}
 .product{{display:grid;grid-template-columns:1fr 1fr;gap:32px;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:24px}}
 @media(max-width:720px){{.product{{grid-template-columns:1fr}}}}
 h1{{margin:0 0 8px;font-size:28px}}
 select,.add{{width:100%;padding:12px;border-radius:8px;font:inherit;box-sizing:border-box}}
 select{{border:1px solid #d0d7de;background:#fff;margin:8px 0 12px}}
 .add{{background:#1f2328;color:#fff;border:0;font-weight:600;cursor:pointer}}
 .muted{{color:#57606a}}
</style></head>
<body>
<header><a href="{home}">{store}</a><span class="tag">Demo store</span></header>
<main>{body}</main>
<script src="{widget}" defer data-number="{number}" data-join="{join}" data-name="{assistant}"></script>
</body></html>"""


def _money(value):
    return f"{settings['currency']} {value:,.0f}"


def _price_html(p):
    html = f'<span class="price">{_money(p["price"])}</span>'
    if p["on_sale"] and p["compare_at_price"]:
        html += f'<span class="was">{_money(p["compare_at_price"])}</span><span class="sale">SALE</span>'
    return html


def _image(p):
    if p.get("image"):
        return f'<div class="img" style="background-image:url(\'{escape(p["image"])}\')"></div>'
    return '<div class="img">No photo</div>'


def _page(title, body, meta=""):
    return PAGE.format(
        title=escape(title), meta=meta, body=body,
        home=url_for("shop.grid"), store=escape(settings["store"]),
        widget=url_for("static", filename="whatsapp-widget.js"),
        number=escape(settings["number"]), join=escape(settings["join"]),
        assistant=escape(settings["assistant"]),
    )


@shop.route("/shop")
def grid():
    cards = "".join(
        f'<a class="card" href="{url_for("shop.product", handle=p["handle"])}">{_image(p)}'
        f'<div class="info"><div class="name">{escape(p["title"])}</div>{_price_html(p)}'
        f'{"" if p["available"] else " <span class=muted>· Sold out</span>"}</div></a>'
        for p in settings["catalog"].products
    )
    return _page(settings["store"], f'<div class="grid">{cards}</div>')


@shop.route("/products/<handle>")
def product(handle):
    p = settings["catalog"].get(handle)
    if not p:
        abort(404)
    options = ""
    for option_name, values in p["options"].items():
        opts = "".join(
            f'<option{" disabled" if v in p["sold_out"] else ""}>{escape(v)}'
            f'{" (sold out)" if v in p["sold_out"] else ""}</option>' for v in values)
        options += f'<label class="muted">{escape(option_name)}<select>{opts}</select></label>'
    body = (
        f'<div class="product">{_image(p)}<div>'
        f'<h1>{escape(p["title"])}</h1><p>{_price_html(p)}</p>'
        f'<p class="muted">{escape(p["description"])}</p>'
        f'<form action="/cart/add" method="post" onsubmit="event.preventDefault();alert(\'Demo store: checkout is off.\')">'
        f'{options}<button class="add" type="submit">Add to cart</button></form>'
        f'</div></div>'
    )
    meta = f'<meta property="og:title" content="{escape(p["title"])}">'
    return _page(p["title"], body, meta)
