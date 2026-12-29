"""
SolarSaathi AI - Function tools
All rates come from data/company_policy.json and data/products.json
(the same values as the Pricing and Sizing Policy PDF in the knowledge base).

Quick test:  python functions.py
"""

import json
import math
import os
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output" / "quotations"
os.makedirs(OUTPUT_DIR, exist_ok=True)

POLICY = json.loads((DATA_DIR / "company_policy.json").read_text())
PRODUCTS = json.loads((DATA_DIR / "products.json").read_text())

# Typical appliance power (watts) used for load estimation
APPLIANCE_WATTS = {
    "fan": 80,
    "led light": 15,
    "tube light": 40,
    "1 ton ac": 1100,
    "1.5 ton ac": 1500,
    "2 ton ac": 2000,
    "fridge": 150,
    "deep freezer": 200,
    "tv": 100,
    "laptop": 60,
    "desktop computer": 200,
    "washing machine": 500,
    "iron": 1000,
    "water pump": 750,
    "microwave": 1200,
    "water dispenser": 500,
}

INVERTER_SIZES = [6, 10, 15]  # kW sizes available in the catalog


def _product(name: str) -> dict:
    return next(p for p in PRODUCTS if p["name"] == name)


def _round_up_half(x: float) -> float:
    return math.ceil(x * 2) / 2


# =====================================================
# 1. ESTIMATE LOAD (when the customer has no bill)
# =====================================================


def estimate_load(appliances: list) -> str:
    """
    Estimate monthly electricity units from a list of appliances.
    appliances: [{"name": "fan", "quantity": 5, "hours_per_day": 12}, ...]
    """

    rows = []
    unknown = []
    total_units = 0.0

    for item in appliances:
        name = item["name"].strip().lower()
        watts = APPLIANCE_WATTS.get(name)
        if watts is None:
            unknown.append(item["name"])
            continue
        units = watts * item["quantity"] * item["hours_per_day"] * 30 / 1000
        total_units += units
        rows.append(
            {
                "appliance": name,
                "quantity": item["quantity"],
                "hours_per_day": item["hours_per_day"],
                "watts_each": watts,
                "monthly_units": round(units, 1),
            }
        )

    result = {
        "appliances": rows,
        "estimated_monthly_units": round(total_units),
        "unknown_appliances": unknown,
        "known_appliance_names": list(APPLIANCE_WATTS.keys()) if unknown else [],
    }
    return json.dumps(result)


# =====================================================
# 2. CALCULATE SOLAR SYSTEM (size + cost + saving + payback)
# =====================================================


