from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

EXCEL_EPOCH = datetime(1899, 12, 30)


def _to_iso_date(val: Any, fallback: str = "") -> str:
    if val is None or val == "":
        return fallback
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, (int, float)):
        try:
            return (EXCEL_EPOCH + timedelta(days=float(val))).date().isoformat()
        except Exception:
            return fallback
    text = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return (EXCEL_EPOCH + timedelta(days=float(text))).date().isoformat()
    except Exception:
        return fallback


def _to_float(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = str(val).replace(",", "").replace("₹", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    return " ".join(str(val).split())


def parse_profit_sheet_xlsx(file_bytes: bytes) -> dict[str, list[dict[str, Any]]]:
    wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb["Crop Profit Tracker"] if "Crop Profit Tracker" in wb.sheetnames else wb.active

    header_row_idx = None
    col_map: dict[str, int] = {}
    for row_idx in range(1, min(ws.max_row + 1, 25)):
        row_vals = {
            c: _clean_text(ws.cell(row=row_idx, column=c).value).lower()
            for c in range(1, ws.max_column + 1)
        }
        if any("crop" in v for v in row_vals.values()) and any(
            "quantity" in v for v in row_vals.values()
        ):
            header_row_idx = row_idx
            for c, txt in row_vals.items():
                if "date" in txt:
                    col_map["date"] = c
                elif "crop" in txt:
                    col_map["crop_name"] = c
                elif txt == "unit":
                    col_map["unit"] = c
                elif "quantity" in txt:
                    col_map["quantity_sold"] = c
                elif "selling price" in txt or "price" in txt:
                    col_map["price_per_unit"] = c
                elif "labor" in txt:
                    col_map["labor_charge"] = c
                elif "vehicle" in txt or "other expense" in txt:
                    col_map["vehicle_other_expenses"] = c
                elif "notes" in txt:
                    col_map["notes"] = c
            break

    if header_row_idx is None:
        raise ValueError("Could not find crop sales headers in Profit Sheet workbook.")

    sales: list[dict[str, Any]] = []
    total_labor = 0.0
    total_vehicle = 0.0

    for r in range(header_row_idx + 1, ws.max_row + 1):
        crop = _clean_text(ws.cell(row=r, column=col_map.get("crop_name", 2)).value)
        if not crop:
            continue
        if crop.upper().startswith("TOTAL") or crop.upper().startswith("OVERALL HARVEST"):
            break
        unit = _clean_text(ws.cell(row=r, column=col_map.get("unit", 3)).value) or "Bundle"
        qty = _to_float(ws.cell(row=r, column=col_map.get("quantity_sold", 4)).value)
        price = _to_float(ws.cell(row=r, column=col_map.get("price_per_unit", 5)).value)
        if "labor_charge" in col_map:
            total_labor += _to_float(ws.cell(row=r, column=col_map["labor_charge"]).value)
        if "vehicle_other_expenses" in col_map:
            total_vehicle += _to_float(
                ws.cell(row=r, column=col_map["vehicle_other_expenses"]).value
            )
        sale_date = (
            _to_iso_date(ws.cell(row=r, column=col_map["date"]).value)
            if "date" in col_map
            else ""
        )
        notes = (
            _clean_text(ws.cell(row=r, column=col_map["notes"]).value)
            if "notes" in col_map
            else ""
        )
        total_sales = round(qty * price, 2)
        sales.append(
            {
                "sale_date": sale_date,
                "crop_name": crop,
                "unit": unit,
                "quantity_sold": qty,
                "price_per_unit": price,
                "total_sales": total_sales,
                "notes": notes,
            }
        )

    harvest_expenses: list[dict[str, Any]] = []
    if total_labor > 0:
        harvest_expenses.append(
            {
                "expense_date": "",
                "expense_type": "Labor Charge",
                "description": "Overall Harvest Labor",
                "amount": round(total_labor, 2),
                "notes": "Overall harvest labor across all crops",
            }
        )
    if total_vehicle > 0:
        harvest_expenses.append(
            {
                "expense_date": "",
                "expense_type": "Vehicle & Other Expenses",
                "description": "Overall Vehicle & Other Harvest Expenses",
                "amount": round(total_vehicle, 2),
                "notes": "Overall transport & other harvest expenses",
            }
        )

    # Also support re-importing our exported "Overall Harvest Labor & Other Expenses" section
    for row_idx in range(header_row_idx + 1, ws.max_row + 1):
        row_vals = {
            c: _clean_text(ws.cell(row=row_idx, column=c).value).lower()
            for c in range(1, ws.max_column + 1)
        }
        if any("expense type" in v for v in row_vals.values()) and any(
            "amount" in v for v in row_vals.values()
        ):
            he_cols = {}
            for c, txt in row_vals.items():
                if "date" in txt:
                    he_cols["date"] = c
                elif "expense type" in txt:
                    he_cols["expense_type"] = c
                elif "description" in txt:
                    he_cols["description"] = c
                elif "amount" in txt:
                    he_cols["amount"] = c
                elif "notes" in txt:
                    he_cols["notes"] = c
            for r in range(row_idx + 1, ws.max_row + 1):
                etype = _clean_text(ws.cell(row=r, column=he_cols.get("expense_type", 2)).value)
                if not etype or etype.upper().startswith("TOTAL"):
                    break
                amt = _to_float(ws.cell(row=r, column=he_cols.get("amount", 4)).value)
                if amt <= 0:
                    continue
                harvest_expenses.append(
                    {
                        "expense_date": _to_iso_date(ws.cell(row=r, column=he_cols["date"]).value)
                        if "date" in he_cols
                        else "",
                        "expense_type": etype,
                        "description": _clean_text(
                            ws.cell(row=r, column=he_cols.get("description", 3)).value
                        )
                        or etype,
                        "amount": round(amt, 2),
                        "notes": _clean_text(ws.cell(row=r, column=he_cols["notes"]).value)
                        if "notes" in he_cols
                        else "",
                    }
                )
            break

    return {"sales": sales, "harvest_expenses": harvest_expenses}


def export_profit_sheet_xlsx(summary: dict[str, Any]) -> bytes:
    wb = Workbook()
    header_fill = PatternFill(start_color="1B4332", end_color="1B4332", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    title_font = Font(size=14, bold=True, color="1B4332")

    ws_prof = wb.active
    ws_prof.title = "Crop Profit Tracker"
    o1 = summary["settings"]["owner1_name"]
    o2 = summary["settings"]["owner2_name"]
    cycle_name = (summary.get("active_cycle") or {}).get("name", "Cycle 1")

    ws_prof["A1"] = f"{summary['settings']['farm_name']} ({cycle_name}) — Crop Harvest Sales & 50/50 Profit Split"
    ws_prof["A1"].font = title_font

    prof_headers = [
        "Date",
        "Crop/Seed Name",
        "Unit",
        "Quantity Sold",
        "Selling Price/Unit",
        "Total Sales",
        "Notes",
    ]
    for c_idx, h in enumerate(prof_headers, start=1):
        cell = ws_prof.cell(row=3, column=c_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    sales_start = 4
    for offset, sale in enumerate(summary["harvest_sales"]):
        r_idx = sales_start + offset
        ws_prof.cell(row=r_idx, column=1, value=sale["sale_date"])
        ws_prof.cell(row=r_idx, column=2, value=sale["crop_name"])
        ws_prof.cell(row=r_idx, column=3, value=sale["unit"])
        ws_prof.cell(row=r_idx, column=4, value=sale["quantity_sold"])
        ws_prof.cell(row=r_idx, column=5, value=sale["price_per_unit"])
        ws_prof.cell(row=r_idx, column=6, value=f"=D{r_idx}*E{r_idx}")
        ws_prof.cell(row=r_idx, column=7, value=sale["notes"])

    sales_end = sales_start + max(len(summary["harvest_sales"]) - 1, 0)
    total_sales_row = sales_end + 1
    ws_prof.cell(row=total_sales_row, column=2, value="TOTAL SALES").font = Font(bold=True)
    if summary["harvest_sales"]:
        ws_prof.cell(row=total_sales_row, column=4, value=f"=SUM(D{sales_start}:D{sales_end})").font = Font(bold=True)
        ws_prof.cell(row=total_sales_row, column=6, value=f"=SUM(F{sales_start}:F{sales_end})").font = Font(bold=True)
    else:
        ws_prof.cell(row=total_sales_row, column=6, value=0).font = Font(bold=True)

    # Overall Harvest Labor & Other Expenses section
    he_title_row = total_sales_row + 2
    ws_prof.cell(row=he_title_row, column=1, value="Overall Harvest Labor & Other Expenses").font = title_font
    he_hdr_row = he_title_row + 1
    he_headers = ["Date", "Expense Type", "Description", "Amount", "Notes"]
    for c_idx, h in enumerate(he_headers, start=1):
        cell = ws_prof.cell(row=he_hdr_row, column=c_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    he_start = he_hdr_row + 1
    for offset, he in enumerate(summary["harvest_expenses"]):
        r_idx = he_start + offset
        ws_prof.cell(row=r_idx, column=1, value=he["expense_date"])
        ws_prof.cell(row=r_idx, column=2, value=he["expense_type"])
        ws_prof.cell(row=r_idx, column=3, value=he["description"])
        ws_prof.cell(row=r_idx, column=4, value=he["amount"])
        ws_prof.cell(row=r_idx, column=5, value=he["notes"])

    he_end = he_start + max(len(summary["harvest_expenses"]) - 1, 0)
    total_he_row = he_end + 1
    ws_prof.cell(row=total_he_row, column=2, value="TOTAL HARVEST COST").font = Font(bold=True)
    if summary["harvest_expenses"]:
        ws_prof.cell(row=total_he_row, column=4, value=f"=SUM(D{he_start}:D{he_end})").font = Font(bold=True)
    else:
        ws_prof.cell(row=total_he_row, column=4, value=0).font = Font(bold=True)

    net_row = total_he_row + 2
    ws_prof.cell(row=net_row, column=2, value="TOTAL NET PROFIT (Sales - Harvest Cost)").font = Font(bold=True)
    ws_prof.cell(row=net_row, column=4, value=f"=F{total_sales_row}-D{total_he_row}").font = Font(bold=True)
    ws_prof.cell(row=net_row + 1, column=2, value=f"{o1} / {o2} Share (50% Each)").font = Font(bold=True)
    ws_prof.cell(row=net_row + 1, column=4, value=f"=D{net_row}/2").font = Font(bold=True)

    for col_letter, w in zip("ABCDEFG", [14, 28, 34, 16, 18, 16, 28]):
        ws_prof.column_dimensions[col_letter].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
