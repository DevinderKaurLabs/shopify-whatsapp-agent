"""
WhatsApp shopping assistant for any Shopify store
-------------------------------------------------
Customer on WhatsApp -> Twilio -> this app -> Gemini (decides to search) -> search_products()
-> Gemini writes the reply -> customer gets products with prices, links and a photo.

Set it up for a new store by changing .env only. No code changes needed.
"""

import json
import os
import re
import threading
import time
from collections import defaultdict, deque

from dotenv import load_dotenv
from flask import Flask, abort, request
from google import genai
from google.genai import types
from twilio.request_validator import RequestValidator
from twilio.rest import Client as TwilioClient
from twilio.twiml.messaging_response import MessagingResponse

import storefront
from catalog import Catalog

load_dotenv(override=True)  # .env always wins over old keys saved in Windows

# ---------- Store settings (all from .env) ----------
STORE_NAME = os.getenv("STORE_NAME", "Our Store")
STORE_URL = os.getenv("STORE_URL", "").rstrip("/")
CURRENCY = os.getenv("STORE_CURRENCY", "USD")
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME", "Noor")
HUMAN_CONTACT = os.getenv("HUMAN_CONTACT", "our customer care team")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
# Backup models, used when the main one is busy. Comma-separated. Run list_models.py to see yours.
MODELS = [MODEL] + [m.strip() for m in os.getenv("GEMINI_BACKUP_MODELS", "gemini-3.7-flash,gemini-3.5-flash").split(",") if m.strip()]
SEND_IMAGES = os.getenv("SEND_IMAGES", "true").lower() == "true"

# ---------- The catalog (the agent's knowledge) ----------
catalog = Catalog(
    store_url=STORE_URL,
    catalog_file=os.getenv("CATALOG_FILE", ""),
    refresh_minutes=int(os.getenv("REFRESH_MINUTES", "30")),
)

# ---------- Personality ----------
def system_prompt() -> str:
    return f"""
You are {ASSISTANT_NAME}, the WhatsApp shopping assistant for {STORE_NAME} ({STORE_URL}).
The store has {catalog.summary()} Prices are in {CURRENCY}.

How you work:
- ALWAYS call search_products before recommending anything. Never invent products, prices,
  stock or links. Only mention products the tool returned.
- If the request is vague (no type, size or budget), ask ONE short question, or search broadly
  and show the best options.
- Recommend at most 3 products. For each: name, price in {CURRENCY} (mention the old price if
  it is on sale), one short reason it fits, and the product link on its own line.
- If nothing matches, say so honestly and suggest the closest alternative you found.
- Messages from the website's "Ask about this product" button include a [Product page] note
  with that product's details. Answer about THAT product first: price, which sizes/options
  are in stock (in_stock) and which are sold out (sold_out). Only search for alternatives if
  they ask, or if what they want is sold out.
- If the customer says "this", "these", "it" or "they" without naming a product, they mean the
  product from the most recent [Product page] note in the chat. Answer about that product.
- For orders, delivery, returns or payments, say you can't check those yet and point them
  to {HUMAN_CONTACT}.
- Write like a friendly WhatsApp message: short, no markdown headings, at most 2 emojis.
- Reply in the customer's language (English or Arabic).
"""

# ---------- Memory: last 10 messages per customer ----------
memory = defaultdict(lambda: deque(maxlen=10))
# One message at a time per customer, so quick follow-ups are answered in order
# and the memory never gets mixed up.
locks = defaultdict(threading.Lock)

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

PRODUCT_LINK = re.compile(r"/products/([A-Za-z0-9][A-Za-z0-9_-]*)")


def product_from_message(message: str):
    """If the message contains a product link from the store, return that product."""
    match = PRODUCT_LINK.search(message)
    return catalog.get(match.group(1).lower()) if match else None


def ask_agent(phone: str, message: str):
    """Returns (reply_text, image_url_or_None)."""
    found = []  # products the agent looked at during this turn

    # ---------- The tool: Gemini decides when to call it ----------
    def search_products(query: str, max_price: float = 0, min_price: float = 0,
                        on_sale_only: bool = False) -> list[dict]:
        """Search the store's catalog for products the customer can buy now.

        Args:
            query: What the customer wants, in a few keywords, e.g. "black running shoes".
            max_price: Highest price in the store currency. 0 means no limit.
            min_price: Lowest price in the store currency. 0 means no limit.
            on_sale_only: True if the customer only wants discounted items.
        """
        results = catalog.search(query, max_price, min_price, on_sale_only)
        print(f"  tool: search_products({query!r}, max={max_price}, sale={on_sale_only}) -> {len(results)}")
        found.extend(results)
        return results

    # Came from a product page? Attach that product's live details so the agent
    # (and its memory, for follow-ups like "is M available?") knows exactly what they mean.
    product = product_from_message(message)
    if product:
        found.append(product)
        message += "\n\n[Product page] " + json.dumps(product, ensure_ascii=False)

    history = memory[phone]
    history.append(types.Content(role="user", parts=[types.Part(text=message)]))

    reply = None
    for model in MODELS:  # your main model first, then the backups from .env
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=list(history),
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt(),
                        tools=[search_products],  # automatic function calling
                    ),
                )
                reply = (response.text or "").strip() or "Sorry, could you rephrase that?"
                break
            except Exception as error:
                busy = any(code in str(error) for code in ("503", "UNAVAILABLE", "429", "500", "overloaded"))
                print(f"AI error ({model}, try {attempt + 1}):", str(error)[:200])
                if not busy:
                    break  # wrong key or model name: retrying won't help, try the next model
                time.sleep(2 * (attempt + 1))  # busy: wait 2s, then 4s, then try again
        if reply:
            if model != MODEL:
                print(f"  answered by backup model {model}")
            break

    if not reply:
        reply = "Sorry, I'm having a little trouble right now. Please try again in a minute."
        found.clear()

    history.append(types.Content(role="model", parts=[types.Part(text=reply)]))

    # Attach the photo of the first product the reply actually mentions.
    image = next((p["image"] for p in found if p["image"] and p["url"] in reply), None)
    return reply, image