def calculate_solar_system(
    monthly_units: float, sun_hours: float, system_type: str
) -> str:
    """
    Size a solar system and calculate its full cost, monthly saving and payback.
    system_type: "on-grid", "hybrid" or "off-grid"
    sun_hours: peak sun hours of the customer's city (from the MCP sun-hours tool)
    """

    system_type = system_type.lower()
    if system_type not in ("on-grid", "hybrid", "off-grid"):
        return json.dumps({"error": "system_type must be on-grid, hybrid or off-grid"})

    # --- Size (Pricing Policy, Section 1) ---
    raw_kw = monthly_units / (sun_hours * 30 * POLICY["loss_factor"])
    system_kw = max(POLICY["min_system_kw"], _round_up_half(raw_kw))
    notes = []
    if system_kw > POLICY["max_home_system_kw"]:
        notes.append(
            f"Required size {system_kw} kW is above the {POLICY['max_home_system_kw']} kW home limit; "
            "a commercial site survey is needed. Quotation is capped at 15 kW."
        )
        system_kw = POLICY["max_home_system_kw"]

    panels = math.ceil(system_kw * 1000 / POLICY["panel_watt"])
    panel = _product("SunMax 585W")

    # --- Inverter (Pricing Policy, Section 2) ---
    inv_kw = next(s for s in INVERTER_SIZES if system_kw <= s)
    inv_name = (
        f"GridLink {inv_kw}kW"
        if system_type == "on-grid"
        else f"VoltMax {inv_kw}kW Hybrid"
    )
    inverter = _product(inv_name)
    if not inverter["in_stock"]:
        notes.append(f"{inv_name} is currently out of stock.")

    # --- Battery ---
    battery_cost = 0
    battery_text = "None"
    if system_type in ("hybrid", "off-grid"):
        kwh_needed = POLICY["battery_kwh_per_6kw"][system_type] * math.ceil(
            system_kw / 6
        )
        packs_10 = kwh_needed // 10
        packs_5 = math.ceil((kwh_needed - packs_10 * 10) / 5)
        battery_cost = (
            packs_10 * _product("PowerCell 10kWh")["price"]
            + packs_5 * _product("PowerCell 5kWh")["price"]
        )
        packs = []
        if packs_10:
            packs.append(f"{packs_10} x PowerCell 10kWh")
        if packs_5:
            packs.append(f"{packs_5} x PowerCell 5kWh")
        battery_text = f"{kwh_needed} kWh ({', '.join(packs)})"

    # --- Cost (Pricing Policy, Section 3) ---
    panel_cost = panels * panel["price"]
    structure_cost = system_kw * POLICY["structure_wiring_per_kw"]
    installation_cost = system_kw * POLICY["installation_per_kw"]
    net_metering_fee = POLICY["net_metering_fee"] if system_type != "off-grid" else 0
    subtotal = (
        panel_cost
        + inverter["price"]
        + battery_cost
        + structure_cost
        + installation_cost
        + net_metering_fee
    )

    discount = subtotal * POLICY["discount_10kw_plus"] if system_kw >= 10 else 0
    total_cost = subtotal - discount

    # --- Saving and payback (Pricing Policy, Section 4) ---
    monthly_saving = (
        monthly_units * POLICY["solar_coverage"] * POLICY["tariff_per_unit"]
    )
    payback_years = total_cost / (monthly_saving * 12)

    if system_type != "off-grid" and system_kw < 5:
        notes.append(
            "Net-metering needs a system of 5 kW or more (Net-Metering Guide, Section 2)."
        )
    if system_type != "off-grid":
        notes.append("Net-metering needs a 3-phase meter.")

    result = {
        "system_type": system_type,
        "monthly_units": monthly_units,
        "sun_hours": sun_hours,
        "calculated_kw": round(raw_kw, 2),
        "system_kw": system_kw,
        "panels": f"{panels} x SunMax 585W",
        "inverter": inv_name,
        "battery": battery_text,
        "roof_area_sqft": round(system_kw * 65),
        "cost_breakdown": {
            "panels": panel_cost,
            "inverter": inverter["price"],
            "battery": battery_cost,
            "structure_and_wiring": structure_cost,
            "installation": installation_cost,
            "net_metering": net_metering_fee,
            "discount": -round(discount),
        },
        "total_cost": round(total_cost),
        "monthly_saving": round(monthly_saving),
        "payback_years": round(payback_years, 1),
        "notes": notes,
        "currency": "PKR",
    }
    return json.dumps(result)


# =====================================================
# 3. COMPARE SYSTEM TYPES
# =====================================================


def compare_system_types(monthly_units: float, sun_hours: float) -> str:
    """
    Compare on-grid, hybrid and off-grid systems for the same customer.
    """

    comparison = []
    for t in ("on-grid", "hybrid", "off-grid"):
        r = json.loads(calculate_solar_system(monthly_units, sun_hours, t))
        comparison.append(
            {
                "system_type": t,
                "system_kw": r["system_kw"],
                "battery": r["battery"],
                "total_cost": r["total_cost"],
                "monthly_saving": r["monthly_saving"],
                "payback_years": r["payback_years"],
                "works_in_load_shedding": t != "on-grid",
                "net_metering": t != "off-grid",
            }
        )

    return json.dumps(
        {
            "monthly_units": monthly_units,
            "comparison": comparison,
            "guide": "On-grid: lowest cost, no backup. Hybrid: backup in load-shedding + net-metering (best for most homes). Off-grid: only where there is no grid.",
            "currency": "PKR",
        }
    )


# =====================================================
# 4. CALCULATE FINANCING (installments)
# =====================================================


def calculate_financing(total_cost: float, months: int) -> str:
    """
    Installment plan: 30% down payment, rest over 12/24/36 months
    with 15% flat markup per year (Installation & FAQs, Section 2).
    """

    if months not in POLICY["installment_months"]:
        return json.dumps(
            {"error": f"months must be one of {POLICY['installment_months']}"}
        )

    down_payment = total_cost * POLICY["installment_down_payment"]
    financed = total_cost - down_payment
    markup = financed * POLICY["installment_markup_per_year"] * (months / 12)
    total_payable = financed + markup
    monthly_installment = total_payable / months

    return json.dumps(
        {
            "total_cost": round(total_cost),
            "down_payment": round(down_payment),
            "financed_amount": round(financed),
            "months": months,
            "markup": round(markup),
            "monthly_installment": round(monthly_installment),
            "total_paid_with_markup": round(down_payment + total_payable),
            "currency": "PKR",
        }
    )


