# Patel's Restaurant: Restaurant Ordering, Table Service & Reservations

A full-stack restaurant system for Patel's Restaurant, a pure-vegetarian Gujarati thali restaurant. It is built with a **Python (Flask) REST API**, a **SQLite** database, and **HTML / CSS / vanilla JavaScript** frontends.

> Portfolio project by Jenish Patel. Menu items and prices are sample data; edit them in `app.py` (`SEED_MENU`) or in Admin → Menu & prices.

## Three apps, one backend

| Page | Who | What it does |
|---|---|---|
| `/` | Customers | Takeout & delivery ordering (thalis, tiffins, combos, parathas, add-ons); **"At my table"** ordering that adds extras straight to a table's bill; live order tracking; table booking with live availability; Jain / Swaminarayan preparation choice |
| `/server` | Servers (waiters) | **Live floor plan of all 15 tables.** Shows which tables are occupied, guests, minutes seated, items ordered and the **running bill after tax**. Seat guests (one unlimited thali per guest is added at today's weekday/weekend price), add items, mark items Ordered → Preparing → Served, void items, close the bill with a payment method and see a receipt. A **"Live bills by table"** grid lists every table's order with subtotal, gratuity, HST and total after tax, plus totals for all tables. Also shows open takeout orders and upcoming reservations. |
| `/admin` | Owner / manager | Today's revenue (dine-in + takeout), HST collected, gratuity, payment-method breakdown, top dishes; live tables; closed bills; all takeout orders; reservations (cancel); menu prices and sold-out switches |

Pages refresh themselves: the server view every 5 s, admin every 8 s, and the guest's table bill every 8 s.

## Billing rules (in `app.py`)

- **HST 13%** on every bill.
- **18% gratuity** is added automatically for dine-in parties of **6 or more guests**. HST is charged on the gratuity too (`GRATUITY_TAXABLE = True`), as for mandatory gratuities in Ontario.
- Unlimited thali: **$18.99** adults Mon–Fri, **$21.99** Sat–Sun, **$9.99** kids 5–10 (editable in Admin → Menu & prices).
- Delivery fee: $4.99. All prices are calculated **on the server**; the browser only sends item IDs and quantities.

## Tech stack

Python 3.10+, Flask 3 (app factory), SQLite (parameterized SQL, foreign keys, a partial unique index so a table can only have one open bill), vanilla JS (`fetch`, async/await, polling), responsive CSS, pytest (21 tests), gunicorn for deployment.

## Project structure

```
patels-restaurant/
├── app.py                 # API, database schema, seed menu, billing rules, staff roles
├── static/
│   ├── index.html, app.js     # customer site
│   ├── server.html, server.js # server (waiter) dashboard
│   ├── admin.html, admin.js   # admin dashboard
│   ├── common.js              # shared API client, bill display, staff login
│   └── style.css
├── tests/test_api.py
├── requirements.txt, pytest.ini, .gitignore
```

## Run locally

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

- Customer site: http://localhost:5000
- Server dashboard: http://localhost:5000/server (key `server123`)
- Admin dashboard: http://localhost:5000/admin (key `admin123`)

Change the keys with environment variables: `ADMIN_KEY=... SERVER_KEY=... python app.py`. The admin key also works on the server page.

**Try the full flow:** sign in at `/server` and seat table 5 (3 adults, 1 kid). On `/` choose *At my table* → Table 5 and order extra rotis. Watch the items and the new total appear on the server dashboard. Then close the bill and see it in Admin → Closed bills today.

Run the tests: `pytest`

## API reference

**Public**

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/info` | Restaurant info, tax/gratuity rules, today's thali price, table numbers |
| GET | `/api/menu?channel=takeout\|dinein\|all&category=&q=` | Menu |
| POST | `/api/orders/quote` · `/api/orders` | Price / place a takeout or delivery order |
| GET | `/api/orders/<code>` | Track an order |
| GET | `/api/tables/<n>/bill` | Guest view of their table's items and bill |
| POST | `/api/tables/<n>/items` | Guest adds items to their (seated) table |
| GET | `/api/reservations/availability?date=` · POST `/api/reservations` | Booking |

**Staff** (header `X-Staff-Key`, server or admin key)

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/staff/tables` | All tables, each with its order and bill after tax, plus floor totals |
| GET | `/api/staff/tables/<n>` | One table |
| POST | `/api/staff/tables/<n>/seat` | `{adults, kids, diet, server_name, add_thalis}` |
| POST | `/api/staff/tables/<n>/items` | Add items to the bill |
| PATCH | `/api/staff/table-items/<id>` | `{status}` or `{quantity}` (0 = void) |
| POST | `/api/staff/tables/<n>/close` | `{payment_method}`: finalizes the bill |
| DELETE | `/api/staff/tables/<n>` | Free a table seated by mistake |
| GET | `/api/staff/bills?date=` | Closed bills |
| GET/PATCH | `/api/staff/orders[/<code>]` | Takeout orders and status |
| GET | `/api/staff/reservations` | Upcoming bookings |

**Admin only** (admin key): `GET /api/admin/stats`, `GET /api/admin/menu`, `PATCH /api/admin/menu/<id>` (`{price, available}`), `DELETE /api/admin/reservations/<code>`.

## Deploy (Render)

Build command `pip install -r requirements.txt`, start command `gunicorn app:app`. Set `ADMIN_KEY` and `SERVER_KEY` environment variables. On free plans the SQLite file resets on redeploy; attach a persistent disk and set `DATABASE_PATH`, or move to PostgreSQL.

## Ideas to extend

Kitchen display screen, QR code per table, staff accounts with passwords (JWT), WebSockets instead of polling, split bills, online payment (Stripe), printable receipts, PostgreSQL + SQLAlchemy, Docker.

---
Built by Jenish Patel.
