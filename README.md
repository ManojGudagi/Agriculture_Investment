# Crop Harvest Profit Dashboard

A mobile-first **FastAPI** web application for tracking crop harvest sales, overall harvest labor & transport expenses, profit margins, and 50/50 2-partner profit splits—with multi-language support (**English**, **हिन्दी**, **ಕನ್ನಡ**), role-based PIN access, and Excel import/export.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20%2F%20SQLite-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)

## Key Features

* **Role-Based PIN Authentication**:
  * **User PIN (`DASHBOARD_PIN`)**: View analytics, log/edit crop sales and harvest costs, and import/export Excel sheets.
  * **Admin PIN (`ADMIN_PIN`)**: Full access plus the ability to update the shared dashboard PIN in Settings.
* **Multi-Language Interface**: Instant switching across **English**, **Hindi (हिन्दी)**, and **Kannada (ಕನ್ನಡ)** persisted per browser.
* **Financial Analytics & 50/50 Split**:
  * Tracks total harvest revenue, overall harvest labor & vehicle/other expenses, net profit, profit margin (SVG donut chart), and equal 50/50 partner shares.
  * Separates overall harvest costs from individual crop sales so crop revenues stay accurate.
* **Mobile-First Responsive UI**: Compact header, bottom action bar, bottom-sheet modals, and card-based ledgers built for phones and desktops.
* **Excel Import & Export**: Upload `.xlsx` profit sheets or export a formatted `Crop Profit Tracker` workbook with live Excel formulas.
* **Dual Database Support**: Uses **PostgreSQL** (`DATABASE_URL`) in cloud production and **SQLite** locally out of the box.

## Tech Stack

* **Backend**: Python, FastAPI, Uvicorn, Pydantic
* **Database**: PostgreSQL (`pg8000`) / SQLite (`sqlite3`)
* **Frontend**: Vanilla HTML5, CSS3, JavaScript (zero build step)
* **Spreadsheets**: `openpyxl`
* **Deployment**: Docker, Render

## Project Structure

```text
Agriculture_Investment/
├── app/
│   ├── db.py           # SQLite & PostgreSQL adapter, schema, summary calculations
│   ├── excel_io.py     # .xlsx parser and formula-enabled exporter
│   └── main.py         # FastAPI app, auth cookies, REST endpoints
├── static/
│   ├── index.html      # Responsive dashboard & PIN lock screen
│   ├── styles.css      # Desktop & mobile-first styling
│   ├── app.js          # Dashboard state, charts, modals, mobile cards
│   └── i18n.js         # English, Hindi, and Kannada translations
├── main.py             # Root ASGI entrypoint
├── seed_from_excel.py  # CLI helper to seed database from an .xlsx file
├── Dockerfile          # Production container image
├── render.yaml         # Render Web Service blueprint
├── requirements.txt    # Python dependencies
└── .env.example        # Environment variable template
```

## Quick Start (Local Development)

1. **Clone the repository** and create a virtual environment:
   ```bash
   git clone https://github.com/ManojGudagi/Agriculture_Investment.git
   cd Agriculture_Investment
   python -m venv .venv
   ```
2. **Install dependencies**:
   ```powershell
   # Windows PowerShell
   .\.venv\Scripts\pip install -r requirements.txt
   ```
   ```bash
   # macOS / Linux
   .venv/bin/pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   Copy `.env.example` to `.env` and set your own PINs (`DASHBOARD_PIN`, `ADMIN_PIN`).
   *(If `DATABASE_URL` is omitted, the app stores data locally in `data/farm.db`.)*
4. **Run the server**:
   ```powershell
   .\.venv\Scripts\uvicorn main:app --reload --port 8000
   ```
   Open `http://localhost:8000` in your browser.

## Environment Variables

| Variable | Required | Description |
| :--- | :--- | :--- |
| `DASHBOARD_PIN` | Yes | Shared login PIN for regular users |
| `ADMIN_PIN` | Recommended | Admin-only PIN required to update `DASHBOARD_PIN` in Settings |
| `DATABASE_URL` | Cloud | PostgreSQL connection URL (falls back to SQLite if unset) |
| `SESSION_SECRET` | Recommended | Secret key used to sign HTTP-only session cookies |
| `USE_SQLITE` | Optional | Set to `1` to force local SQLite even when `.env` defines `DATABASE_URL` |

## Deployment (Render + Docker)

1. Push to GitHub and create a **Web Service** (Docker runtime) on Render using the included `Dockerfile`.
2. Set `DATABASE_URL` (e.g., Neon PostgreSQL), `DASHBOARD_PIN`, `ADMIN_PIN`, and `SESSION_SECRET` in Render's **Environment** tab.
3. Set the Health Check Path to `/api/health`.
4. After first deploy, open the app, unlock, and import your `.xlsx` sheet via **Excel Import/Export**.
