# Drape & Co. implementation plan

Drape & Co. is a single-seller student shop for Bangladeshi lungis. A customer should be able to find a suitable lungi, ask the seller a question, place a test order in taka, and follow its delivery. The full application will run on the student's laptop using Docker Compose. The budget for hosting, domains, paid APIs, and real payment transactions is **৳0**.

**Current storefront.** The shop opens to a separate model-led welcome landing, followed by the storefront home and shoppable lookbook. Product pages show colour-specific galleries with arrows and thumbnails, and same-origin page navigation uses view transitions where supported. The shop also has six featured pattern collections, including Hand Painted for both brush-painted and hand-printed lungis, search, saved items, editable store pages, accounts, the Finder, a cart, simulated checkout, delivery tracking, and buyer–seller messaging. The SSLCOMMERZ sandbox adapter has automated tests with synthetic gateway responses. End-to-end sandbox payments and refunds work with the browser return. IPN notifications still need a reachable callback URL. Backup recovery and high availability remain pending.

**Reading order.** Start with [shop requirements](#what-the-project-must-cover), then follow the [visual design](#storefront-design), [screen and button map](#screens-and-button-behaviour), [Django code layout](#django-code-layout), [database design](#database-design), [password lifecycle](#passwords-and-account-security), and [build sequence](#build-milestones). These sections describe the same shop from the shopper's click through to the database write.

**Planning sources.** The course proposal defines the assessed workflows. The shared discussion supplies the ideas for local Docker, role permissions, an explainable recommender, staff analytics, and an offline payment simulator. This plan adapts those to Drape & Co. The palette, layouts, delivery-fee example, and exact ranking rules below are proposed design choices. [Shared planning conversation](https://chatgpt.com/share/6b105c81-f7b8-83e8-a084-a4abd5ce7aa0) · [Local roadmap and Docker notes](./E-Commerce_Project_Roadmap_and_Docker_Setup.docx)

## What the project must cover

The [course proposal](./E-Commerce_Platform_Project_Proposal-v2.pdf) supplies the requirements in the first column. The second column describes how Drape & Co. will demonstrate each one. The single-seller model, technology choices, and demo data are project decisions.

| Proposal requirement | What a reviewer should be able to do |
|---|---|
| User accounts and roles | Register as a customer, sign in, edit a profile, and log out. A staff account can manage the shop. Only an administrator can grant staff access. |
| Browse, search, and filter | Find a lungi by name, browse categories such as checked, striped, and plain, and combine category, price range, and minimum star rating. Show fabric, dimensions, pattern, photo, price in BDT, and stock on the product page. |
| Shopping cart | Add and remove a variant, change quantities, and see subtotal, delivery charge, and final total. Explain stock changes before the customer pays. |
| Checkout and secure payment | Enter a Bangladesh delivery address and phone number, review the total, and complete hosted SSLCOMMERZ sandbox checkout. Show a receipt only for a verified payment. |
| Order history and tracking | Reopen a past order and see a dated delivery timeline. Staff can advance a paid order through order placement, carrier handoff, final mile, and completion. The demo uses manual staff updates. |
| Product and stock management | As staff, create a product, edit its price or photo, update variant stock, and remove it from sale. Previously placed orders keep the purchased name, variant, and price. |
| Real-time messaging | Open a conversation from a product or an owned order. A staff member replies in a second browser session and the reply appears without refreshing. Both can reopen the conversation later. |
| One student-defined headline feature | Proposed **Lungi Finder**. Show the reviewer how recommendations change with the shopper's answers and available stock. |
| GitHub repository and prompts log | A reviewer can clone the source, follow the README to run the demo, read a short description of the headline feature, and inspect the actual prompts used during development. |

## Proposed headline feature — Lungi Finder

Ask three short questions about **budget, preferred fabric, and occasion**. Treat budget and available stock as hard limits. Rank the eligible lungis by matching seller-entered fabric and occasion tags, with a consistent tie-breaker such as price. Show up to three results, the matching variant's price, and a reason derived from its catalog fields. If no item is affordable and in stock, offer to change the budget. If a preference has no match, say which preference could be relaxed.

For example, with a ৳900 budget, a cotton preference, and an everyday-use occasion, a seeded ৳750 cotton lungi tagged for everyday use should appear with those reasons. A sold-out variant and a ৳950 variant must stay out of the results. These are fictional acceptance-test prices. The feature runs locally and needs no AI subscription or external product database.

**How to build and evaluate it.** Implement `rank_lungis(budget, fabric, occasion)` as a read-only catalog function. Take at most one eligible variant per product. Give one point per matching preference, sort ties by price then SKU, and derive each explanation from the fields that scored. A new shopper needs no history. Test exact-budget matches, missing preferences, ties, and a product with one sold-out and one available variant.

**Photo try-on.** Add **Try on** to each Finder match and a photo preview to product pages. Automatic fit finds the body with the bundled MediaPipe model and tells clothes, hands and legs apart with a CNN trained for this shop. It then dresses the person in a simulated lungi. Manual fit lets the shopper move the four fitting points. The browser draws the chosen fabric onto the same photo in either mode, with an original-photo comparison and a PNG download. Customer images stay in browser memory. Staff can add a fabric swatch to each variant in Django admin. Verify the Finder SKU, mode and colour switching on the same photo, and the automatic fit on near, far, turned and cropped photos.

**Catalog expansion.** Seed five new designs each for Print & Batik, Solid, Dobby & Jacquard, Hand Printed, Block Print, and Deep colours. Give each design five product photos and one fabric swatch for try-on. Verify the collection membership, the gallery and swatch URLs, and that a second seed run preserves staff changes.

**Admin dashboard.** Link to staff sign-in from the welcome page. Retain the existing Django permissions and forms for catalog and checkout operations. Report gross paid sales by the Dhaka payment-confirmation date, use one reporting segment per active variant, and keep fictional sales history separate. Stored sample purchases have their own tables and are labelled wherever they are counted. Estimate 28-day demand from completed weeks and let staff adjust the lead time and stock buffer before reviewing reorder suggestions.

**How the shared chat's hybrid idea fits.** If the student selects the ML extension, keep the same Finder screen and stock/budget limits. Compute content similarity from product attributes locally. Add item similarity from co-purchases and popularity from completed purchases using clearly labeled synthetic histories for the demo. Start with the sample's proposed weights of 50%, 30%, and 20%, normalize each signal, and redistribute weight across available signals for a new shopper. Display an explanation only if that signal contributed. Compare precision among the top three and catalog coverage against the rules-only Finder using held-out purchases. This is a second stage of the same headline feature.

## Storefront design

Use a cloth-shop aesthetic. Let the customer see the weave, then check dimensions and care beside the buying controls. The homepage uses an original editorial photograph and opens into collections curated by the seller. Use consistent lighting, descriptive alt text, and a 4:5 crop in product cards. Show prices consistently, for example **৳750** on cards and **BDT 750.00** on a receipt. The storefront update adapts product browsing, shopping tools, and support navigation from [Amanat Shah Lungi](https://amanatshahlungi.com/). The new cotton checks and stripes draw their colours and patterns from [Swan Lungi’s deep-colour collection](https://swanlungi.com/product-category/ডিপ-কালার-সাড়ে-পাঁচ-হাত/).

| Design decision | Implementation |
|---|---|
| Palette | Warm cotton `#F8F5EF` for the page, soft white for forms, ink `#252E2A` for text, forest green `#143C36` for primary buttons, and terracotta `#91492D` for selected accents. Use deep green `#245742` with “Paid” and brick `#9B352B` with error text. |
| Typography | Use locally served **Spectral** for headings and **DM Sans** for controls and body copy, with serif and sans-serif fallbacks. Keep font licenses with the files. Use a 16 px base, 1.5 line height, and tabular figures for order totals. Check the ৳ glyph on Windows and mobile. |
| Layout | Use a 4/8/16/24/32 px spacing scale, 8 px corner radius, and a 1200 px content maximum. One catalog column below 400 px, two from 400 px, three from 768 px, four from 1100 px. Checkout stays single-column on phones. |
| Buttons | Make the main purchase action solid forest green with white text. Use an outlined secondary button for “Ask seller” and a text action for “Remove”. Use a darker hover, a visible keyboard focus ring with an offset, and at least 44 × 44 px hit areas. Use a link for navigation and a button for an action or form submission. |
| Shared states | Give every form a ready, submitting, success, and recoverable error state. Keep the visible label when busy, announce the outcome in a live region, preserve valid fields on errors, and move focus to the first invalid field. Label sold-out and pending states in text. Respect reduced motion. |

**Screen layouts to implement first**

| Screen | Desktop | Phone |
|---|---|---|
| Home and catalog | Header with a single animated wordmark, store search, a hover-open Collections dropdown, Lungi Finder, saved items, account, messages, and cart count. The welcome page uses full-width photos of models wearing lungis and six shoppable lookbook panels. Shop places filters and sort controls beside a product grid. | Put search below the logo and shopping tools. Open the dropdown by touch or keyboard. Stack lookbook panels on narrow screens. Respect reduced motion in the logo and welcome carousel. |
| Product | Gallery on the left. On the right show product name, rating count, price, labeled variant choices, dimensions, availability, quantity, Add to cart, and Ask seller. | Show the main photo, then buying controls, then care details and reviews. A variant change updates the corresponding image, price, and stock message together. |
| Checkout and order | Shipping form on the left and an itemized summary on the right. The receipt shows a local order reference, payment state, and delivery timeline. | Show the itemized total directly above Pay. Keep the pending or failure explanation in that same area when the browser returns. |
| Seller workspace | Use Django admin for stock and fulfillment, with a permission-filtered order list and a link to the support inbox. | Display order number, state, and next action first. Put long item details on the order page and use a full-width message composer. |

## Screens and button behaviour

The routes below are proposed implementation contracts. GET reads data. Ordinary writes use CSRF-protected POST forms and redirect to a fresh GET after success. Browsing and the Finder are public. Checkout, order history, ratings, and support chats require sign-in.

| Screen and control | Request and backend behaviour | Visible result and edge case |
|---|---|---|
| Home → **Shop lungis** / **Find my lungi** | `GET /shop/` or `GET /finder/`. Product cards link to `/shop/<slug>/`. | Opens the catalog or Finder. An archived product drops out of results. |
| Catalog → **Search**, **Apply filters**, **Clear** | `GET /shop/` or `GET /collections/<slug>/` with search, pattern, fabric, occasion, price, rating, and sort parameters. Validate ranges and keep query parameters in page links. | Show the count and the price of the matching variant. An empty result offers Clear filters. An inverted price range shows an inline error. |
| Product → **Save for later**, header → **Saved** | Signed-in customers read `GET /saved/` and use CSRF-protected `POST /saved/<slug>/` to add or remove their own saved product. | Saved entries persist between sessions. Repeated saves produce one entry and archived products drop out of the list. |
| Footer → **Contact**, **Track an order**, store information | Read seller-editable pages at `/info/<slug>/` and the directory at `/site-map/`. Use the existing private messaging and order history routes for customer-specific actions. | Shipping shows the fee used at checkout, and Payment shows the configured simulator or sandbox mode. |
| Product → **Choose variant**, **Add to cart** | Update variant details in the page. `POST /cart/items/` accepts SKU and quantity. Server loads the price and available stock. A guest cart is tied to the session. | Show the added variant and a **View cart** link. If the last piece sells meanwhile, explain the stock change and keep the selected variant visible. |
| Finder → **Show matches**, **Change answers** | `GET /finder/` with budget, fabric, and occasion. Render ranked products with reasons and links to the matching variants. | Editing answers repopulates the form. An over-budget or sold-out item cannot appear in results. |
| Accounts → **Create account**, **Sign in**, **Save profile**, **Sign out** | Use `/accounts/register/`, `/accounts/login/`, `/account/profile/`, and POST logout. Assign customer permissions at registration. Merge a guest cart into the customer's cart once on sign-in. | Return to the intended local page. Show a generic invalid-login message. If the merged quantity exceeds stock, ask the customer to review the adjusted line. |
| Cart → **Update quantity**, **Remove**, **Checkout** | POST to `/cart/items/<id>/update/` or `…/remove/` within the owned cart. GET `/checkout/` renders the shipping form and current totals. | Redisplay affected line and total. An empty cart offers **Continue shopping**. An anonymous shopper returns to checkout after sign-in. |
| Checkout → **Review order**, **Pay ৳…** | POST shipping details to `/checkout/review/`. POST `/checkout/pay/` with a one-use checkout key and the reviewed quote reference. Recheck the quote, save the order, reserve stock, then request a hosted gateway session. | Show line totals and delivery before Pay. A changed price, fee, or quantity returns the shopper to review. Two clicks on Pay resolve to the same attempt. |
| Payment result → **View order**, **Check status**, **Retry payment** | Return to the owned `/orders/<ref>/`. Check status reads the saved result. An authorized retry is a POST and starts a fresh attempt on the same order only after the previous attempt is definitively unsuccessful and stock is available. | Pending shows “Awaiting payment confirmation”. A paid order has a receipt. Show the recovery action appropriate to the stored state. |
| Orders → **Track order**, **Rate product** | `GET /orders/` and `/orders/<ref>/` are owner-scoped. POST a 1–5 rating to `/orders/<ref>/items/<id>/rating/` after delivery. | Show timestamped shipping updates. An existing rating opens for editing. Another customer's order reference returns 404. |
| Product or order → **Ask seller**, inbox → **Send** | `POST /messages/start/` verifies context and reopens or creates a private thread. `GET /messages/<id>/` loads history. The authenticated socket `/ws/messages/<id>/` handles new messages. | Keep typed text on connection loss. After a successful write, display the saved message and timestamp in both browsers. |
| Seller → **Save product**, **Adjust stock**, **Archive**, **Mark shipped** | Permission-checked Django admin forms call the same inventory and fulfillment functions used elsewhere. Record actor, change, and time. Ask for confirmation on archive. | Public catalog reflects stock changes. Existing receipts retain their details. Show only valid next delivery states for a verified paid order. |
| Administrator → **Assign seller access** | A designated administrator edits Django groups. Seller accounts can manage this single store's stock, orders, and support inbox. Customer sign-up accepts no role field. | The new role gains the specified controls. A seller's workspace exposes no role-management controls, and the backend denies permission changes by sellers. |

## Local architecture and cost

| Component | Decision and purpose |
|---|---|
| Storefront and staff tools | One Python/Django application. Use Django templates, responsive CSS, and small amounts of JavaScript for the cart and chat. Use Django admin with staff permissions for stock and fulfillment. |
| Database | PostgreSQL in Docker holds users, products, inventory, orders, payments, ratings, and message history. Use decimal amounts in BDT. |
| Live chat | Serve the app with an ASGI server. Django Channels handles WebSockets and Redis distributes new messages. Save each message in PostgreSQL before broadcasting it so reconnecting clients can recover history. [Django Channels documentation](https://channels.readthedocs.io/en/stable/topics/channel_layers.html) |
| HTTPS | Caddy fronts the app at the planned address `https://localhost` and proxies secure WebSockets. Use project-scoped certificate verification for tests and an isolated browser profile for the demo. Persist the certificate authority in a private volume. [Caddy local HTTPS](https://caddyserver.com/docs/automatic-https#local-https) |
| Docker and storage | Compose services are `web`, `worker`, `db`, `redis`, `proxy`, and `mailpit`. The worker sends order emails and releases stock from unpaid orders. Only the proxy needs a host port, bound to loopback. Named volumes hold database data, product images, and Caddy state. Docker Desktop lists education under its free uses. [Docker Desktop licensing](https://docs.docker.com/subscription-billing/desktop-license/) |
| GitHub showcase | Put the source, setup guide, screenshots, and a short walkthrough in the repository. An examiner can view these on GitHub and run the interactive shop locally. An optional GitHub Pages project page can show screenshots and link to the repository. Keep login, chat, and checkout in Docker. [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) |

## Django code layout

Use one Django codebase with database-backed sessions. Proposed starting versions are Python 3.12, Django 5.2 LTS on a supported patch, and PostgreSQL 17. Record tested package and image versions during the first working build. Serve templates and static assets locally so classroom browsing works after the initial download. [Django release support](https://www.djangoproject.com/download/)

```text
compose.yaml, Dockerfile, requirements.txt, .env.example
config/          settings, root URLs, ASGI application and WebSocket routing
apps/accounts/   user model, registration forms, profiles and permissions
apps/catalog/    products, variants, ratings, Finder queries and seller forms
apps/cart/       session/user cart, merge on login, totals and delivery quote
apps/orders/     checkout, reservations, order lines and delivery transitions
apps/payments/   gateway adapter, callbacks, validation and reconciliation
apps/messaging/  inbox views, conversation permissions and WebSocket consumer
templates/       base.html, pages by app, shared form and product components
static/          css/tokens.css, css/shop.css, js/cart.js, js/chat.js, fonts/
data/demo/       repeatable fictional catalog, test users' purchase histories
infra/           Caddyfile, callback-only proxy rules, backup/restore scripts
tests/           cross-app checkout, permissions, browser and recovery tests
README.md, PROMPTS_LOG.md, PROJECT_PLAN.md
```

Each app owns its models, migrations, URLs, views, forms, and tests. A view checks access, validates a form, calls the domain function, and returns a template or redirect. Put rules shared by multiple callers in the owning app's `services.py`. Use template partials for a product card, variant selector, money summary, form errors, and order timeline. Core shopping forms work with JavaScript disabled. JavaScript adds immediate quantity feedback, variant previews, and live chat.

| Backend function to implement | Responsibility and callers |
|---|---|
| `catalog.search_products(filters)` | Serve the shop grid and category links. Calculate rating from eligible reviews, paginate, and expose the price of the matching variant when a price filter is active. |
| `cart.set_quantity(cart, sku, qty)` and `cart.quote_cart(cart, shipping)` | Validate quantity, compute BDT line totals from current DB prices, apply the configured delivery fee, and return one itemized quote used by cart, review, and payment creation. |
| `orders.place_order(customer, quote, checkout_key)` | Lock the cart and affected variants in a consistent SKU order. Write order, snapshots, reservations, and pending attempt atomically. Uniqueness on the checkout key prevents repeated orders. Commit before any external HTTP request. |
| `payments.start_session(attempt)` and `payments.reconcile_attempt(reference)` | Start sandbox checkout from the stored amount. On callback or staff retry, read gateway evidence, compare it to the order, then lock and update the attempt and order once. A timeout after initiation goes to reconciliation before any new transaction. |
| `orders.advance_delivery(order, next_state, actor)` | Check staff permission and current state, save the transition and timestamp together, and make it visible to the customer. Use this for both admin edits and the tracking screen. |
| `messaging.append_message(thread, sender, client_id, text)` | Check membership and length, deduplicate retries, store the message, and broadcast after commit. On reconnect, retrieve messages after the last saved message ID. |

**Request and data flow**

```mermaid
flowchart LR
    Shopper[Customer browser] -->|HTTPS forms and WSS chat| Proxy[Local Caddy]
    Staff[Seller or admin browser] -->|HTTPS| Proxy
    Proxy --> Web[Django and Daphne]
    Web -->|orders, stock, users, chat history| DB[(PostgreSQL)]
    Web <-->|live chat events| Redis[(Redis)]
    Web -->|create session and validate| Gateway[SSLCOMMERZ sandbox]
    Shopper -->|hosted test payment| Gateway
    Gateway -->|IPN| Tunnel[Temporary HTTPS callback listener]
    Tunnel -->|payment paths only| Web
```

## Database design

| Model and relationship | Important fields and integrity rules |
|---|---|
| User → Profile | Create `accounts.User` from `AbstractUser` and set `AUTH_USER_MODEL` before the first migration. Use username for sign-in and a unique normalized email for reset. One profile per user. Use Django groups for seller and administrator permissions. |
| Category → Product → Variant | Category slug, product slug, name, fabric, care instructions, width/length in cm, occasion tags, and active flag. Each variant has a unique SKU, colour/pattern, photo, decimal price, on-hand stock, and reserved stock. Enforce `0 ≤ reserved ≤ on_hand` and nonnegative prices in PostgreSQL. |
| Collection ↔ Category / Product | A collection can include all products assigned to selected patterns and add individually selected products. The slug, public visibility, and navigation flag control its page and placement in the dropdown and welcome page. The catalog shows each matching product once and reads its current variant prices. |
| WelcomeSlide → Collection | Seller-editable text, preset or uploaded image, shopping link, display order, and visibility drive the welcome carousel. A slide can link to a collection or the full catalog. |
| Variant → VariantPhoto | Additional uploaded images have a label, alternative text and display order. The demo gallery provides four alternate views per bundled design. Seller-uploaded photos keep the gallery tied to the actual variant. |
| User → SavedProduct → Product | One row per customer and product, enforced by a database uniqueness constraint. The saved list uses the current catalog price and visibility. |
| StorePage | A unique slug, title, and plain-text body. The migration installs seven starter pages and sellers edit them through Django admin. Shipping and Payment read their current operational values from the application. |
| Cart → CartItem → Variant | One active cart per user or anonymous session. Each cart/variant pair is unique. Require positive quantities. Mark the old cart converted after its reviewed checkout has been accepted. |
| User → Order → OrderLine | Unique public order reference and checkout key. Snapshot delivery address, recipient, phone, fee, total, currency, and each line's product name, SKU, unit price, and quantity. Ownership is checked independently of the public reference. |
| Order → Reservation / PaymentAttempt / StatusEvent | Reservations identify order, SKU, quantity, expiry, and state. Each payment attempt has its own unique gateway transaction ID and provider mode. A status event records the delivery transition, actor, and time. Index order history by customer and date and pending attempts by state and age. |
| User + Product → Rating | Unique customer/product pair, score from 1 to 5, and a qualifying delivered order line for verification. |
| Conversation → Message | Record customer, shop support context, and optional product or order. Each message holds sender, body, server timestamp, and client message ID, unique per sender and conversation. Index by conversation and message ID. |

**Inventory example.** If on-hand stock is 3 and 1 unit is reserved, customers can buy 2. Reserving one more changes reserved to 2. A verified payment for that new order changes on-hand to 2 and reserved to 1. A definitive failure would instead return reserved to 1 and leave on-hand at 3. Lock the relevant rows in each transition. Refuse staff adjustments below the reserved count. These numbers make a useful fixture for testing a duplicate notification.

**Relationships at checkout**

```mermaid
erDiagram
    CUSTOMER ||--o{ PURCHASE_ORDER : places
    PURCHASE_ORDER ||--|{ ORDER_LINE : contains
    PRODUCT ||--|{ VARIANT : offers
    VARIANT ||--o{ ORDER_LINE : identifies
    PURCHASE_ORDER ||--o{ PAYMENT_ATTEMPT : records
    PURCHASE_ORDER ||--o{ RESERVATION : holds
    VARIANT ||--o{ RESERVATION : reserves
    PURCHASE_ORDER ||--o{ STATUS_EVENT : tracks
```

**Demo catalog.** Use original or reuse-licensed images. Seed known cases for an unrated product, a sold-out variant, and a customer who bought an item that was later archived. Build rated fixtures from fictional delivered purchases. Display average and count on the product, label unrated products, and exclude them when a minimum rating is selected.

## Sandbox checkout on a laptop

1. Confirm the Drape & Co. store has **sandbox** credentials by initiating a test session. Supply the store ID and password through the local environment. Use only the sandbox host and the provider's test payment details. The student shop never handles card numbers or PINs. [SSLCOMMERZ integration guide](https://developer.sslcommerz.com/doc/v4/index.html)
2. Save a pending order and a unique payment attempt before redirecting to hosted checkout. Send the saved BDT total. Configure success, fail, cancel, and instant payment notification (IPN) URLs. The browser can return from checkout, but the gateway's server needs a publicly reachable IPN route.
3. For the end-to-end demo, use a temporary HTTPS Quick Tunnel to a proxy listener that forwards **only the payment callback paths**. Set the current tunnel hostname before starting a payment and verify that the sandbox accepts it. Keep the shop and admin on localhost. The tunnel URL changes on restart. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
4. On a success return or IPN, have the backend call the gateway's validation API. Match the transaction ID, amount, and currency to the saved attempt. A verified successful payment confirms the order once. A mismatch or risk flag goes to staff review. Duplicate notifications, or a later cancel return, must never change a confirmed sale or deduct stock twice. [SSLCOMMERZ validation and transaction queries](https://developer.sslcommerz.com/doc/v4/index.html)
5. If the browser closes or validation times out, keep the payment pending and provide a staff retry using the gateway's transaction query. Reconcile abandoned attempts before releasing reserved stock. If a late success arrives after a release, flag it for review before fulfillment. Use a clearly labeled, previously recorded sandbox run for the walkthrough if classroom internet is unavailable.

Implement a local **simulator** for automated tests and offline rehearsals. Select it only through server configuration. Give it separate credentials-free routes available on loopback in demo mode, a visible “Simulated payment” label, and the same order-state rules. In sandbox mode those routes are disabled. The submission evidence for online payment is a separately verified SSLCOMMERZ sandbox checkout.

## Passwords and account security

1. **Configure storage before registering users.** Install `django[argon2]` in the web image, select `django.contrib.auth.hashers.Argon2PasswordHasher` as the first entry of `PASSWORD_HASHERS`, and retain Django's other supported defaults as fallbacks for existing hashes. Enable Django's common-password, length, numeric, and similarity validators on password-setting forms. [Django password management](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)
2. **Register.** A registration form based on `UserCreationForm` validates the two password fields and saves through `set_password()`. Django generates a random salt and stores the encoded Argon2id result in the user row. The admin, demo seed command, and password-change flow must use the same user APIs. Keep password inputs, hashes, and reset links out of logs and fixtures.
3. **Sign in and out.** Use Django's `AuthenticationForm`, `authenticate()`, `login()`, and POST logout. On success Django verifies the hash and establishes the session. Throttle failed attempts by account and source with a bounded cooldown. Permit password managers and paste. Restrict the return URL to the shop. [Django authentication](https://docs.djangoproject.com/en/5.2/topics/auth/default/)
4. **Change and reset.** A signed-in user supplies the current password and confirms the new one. For a forgotten password, always give the same response to an email submission. Use Django's expiring reset token and a local Mailpit inbox for demo recovery. Publish the test inbox only on loopback in the local Compose stack. After reset, the old password and used link must fail.
5. **Protect the rest of the session.** Configure HTTPS-only session and CSRF cookies, HttpOnly session cookies, CSRF tokens on shop writes, precise allowed hosts/origins, escaped user text, and `DEBUG=False` for the demo. Restrict WebSocket origins, verify the signed-in user and thread membership on connect and send, and enforce message size and rate limits. Validate seller photos by decoding and re-encoding allowed image types, cap dimensions and upload size, and generate server-side filenames. [Channels WebSocket security](https://channels.readthedocs.io/en/stable/topics/security.html)

**Proof for the assessor.** Use two disposable accounts with the same test password. Assert the encoded values differ, identify both as Argon2id, verify the correct password through Django, and verify that a wrong password fails. Report pass/fail and algorithm name without displaying passwords or hashes. Then test a reset, a signed-out visit to a private page, and account B trying to open account A's order and conversation.

## Security and quality checks

| Area | Implementation and evidence to keep |
|---|---|
| Roles and payment callbacks | Test customer A, customer B, seller, and administrator on the actual URLs. Verify the external-callback CSRF exception applies only to the payment endpoints. A browser visit or an unverified callback must leave the order unpaid. |
| Secrets and privacy | Commit an `.env.example` with placeholders. Exclude real environment files, certificates' private keys, database dumps, and private media from Git. Use fictional contact and shipping details for demos. Redact payment credentials from logs, screenshots, and the prompts log. |
| Performance and growth | The proposal targets page loads under two seconds with multiple active users. For the first benchmark, run 10 concurrent local shoppers for five minutes and measure browser page-load time for catalog, product, and cart pages. Record the 95th percentile **for each page**, errors, dataset size, and machine details. Report the externally hosted gateway separately. Paginate listings and chat history, resize images, and index frequently filtered or joined fields. |
| Mobile usability | Complete browse → cart → checkout at a 360 px viewport and on desktop. Verify visible labels, keyboard navigation, readable BDT totals, and useful empty, sold-out, and payment-pending states. |
| Reliability and availability | Add service health checks, restart policies, and user-readable error messages. Schedule daily local backups of PostgreSQL and uploaded photos while the laptop is on, storing copies outside the application volumes. Restore them into fresh volumes and verify an order, photo, and conversation. A single laptop is a single point of failure. Record restart recovery time and the limits of the classroom setup against the proposal's high-availability goal. |

## Build milestones

Follow the dependencies in this order. Record the date, actual prompt, what changed, and how it was checked in `PROMPTS_LOG.md`, starting with the two planning requests. During development, keep a short progress note beside the last completed milestone.

| Done | Milestone and work to do | Ready to move on when |
|---|---|---|
| [x] | **1 · First running slice.** Verify the installed Docker engine and Compose. Add the Dockerfile, Compose services, Caddy routing, private environment template, and Django settings. Define the user model and password hashers before migrating. Add Category, Product, and Variant, register them in admin, and build one product page with the theme tokens. | From a fresh database, create a seller and one indigo checked lungi. Visit its trusted HTTPS page, see its swatch and BDT price, and confirm the product survives a container restart. |
| [x] | **2 · Accounts and roles.** Build registration, login, logout, profile editing, password change, and local reset mail. Add a repeatable group/permission setup. Create two customers and one seller using fictional data. | All password checks above pass. A seller can manage stock, a customer cannot open staff tools, and a seller cannot grant staff access. |
| [x] | **3 · Catalog and interface.** Create `base.html`, typography, buttons, product cards, gallery, navigation, filter form, empty states, and mobile layouts. Seed 12 products with varied fabrics, prices, stock, and clearly identified demonstration ratings. Implement the first-stage Finder against these attributes. | Keyboard and phone users can find a cotton lungi under a chosen budget, inspect its dimensions, change variants, and see why it was recommended. Combined category, price, and rating filters work after pagination. |
| [x] | **3a · Storefront refresh.** Add seller-curated collections, four deep-colour products, catalog sorting and SKU search, customer saved items, and editable store information. Run the additive migration and repeatable seed against the existing PostgreSQL volume. | The local database has 16 products, three collections and seven information pages. Existing users and carts survive the upgrade. Check collection sorting and exact SKU search, saved-item privacy, and desktop and phone layouts. |
| [x] | **3b · Pattern navigation and welcome page.** Seed Print & Batik, Solid, Stripe & Check, Jacquard, Hand Printed, and Block Print segments with category-based membership. Add an animated wordmark and two editable welcome slides. | Both the dropdown and welcome page update when a collection changes. Reclassifying a product updates the matching segment. Customers can navigate or pause the welcome slides. |
| [x] | **3c · Welcome lookbook and hover refinement.** Open the Collections menu on mouse hover. Add three model-led slides and six full-size category photographs, with Dobby & Jacquard and Hand Painted as separate pattern options from the existing Hand Printed collection. Animate the loom mark and letters together. | Check hover, touch, keyboard, slide controls, and catalog membership. Sellers can edit the slide and lookbook images in Django admin. |
| [x] | **3d · Welcome entry and product galleries.** Add the landing at `/`, keep the storefront at `/home/`, and add four alternate images for each bundled design. Apply same-origin view transitions and a loading indicator for slow links. | Verify the landing controls, store entry, gallery links with JavaScript disabled, variant-specific photo selection, mobile layouts, and reduced-motion behavior. |
| [x] | **4 · Cart and checkout.** Implement guest cart, sign-in merge, shipping form, quotation, order snapshots, stock reservations, and the simulator. Implement failed and pending screens alongside success. | A 360 px Chrome session verified the ৳1,560 total, customer registration with guest-cart merge, cancellation, retry, and the receipt. PostgreSQL tests verified duplicate checkout and competing reservations for the last unit. |
| [ ] | **5 · Sandbox and fulfillment.** Implement initiation, callback-only tunnel, validation, timeout reconciliation, and status views. Add seller fulfillment actions, dated buyer timeline, and delivered-purchase ratings. | A real sandbox test completes once, even with a repeated IPN. Failure/cancel paths and late confirmation are handled. A paid order goes from packed to delivered, and the buyer can rate it once. |
| [ ] | **6 · Support and seller overview.** Implement the inbox and socket consumer, membership tests, saved history, and reconnect handling. Add a small seller overview with paid-order count, gross paid sandbox order totals, and low-stock variants. Compute order totals once per verified order. | In two browsers the buyer asks about a specific product and the seller replies. A reconnect recovers the reply and a third account cannot read it. The overview counts one paid order once and labels demo figures. |
| [ ] | **7 · Testing and recovery.** Run model/form/service tests against PostgreSQL, browser journeys at desktop and 360 px, two-browser chat tests, payment contract tests using recorded or synthetic responses, concurrent stock tests, timed browser loads, and a backup restore into fresh volumes. | Save the workload, machine details, browser timings, failures and fixes, sandbox evidence, and restoration result. Distinguish a mocked gateway test from the end-to-end provider test. |
| [ ] | **8 · Submission.** Test the README from a clean clone, describe the headline feature, include setup and demo commands, finish the prompts log, and capture sanitized screenshots plus a short sandbox walkthrough. | A reviewer can run the local app, follow the demo below, and find the source, feature description, prompts, and results in the GitHub repository. |

### Verified local setup and milestone evidence

Follow the [README](README.md) for the tested Docker commands. On this laptop, project tests trust the local Caddy certificate only for their own connections. Public catalog browsing is available on loopback port 8080. Account and seller actions use HTTPS. The Mailpit service is included in the local stack so password recovery can be demonstrated without an email provider.

| Milestone | Verification on 3 December 2026 |
|---|---|
| Foundation | Applied migrations to a fresh PostgreSQL volume. Reran the seed command and it added zero duplicates. After restarting PostgreSQL and Django, the same 12 products, 13 variants, seller permissions, and ৳750 indigo variant with 12 units were present. |
| Accounts and roles | Passed checks for registration, independent Argon2id salts, sign-in, password changes, single-use reset links, CSRF, login throttling, and permissions. Registered the local seller, edited stock in Django admin, verified the change on the storefront, restored the original quantity, and received a test recovery email in Mailpit. |
| Catalog and Finder | Exercised pagination, combined filters, variant selection and price updates on desktop. At 360 px, the Finder returned three eligible matches under a ৳750 ceiling. Demo ratings are identified as fictional. Verified-purchase ratings depend on delivered orders in milestone 5. [Desktop storefront](docs/screenshots/storefront.jpg) · [Mobile product](docs/screenshots/product-mobile.jpg) |
| Checkout and fulfillment | A buyer verified the full simulated checkout and order history. A seller advanced the paid order to Packed, Shipped, and Delivered through Django admin. Synthetic SSLCOMMERZ responses covered duplicate notifications, timeouts, mismatched amounts, and late confirmation. An unpaid order returned its stock after its deadline, and tests raced a payment against the release. A seller accepted one flagged payment, refunded another, and cancelled a paid order. The buyer saw each outcome with its reason. On the real SSLCOMMERZ sandbox with its public test store, a payment succeeded, failed, was flagged as risky, and was abandoned, and the shop, PostgreSQL, and SSLCOMMERZ agreed each time. A refund was accepted, a second one was refused, and a payment was found after the buyer closed the browser. IPN delivery still needs a public callback URL. Order emails reached a local mail server from the worker, and none were lost while that server was stopped. |
| Buyer–seller messaging | Two Chrome sessions exchanged messages over secure WebSockets after the connections had been idle. The reply persisted after a reload. Automated tests denied access to an unrelated customer and rejected a socket from a foreign origin. |

### Classroom demonstration

1. Open the shop on a narrow screen, choose fabric and budget in the Finder, and explain why a particular checked lungi was recommended.
2. Open the shortlisted variant, send the seller a question, and reply from a separate staff session. Refresh the buyer's page to show that history is saved.
3. Add the item, review shipping and the BDT total, and complete the sandbox payment. Show the same order reference and total in the buyer receipt and seller view.
4. Move the order through its shipping stages to delivered. Show the dated buyer timeline, submit a rating, and demonstrate the catalog rating filter.
5. Show the password-test summary, two-customer access test, measured page loads, restore result, and GitHub prompts log. If the internet is down, use the labeled simulator for interaction and the recorded sandbox run for payment evidence.

### Decisions to revisit

Start with one shop, a configurable flat delivery fee, manual delivery tracking, and the proposed Lungi Finder. Confirm the delivery fee, photos, and Finder scope before freezing demo data. Add the hybrid ranking experiment if selected. The shared sample also suggests wishlists, coupons, comparison, cash on delivery, and advanced analytics. Schedule those individually after the assessed workflows pass. No additional paid service is needed for the planned submission.
