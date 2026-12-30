# Drape & Co.

A local Docker storefront for Bangladeshi lungis. Browse collections, search by product or SKU, filter and sort the catalog, or use the Lungi Finder. Sign in to save lungis, check out with a demo payment, follow orders, and chat with the shop. Sellers manage the catalog, store pages, and fulfillment through Django admin.

[Storefront screenshot from the first classroom demo](docs/screenshots/storefront.jpg)

## Run locally on Windows

Start Docker Desktop with its WSL 2 engine. The first build downloads images and Python packages. If Docker is installed for your Windows user and PowerShell cannot find its CLI, set `$env:Path = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;" + $env:Path` for the current terminal.

```powershell
git clone https://github.com/ahnafhasanevan/drape-and-co.git
cd drape-and-co
python scripts/init_env.py
docker compose up --build -d --wait
docker compose exec web python manage.py seed_demo
python scripts/check_local.py
```

- **Browse** the [local preview](http://127.0.0.1:8080/). **Enter the store** opens the [storefront home](https://localhost/home/) with the lookbook and catalog. Use the secure storefront to add items or use your account.
- **Test accounts and admin** with `python scripts/open_test_browser.py`. It verifies the local certificate against this project's Caddy authority and opens [the HTTPS storefront](https://localhost/) in a separate Chrome or Edge test profile. The browser trusts the verified server key for this test process. The Windows trust store stays untouched. Close the test browser before rerunning the command if Caddy rotates its key.
- **Manage the shop** in the [seller workspace](https://localhost/admin/). Edit price and stock under Products or Variants. Open a variant to add gallery photos, labels, alternative text, and display order. Under Collections, choose which patterns appear in the dropdown, lookbook, and welcome page. Under Welcome slides, edit the storefront home's carousel. Use Store pages for support and policy copy. Create a local administrator with `docker compose exec web python manage.py createsuperuser`. Grant seller permissions to a registered user with `docker compose exec web python manage.py setup_shop_roles --seller USERNAME`.
- **Test password recovery** using a fictional email address and the [Mailpit inbox](http://127.0.0.1:8025/). Mail stays on the laptop. Anyone with access to the local inbox can read it.
- **Stop and resume** with `docker compose down` and `docker compose up -d --wait`. PostgreSQL, uploads, and Caddy state use named volumes. Rerunning `seed_demo` preserves staff edits.

The initial demonstration on the project laptop uses the seller username `shopkeeper`. Set your own local password with `docker compose exec web python manage.py changepassword shopkeeper`. New clones create their own accounts.

Startup runs migrations, sets up the seller group, and collects static assets. Rebuild after code changes. Keep the private `.env` alongside the checkout for future runs with the existing database.

## Try the collections and saved items

The [welcome landing](http://127.0.0.1:8080/) has three model scenes with an **Autoplay** switch. **Enter the store** opens the separate [storefront home](http://127.0.0.1:8080/home/) with its shoppable lookbook. Hover over **Collections** to browse the six featured patterns. **Hand Painted** includes brush-painted and hand-printed lungis. On phones, tap **Collections**. The logo wave plays once, pauses for two seconds, and repeats. Reduced-motion settings select a still logo, manual slides, and instant navigation.

1. Open **Collections**, then **Deep colours**. Set **Fabric** to Cotton and **Sort by** to Price: low to high. The result cards show the price of the matching variant.
2. Open a product and use the left and right arrows to browse photos. You can also jump straight to Product photo, Full cloth, Draped view, Weave close-up, or Folded angle. Switching colour loads that variant's gallery. The demo includes five views for each of its 46 designs.
3. On the secure site, sign in and open a product. Use **Save for later**, then open **Saved** in the header. **Remove from saved** removes the item from your list.
4. Open **Contact** to start a seller conversation. Use **Track an order** to view your own orders. The footer links to shipping, returns, payment, privacy and demo terms.

## Try a purchase and chat

1. Open the HTTPS storefront. Add two ৳750 indigo variants to the cart and check the **৳1,560** total, including ৳60 delivery. Sign in or create a customer account at checkout to keep the guest cart.
2. Enter a fictional address and Bangladesh mobile number, review the order, then select **Simulate success**. The order shows a demo receipt and a **Confirmed** delivery event. **Simulate cancellation** releases reserved stock and makes the order eligible for a retry.
3. Open **Admin sign in** in a second tab of the same browser and sign in as a seller. In the admin dashboard, choose **Process orders**, open **Process** on the order's row, and select the highlighted stage. The buyer sees the dated tracker under **Orders**. To move several orders together, select them and use **Move selected paid orders to their next shipping stage**.
4. As the buyer, use **Ask seller** on a product or order. As the seller, choose **Customer messages** in the admin dashboard, open the conversation, and reply. Replies appear in both windows and stay in the conversation history. The seller can also write first with **Message customer** in an order's **Process** menu. **Messages** in the shop and **Customer messages** in the admin panel show a counter for anything unread or unanswered. It updates every 10 seconds on any page.

| Stage | Customer sees | Admin sees |
|---|---|---|
| 1. Order Placement | Order Placed / Confirmed | Order Received & Validated |
| 2. Carrier Handoff | Packed, Awaiting Courier | Ready for Pickup / Manifested |
| 3. Final Mile | Out for Delivery | Last-Mile Dispatch |
| 4. Completion | Delivered | Proof of Delivery (POD) & Settlement |

Both sets of wording live in `apps/orders/stages.py` and `DeliveryState`. Move an order to stage 3 when the courier collects the parcel. Orders from the earlier flow keep their dates: Packed becomes stage 2, and Shipped becomes stage 3 because the courier already had the parcel.

### Unpaid orders

Placing an order holds its stock for 30 minutes. The buyer sees the deadline on the payment and order pages, and the seller sees it under the payment state in **Orders**. The `worker` service checks every minute. It marks an overdue order **Not paid in time** and puts its stock back on sale. The buyer can still choose **Retry payment** while the items are available, which starts a new 30 minutes.

To show this in a demo, set `UNPAID_ORDER_MINUTES=1` in the private `.env` and run `docker compose up -d --wait`. Place an order, leave the payment page, and watch the available count on the product page return within two minutes. `docker compose logs worker` lists each release. `docker compose exec web python manage.py release_unpaid_orders` runs one check by hand.

If **Stock hold ended** stays in red on an order, the worker is stopped or SSLCOMMERZ could not be reached. Orders under payment review keep any stock they hold until the payment is settled.

### Payment review and refunds

1. **Flag a payment.** At checkout, choose **Simulate a flagged payment**. In sandbox mode, a payment is flagged when the amount or currency does not match, SSLCOMMERZ marks it as risky, it arrives after the order closed, or the customer paid twice.
2. **Settle it.** In **Orders**, open **Settle** on the order's row and choose **Settle this payment**. The page shows the amount received and why the payment was flagged. **Accept payment and confirm order** uses the held stock, or takes it from the available stock if the hold has ended. An underpaid order, or one without enough stock, can only be refunded.
3. **Cancel a paid order.** Open its menu, choose **Cancel and refund**, and enter a reason. Choose whether the items go back on sale. The box starts ticked while the parcel is still in the shop.

The customer sees the amount, date, and reason on their order. A refunded order leaves the sales figures and the demand forecast, so an earlier period's total can go down. When a customer pays twice, refunding the extra payment does not change the order.

For an SSLCOMMERZ payment, the refund is requested from SSLCOMMERZ. It shows **Refund pending** until SSLCOMMERZ reports that the money is back, which the worker checks every 30 minutes. If SSLCOMMERZ refuses, the order shows **Refund not sent** and the customer is not told that the money is back. Staff can then try again, or make the refund in the merchant panel and enter its reference. A simulated payment is refunded at once. Sellers can settle payments by default. For staff who should not, leave them out of the Seller group and give them individual permissions without **Can accept and refund payments**.

### Order emails

Customers get an email when an order is confirmed, packed, out for delivery, or delivered, when it was not paid, when a payment is under review, and when a refund is recorded. The confirmation is also the receipt. Read them in the [Mailpit inbox](http://127.0.0.1:8025/). **All mail stays on the laptop.** To reach real inboxes, the shop needs a mail provider in the `EMAIL_` settings and a public address in `SHOP_ORIGIN`, both in `config/settings.py`.

Each email is saved together with the order change, and the `worker` sends it within a few seconds. If Mailpit is down, checkout still works and the emails wait. If an order moves two stages before the first email leaves, only the latest stage is sent. In the seller workspace, **Emails to the customer** on the order page shows what was sent, skipped, or failed. Chat replies do not send email.

### SSLCOMMERZ sandbox

The local default is `PAYMENT_MODE=simulator`. To use hosted sandbox checkout, set `PAYMENT_MODE=sandbox`, `SSL_STORE_ID`, `SSL_STORE_PASSWORD`, and `SSL_CALLBACK_ORIGIN` in the private `.env`. Use your own test-store credentials and an HTTPS callback origin with no path. Forward that HTTPS origin to the callback-only listener at `http://127.0.0.1:8090`. It accepts only the return and IPN paths. Configure the store's IPN URL as `<SSL_CALLBACK_ORIGIN>/payments/ssl/ipn/` and run `docker compose up -d --wait` to apply the environment changes. Use fictional shipping details and SSLCOMMERZ’s sandbox payment methods. [SSLCOMMERZ integration guide](https://developer.sslcommerz.com/doc/v4/index.html)

To try it on one laptop without a tunnel, use `SSL_CALLBACK_ORIGIN=https://localhost`. The buyer's browser carries the result back to the shop. SSLCOMMERZ's server cannot reach the laptop, so there are no IPN notifications. If the buyer closes the browser after paying, the worker finds the payment within about 45 minutes, or choose **Check payment status** on the order. SSLCOMMERZ publishes a shared test store in its [sandbox documentation](https://sandbox.sslcommerz.com/docs). Its test bank page offers **Success**, **Failed**, and **Success with risk**. If SSLCOMMERZ refuses to open a payment, for example because the store ID is wrong, the reason is in the order's payments page and in `docker compose logs web`.

The store checks the transaction reference, BDT amount, and risk status with SSLCOMMERZ before marking an order paid. An uncertain result remains pending or under review. A buyer who has opened the SSLCOMMERZ page gets 15 extra minutes, and the worker asks SSLCOMMERZ about the payment before releasing the stock. If SSLCOMMERZ cannot answer, the stock stays held. A payment that arrives after the release goes to review, where staff accept or refund it. Use **Check payment status** on the order page, or **Check payment with SSLCOMMERZ** in the order's menu in the seller workspace.

## Admin dashboard

Staff and superusers cannot shop with their admin accounts. Choose **View storefront** to open a new tab as a guest or as the customer already signed in there. Use a separate customer account to check out. Signing in or out on one side leaves the other side and its cart or conversations alone. All storefront tabs share the same customer sign-in, and all admin tabs share the same staff sign-in.

Use **Admin sign in** in the top right of the welcome page with a staff account. The [admin dashboard](https://localhost/admin/) links to product, stock, order, and storefront management. Use **Add product** to create a product and its first variant. Use **Stock and pricing** to edit a variant, including its on-hand quantity, price, photos, and try-on swatch. In **Products**, the archive and restore actions control whether shoppers can buy the item.

For a practice upload, choose a design from [Photos For Uploading Products](Photos%20For%20Uploading%20Products/README.md). Each category includes five product photos, a try-on fabric swatch and a text guide with the admin fields.

- **Inventory** shows on-hand, reserved, and available units for each segment. Each active variant counts once. Checked and striped products in Deep colours are reported there.
- **Sales and finance** show daily, weekly, and monthly trends and period-to-date totals in BDT. Changing the sales source or chart interval refreshes the dashboard in place. Recorded sales use the Dhaka date of payment confirmation. The CSV contains the selected trend intervals. The report shows gross paid receipts without refunded orders, with merchandise and delivery broken out.
- **Payment assurance** lists real records from this checkout, including the simulator and sandbox. The review queue includes orders and payment attempts flagged for review. The existing SSLCOMMERZ reconciliation action verifies sandbox attempts.
- **Sample purchases** give the reports and the forecast a history to work with. Run `docker compose exec web python manage.py seed_sales` to add about 4,000 fictional purchases from 1 July 2026 up to yesterday, and no later than 31 December. Run it again on a later day to fill the days since. The dashboard then opens on **Orders and sample purchases** and says how many samples are included. Choose **Recorded orders** to see real orders alone. Samples have their own database tables and a read-only page under **Orders**. They have no customer, payment, email, or stock effect, and they never appear in the Orders list or the payment counts. `seed_sales --clear` removes them and nothing else. After December, use `--end YYYY-MM-DD` to extend them, because the forecast reads the latest completed weeks.
- **Forecast and restocking** estimates 28 days of unit demand and the merchandise value at current prices. It compares a moving average and a recency-weighted average on prior completed weeks and needs at least eight weeks of history with sales in three. Use **Recalculate** to refresh targets after changing lead time or buffer. Filter the reorder list by product name, SKU, or segment. The suggested quantity is the shortfall against demand during the entered supplier lead time and buffer. Account for any incoming supplier orders when using the suggestion.

The **Sales** source uses reproducible fictional history and opens by default when there are no recorded confirmations. Select **Recorded orders** to use actual order confirmations for sales and forecasts. Inventory and payment status always come from the store database. Fictional history creates no orders or payment records.

## Try the Finder and photo preview

Choose **৳750**, **Cotton**, and **Everyday**. Each result shows the matching variant and explains its eligibility. The initial Indigo Check Lungi has a ৳750 indigo variant and a ৳820 moss variant. Only the indigo variant fits this budget. Rankings run locally.

1. Choose **Try on** under a Finder match, or **Try it on with your photo** on any product page.
2. Click **Try on me** and choose a JPG, PNG, or WebP photo of yourself standing, with your waist and legs in view. Near and far photos both work, from the front, the side, or the back. **Automatic fit** places the lungi without any help. Your hands may rest anywhere and stay in front of the cloth. Keep bags away from your legs, because the lungi may cover them. **Manual fit** starts from the same place and lets you drag the waist and hem guides or move them with the arrow keys.
3. Compare the original photo and preview, switch the preview colour if the product has multiple variants, or download the picture as a PNG. If a photo cannot be used, the page says what to change.

The folder [Photos for Testing Automatic Fit](Photos%20for%20Testing%20Automatic%20Fit) holds 13 photos to try, with the expected results.

Everything happens in the browser, in a background worker, and customer photos never leave it. The bundled MediaPipe Pose Landmarker finds the body. A small CNN, trained for this shop, tells the shirt, lower garment, arms, legs, and shoes apart. A lungi from a cloth simulation is then bent to the person's outline, covered with the chosen fabric, and lit like the photo. The models and the WebAssembly runtime load from the shop on the first automatic fit. No API key or external image service is needed. [training/README.md](training/README.md) explains how the CNN and the cloth were made and how to repeat it.

A seller can set a **Try-on fabric swatch** in each variant's admin form using a rectangular crop of the flat fabric, with the hem at the bottom. The swatch repeats around the body without a visible seam. The demo swatches are crops of the existing catalog artwork. A variant with only a colour swatch previews as plain cotton in that colour.

## Engineering checks

```powershell
docker compose ps
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
python scripts/check_local.py
```

Django and Daphne serve the application, PostgreSQL stores orders and chat history, Redis supports login throttling and live chat, Caddy handles HTTPS, and a small worker sends order emails and releases stock from unpaid orders. Passwords use salted Argon2id. The tests cover account recovery, seller permissions, catalog filters, cart totals, concurrent stock reservations, the release of unpaid stock, order ownership, sandbox response handling, payment review, refunds, order emails, sample sales history, delivery transitions, and private WebSocket connections.

## Project records

The [implementation plan](PROJECT_PLAN.md) tracks milestone evidence. The [prompts log](PROMPTS_LOG.md) records development and artwork prompts.

The 52 seeded products, prices, and ratings are fictional. Thirty products expand Print & Batik, Solid, Dobby & Jacquard, Hand Painted, Block Print, and Deep colours with five new designs each. The added designs in Hand Painted are hand-printed. The campaign, lookbook, and catalog photographs are AI-generated illustrations. The Deep colours collection takes visual cues from [Swan Lungi](https://swanlungi.com/product-category/ডিপ-কালার-সাড়ে-পাঁচ-হাত/) and the shopping routes and welcome page take cues from [Amanat Shah Lungi](https://amanatshahlungi.com/). The licenses for the locally served Spectral and DM Sans fonts are in [static/fonts](static/fonts/).

[360 px product-page screenshot from the first classroom demo](docs/screenshots/product-mobile.jpg)
