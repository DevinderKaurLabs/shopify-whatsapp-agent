# WhatsApp Shopping Agent for Shopify

Customers tap a WhatsApp button on the store's website and chat with an AI assistant that knows the
store's live products, prices, sizes and stock. Full guide: https://whatsapp-agent-guide.vercel.app

**On the website** (`static/whatsapp-widget.js`)
- A floating "Chat on WhatsApp" button on every page
- An "Ask Noor about this product" button under Add to cart, pre-filled with the product name and link

**On WhatsApp** (`app.py`)
- Finds products ("black dress under 300") with price, sale price, link and photo
- Answers about the product the customer came from ("is M in stock?")
- Remembers the last 10 messages, replies in English or Arabic, never invents products
- Replies in the background, so slow AI answers never hit Twilio's 15-second limit
- Retries when Google's AI is busy and switches to a backup model

## Files
| File | What it does |
|---|---|
| `app.py` | The agent: personality, memory, product search tool, WhatsApp webhook |
| `catalog.py` | Loads the store's products from `https://STORE/products.json` and searches them |
| `storefront.py` | A demo store at `/shop` for pitching, with the website buttons installed |
| `static/whatsapp-widget.js` | The website buttons. This is what goes into the Shopify theme |
| `sample_products.json` | 14 demo products, with photos hosted online |
| `list_models.py` | Shows which Gemini models your key can use |
| `.env.example` | Every setting. Copy it to `.env` |

## Run the demo
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill in:
   - `GEMINI_API_KEY` from aistudio.google.com (no quotes, only one line, never inside the code)
   - `SANDBOX_JOIN`, your Twilio sandbox phrase, e.g. `join silver-lion`
   - `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` from the Twilio Console home page
3. `python list_models.py` and check the models in `GEMINI_MODEL` / `GEMINI_BACKUP_MODELS` are in the list
4. `python app.py` (it should say "Replies: sent in the background through Twilio"), then in a second terminal `ngrok http 5000`
5. In Twilio's WhatsApp sandbox settings, set **When a message comes in** to `https://YOUR-NGROK/whatsapp` (POST)
6. Open `https://YOUR-NGROK/shop` on your phone, tap a product, tap **Ask Noor about this product**

## Install on a real Shopify store
1. Shopify admin → Online Store → Themes → `...` → Edit code
2. Right-click the **assets** folder → Upload → `whatsapp-widget.js`
3. Open `layout/theme.liquid` and paste this just above `</body>`:

```html
<script src="{{ 'whatsapp-widget.js' | asset_url }}" defer
        data-number="14155238886"
        data-join="join your-code"
        data-name="Noor"></script>
```
For the store's own WhatsApp number, change `data-number` and delete the `data-join` line.
Then set `STORE_URL=https://the-store.com` and empty `CATALOG_FILE` in `.env`.

## If something breaks
| What you see | Fix |
|---|---|
| "API key not valid" | The key in `.env` is wrong, or `GEMINI_API_KEY` appears twice. The key never goes in `app.py` |
| "model ... no longer available" or "not found" | Run `python list_models.py` and use a model from that list |
| "503 ... high demand" | Google's model is busy. The app retries and uses `GEMINI_BACKUP_MODELS` |
| No reply at all | Check both terminals are running. No `POST /whatsapp` line = ngrok stopped or the Twilio address is wrong |
| Text replies work but photo replies never arrive | The photo link can't be downloaded. Set `SEND_IMAGES=false` to test |

## Limits of the demo setup
- Twilio sandbox: customers must send the join phrase once, and access expires after 3 days.
- It runs while your laptop and ngrok are running. Going live needs hosting and the store's own WhatsApp number.
- Product data only: no order tracking yet (needs the store's Admin API key).
