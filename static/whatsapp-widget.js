/*
 * WhatsApp shopping assistant widget for Shopify (works on any website).
 *
 * Adds:
 *   1. A floating "Chat on WhatsApp" button on every page.
 *   2. An "Ask about this product on WhatsApp" button under Add to cart on product pages.
 *      The WhatsApp message is pre-filled with the product name and link, so the agent
 *      knows exactly which product the customer means.
 *
 * Install: load this file with a <script> tag and set the options as data- attributes:
 *   <script src="whatsapp-widget.js" defer
 *           data-number="14155238886"          WhatsApp number, digits only (required)
 *           data-join="join your-code"         Twilio sandbox only: the join phrase (demo mode)
 *           data-name="Noor"                   Assistant name shown on the buttons
 *           data-greeting="Hi! I'm shopping on your website."
 *           data-position="right"></script>    right or left
 */
(function () {
  if (window.__waShoppingWidget) return; // never add the buttons twice
  window.__waShoppingWidget = true;

  var script = document.currentScript || document.querySelector("script[data-number]");
  var cfg = (script && script.dataset) || {};
  var number = (cfg.number || "").replace(/\D/g, "");
  if (!number) { console.warn("WhatsApp widget: add data-number to the script tag"); return; }

  var joinPhrase = (cfg.join || "").trim();
  var name = cfg.name || "our assistant";
  var greeting = cfg.greeting || "Hi! I'm shopping on your website.";
  var side = cfg.position === "left" ? "left" : "right";
  var GREEN = "#1FAF54";

  // ---------- Is this a product page? ----------
  var match = location.pathname.match(/\/products\/([^\/?#]+)/);
  var product = null;
  if (match) {
    var og = document.querySelector('meta[property="og:title"]');
    var h1 = document.querySelector("h1");
    product = {
      title: ((og && og.content) || (h1 && h1.textContent) || document.title).trim(),
      url: location.origin + "/products/" + match[1]
    };
  }

  var chatMessage = product
    ? "Hi! I have a question about " + product.title + "\n" + product.url
    : greeting;

  function waLink(text) {
    return "https://wa.me/" + number + "?text=" + encodeURIComponent(text);
  }
  function openChat(text) {
    window.open(waLink(text), "_blank", "noopener");
  }

  var chatIcon =
    '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" ' +
    'd="M12 3C6.9 3 3 6.6 3 11c0 2.2 1 4.2 2.6 5.6L5 21l4.2-2.1c.9.2 1.8.3 2.8.3 5.1 0 9-3.6 9-8.1S17.1 3 12 3zm-4 9.2a1.2 1.2 0 1 1 0-2.4 1.2 1.2 0 0 1 0 2.4zm4 0a1.2 1.2 0 1 1 0-2.4 1.2 1.2 0 0 1 0 2.4zm4 0a1.2 1.2 0 1 1 0-2.4 1.2 1.2 0 0 1 0 2.4z"/></svg>';

  // ---------- 1. Floating button (+ demo panel) ----------
  var host = document.createElement("div");
  host.id = "wa-shopping-widget";
  document.body.appendChild(host);
  var root = host.attachShadow({ mode: "open" });

  root.innerHTML =
    "<style>" +
    ":host{all:initial}" +
    ".wrap{position:fixed;bottom:20px;" + side + ":20px;z-index:2147483000;font:14px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;display:flex;flex-direction:column;align-items:" + (side === "left" ? "flex-start" : "flex-end") + ";gap:12px}" +
    ".fab{display:flex;align-items:center;gap:8px;background:" + GREEN + ";color:#fff;border:0;border-radius:999px;padding:12px 18px;font:600 15px/1 inherit;font-family:inherit;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.18)}" +
    ".fab:hover{filter:brightness(1.05)}" +
    ".fab:focus-visible,.step:focus-visible,.x:focus-visible{outline:3px solid #0B5ED7;outline-offset:2px}" +
    ".panel{display:none;width:280px;background:#fff;color:#1f2328;border-radius:14px;box-shadow:0 8px 28px rgba(0,0,0,.2);padding:16px;box-sizing:border-box}" +
    ".panel.open{display:block}" +
    ".head{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px}" +
    ".title{font-weight:700;font-size:15px}" +
    ".x{background:none;border:0;font-size:20px;line-height:1;cursor:pointer;color:#57606a;padding:2px 6px}" +
    ".note{color:#57606a;font-size:13px;margin:0 0 12px}" +
    ".about{background:#f3f4f6;border-radius:8px;padding:8px 10px;font-size:13px;margin:0 0 12px}" +
    ".step{display:block;width:100%;box-sizing:border-box;text-align:left;border-radius:10px;padding:10px 12px;margin-top:8px;font:600 14px/1.3 inherit;font-family:inherit;cursor:pointer}" +
    ".one{background:#fff;color:" + GREEN + ";border:1.5px solid " + GREEN + "}" +
    ".two{background:" + GREEN + ";color:#fff;border:1.5px solid " + GREEN + "}" +
    ".small{display:block;font-weight:400;font-size:12px;opacity:.85;margin-top:2px}" +
    "</style>" +
    '<div class="wrap">' +
    '<div class="panel" role="dialog" aria-label="Chat on WhatsApp">' +
    '<div class="head"><span class="title"></span><button class="x" aria-label="Close">&times;</button></div>' +
    '<p class="note">Demo mode: connect once, then chat.</p>' +
    '<p class="about" hidden></p>' +
    '<button class="step one">1. Connect to WhatsApp<span class="small">First time only</span></button>' +
    '<button class="step two"></button>' +
    "</div>" +
    '<button class="fab" aria-label="Chat on WhatsApp">' + chatIcon + "<span>Chat on WhatsApp</span></button>" +
    "</div>";

  var panel = root.querySelector(".panel");
  var about = root.querySelector(".about");
  var stepTwo = root.querySelector(".two");
  var pendingMessage = chatMessage;
  root.querySelector(".title").textContent = "Chat with " + name;

  function showPanel(text, productTitle) {
    pendingMessage = text;
    stepTwo.textContent = "2. " + (productTitle ? "Ask about this product" : "Start chatting");
    if (productTitle) { about.textContent = "About: " + productTitle; about.hidden = false; }
    else { about.hidden = true; }
    panel.classList.add("open");
  }

  function start(text, productTitle) {
    if (joinPhrase) showPanel(text, productTitle); // sandbox demo: show the 2 steps
    else openChat(text);                            // real WhatsApp number: open chat directly
  }

  root.querySelector(".fab").addEventListener("click", function () {
    start(chatMessage, product && product.title);
  });
  root.querySelector(".x").addEventListener("click", function () { panel.classList.remove("open"); });
  root.querySelector(".one").addEventListener("click", function () { openChat(joinPhrase); });
  stepTwo.addEventListener("click", function () { openChat(pendingMessage); });

  // ---------- 2. "Ask about this product" button on product pages ----------
  if (product) {
    var form = document.querySelector('form[action*="/cart/add"]');
    if (form) {
      var inlineHost = document.createElement("div");
      inlineHost.id = "wa-product-question";
      form.insertAdjacentElement("afterend", inlineHost);
      var inline = inlineHost.attachShadow({ mode: "open" });
      inline.innerHTML =
        "<style>button{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;margin:12px 0;padding:12px 16px;border-radius:8px;" +
        "border:1.5px solid " + GREEN + ";background:#fff;color:" + GREEN + ";font:600 15px/1.2 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;cursor:pointer}" +
        "button:hover{background:#f0fbf4}button:focus-visible{outline:3px solid #0B5ED7;outline-offset:2px}</style>" +
        "<button>" + chatIcon + "<span>Ask " + "</span></button>";
      inline.querySelector("span").textContent = "Ask " + name + " about this product";
      inline.querySelector("button").addEventListener("click", function () {
        start(chatMessage, product.title);
      });
    }
  }
})();
