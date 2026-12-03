# Drape & Co.

A local Docker storefront for Bangladeshi lungis. Browse products in taka, check dimensions and available colours, filter by price or rating, and try the Lungi Finder. Sellers can manage stock, upload variant photos, and archive products through Django admin.

![Drape & Co. storefront running locally](docs/screenshots/storefront.jpg)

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

- **Browse** the [local preview](http://127.0.0.1:8080/) for the public catalog and Finder. Account links lead to HTTPS.
- **Test accounts and admin** with `python scripts/open_test_browser.py`. It verifies the local certificate against this project's Caddy authority and opens [the HTTPS storefront](https://localhost/) in a separate Chrome or Edge test profile. The browser trusts the verified server key for this test process. The Windows trust store stays untouched. Close the test browser before rerunning the command if Caddy rotates its key.
- **Manage products** in the [seller workspace](https://localhost/admin/). Create a local administrator with `docker compose exec web python manage.py createsuperuser`. Grant catalog permissions to a registered user with `docker compose exec web python manage.py setup_shop_roles --seller USERNAME`.
- **Test password recovery** using a fictional email address and the [Mailpit inbox](http://127.0.0.1:8025/). Mail stays on the laptop. Anyone with access to the local inbox can read it.
- **Stop and resume** with `docker compose down` and `docker compose up -d --wait`. PostgreSQL, uploads, and Caddy state use named volumes. Rerunning `seed_demo` preserves staff edits.

The initial demonstration on the project laptop uses the seller username `shopkeeper`. Set your own local password with `docker compose exec web python manage.py changepassword shopkeeper`. New clones create their own accounts.

Startup runs migrations, sets up the seller group, and collects static assets. Rebuild after code changes. Keep the private `.env` alongside the checkout for future runs with the existing database.

## Try the Finder

Choose **৳750**, **Cotton**, and **Everyday**. Each result shows the matching variant and explains its eligibility. The initial Indigo Check Lungi has a ৳750 indigo variant and a ৳820 moss variant. Only the indigo variant fits this budget. Rankings run locally.

## Engineering checks

```powershell
docker compose ps
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
python scripts/check_local.py
```

Django and Daphne serve the application, PostgreSQL stores users and stock, Redis supports login throttling, and Caddy handles HTTPS. Passwords use salted Argon2id. The tests cover account recovery, seller permissions, catalog filters, ranking, upload handling, and stock constraints.

## Project records

The [implementation plan](PROJECT_PLAN.md) tracks milestone evidence. The [prompts log](PROMPTS_LOG.md) records development and artwork prompts. Cart, checkout, SSLCOMMERZ sandbox payments, delivery tracking, and live buyer–seller messaging are planned.

The 12 seeded products, their prices, and their ratings are fictional. The cover and six product photographs are AI-generated illustrations for this demo. The licenses for the locally served Spectral and DM Sans fonts are in [static/fonts](static/fonts/).

[360 px mobile product-page screenshot](docs/screenshots/product-mobile.jpg)
