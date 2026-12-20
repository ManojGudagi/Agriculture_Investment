from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.db import (
    HARVEST_EXPENSE_TYPES,
    _now_iso,
    authenticate_pin,
    compute_summary,
    ensure_db,
    get_conn,
    get_settings,
    hash_pin,
    init_db,
    resolve_cycle,
)
from app.excel_io import export_profit_sheet_xlsx, parse_profit_sheet_xlsx

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
COOKIE_NAME = "farm_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 14  # 14 days

app = FastAPI(title="Crop Harvest Profit Dashboard")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def _sign_session(secret: str, role: str, issued_at: int) -> str:
    payload = f"farm:{role}:{issued_at}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def _get_session_role(secret: str, token: str | None) -> str | None:
    if not token:
        return None
    parts = token.split(":")
    if len(parts) == 4 and parts[0] == "farm" and parts[1] in ("admin", "user"):
        role = parts[1]
        ts_str = parts[2]
        expected = _sign_session(secret, role, int(ts_str)) if ts_str.isdigit() else ""
    elif len(parts) == 3 and parts[0] == "farm-owner":
        role = "user"
        ts_str = parts[1]
        payload = f"farm-owner:{ts_str}"
        expected = f"{payload}:{hmac.new(secret.encode('utf-8'), payload.encode('utf-8'), hashlib.sha256).hexdigest()}"
    else:
        return None

    try:
        issued_at = int(ts_str)
    except ValueError:
        return None
    if time.time() - issued_at > SESSION_TTL_SECONDS:
        return None
    if not hmac.compare_digest(expected, token):
        return None
    return role


def require_auth(request: Request) -> str:
    ensure_db()
    token = request.cookies.get(COOKIE_NAME)
    with get_conn() as conn:
        secret = get_settings(conn)["session_secret"]
    role = _get_session_role(secret, token)
    if not role:
        raise HTTPException(status_code=401, detail="Authentication required")
    return role


class LoginPayload(BaseModel):
    pin: str = Field(..., min_length=1, max_length=64)


class HarvestSalePayload(BaseModel):
    cycle_id: int | None = None
    sale_date: str = ""
    crop_name: str = Field(..., min_length=1, max_length=200)
    unit: str = Field(default="Bundle", min_length=1, max_length=50)
    quantity_sold: float = Field(..., gt=0)
    price_per_unit: float = Field(..., ge=0)
    notes: str = ""


class HarvestExpensePayload(BaseModel):
    cycle_id: int | None = None
    expense_date: str = ""
    expense_type: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1, max_length=300)
    amount: float = Field(..., gt=0)
    notes: str = ""


class CyclePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    start_date: str = ""
    notes: str = ""


class SettingsPayload(BaseModel):
    farm_name: str = Field(..., min_length=1, max_length=120)
    plot_size: str = Field(..., min_length=1, max_length=60)
    owner1_name: str = Field(..., min_length=1, max_length=60)
    owner2_name: str = Field(..., min_length=1, max_length=60)
    new_pin: str | None = Field(default=None, min_length=4, max_length=32)


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/auth/status")
def auth_status(request: Request) -> dict:
    ensure_db()
    token = request.cookies.get(COOKIE_NAME)
    with get_conn() as conn:
        secret = get_settings(conn)["session_secret"]
        role = _get_session_role(secret, token)
    return {"authenticated": role is not None, "is_admin": role == "admin"}


@app.post("/api/auth/login")
def login(payload: LoginPayload, response: Response, request: Request) -> dict:
    ensure_db()
    with get_conn() as conn:
        role = authenticate_pin(conn, payload.pin)
        if not role:
            raise HTTPException(status_code=401, detail="Invalid PIN")
        secret = get_settings(conn)["session_secret"]

    token = _sign_session(secret, role, int(time.time()))
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=SESSION_TTL_SECONDS,
    )
    return {"authenticated": True, "is_admin": role == "admin"}


