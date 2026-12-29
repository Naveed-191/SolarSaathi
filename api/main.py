"""
SolarSaathi AI - FastAPI + PostgreSQL
The agent calls these endpoints through the Foundry OpenAPI tool (via ngrok).

Run:   uvicorn main:app --port 8000 --reload
Docs:  http://localhost:8000/docs
Spec for Foundry:  http://localhost:8000/openapi-foundry.json
MCP server:        https://<ngrok-url>/solar-mcp/mcp   (solar_data, added in agent.py with MCPTool)
"""

import contextlib
from pathlib import Path
import os
from datetime import date

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))  # project root .env

DATABASE_URL = os.getenv("DATABASE_URL")
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000")

from mcp_tools import solar_mcp              # MCP server solar_data (sun hours + weather)


@contextlib.asynccontextmanager
async def lifespan(app):
    async with contextlib.AsyncExitStack() as stack:
        for server in (solar_mcp,):
            await stack.enter_async_context(server.session_manager.run())
        yield


app = FastAPI(
    lifespan=lifespan,
    title="SolarSaathi API",
    version="1.0.0",
    description="Customers, products, quotations and site-survey bookings for SolarSaathi Energy.",
)


def db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)


def run(sql, params=(), one=False, commit=False):
    with db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
        if commit:
            conn.commit()
    return (rows[0] if rows else None) if one else rows


# ---------- Request models ----------

class CustomerIn(BaseModel):
    name: str = Field(..., description="Customer full name")
    phone: str = Field(..., description="Mobile number, e.g. 03001234567")
    city: str = Field(..., description="Customer city")


class QuotationIn(BaseModel):
    quotation_no: str = Field(..., description="Quotation number returned by generate_quotation_pdf, e.g. SS-20270105103000")
    phone: str = Field(..., description="Customer phone number")
    monthly_units: int
    system_kw: float
    system_type: str = Field(..., description="on-grid, hybrid or off-grid")
    total_cost: float
    monthly_saving: float
    payback_years: float
    installment_months: int = Field(0, description="0 for full payment, or 12/24/36")
    pdf_file: str = Field("", description="Path of the quotation PDF")


class BookingIn(BaseModel):
    phone: str = Field(..., description="Customer phone number")
    slot_id: int = Field(..., description="Slot id from get_available_slots")
    address: str = Field(..., description="Full site address for the survey")


# ---------- Endpoints ----------

@app.post("/customers", operation_id="save_customer",
          summary="Save a new customer, or return the existing customer with the same phone number.")
def save_customer(c: CustomerIn):
    existing = run("SELECT * FROM customers WHERE phone=%s", (c.phone,), one=True)
    if existing:
        return {"status": "exists", "customer": existing}
    row = run("INSERT INTO customers (name, phone, city) VALUES (%s,%s,%s) RETURNING *",
              (c.name, c.phone, c.city), one=True, commit=True)
    return {"status": "created", "customer": row}


@app.get("/customers/{phone}", operation_id="get_customer_history",
         summary="Get a customer by phone number with their previous quotations and bookings.")
def get_customer_history(phone: str):
    cust = run("SELECT * FROM customers WHERE phone=%s", (phone,), one=True)
    if not cust:
        return {"status": "not_found", "message": "No customer with this phone number."}
    quotes = run("SELECT quotation_no, system_kw, system_type, total_cost, created_at "
                 "FROM quotations WHERE customer_id=%s ORDER BY created_at DESC", (cust["id"],))
    books = run("SELECT b.id, s.slot_date, s.slot_time, b.address, b.status FROM bookings b "
                "JOIN survey_slots s ON s.id=b.slot_id WHERE b.customer_id=%s ORDER BY s.slot_date", (cust["id"],))
    return {"status": "found", "customer": cust, "quotations": quotes, "bookings": books}


@app.get("/products", operation_id="get_products",
         summary="Get the price list. category can be panel, inverter, battery, or all.")
def get_products(category: str = "all"):
    if category == "all":
        return run("SELECT name, category, type, capacity, price, in_stock FROM products ORDER BY category, price")
    return run("SELECT name, category, type, capacity, price, in_stock FROM products WHERE category=%s ORDER BY price",
               (category.lower(),))


@app.post("/quotations", operation_id="save_quotation",
          summary="Save a generated quotation for a customer (customer must be saved first).")
def save_quotation(q: QuotationIn):
    cust = run("SELECT id FROM customers WHERE phone=%s", (q.phone,), one=True)
    if not cust:
        raise HTTPException(404, "Customer not found. Call save_customer first.")
    row = run("""INSERT INTO quotations (quotation_no, customer_id, monthly_units, system_kw, system_type,
                 total_cost, monthly_saving, payback_years, installment_months, pdf_file)
                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, quotation_no, created_at""",
              (q.quotation_no, cust["id"], q.monthly_units, q.system_kw, q.system_type, q.total_cost,
               q.monthly_saving, q.payback_years, q.installment_months, q.pdf_file), one=True, commit=True)
    return {"status": "success", "quotation": row}


