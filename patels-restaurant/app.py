"""Patel's Restaurant - restaurant ordering, table service and reservations (demo project).

Flask + SQLite REST backend serving three static frontends:
    /         customer site (takeout/delivery, order from your table, book a table)
    /server   server (waiter) dashboard: live floor plan, every table's order and bill after tax
    /admin    admin dashboard: sales, tables, takeout orders, reservations, menu

Run:  python app.py   ->  http://localhost:5000
"""
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import Flask, g, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

RESTAURANT = {
    "name": "Patel's Restaurant",
    "tagline": "Pure vegetarian Gujarati & Kathiyawadi thali",
    "address": "Etobicoke, Toronto, ON",
    "hours": "Open daily 12:00 PM - 10:00 PM",
}
TAX_RATE = 0.13               # Ontario HST
DELIVERY_FEE = 4.99
GRATUITY_RATE = 0.18          # auto-gratuity for large dine-in parties
GRATUITY_MIN_GUESTS = 6
GRATUITY_TAXABLE = True       # HST is charged on mandatory gratuities
DIETS = ["Regular", "Jain", "Swaminarayan"]
PAYMENT_METHODS = ["Cash", "Debit", "Credit card"]
ORDER_STATUSES = ["Received", "Preparing", "Ready", "Completed", "Cancelled"]
ITEM_STATUSES = ["Ordered", "Preparing", "Served"]
MAX_GUESTS_PER_SLOT = 40
MAX_PARTY_SIZE = 20
BOOKING_WINDOW_DAYS = 30
# table number -> seats
TABLES = {n: 2 for n in (1, 2, 3)} | {n: 4 for n in range(4, 11)} | {n: 6 for n in (11, 12, 13)} | {14: 8, 15: 10}

# (sku, name, category, price, description, channel, color)
# channel: 'dinein' = only added by staff per guest, 'takeout' = takeout/delivery/table, 'both' = everywhere
SEED_MENU = [
    ("THALI_ADULT_WD", "Unlimited Gujarati Thali - Adult (Mon-Fri)", "Unlimited Thali", 18.99,
     "Rotating daily feast: sweets, sabzis, farsan, rotli, puri, dal, rice, kadhi, buttermilk, papad.", "dinein", "#e8a33d"),
    ("THALI_ADULT_WE", "Unlimited Gujarati Thali - Adult (Sat-Sun)", "Unlimited Thali", 21.99,
     "Weekend unlimited thali with the full rotating spread.", "dinein", "#e8a33d"),
    ("THALI_KID", "Unlimited Gujarati Thali - Kids (5-10)", "Unlimited Thali", 9.99,
     "Unlimited thali for children aged 5 to 10.", "dinein", "#f2c14e"),
    (None, "Gujarati Takeout Thali", "Takeout Thalis", 15.99,
     "5 rotlis, 2 sabzis (4 oz each), dal (4 oz), rice (6 oz), sweet (4 oz) and farsan (2-3 pcs).", "takeout", "#e8a33d"),
    (None, "Punjabi Thali", "Takeout Thalis", 19.99,
     "Three chef's-choice curries (one paneer), rice, 1 roti or naan, salad, pickle and a sweet.", "takeout", "#d9622b"),
    (None, "Regular Tiffin", "Tiffins", 13.99, "Rotis, 2 sabzis or dal, and rice.", "takeout", "#c9873a"),
    (None, "Special Tiffin", "Tiffins", 16.99, "Regular tiffin plus extra rotis, a third sabzi, sweet and farsan.",
     "takeout", "#b8632a"),
    (None, "Gujarati Dal-Rice Combo", "Combos", 12.99, "Authentic sweet-and-tangy Gujarati dal with steamed rice.",
     "takeout", "#e2b23f"),
    (None, "Rajma Chawal Combo", "Combos", 16.99, "Kidney bean curry with steamed rice.", "takeout", "#9b3b22"),
    (None, "Family Combo (serves 3-5)", "Combos", 45.99, "A shareable family meal for 3 to 5 people.",
     "takeout", "#7d2f1e"),
    (None, "Aloo Stuffed Tawa Paratha", "Parathas", 10.00, "Flatbread stuffed with spiced potato, cooked on the tawa.",
     "takeout", "#d8a85e"),
    (None, "Paneer Stuffed Tawa Paratha", "Parathas", 10.00, "Flatbread stuffed with spiced paneer, cooked on the tawa.",
     "takeout", "#e6c27d"),
    (None, "Tandoori Paratha", "Parathas", 16.99, "Layered paratha baked in the tandoor.", "takeout", "#c28a4a"),
    (None, "Extra Roti", "Add-ons", 0.75, "One extra rotli.", "both", "#e9cf9a"),
    (None, "Extra Farsan (3 pcs)", "Add-ons", 1.50, "Three pieces of the day's farsan.", "both", "#f0b94a"),
    (None, "Small Sabzi (8 oz)", "Add-ons", 5.00, "8 oz of a sabzi of the day.", "both", "#6f9a3c"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL CHECK (price >= 0),
    description TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT 'both' CHECK (channel IN ('dinein', 'takeout', 'both')),
    color TEXT NOT NULL DEFAULT '#e8a33d',
    available INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('pickup', 'delivery')),
    address TEXT NOT NULL DEFAULT '',
    diet TEXT NOT NULL DEFAULT 'Regular',
    subtotal REAL NOT NULL, delivery_fee REAL NOT NULL, tax REAL NOT NULL, total REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'Received',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
    name TEXT NOT NULL, unit_price REAL NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0)
);
CREATE TABLE IF NOT EXISTS restaurant_tables (
    number INTEGER PRIMARY KEY,
    seats INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS table_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_number INTEGER NOT NULL REFERENCES restaurant_tables(number),
    adults INTEGER NOT NULL, kids INTEGER NOT NULL,
    diet TEXT NOT NULL DEFAULT 'Regular',
    server_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'paid')),
    payment_method TEXT,
    subtotal REAL, gratuity REAL, tax REAL, total REAL,
    opened_at TEXT NOT NULL, closed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_session_per_table
    ON table_sessions(table_number) WHERE status = 'open';
