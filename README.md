# CouponDashboard

This is the next step for the Coupon Radar idea: a Flask-powered dashboard that automatically pulls your latest newsletter threads via the `gog` Gmail CLI, extracts coupon metadata, caches it, and renders it in a single web view with filters & manual status toggles. The dashboard is meant to be the sole interface—no manual parsing scripts for you.

## Features

- `app.py` runs a Flask server exposing `/` (the dashboard) and `/api/coupons` (JSON feed). The API refreshes data from Gmail when the cache is stale or you hit the refresh button.
- Gmail threads are fetched via `gog gmail search "subject:(gutschein OR Gutschein OR Angebot)" --json` and `gog gmail get <id> --format full --json`. The parser reads plain text bodies and extracts code, discount, minimum order, expires-on, and restrictions.
- Coupons are cached under `data/cache.json` to keep toggle states and reduce Gmail API pressure. You can still force-refresh from the UI.
- The UI is a dark, mobile-friendly page served by Flask using local `static/*` assets. It filters by status, store, and shows buttons to mark coupons as `used`/`new`.
- There is also a quick note on how to push this repo to GitHub and point Vercel at it so you can host the dashboard in the cloud.

## Running locally

1. `cd coupon-dashboard`
2. `python3 -m venv .venv && source .venv/bin/activate`
3. `pip install -r requirements.txt`
4. `python app.py`
5. Visit <http://localhost:5000> to see the dashboard. It hits Gmail via the credentialed `gog` CLI, so make sure the CLI is already authenticated (it is, from earlier steps). If you want the freshest coupons in the UI, click **Erneut laden**.

## Deployment notes

- Push this folder to GitHub and connect the repo to Vercel (use the Python build settings). Vercel can run `python app.py` as the entrypoint (create `vercel.json` with `functions` pointing to `app.py`).
- Make sure to set the `GOG_KEYRING_PASSWORD` env var in Vercel and sync the `~/.openclaw/.env` secrets there if you want it to keep accessing Gmail.
- The Flask app is lightweight and will keep running on the host as long as the process stays alive—no manual parsing steps beyond starting the service.