# =====================================================
# 5. GENERATE QUOTATION PDF
# =====================================================


def generate_quotation_pdf(
    customer_name: str,
    city: str,
    monthly_units: float,
    sun_hours: float,
    system_type: str,
    installment_months: int,
) -> str:
    """
    Create a PDF quotation. installment_months: 0 for full payment, or 12/24/36.
    """

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    s = json.loads(calculate_solar_system(monthly_units, sun_hours, system_type))
    if "error" in s:
        return json.dumps(s)

    quotation_no = "SS-" + datetime.now().strftime("%Y%m%d%H%M%S")
    safe_name = (
        "".join(c for c in customer_name if c.isalnum() or c == " ")
        .strip()
        .replace(" ", "_")
    )
    filename = OUTPUT_DIR / f"{quotation_no}_{safe_name}.pdf"

    styles = getSampleStyleSheet()
    story = [
        Paragraph("SolarSaathi Energy (Fictional) - Solar Quotation", styles["Title"]),
        Paragraph(
            f"Quotation No: {quotation_no} &nbsp;&nbsp; Date: {datetime.now():%d %b %Y} &nbsp;&nbsp; Valid for 15 days",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph(
            f"<b>Customer:</b> {customer_name} &nbsp;&nbsp; <b>City:</b> {city}",
            styles["Normal"],
        ),
        Paragraph(
            f"<b>Average monthly units:</b> {monthly_units:g} &nbsp;&nbsp; <b>Sun hours:</b> {sun_hours:g}",
            styles["Normal"],
        ),
        Spacer(1, 10),
        Paragraph("System", styles["Heading2"]),
    ]

    def table(rows):
        t = Table(rows, colWidths=[220, 230], hAlign="LEFT")
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#fdf0d5")),
                ]
            )
        )
        return t

    story.append(
        table(
            [
                ["Item", "Details"],
                ["System type", s["system_type"]],
                ["System size", f"{s['system_kw']} kW"],
                ["Panels", s["panels"]],
                ["Inverter", s["inverter"]],
                ["Battery", s["battery"]],
                ["Roof area needed", f"about {s['roof_area_sqft']} sq ft"],
            ]
        )
    )
    story += [Spacer(1, 10), Paragraph("Cost (PKR)", styles["Heading2"])]
    cb = s["cost_breakdown"]
    story.append(
        table(
            [
                ["Component", "Amount"],
                ["Panels", f"{cb['panels']:,.0f}"],
                ["Inverter", f"{cb['inverter']:,.0f}"],
                ["Battery", f"{cb['battery']:,.0f}"],
                ["Structure and wiring", f"{cb['structure_and_wiring']:,.0f}"],
                ["Installation", f"{cb['installation']:,.0f}"],
                ["Net-metering", f"{cb['net_metering']:,.0f}"],
                ["Discount", f"{cb['discount']:,.0f}"],
                ["TOTAL", f"{s['total_cost']:,.0f}"],
            ]
        )
    )
    story += [
        Spacer(1, 10),
        Paragraph(
            f"<b>Estimated monthly saving:</b> PKR {s['monthly_saving']:,} &nbsp;&nbsp; "
            f"<b>Payback:</b> about {s['payback_years']} years",
            styles["Normal"],
        ),
    ]

    financing = None
    if installment_months:
        financing = json.loads(calculate_financing(s["total_cost"], installment_months))
        if "error" not in financing:
            story += [Spacer(1, 10), Paragraph("Installment plan", styles["Heading2"])]
            story.append(
                table(
                    [
                        ["Item", "PKR"],
                        ["Down payment (30%)", f"{financing['down_payment']:,}"],
                        [
                            f"Monthly installment x {installment_months}",
                            f"{financing['monthly_installment']:,}",
                        ],
                        [
                            "Total paid with markup",
                            f"{financing['total_paid_with_markup']:,}",
                        ],
                    ]
                )
            )

    for n in s["notes"]:
        story.append(Paragraph(f"Note: {n}", styles["Normal"]))
    story += [
        Spacer(1, 12),
        Paragraph(
            "Final price is confirmed after the site survey. Sample quotation for a project demo.",
            styles["Italic"],
        ),
    ]

    SimpleDocTemplate(str(filename), pagesize=A4).build(story)

    return json.dumps(
        {
            "status": "success",
            "message": "Quotation PDF generated successfully.",
            "quotation_no": quotation_no,
            "file": str(filename),
            "pdf_url": f"{os.getenv('PUBLIC_URL', 'http://localhost:8000').rstrip('/')}/quotations/{filename.name}",
            "system_kw": s["system_kw"],
            "system_type": s["system_type"],
            "total_cost": s["total_cost"],
            "monthly_installment": (
                financing["monthly_installment"]
                if financing and "error" not in financing
                else None
            ),
        }
    )