CREATE TABLE IF NOT EXISTS table_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES table_sessions(id) ON DELETE CASCADE,
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id),
    name TEXT NOT NULL, unit_price REAL NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status TEXT NOT NULL DEFAULT 'Ordered',
    source TEXT NOT NULL DEFAULT 'server' CHECK (source IN ('server', 'guest')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    customer_name TEXT NOT NULL, phone TEXT NOT NULL,
    res_date TEXT NOT NULL, res_time TEXT NOT NULL,
    party_size INTEGER NOT NULL,
    diet TEXT NOT NULL DEFAULT 'Regular',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_res_slot ON reservations(res_date, res_time);
"""


# ---------------------------------------------------------------- helpers
class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def money(x):
    return round(x + 1e-9, 2)


def is_weekend(d=None):
    return (d or date.today()).weekday() >= 5


def time_slots():
    """Bookable times 12:00-21:00 every 30 minutes (kitchen closes at 22:00)."""
    return [f"{h:02d}:{m:02d}" for h in range(12, 22) for m in (0, 30) if (h, m) <= (21, 0)]


def clean_str(value, field, required=True, max_len=200):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ApiError(f"'{field}' must be text.")
    value = value.strip()
    if required and not value:
        raise ApiError(f"'{field}' is required.")
    if len(value) > max_len:
        raise ApiError(f"'{field}' must be at most {max_len} characters.")
    return value


def clean_phone(value):
    value = clean_str(value, "phone", max_len=30)
    if len(re.sub(r"\D", "", value)) < 10:
        raise ApiError("'phone' must contain at least 10 digits.")
    return value


def clean_int(value, field, lo, hi):
    if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
        raise ApiError(f"'{field}' must be a whole number from {lo} to {hi}.")
    return value


def clean_diet(value):
    value = value or "Regular"
    if value not in DIETS:
        raise ApiError(f"'diet' must be one of {DIETS}.")
    return value


def as_dict(row):
    return {k: row[k] for k in row.keys()}


def calc_bill(subtotal, guests):
    """Dine-in bill: 18% gratuity for 6+ guests, then 13% HST."""
    subtotal = money(subtotal)
    gratuity = money(subtotal * GRATUITY_RATE) if guests >= GRATUITY_MIN_GUESTS else 0.0
    taxable = subtotal + (gratuity if GRATUITY_TAXABLE else 0)
    tax = money(taxable * TAX_RATE)
    return {"subtotal": subtotal, "gratuity": gratuity, "tax": tax, "total": money(subtotal + gratuity + tax)}


# ---------------------------------------------------------------- app factory
def create_app(test_config=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.update(
        DATABASE=os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "patels.db")),
        ADMIN_KEY=os.environ.get("ADMIN_KEY", "admin123"),
        SERVER_KEY=os.environ.get("SERVER_KEY", "server123"),
    )
    if test_config:
        app.config.update(test_config)

    # ---------- database
    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        if db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0:
            db.executemany("INSERT INTO menu_items (sku, name, category, price, description, channel, color)"
                           " VALUES (?, ?, ?, ?, ?, ?, ?)", SEED_MENU)
        db.executemany("INSERT OR IGNORE INTO restaurant_tables (number, seats) VALUES (?, ?)", TABLES.items())
        db.commit()

    # ---------- auth: X-Staff-Key header; admin key can do everything a server can
    def staff_role():
        key = request.headers.get("X-Staff-Key", "")
        if key and secrets.compare_digest(key, app.config["ADMIN_KEY"]):
            return "admin"
        if key and secrets.compare_digest(key, app.config["SERVER_KEY"]):
            return "server"
        return None

    def require(*roles):
        def deco(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                role = staff_role()
                if role is None:
                    raise ApiError("Staff key missing or incorrect.", 401)
                if role not in roles:
                    raise ApiError("This action needs the admin key.", 403)
                return fn(*args, **kwargs)
            return wrapper
        return deco

    staff = require("server", "admin")
    admin_only = require("admin")

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("Request body must be a JSON object.")
        return data

    # ---------- errors
    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return jsonify(error=err.message), err.status

    @app.errorhandler(404)
    def handle_404(_err):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found."), 404
        return send_from_directory(app.static_folder, "index.html")

    @app.errorhandler(405)
    def handle_405(_err):
        return jsonify(error="Method not allowed."), 405

    # ---------- pages
    @app.get("/")
    def page_customer():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/server")
    def page_server():
        return send_from_directory(app.static_folder, "server.html")

    @app.get("/admin")
    def page_admin():
        return send_from_directory(app.static_folder, "admin.html")

    # ================================================================ shared logic
    def load_items(ids_qty, allowed_channels):
        """Validate [{id, quantity}] against the menu; returns priced lines."""
        if not isinstance(ids_qty, list) or not ids_qty:
            raise ApiError("'items' must be a non-empty list.")
        qty_by_id = {}
        for it in ids_qty:
            if not isinstance(it, dict):
                raise ApiError("Each item must be an object with 'id' and 'quantity'.")
            mid = it.get("id")
            if not isinstance(mid, int) or isinstance(mid, bool):
                raise ApiError("Each item needs an integer 'id'.")
            qty_by_id[mid] = qty_by_id.get(mid, 0) + clean_int(it.get("quantity"), "quantity", 1, 50)
        marks = ",".join("?" * len(qty_by_id))
        rows = get_db().execute(
            f"SELECT * FROM menu_items WHERE available = 1 AND id IN ({marks})", list(qty_by_id)).fetchall()
        found = {r["id"]: r for r in rows if r["channel"] in allowed_channels}
        missing = [i for i in qty_by_id if i not in found]
        if missing:
            raise ApiError(f"Menu item(s) not available here: {missing}.")
        return [{"menu_item_id": i, "name": found[i]["name"], "unit_price": found[i]["price"], "quantity": q}
                for i, q in qty_by_id.items()]

    def price_takeout(lines, mode):
        subtotal = money(sum(l["unit_price"] * l["quantity"] for l in lines))
        fee = DELIVERY_FEE if mode == "delivery" else 0.0
        tax = money((subtotal + fee) * TAX_RATE)
        return {"subtotal": subtotal, "delivery_fee": fee, "tax": tax, "total": money(subtotal + fee + tax)}

    def load_order(code):
        db = get_db()
        o = db.execute("SELECT * FROM orders WHERE code = ?", (code,)).fetchone()
        if o is None:
            raise ApiError("Order not found.", 404)
        out = as_dict(o)
        out["items"] = [as_dict(r) for r in db.execute(
            "SELECT name, unit_price, quantity FROM order_items WHERE order_id = ?", (out.pop("id"),))]
        return out

    def get_table(number):
        t = get_db().execute("SELECT * FROM restaurant_tables WHERE number = ?", (number,)).fetchone()
        if t is None:
            raise ApiError("Table not found.", 404)
        return t

    def open_session(number):
        return get_db().execute(
            "SELECT * FROM table_sessions WHERE table_number = ? AND status = 'open'", (number,)).fetchone()

    def session_view(s, include_private=True):
        """A table session with its items and live bill."""
        items = [as_dict(r) for r in get_db().execute(
            "SELECT id, name, unit_price, quantity, status, source, note, created_at FROM table_items"
            " WHERE session_id = ? ORDER BY id", (s["id"],))]
        for it in items:
            it["line_total"] = money(it["unit_price"] * it["quantity"])
        guests = s["adults"] + s["kids"]
        bill = calc_bill(sum(i["line_total"] for i in items), guests) if s["status"] == "open" else {
            k: s[k] for k in ("subtotal", "gratuity", "tax", "total")}
        out = {"session_id": s["id"], "table_number": s["table_number"], "adults": s["adults"], "kids": s["kids"],
               "guests": guests, "diet": s["diet"], "status": s["status"], "opened_at": s["opened_at"],
               "closed_at": s["closed_at"], "items": items, "bill": bill,
               "gratuity_applies": guests >= GRATUITY_MIN_GUESTS}
        if include_private:
            out |= {"server_name": s["server_name"], "payment_method": s["payment_method"]}
        return out

    def add_table_items(session_id, lines, source, note=""):
        ts = now_iso()
        get_db().executemany(
            "INSERT INTO table_items (session_id, menu_item_id, name, unit_price, quantity, source, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(session_id, l["menu_item_id"], l["name"], l["unit_price"], l["quantity"], source, note, ts)
             for l in lines])

    # ================================================================ public API
    @app.get("/api/info")
    def info():
        weekend = is_weekend()
        prices = dict(get_db().execute("SELECT sku, price FROM menu_items WHERE sku IS NOT NULL").fetchall())
        return jsonify(**RESTAURANT, tax_rate=TAX_RATE, delivery_fee=DELIVERY_FEE, gratuity_rate=GRATUITY_RATE,
                       gratuity_min_guests=GRATUITY_MIN_GUESTS, diets=DIETS, tables=sorted(TABLES),
                       thali_today={"adult": prices["THALI_ADULT_WE" if weekend else "THALI_ADULT_WD"],
                                    "kid": prices["THALI_KID"], "weekend": weekend})

    @app.get("/api/menu")
    def list_menu():
        channel = request.args.get("channel", "takeout")
        allowed = {"takeout": ("takeout", "both"), "dinein": ("dinein", "both"),
                   "all": ("dinein", "takeout", "both")}.get(channel)
        if allowed is None:
            raise ApiError("'channel' must be takeout, dinein or all.")
        sql = f"SELECT * FROM menu_items WHERE available = 1 AND channel IN ({','.join('?' * len(allowed))})"
        args = list(allowed)
        cat = request.args.get("category", "").strip()
        if cat and cat.lower() != "all":
            sql += " AND category = ?"
            args.append(cat)
        q = request.args.get("q", "").strip()
        if q:
            sql += " AND (name LIKE ? OR description LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        items = [as_dict(r) for r in get_db().execute(sql + " ORDER BY id", args)]
        cats = list(dict.fromkeys(i["category"] for i in [as_dict(r) for r in get_db().execute(
            f"SELECT category FROM menu_items WHERE available = 1 AND channel IN ({','.join('?' * len(allowed))})"
            " ORDER BY id", list(allowed))]))
        return jsonify(items=items, categories=cats)

    # ---------- takeout & delivery
    @app.post("/api/orders/quote")
    def quote_order():
        data = body()
        mode = data.get("mode", "pickup")
        if mode not in ("pickup", "delivery"):
            raise ApiError("'mode' must be 'pickup' or 'delivery'.")
        lines = load_items(data.get("items"), ("takeout", "both"))
        return jsonify(lines=lines, **price_takeout(lines, mode))

    @app.post("/api/orders")
    def create_order():
        data = body()
        name = clean_str(data.get("name"), "name", max_len=80)
        phone = clean_phone(data.get("phone"))
        mode = data.get("mode")
        if mode not in ("pickup", "delivery"):
            raise ApiError("'mode' must be 'pickup' or 'delivery'.")
        address = clean_str(data.get("address"), "address", required=mode == "delivery") if mode == "delivery" else ""
        diet = clean_diet(data.get("diet"))
        lines = load_items(data.get("items"), ("takeout", "both"))
        t = price_takeout(lines, mode)
        db, code, ts = get_db(), secrets.token_hex(3).upper(), now_iso()
        cur = db.execute(
            "INSERT INTO orders (code, customer_name, phone, mode, address, diet, subtotal, delivery_fee, tax, total,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (code, name, phone, mode, address, diet, t["subtotal"], t["delivery_fee"], t["tax"], t["total"], ts, ts))
        db.executemany("INSERT INTO order_items (order_id, menu_item_id, name, unit_price, quantity)"
                       " VALUES (?, ?, ?, ?, ?)",
                       [(cur.lastrowid, l["menu_item_id"], l["name"], l["unit_price"], l["quantity"]) for l in lines])
        db.commit()
        return jsonify(load_order(code)), 201

    @app.get("/api/orders/<code>")
    def get_order(code):
        return jsonify(load_order(code.upper()))

    # ---------- dine-in: guests order from their table
    @app.get("/api/tables/<int:number>/bill")
    def guest_bill(number):
        get_table(number)
        s = open_session(number)
        if s is None:
            raise ApiError("This table isn't open yet. Please ask your server to seat you.", 404)
        return jsonify(session_view(s, include_private=False))

    @app.post("/api/tables/<int:number>/items")
    def guest_order(number):
        get_table(number)
        data = body()
        s = open_session(number)
        if s is None:
            raise ApiError("This table isn't open yet. Please ask your server to seat you.", 409)
        lines = load_items(data.get("items"), ("takeout", "both"))
        add_table_items(s["id"], lines, "guest", clean_str(data.get("note"), "note", required=False, max_len=200))
        get_db().commit()
        return jsonify(session_view(s, include_private=False)), 201

    # ---------- reservations
    @app.get("/api/reservations/availability")
    def availability():
        day = request.args.get("date", "")
        try:
            date.fromisoformat(day)
        except ValueError:
            raise ApiError("'date' must be YYYY-MM-DD.")
        booked = dict(get_db().execute(
            "SELECT res_time, SUM(party_size) FROM reservations WHERE res_date = ? GROUP BY res_time", (day,)))
        return jsonify(date=day, slots=[{"time": t, "seats_left": MAX_GUESTS_PER_SLOT - (booked.get(t) or 0)}
                                        for t in time_slots()])

    @app.post("/api/reservations")
    def create_reservation():
        data = body()
        name = clean_str(data.get("name"), "name", max_len=80)
        phone = clean_phone(data.get("phone"))
        try:
            day = date.fromisoformat(str(data.get("date", "")))
        except ValueError:
            raise ApiError("'date' must be YYYY-MM-DD.")
        today = date.today()
        if not today <= day <= today + timedelta(days=BOOKING_WINDOW_DAYS):
            raise ApiError(f"Bookings can be made from today up to {BOOKING_WINDOW_DAYS} days ahead.")
        slot = data.get("time")
        if slot not in time_slots():
            raise ApiError("'time' must be a valid slot between 12:00 and 21:00.")
        if day == today and slot <= datetime.now().strftime("%H:%M"):
            raise ApiError("That time has already passed today.")
        size = clean_int(data.get("party_size"), "party_size", 1, MAX_PARTY_SIZE)
        diet = clean_diet(data.get("diet"))
        notes = clean_str(data.get("notes"), "notes", required=False, max_len=300)
        db = get_db()
        taken = db.execute("SELECT COALESCE(SUM(party_size), 0) FROM reservations WHERE res_date = ? AND res_time = ?",
                           (day.isoformat(), slot)).fetchone()[0]
        if taken + size > MAX_GUESTS_PER_SLOT:
            raise ApiError("That time slot is full. Please choose another time.", 409)
        code = "R" + secrets.token_hex(3).upper()
        db.execute("INSERT INTO reservations (code, customer_name, phone, res_date, res_time, party_size, diet, notes,"
                   " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (code, name, phone, day.isoformat(), slot, size, diet, notes, now_iso()))
        db.commit()
        out = as_dict(db.execute("SELECT * FROM reservations WHERE code = ?", (code,)).fetchone())
        out.pop("id")
        out["gratuity_note"] = size >= GRATUITY_MIN_GUESTS
        return jsonify(out), 201

    # ================================================================ staff API (server + admin)
    @app.get("/api/staff/whoami")
    @staff
    def whoami():
        return jsonify(role=staff_role())

    @app.get("/api/staff/tables")
    @staff
    def staff_tables():
        """Floor plan: every table, and for occupied ones what they ordered and the bill after tax."""
        db = get_db()
        sessions = {s["table_number"]: s for s in db.execute("SELECT * FROM table_sessions WHERE status = 'open'")}
        tables = []
        for t in db.execute("SELECT * FROM restaurant_tables ORDER BY number"):
            s = sessions.get(t["number"])
            tables.append({"number": t["number"], "seats": t["seats"], "occupied": s is not None,
                           "session": session_view(s) if s else None})
        open_bills = [t["session"]["bill"] for t in tables if t["occupied"]]
        summary = {"open_tables": len(open_bills), "free_tables": len(tables) - len(open_bills),
                   "guests_seated": sum(t["session"]["guests"] for t in tables if t["occupied"]),
                   "open_subtotal": money(sum(b["subtotal"] for b in open_bills)),
                   "open_tax": money(sum(b["tax"] for b in open_bills)),
                   "open_total": money(sum(b["total"] for b in open_bills))}
        return jsonify(tables=tables, summary=summary)

    @app.get("/api/staff/tables/<int:number>")
    @staff
    def staff_table(number):
        t = get_table(number)
        s = open_session(number)
        return jsonify(number=t["number"], seats=t["seats"], occupied=s is not None,
                       session=session_view(s) if s else None)

    @app.post("/api/staff/tables/<int:number>/seat")
    @staff
    def seat_table(number):
        get_table(number)
        data = body()
        adults = clean_int(data.get("adults", 0), "adults", 0, MAX_PARTY_SIZE)
        kids = clean_int(data.get("kids", 0), "kids", 0, MAX_PARTY_SIZE)
        if not 1 <= adults + kids <= MAX_PARTY_SIZE:
            raise ApiError(f"Party must be 1 to {MAX_PARTY_SIZE} guests.")
        diet = clean_diet(data.get("diet"))
        server_name = clean_str(data.get("server_name"), "server_name", required=False, max_len=40)
        if open_session(number):
            raise ApiError(f"Table {number} is already occupied.", 409)
        db = get_db()
        cur = db.execute("INSERT INTO table_sessions (table_number, adults, kids, diet, server_name, opened_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)", (number, adults, kids, diet, server_name, now_iso()))
        # one unlimited thali per guest, priced for today (weekday / weekend / kids)
        if data.get("add_thalis", True):
            skus = {r["sku"]: r for r in db.execute("SELECT * FROM menu_items WHERE sku IS NOT NULL")}
            adult = skus["THALI_ADULT_WE" if is_weekend() else "THALI_ADULT_WD"]
            lines = [{"menu_item_id": r["id"], "name": r["name"], "unit_price": r["price"], "quantity": q}
                     for r, q in ((adult, adults), (skus["THALI_KID"], kids)) if q]
            add_table_items(cur.lastrowid, lines, "server", "" if diet == "Regular" else f"{diet} thali")
        db.commit()
        return jsonify(session_view(open_session(number))), 201

    @app.post("/api/staff/tables/<int:number>/items")
    @staff
    def staff_add_items(number):
        get_table(number)
        data = body()
        s = open_session(number)
        if s is None:
            raise ApiError(f"Table {number} is not seated.", 409)
        lines = load_items(data.get("items"), ("dinein", "takeout", "both"))
        add_table_items(s["id"], lines, "server", clean_str(data.get("note"), "note", required=False, max_len=200))
        get_db().commit()
        return jsonify(session_view(s)), 201

    @app.patch("/api/staff/table-items/<int:item_id>")
    @staff
    def staff_update_item(item_id):
        data = body()
        db = get_db()
        row = db.execute("SELECT ti.*, ts.status AS session_status FROM table_items ti"
                         " JOIN table_sessions ts ON ts.id = ti.session_id WHERE ti.id = ?", (item_id,)).fetchone()
        if row is None:
            raise ApiError("Item not found.", 404)
        if row["session_status"] != "open":
            raise ApiError("This bill is already closed.", 409)
        if "status" in data:
            if data["status"] not in ITEM_STATUSES:
                raise ApiError(f"'status' must be one of {ITEM_STATUSES}.")
            db.execute("UPDATE table_items SET status = ? WHERE id = ?", (data["status"], item_id))
        if "quantity" in data:
            qty = clean_int(data["quantity"], "quantity", 0, 50)
            if qty == 0:
                db.execute("DELETE FROM table_items WHERE id = ?", (item_id,))   # void the line
            else:
                db.execute("UPDATE table_items SET quantity = ? WHERE id = ?", (qty, item_id))
        db.commit()
        s = db.execute("SELECT * FROM table_sessions WHERE id = ?", (row["session_id"],)).fetchone()
        return jsonify(session_view(s))

    @app.post("/api/staff/tables/<int:number>/close")
    @staff
    def close_table(number):
        get_table(number)
        method = body().get("payment_method")
        if method not in PAYMENT_METHODS:
            raise ApiError(f"'payment_method' must be one of {PAYMENT_METHODS}.")
        s = open_session(number)
        if s is None:
            raise ApiError(f"Table {number} is not seated.", 409)
        view = session_view(s)
        if not view["items"]:
            raise ApiError("Bill has no items. Add items or void the table.")
        b = view["bill"]
        db = get_db()
        db.execute("UPDATE table_sessions SET status = 'paid', payment_method = ?, subtotal = ?, gratuity = ?, tax = ?,"
                   " total = ?, closed_at = ? WHERE id = ?",
                   (method, b["subtotal"], b["gratuity"], b["tax"], b["total"], now_iso(), s["id"]))
        db.commit()
        return jsonify(session_view(db.execute("SELECT * FROM table_sessions WHERE id = ?", (s["id"],)).fetchone()))

    @app.delete("/api/staff/tables/<int:number>")
    @staff
    def void_table(number):
        """Free a table seated by mistake; its open (unpaid) bill is discarded."""
        s = open_session(number)
        if s is None:
            raise ApiError(f"Table {number} is not seated.", 404)
        db = get_db()
        db.execute("DELETE FROM table_sessions WHERE id = ?", (s["id"],))
        db.commit()
        return "", 204

    @app.get("/api/staff/bills")
    @staff
    def closed_bills():
        day = request.args.get("date", date.today().isoformat())
        rows = get_db().execute("SELECT * FROM table_sessions WHERE status = 'paid' AND substr(closed_at, 1, 10) = ?"
                                " ORDER BY closed_at DESC", (day,)).fetchall()
        return jsonify(bills=[session_view(r) for r in rows])

    @app.get("/api/staff/orders")
    @staff
    def staff_orders():
        status = request.args.get("status")
        sql, args = "SELECT code FROM orders", []
        if status:
            sql += " WHERE status = ?"
            args.append(status)
        return jsonify(orders=[load_order(r[0]) for r in get_db().execute(sql + " ORDER BY id DESC LIMIT 200", args)])

    @app.patch("/api/staff/orders/<code>")
    @staff
    def staff_update_order(code):
        status = body().get("status")
        if status not in ORDER_STATUSES:
            raise ApiError(f"'status' must be one of {ORDER_STATUSES}.")
        db = get_db()
        if db.execute("UPDATE orders SET status = ?, updated_at = ? WHERE code = ?",
                      (status, now_iso(), code.upper())).rowcount == 0:
            raise ApiError("Order not found.", 404)
        db.commit()
        return jsonify(load_order(code.upper()))

    @app.get("/api/staff/reservations")
    @staff
    def staff_reservations():
        day = request.args.get("from", date.today().isoformat())
        rows = get_db().execute("SELECT code, customer_name, phone, res_date, res_time, party_size, diet, notes"
                                " FROM reservations WHERE res_date >= ? ORDER BY res_date, res_time", (day,))
        return jsonify(reservations=[as_dict(r) for r in rows])

    # ================================================================ admin-only API
    @app.delete("/api/admin/reservations/<code>")
    @admin_only
    def cancel_reservation(code):
        db = get_db()
        if db.execute("DELETE FROM reservations WHERE code = ?", (code.upper(),)).rowcount == 0:
            raise ApiError("Reservation not found.", 404)
        db.commit()
        return "", 204

    @app.get("/api/admin/stats")
    @admin_only
    def admin_stats():
        db, today = get_db(), date.today().isoformat()
        to = db.execute("SELECT COUNT(*), COALESCE(SUM(total), 0), COALESCE(SUM(tax), 0) FROM orders"
                        " WHERE substr(created_at, 1, 10) = ? AND status != 'Cancelled'", (today,)).fetchone()
        di = db.execute("SELECT COUNT(*), COALESCE(SUM(total), 0), COALESCE(SUM(tax), 0),"
                        " COALESCE(SUM(gratuity), 0), COALESCE(SUM(adults + kids), 0) FROM table_sessions"
                        " WHERE status = 'paid' AND substr(closed_at, 1, 10) = ?", (today,)).fetchone()
        top = db.execute(
            "SELECT name, SUM(q) AS qty FROM ("
            " SELECT oi.name, oi.quantity AS q FROM order_items oi JOIN orders o ON o.id = oi.order_id"
            "  WHERE o.status != 'Cancelled' AND substr(o.created_at, 1, 10) = ?"
            " UNION ALL SELECT ti.name, ti.quantity FROM table_items ti JOIN table_sessions s ON s.id = ti.session_id"
            "  WHERE substr(s.opened_at, 1, 10) = ?) GROUP BY name ORDER BY qty DESC LIMIT 5", (today, today))
        by_method = db.execute("SELECT payment_method, COUNT(*), SUM(total) FROM table_sessions WHERE status = 'paid'"
                               " AND substr(closed_at, 1, 10) = ? GROUP BY payment_method", (today,)).fetchall()
        return jsonify(
            takeout={"orders": to[0], "revenue": money(to[1]), "tax": money(to[2])},
            dinein={"bills": di[0], "revenue": money(di[1]), "tax": money(di[2]), "gratuity": money(di[3]),
                    "guests_served": di[4]},
            total_revenue=money(to[1] + di[1]), total_tax=money(to[2] + di[2]),
            open_orders=db.execute("SELECT COUNT(*) FROM orders WHERE status NOT IN ('Completed', 'Cancelled')"
                                   ).fetchone()[0],
            upcoming_reservations=db.execute("SELECT COUNT(*) FROM reservations WHERE res_date >= ?",
                                             (today,)).fetchone()[0],
            payments=[{"method": r[0], "bills": r[1], "total": money(r[2])} for r in by_method],
            top_items=[as_dict(r) for r in top])

    @app.get("/api/admin/menu")
    @admin_only
    def admin_menu():
        return jsonify(items=[as_dict(r) for r in get_db().execute("SELECT * FROM menu_items ORDER BY id")])

    @app.patch("/api/admin/menu/<int:item_id>")
    @admin_only
    def admin_update_menu(item_id):
        data = body()
        sets, args = [], []
        if "price" in data:
            p = data["price"]
            if not isinstance(p, (int, float)) or isinstance(p, bool) or not 0 <= p <= 1000:
                raise ApiError("'price' must be a number from 0 to 1000.")
            sets.append("price = ?")
            args.append(money(float(p)))
        if "available" in data:
            if not isinstance(data["available"], bool):
                raise ApiError("'available' must be true or false.")
            sets.append("available = ?")
            args.append(int(data["available"]))
        if not sets:
            raise ApiError("Send 'price' and/or 'available'.")
        db = get_db()
        if db.execute(f"UPDATE menu_items SET {', '.join(sets)} WHERE id = ?", args + [item_id]).rowcount == 0:
            raise ApiError("Menu item not found.", 404)
        db.commit()
        return jsonify(as_dict(db.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("FLASK_DEBUG") == "1")