@app.get("/slots", operation_id="get_available_slots",
         summary="Get free site-survey slots. from_date format YYYY-MM-DD (default today). Returns up to 9 slots.")
def get_available_slots(from_date: str = ""):
    start = from_date or date.today().isoformat()
    return run("SELECT id AS slot_id, slot_date, slot_time FROM survey_slots "
               "WHERE is_booked=FALSE AND slot_date>=%s ORDER BY slot_date, slot_time LIMIT 9", (start,))


@app.post("/bookings", operation_id="book_site_survey",
          summary="Book a site survey for a customer in a free slot.")
def book_site_survey(b: BookingIn):
    cust = run("SELECT id, name FROM customers WHERE phone=%s", (b.phone,), one=True)
    if not cust:
        raise HTTPException(404, "Customer not found. Call save_customer first.")
    slot = run("UPDATE survey_slots SET is_booked=TRUE WHERE id=%s AND is_booked=FALSE RETURNING *",
               (b.slot_id,), one=True, commit=True)
    if not slot:
        raise HTTPException(409, "This slot is already booked or does not exist. Call get_available_slots again.")
    row = run("INSERT INTO bookings (customer_id, slot_id, address) VALUES (%s,%s,%s) RETURNING id",
              (cust["id"], b.slot_id, b.address), one=True, commit=True)
    return {"status": "booked", "booking_id": row["id"], "customer": cust["name"],
            "date": str(slot["slot_date"]), "time": str(slot["slot_time"]), "address": b.address}


# ---------- OpenAPI spec for the Foundry OpenAPI tool ----------

@app.get("/openapi-foundry.json", include_in_schema=False)
def openapi_for_foundry():
    """Same spec as /openapi.json, with the public ngrok URL in 'servers'."""
    spec = dict(app.openapi())
    spec["servers"] = [{"url": PUBLIC_URL}]
    return spec


# ---------- Supplier website (for Browser Automation) ----------
# A fictional supplier price page with NO API. Prices change a little every day,
# so the agent must open it in a browser to read today's market rate.

@app.get("/supplier", response_class=HTMLResponse, include_in_schema=False)
def supplier_price_page():
    import hashlib
    today = date.today()
    rows = run("SELECT category, name, capacity, price FROM products ORDER BY category, price")
    html_rows = ""
    for r in rows:
        seed = int(hashlib.md5(f"{r['name']}{today}".encode()).hexdigest(), 16)
        change = ((seed % 13) - 6) / 100          # between -6% and +6%
        market = round(float(r["price"]) * (1 + change) / 100) * 100
        arrow = "&#9650;" if change > 0 else ("&#9660;" if change < 0 else "&#8211;")
        html_rows += (f"<tr><td>{r['category'].title()}</td><td>{r['name']}</td><td>{r['capacity']}</td>"
                      f"<td class='p'>PKR {market:,}</td><td>{arrow} {change*100:+.0f}%</td></tr>")
    return f"""<!DOCTYPE html><html><head><title>Lahore Solar Market Rates</title>
<style>body{{font-family:Arial;margin:30px;background:#fafafa}}h1{{color:#b45309}}
table{{border-collapse:collapse;background:#fff}}td,th{{border:1px solid #ccc;padding:8px 14px}}
th{{background:#fde68a}}.p{{font-weight:bold}}</style></head><body>
<h1>Lahore Solar Market Rates (Fictional supplier)</h1>
<p>Wholesale market prices updated daily. <b>Last updated: {today:%d %B %Y}</b></p>
<table><tr><th>Category</th><th>Product</th><th>Capacity</th><th>Today's market price</th><th>Change vs list</th></tr>
{html_rows}</table>
<p style="color:#888">Sample website for a student project. Not real market data.</p></body></html>"""


# ---------- Quotation PDF download link (used in the Outlook email) ----------
QUOTATION_DIR = (Path(__file__).parent.parent / "output" / "quotations").resolve()


@app.get("/quotations/{filename}", include_in_schema=False)
def download_quotation(filename: str):
    path = (QUOTATION_DIR / filename).resolve()
    if path.parent != QUOTATION_DIR or path.suffix != ".pdf" or not path.exists():
        raise HTTPException(status_code=404, detail="Quotation not found")
    return FileResponse(path, media_type="application/pdf", filename=filename)


# ---------- MCP server solar_data (same app, same ngrok URL) ----------
app.mount("/solar-mcp", solar_mcp.streamable_http_app())