@app.post("/api/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME)
    return {"authenticated": False}


@app.get("/api/dashboard")
def get_dashboard(cycle_id: int | None = None, role: str = Depends(require_auth)) -> dict:
    with get_conn() as conn:
        summary = compute_summary(conn, cycle_id=cycle_id)
    summary["settings"]["is_admin"] = role == "admin"
    summary["settings"]["using_default_pin"] = (
        role == "admin" and summary["settings"]["using_default_pin"]
    )
    summary["meta"] = {
        "harvest_expense_types": HARVEST_EXPENSE_TYPES,
    }
    return summary


@app.post("/api/cycles", dependencies=[Depends(require_auth)])
def create_cycle(payload: CyclePayload) -> dict:
    with get_conn() as conn:
        new_id = conn.insert(
            """
            INSERT INTO harvest_cycles (name, start_date, notes, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.start_date.strip(),
                payload.notes.strip(),
                _now_iso(),
            ),
        )
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("active_cycle_id", str(new_id)),
        )
    return {"id": new_id, "status": "created"}


@app.put("/api/cycles/{cycle_id}", dependencies=[Depends(require_auth)])
def update_cycle(cycle_id: int, payload: CyclePayload) -> dict:
    with get_conn() as conn:
        rowcount = conn.execute(
            """
            UPDATE harvest_cycles
            SET name=?, start_date=?, notes=?
            WHERE id=?
            """,
            (
                payload.name.strip(),
                payload.start_date.strip(),
                payload.notes.strip(),
                cycle_id,
            ),
        )
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest cycle not found")
    return {"status": "updated"}


@app.delete("/api/cycles/{cycle_id}", dependencies=[Depends(require_auth)])
def delete_cycle(cycle_id: int) -> dict:
    with get_conn() as conn:
        total = conn.fetchone("SELECT COUNT(*) AS cnt FROM harvest_cycles")["cnt"]
        if total <= 1:
            raise HTTPException(status_code=400, detail="Cannot delete the only remaining harvest cycle")
        rowcount = conn.execute("DELETE FROM harvest_cycles WHERE id=?", (cycle_id,))
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest cycle not found")
        conn.execute("DELETE FROM harvest_sales WHERE cycle_id=?", (cycle_id,))
        conn.execute("DELETE FROM harvest_expenses WHERE cycle_id=?", (cycle_id,))
        fallback = conn.fetchone("SELECT id FROM harvest_cycles ORDER BY id DESC LIMIT 1")
        if fallback:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("active_cycle_id", str(fallback["id"])),
            )
    return {"status": "deleted"}


@app.post("/api/harvest-sales", dependencies=[Depends(require_auth)])
def create_harvest_sale(payload: HarvestSalePayload) -> dict:
    total_sales = round(payload.quantity_sold * payload.price_per_unit, 2)
    with get_conn() as conn:
        _, selected_cycle = resolve_cycle(conn, payload.cycle_id)
        new_id = conn.insert(
            """
            INSERT INTO harvest_sales (
                cycle_id, sale_date, crop_name, unit, quantity_sold, price_per_unit,
                total_sales, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(selected_cycle["id"]),
                payload.sale_date.strip(),
                payload.crop_name.strip(),
                payload.unit.strip(),
                payload.quantity_sold,
                payload.price_per_unit,
                total_sales,
                payload.notes.strip(),
                _now_iso(),
            ),
        )
    return {"id": new_id, "status": "created"}


@app.put("/api/harvest-sales/{sale_id}", dependencies=[Depends(require_auth)])
def update_harvest_sale(sale_id: int, payload: HarvestSalePayload) -> dict:
    total_sales = round(payload.quantity_sold * payload.price_per_unit, 2)
    with get_conn() as conn:
        rowcount = conn.execute(
            """
            UPDATE harvest_sales
            SET sale_date=?, crop_name=?, unit=?, quantity_sold=?, price_per_unit=?,
                total_sales=?, notes=?
            WHERE id=?
            """,
            (
                payload.sale_date.strip(),
                payload.crop_name.strip(),
                payload.unit.strip(),
                payload.quantity_sold,
                payload.price_per_unit,
                total_sales,
                payload.notes.strip(),
                sale_id,
            ),
        )
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest sale not found")
    return {"status": "updated"}


@app.delete("/api/harvest-sales/{sale_id}", dependencies=[Depends(require_auth)])
def delete_harvest_sale(sale_id: int) -> dict:
    with get_conn() as conn:
        rowcount = conn.execute("DELETE FROM harvest_sales WHERE id=?", (sale_id,))
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest sale not found")
    return {"status": "deleted"}


@app.post("/api/harvest-expenses", dependencies=[Depends(require_auth)])
def create_harvest_expense(payload: HarvestExpensePayload) -> dict:
    with get_conn() as conn:
        _, selected_cycle = resolve_cycle(conn, payload.cycle_id)
        new_id = conn.insert(
            """
            INSERT INTO harvest_expenses (
                cycle_id, expense_date, expense_type, description, amount, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(selected_cycle["id"]),
                payload.expense_date.strip(),
                payload.expense_type.strip(),
                payload.description.strip(),
                round(payload.amount, 2),
                payload.notes.strip(),
                _now_iso(),
            ),
        )
    return {"id": new_id, "status": "created"}


@app.put("/api/harvest-expenses/{expense_id}", dependencies=[Depends(require_auth)])
def update_harvest_expense(expense_id: int, payload: HarvestExpensePayload) -> dict:
    with get_conn() as conn:
        rowcount = conn.execute(
            """
            UPDATE harvest_expenses
            SET expense_date=?, expense_type=?, description=?, amount=?, notes=?
            WHERE id=?
            """,
            (
                payload.expense_date.strip(),
                payload.expense_type.strip(),
                payload.description.strip(),
                round(payload.amount, 2),
                payload.notes.strip(),
                expense_id,
            ),
        )
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest expense not found")
    return {"status": "updated"}


@app.delete("/api/harvest-expenses/{expense_id}", dependencies=[Depends(require_auth)])
def delete_harvest_expense(expense_id: int) -> dict:
    with get_conn() as conn:
        rowcount = conn.execute("DELETE FROM harvest_expenses WHERE id=?", (expense_id,))
        if rowcount == 0:
            raise HTTPException(status_code=404, detail="Harvest expense not found")
    return {"status": "deleted"}


@app.put("/api/settings")
def update_settings(payload: SettingsPayload, role: str = Depends(require_auth)) -> dict:
    if payload.new_pin and role != "admin":
        raise HTTPException(status_code=403, detail="Only admin can update the dashboard PIN")
    with get_conn() as conn:
        updates = {
            "farm_name": payload.farm_name.strip(),
            "plot_size": payload.plot_size.strip(),
            "owner1_name": payload.owner1_name.strip(),
            "owner2_name": payload.owner2_name.strip(),
        }
        if payload.new_pin and role == "admin":
            updates["pin_hash"] = hash_pin(payload.new_pin.strip())
        for k, v in updates.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, v),
            )
    return {"status": "updated"}


@app.post("/api/import-excel", dependencies=[Depends(require_auth)])
async def import_excel(
    mode: str = Form("append"),
    cycle_id: int | None = Form(None),
    file: UploadFile = File(...),
) -> dict:
    raw = await file.read()
    try:
        parsed_profit = parse_profit_sheet_xlsx(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sales = parsed_profit["sales"]
    harvest_expenses = parsed_profit["harvest_expenses"]

    with get_conn() as conn:
        _, selected_cycle = resolve_cycle(conn, cycle_id)
        target_cycle_id = int(selected_cycle["id"])
        if mode == "replace":
            conn.execute("DELETE FROM harvest_sales WHERE cycle_id = ?", (target_cycle_id,))
            conn.execute("DELETE FROM harvest_expenses WHERE cycle_id = ?", (target_cycle_id,))
        for row in sales:
            conn.insert(
                """
                INSERT INTO harvest_sales (
                    cycle_id, sale_date, crop_name, unit, quantity_sold, price_per_unit,
                    total_sales, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_cycle_id,
                    row["sale_date"],
                    row["crop_name"],
                    row["unit"],
                    row["quantity_sold"],
                    row["price_per_unit"],
                    row["total_sales"],
                    row["notes"],
                    _now_iso(),
                ),
            )
        for row in harvest_expenses:
            conn.insert(
                """
                INSERT INTO harvest_expenses (
                    cycle_id, expense_date, expense_type, description, amount, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    target_cycle_id,
                    row["expense_date"],
                    row["expense_type"],
                    row["description"],
                    row["amount"],
                    row["notes"],
                    _now_iso(),
                ),
            )

    return {
        "imported_count": len(sales) + len(harvest_expenses),
        "sales_count": len(sales),
        "harvest_expenses_count": len(harvest_expenses),
        "cycle_id": target_cycle_id,
        "mode": mode,
    }


@app.get("/api/export-excel", dependencies=[Depends(require_auth)])
def export_excel(cycle_id: int | None = None) -> Response:
    with get_conn() as conn:
        summary = compute_summary(conn, cycle_id=cycle_id)
    xlsx_bytes = export_profit_sheet_xlsx(summary)
    raw_name = (summary.get("active_cycle") or {}).get("name", "Profit_Sheet")
    safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in raw_name).strip("_") or "Cycle"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="Crop_Profit_{safe_name}.xlsx"'
        },
    )


@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
