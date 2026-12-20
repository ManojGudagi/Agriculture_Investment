from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import ssl
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "farm.db"


def _load_dotenv() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv()

HARVEST_EXPENSE_TYPES = [
    "Labor Charge",
    "Vehicle & Other Expenses",
    "Packaging & Supplies",
    "Market / Mandi Fee",
    "Other Harvest Expense",
]


def is_postgres() -> bool:
    if os.environ.get("USE_SQLITE", "").strip().lower() in ("1", "true", "yes"):
        return False
    return bool(os.environ.get("DATABASE_URL", "").strip())


def get_db_path() -> Path:
    return Path(os.environ.get("DATABASE_PATH", str(DEFAULT_DB_PATH)))


class DBConn:
    """Thin database adapter supporting both SQLite (local) and PostgreSQL (DATABASE_URL)."""

    def __init__(self, raw_conn: Any, dialect: str) -> None:
        self.raw = raw_conn
        self.dialect = dialect

    def _sql(self, sql: str) -> str:
        if self.dialect == "postgres":
            return sql.replace("?", "%s")
        return sql

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = self.raw.cursor()
        try:
            cur.execute(self._sql(sql), params)
            cols = [d[0] for d in (cur.description or [])]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        finally:
            cur.close()

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self.fetchall(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        cur = self.raw.cursor()
        try:
            cur.execute(self._sql(sql), params)
            return cur.rowcount if cur.rowcount is not None else 0
        finally:
            cur.close()

    def insert(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        cur = self.raw.cursor()
        try:
            if self.dialect == "postgres":
                cur.execute(self._sql(sql) + " RETURNING id", params)
                row = cur.fetchone()
                return int(row[0]) if row else 0
            cur.execute(self._sql(sql), params)
            return int(cur.lastrowid or 0)
        finally:
            cur.close()


def _open_postgres_conn() -> Any:
    import pg8000.dbapi

    raw_url = os.environ["DATABASE_URL"].strip()
    parsed = urlparse(raw_url)
    query = parse_qs(parsed.query)
    sslmode = (query.get("sslmode", [""])[0] or "").lower()
    host = parsed.hostname or "localhost"

    ssl_ctx = None
    if sslmode != "disable" and (sslmode in ("require", "verify-ca", "verify-full", "") and host not in ("localhost", "127.0.0.1")):
        ssl_ctx = ssl.create_default_context()

    return pg8000.dbapi.connect(
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=host,
        port=parsed.port or 5432,
        database=(parsed.path or "").lstrip("/"),
        ssl_context=ssl_ctx,
    )


@contextmanager
def get_conn() -> Iterator[DBConn]:
    if is_postgres():
        raw = _open_postgres_conn()
        conn = DBConn(raw, "postgres")
        try:
            yield conn
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
    else:
        db_path = get_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(db_path)
        conn = DBConn(raw, "sqlite")
        try:
            yield conn
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_pin(pin: str) -> str:
    return hashlib.sha256(pin.encode("utf-8")).hexdigest()


def _migrate_sqlite_tables(conn: DBConn) -> None:
    """Drop legacy Farm Tracker tables and migrate legacy per-crop cost columns if present."""
    conn.execute("DROP TABLE IF EXISTS expenses")
    conn.execute("DROP TABLE IF EXISTS settlement_transfers")

    cols = [r["name"] for r in conn.fetchall("PRAGMA table_info(harvest_sales)")]
    if "labor_charge" not in cols:
        return

    old_rows = conn.fetchall("SELECT * FROM harvest_sales")
    total_labor = sum(float(r["labor_charge"] or 0) for r in old_rows)
    total_vehicle = sum(float(r["vehicle_other_expenses"] or 0) for r in old_rows)
    existing_he = conn.fetchone("SELECT COUNT(*) AS cnt FROM harvest_expenses")["cnt"]

    if existing_he == 0:
        now = _now_iso()
        if total_labor > 0:
            conn.insert(
                """
                INSERT INTO harvest_expenses (expense_date, expense_type, description, amount, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("", "Labor Charge", "Overall Harvest Labor", round(total_labor, 2), "Overall harvest labor", now),
            )
        if total_vehicle > 0:
            conn.insert(
                """
                INSERT INTO harvest_expenses (expense_date, expense_type, description, amount, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("", "Vehicle & Other Expenses", "Overall Vehicle & Other Harvest Expenses", round(total_vehicle, 2), "Overall vehicle & other expenses", now),
            )

    conn.raw.executescript(
        """
        CREATE TABLE harvest_sales_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_date TEXT NOT NULL DEFAULT '',
            crop_name TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'Bundle',
            quantity_sold REAL NOT NULL,
            price_per_unit REAL NOT NULL,
            total_sales REAL NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        INSERT INTO harvest_sales_new (id, sale_date, crop_name, unit, quantity_sold, price_per_unit, total_sales, notes, created_at)
        SELECT id, sale_date, crop_name, unit, quantity_sold, price_per_unit, total_sales, notes, created_at
        FROM harvest_sales;
        DROP TABLE harvest_sales;
        ALTER TABLE harvest_sales_new RENAME TO harvest_sales;
        """
    )


_SCHEMA_READY = False


def ensure_db() -> None:
    if not _SCHEMA_READY:
        init_db()


def _ensure_cycle_schema(conn: DBConn) -> int:
    """Create harvest_cycles, add cycle_id columns on both dialects, and backfill legacy rows."""
    pk = "SERIAL PRIMARY KEY" if conn.dialect == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS harvest_cycles (
            id {pk},
            name TEXT NOT NULL,
            start_date TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )

    if conn.dialect == "postgres":
        conn.execute("ALTER TABLE harvest_sales ADD COLUMN IF NOT EXISTS cycle_id INTEGER")
        conn.execute("ALTER TABLE harvest_expenses ADD COLUMN IF NOT EXISTS cycle_id INTEGER")
    else:
        sales_cols = [r["name"] for r in conn.fetchall("PRAGMA table_info(harvest_sales)")]
        if "cycle_id" not in sales_cols:
            conn.execute("ALTER TABLE harvest_sales ADD COLUMN cycle_id INTEGER")
        exp_cols = [r["name"] for r in conn.fetchall("PRAGMA table_info(harvest_expenses)")]
        if "cycle_id" not in exp_cols:
            conn.execute("ALTER TABLE harvest_expenses ADD COLUMN cycle_id INTEGER")

    first_cycle = conn.fetchone("SELECT id FROM harvest_cycles ORDER BY id ASC LIMIT 1")
    if first_cycle is None:
        today_str = datetime.now(timezone.utc).date().isoformat()
        first_id = conn.insert(
            """
            INSERT INTO harvest_cycles (name, start_date, notes, created_at)
            VALUES (?, ?, ?, ?)
            """,
            ("Harvest Cycle 1", today_str, "", _now_iso()),
        )
    else:
        first_id = int(first_cycle["id"])

    conn.execute("UPDATE harvest_sales SET cycle_id = ? WHERE cycle_id IS NULL", (first_id,))
    conn.execute("UPDATE harvest_expenses SET cycle_id = ? WHERE cycle_id IS NULL", (first_id,))
    return first_id


def init_db() -> None:
    global _SCHEMA_READY
    with get_conn() as conn:
        pk = "SERIAL PRIMARY KEY" if conn.dialect == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        num_type = "DOUBLE PRECISION" if conn.dialect == "postgres" else "REAL"

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS harvest_sales (
                id {pk},
                cycle_id INTEGER,
                sale_date TEXT NOT NULL DEFAULT '',
                crop_name TEXT NOT NULL,
                unit TEXT NOT NULL DEFAULT 'Bundle',
                quantity_sold {num_type} NOT NULL,
                price_per_unit {num_type} NOT NULL,
                total_sales {num_type} NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS harvest_expenses (
                id {pk},
                cycle_id INTEGER,
                expense_date TEXT NOT NULL DEFAULT '',
                expense_type TEXT NOT NULL,
                description TEXT NOT NULL,
                amount {num_type} NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        if conn.dialect == "sqlite":
            _migrate_sqlite_tables(conn)

        first_cycle_id = _ensure_cycle_schema(conn)

        defaults = {
            "farm_name": "Crop Harvest Profit Tracker",
            "plot_size": "1 Acre",
            "owner1_name": "Person 1",
            "owner2_name": "Person 2",
            "active_cycle_id": str(first_cycle_id),
            "session_secret": os.environ.get("SESSION_SECRET") or secrets.token_hex(32),
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                (key, value),
            )
    _SCHEMA_READY = True


def get_settings(conn: DBConn) -> dict[str, str]:
    rows = conn.fetchall("SELECT key, value FROM settings")
    return {r["key"]: r["value"] for r in rows}


def authenticate_pin(conn: DBConn, candidate_pin: str) -> str | None:
    candidate = candidate_pin.strip()
    if not candidate:
        return None
    admin_pin = os.environ.get("ADMIN_PIN", "").strip()
    if admin_pin and hmac.compare_digest(candidate, admin_pin):
        return "admin"

    settings = get_settings(conn)
    stored_hash = settings.get("pin_hash")
    if stored_hash:
        return "user" if hmac.compare_digest(hash_pin(candidate), stored_hash) else None
    env_pin = os.environ.get("DASHBOARD_PIN", "1234")
    return "user" if hmac.compare_digest(candidate, env_pin) else None


def verify_pin(conn: DBConn, candidate_pin: str) -> bool:
    return authenticate_pin(conn, candidate_pin) is not None


def resolve_cycle(
    conn: DBConn, requested_cycle_id: int | None = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cycles = conn.fetchall("SELECT * FROM harvest_cycles ORDER BY id ASC")
    if not cycles:
        first_id = _ensure_cycle_schema(conn)
        cycles = conn.fetchall("SELECT * FROM harvest_cycles ORDER BY id ASC")
        settings_active = first_id
    else:
        settings = get_settings(conn)
        try:
            settings_active = int(settings.get("active_cycle_id") or cycles[-1]["id"])
        except ValueError:
            settings_active = int(cycles[-1]["id"])

    sales_by_cycle = {
        int(r["cycle_id"]): (int(r["cnt"]), float(r["total"] or 0.0))
        for r in conn.fetchall(
            "SELECT cycle_id, COUNT(*) AS cnt, COALESCE(SUM(total_sales), 0) AS total FROM harvest_sales WHERE cycle_id IS NOT NULL GROUP BY cycle_id"
        )
    }
    cost_by_cycle = {
        int(r["cycle_id"]): (int(r["cnt"]), float(r["total"] or 0.0))
        for r in conn.fetchall(
            "SELECT cycle_id, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total FROM harvest_expenses WHERE cycle_id IS NOT NULL GROUP BY cycle_id"
        )
    }

    for c in cycles:
        cid = int(c["id"])
        s_cnt, s_tot = sales_by_cycle.get(cid, (0, 0.0))
        e_cnt, e_tot = cost_by_cycle.get(cid, (0, 0.0))
        c["sale_count"] = s_cnt
        c["harvest_expense_count"] = e_cnt
        c["total_sales"] = round(s_tot, 2)
        c["total_cost"] = round(e_tot, 2)
        c["net_profit"] = round(s_tot - e_tot, 2)

    by_id = {int(c["id"]): c for c in cycles}
    if requested_cycle_id is not None and requested_cycle_id in by_id:
        selected = by_id[requested_cycle_id]
    elif settings_active in by_id:
        selected = by_id[settings_active]
    else:
        selected = cycles[-1]
    return cycles, selected


def compute_summary(conn: DBConn, cycle_id: int | None = None) -> dict[str, Any]:
    settings = get_settings(conn)
    cycles, selected_cycle = resolve_cycle(conn, cycle_id)
    selected_id = int(selected_cycle["id"])

    sales = conn.fetchall(
        "SELECT * FROM harvest_sales WHERE cycle_id = ? ORDER BY sale_date DESC, id DESC",
        (selected_id,),
    )
    harvest_expenses = conn.fetchall(
        "SELECT * FROM harvest_expenses WHERE cycle_id = ? ORDER BY expense_date DESC, id DESC",
        (selected_id,),
    )

    total_harvest_sales = sum(float(s["total_sales"]) for s in sales)
    total_harvest_cost = sum(float(h["amount"]) for h in harvest_expenses)
    total_harvest_labor = sum(
        float(h["amount"]) for h in harvest_expenses if h["expense_type"] == "Labor Charge"
    )
    total_harvest_vehicle = sum(
        float(h["amount"]) for h in harvest_expenses if h["expense_type"] != "Labor Charge"
    )
    net_profit = total_harvest_sales - total_harvest_cost
    profit_per_owner = net_profit / 2.0
    profit_margin_pct = (
        round((net_profit / total_harvest_sales) * 100.0, 2)
        if total_harvest_sales > 0
        else 0.0
    )
    total_bundles_sold = sum(float(s["quantity_sold"]) for s in sales)

    expense_type_totals: dict[str, dict[str, Any]] = {}
    for h in harvest_expenses:
        t = h["expense_type"]
        if t not in expense_type_totals:
            expense_type_totals[t] = {"expense_type": t, "count": 0, "total": 0.0, "share_pct": 0.0}
        expense_type_totals[t]["count"] += 1
        expense_type_totals[t]["total"] += float(h["amount"])

    for item in expense_type_totals.values():
        item["total"] = round(item["total"], 2)
        item["share_pct"] = (
            round((item["total"] / total_harvest_cost) * 100.0, 2)
            if total_harvest_cost > 0
            else 0.0
        )

    return {
        "settings": {
            "farm_name": settings.get("farm_name", "Crop Harvest Profit Tracker"),
            "plot_size": settings.get("plot_size", "1 Acre"),
            "owner1_name": settings.get("owner1_name", "Person 1"),
            "owner2_name": settings.get("owner2_name", "Person 2"),
            "using_default_pin": (
                "pin_hash" not in settings
                and os.environ.get("DASHBOARD_PIN", "1234") == "1234"
            ),
        },
        "kpis": {
            "total_harvest_sales": round(total_harvest_sales, 2),
            "total_harvest_cost": round(total_harvest_cost, 2),
            "total_harvest_labor": round(total_harvest_labor, 2),
            "total_harvest_vehicle": round(total_harvest_vehicle, 2),
            "net_profit": round(net_profit, 2),
            "profit_per_owner": round(profit_per_owner, 2),
            "profit_margin_pct": profit_margin_pct,
            "total_bundles_sold": round(total_bundles_sold, 2),
            "sale_count": len(sales),
            "harvest_expense_count": len(harvest_expenses),
        },
        "cycles": cycles,
        "active_cycle": selected_cycle,
        "expense_breakdown": list(expense_type_totals.values()),
        "harvest_sales": sales,
        "harvest_expenses": harvest_expenses,
    }