# =====================================================
# 6. READ ELECTRICITY BILL (Content Understanding)
# =====================================================

import re


def _parse_units_table(markdown: str) -> list:
    """Find the month/units table in the Content Understanding markdown
    (HTML <table> or markdown | table |) and return [{"month":..., "units":...}]."""

    rows = []
    # HTML tables
    for table in re.findall(r"<table>(.*?)</table>", markdown, flags=re.S | re.I):
        cells = [
            re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)
            for tr in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S | re.I)
        ]
        rows += _rows_from_cells(cells)
    # Markdown pipe tables
    pipe = [
        [c.strip() for c in line.strip().strip("|").split("|")]
        for line in markdown.splitlines()
        if line.strip().startswith("|") and "---" not in line
    ]
    if not rows and pipe:
        rows = _rows_from_cells(pipe)
    return rows


def _rows_from_cells(cells: list) -> list:
    if not cells:
        return []
    header = [re.sub(r"<[^>]+>", "", h).strip().lower() for h in cells[0]]
    if not any("unit" in h for h in header) or not any("month" in h for h in header):
        return []
    mi = next(i for i, h in enumerate(header) if "month" in h)
    ui = next(i for i, h in enumerate(header) if "unit" in h)
    out = []
    for r in cells[1:]:
        if len(r) <= max(mi, ui):
            continue
        units = re.sub(r"[^0-9]", "", re.sub(r"<[^>]+>", "", r[ui]))
        if units:
            # Keep only "Mon-YY" (removes watermark text such as "May-26SAM")
            month_text = re.sub(r"<[^>]+>", "", r[mi])
            m = re.search(r"[A-Za-z]{3}-\d{2}", month_text)
            out.append(
                {"month": m.group(0) if m else month_text.strip(), "units": int(units)}
            )
    return out


def read_electricity_bill(file_path: str) -> str:
    """
    Read an electricity bill image/PDF with Azure Content Understanding (prebuilt-layout)
    and return the 12-month units history and the average monthly units.
    """

    from azure.ai.contentunderstanding import ContentUnderstandingClient
    from azure.ai.contentunderstanding.models import AnalysisInput
    from azure.core.credentials import AzureKeyCredential
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
    path = Path(file_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.exists():
        return json.dumps(
            {"status": "error", "message": f"File not found: {file_path}"}
        )

    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".pdf": "application/pdf",
    }.get(path.suffix.lower(), "application/octet-stream")

    client = ContentUnderstandingClient(
        endpoint=os.getenv("CONTENT_UNDERSTANDING_ENDPOINT"),
        credential=AzureKeyCredential(os.getenv("CONTENT_UNDERSTANDING_KEY")),
        api_version="2026-06-01-preview",
    )
    try:
        poller = client.begin_analyze(
            analyzer_id="prebuilt-layout",
            inputs=[
                AnalysisInput(data=path.read_bytes(), mime_type=mime, name=path.name)
            ],
        )
        result = poller.result().as_dict()
    except Exception as ex:
        return json.dumps(
            {"status": "error", "message": f"Content Understanding error: {ex}"}
        )
    finally:
        client.close()

    markdown = "\n".join(c.get("markdown", "") for c in result.get("contents", []))
    history = _parse_units_table(markdown)

    response = {
        "status": "success" if history else "partial",
        "file": path.name,
        "units_history": history,
        "bill_text": markdown[
            :1500
        ],  # agent reads name, address, phase, reference from this
    }
    if history:
        units = [h["units"] for h in history]
        response.update(
            {
                "months_found": len(units),
                "average_monthly_units": round(sum(units) / len(units)),
                "highest_month": max(history, key=lambda h: h["units"]),
                "lowest_month": min(history, key=lambda h: h["units"]),
            }
        )
    else:
        response["message"] = (
            "Units table not found. Read the units from bill_text or ask the customer."
        )
    return json.dumps(response)