# ---------- Webhook ----------
app = Flask(__name__)
validator = RequestValidator(os.getenv("TWILIO_AUTH_TOKEN", ""))
PUBLIC_WEBHOOK_URL = os.getenv("PUBLIC_WEBHOOK_URL", "")

# With your Twilio Account SID + Auth Token in .env, replies are sent in the background,
# so slow AI answers never hit Twilio's 15-second limit.
twilio_client = None
if os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"):
    twilio_client = TwilioClient(os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN"))
    print("Replies: sent in the background through Twilio")
else:
    print("Replies: sent directly (add TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN to .env for slow AI models)")


def public_url(link: str) -> str:
    """WhatsApp needs a full web address for photos. Turn '/static/products/x.jpg' into
    'https://your-ngrok-address/static/products/x.jpg'. Full links (Shopify CDN) stay as they are."""
    if link.startswith("http"):
        return link
    base = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    if not base:  # work it out from the request ngrok/Twilio sent us
        proto = request.headers.get("X-Forwarded-Proto", request.scheme)
        base = f"{proto}://{request.host}"
    return base + link


def full_links(reply: str, base: str) -> str:
    """With no STORE_URL (demo store), turn '/products/x' into a clickable full link."""
    return re.sub(r"(?<![\w/.:])/products/", base + "/products/", reply)


@app.route("/whatsapp", methods=["POST"])
def whatsapp():
    # Optional security: only accept requests that really come from Twilio.
    if os.getenv("TWILIO_AUTH_TOKEN") and PUBLIC_WEBHOOK_URL:
        signature = request.headers.get("X-Twilio-Signature", "")
        if not validator.validate(PUBLIC_WEBHOOK_URL, request.form, signature):
            abort(403)

    incoming = request.values.get("Body", "").strip()
    sender = request.values.get("From", "")            # the customer, e.g. whatsapp:+9715...
    our_number = request.values.get("To", "")          # the store's WhatsApp number
    print(f"{sender}: {incoming}")

    # Quick answers: reply straight away.
    if incoming.lower() == "reset" or not incoming:
        if incoming:
            memory.pop(sender, None)
            reply = "Fresh start! What are you shopping for today?"
        else:
            reply = f"Hi! I'm {ASSISTANT_NAME} from {STORE_NAME}. Tell me what you're looking for."
        twiml = MessagingResponse()
        twiml.message(reply)
        return str(twiml), 200, {"Content-Type": "application/xml"}

    # AI answers can take longer than Twilio's 15-second limit. So we answer Twilio at once
    # and send the AI's reply a moment later as a separate message.
    if twilio_client:
        base = public_url("/")[:-1]  # work out our public address now, while we have the request
        threading.Thread(target=answer_later, args=(sender, our_number, incoming, base), daemon=True).start()
        return str(MessagingResponse()), 200, {"Content-Type": "application/xml"}

    # Without Twilio keys: answer in the same request (fine while replies are fast).
    with locks[sender]:
        reply, image = ask_agent(sender, incoming)
    reply = full_links(reply, public_url("/")[:-1])
    twiml = MessagingResponse()
    msg = twiml.message(reply[:1500])
    if image and SEND_IMAGES:
        msg.media(public_url(image))
    return str(twiml), 200, {"Content-Type": "application/xml"}


def answer_later(sender: str, our_number: str, incoming: str, base: str):
    """Runs in the background: ask the AI, then send the reply through Twilio."""
    with locks[sender]:  # wait for this customer's previous message to finish first
        started = time.time()
        try:
            reply, image = ask_agent(sender, incoming)
        except Exception as error:
            print("Agent error:", error)
            reply, image = "Sorry, I'm having a little trouble right now. Please try again in a minute.", None
        reply = full_links(reply, base)
        try:
            # The text goes on its own, so it always arrives even if a photo can't be loaded.
            twilio_client.messages.create(from_=our_number, to=sender, body=reply[:1500])
            print(f"  replied in {time.time() - started:.1f}s")
        except Exception as error:
            print("Twilio send error:", error)
            return
        if image and SEND_IMAGES:
            try:
                photo = image if image.startswith("http") else base + image
                twilio_client.messages.create(from_=our_number, to=sender, media_url=[photo])
            except Exception as error:
                print("Twilio photo error:", error)


@app.route("/")
def home():
    return (f"{STORE_NAME} WhatsApp assistant is running with {len(catalog.products)} products. "
            f'<a href="/shop">Open the demo store</a>')


# ---------- Demo storefront with the website widget (see storefront.py) ----------
storefront.settings.update(
    catalog=catalog,
    store=STORE_NAME,
    currency=CURRENCY,
    assistant=ASSISTANT_NAME,
    number=os.getenv("WHATSAPP_NUMBER", "14155238886"),  # Twilio sandbox number by default
    join=os.getenv("SANDBOX_JOIN", ""),                  # e.g. "join silver-lion"
)
app.register_blueprint(storefront.shop)


# Load products when the app starts.
print(f"Loaded {catalog.load()} products from {os.getenv('CATALOG_FILE') or STORE_URL}")
catalog.start_auto_refresh()

if __name__ == "__main__":
    app.run(port=int(os.getenv("PORT", 5000)))
