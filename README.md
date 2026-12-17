# Crop Harvest Profit Dashboard

A mobile-friendly FastAPI web dashboard (English, हिन्दी, ಕನ್ನಡ) for tracking crop harvest sales, overall harvest labor & other expenses, net profit, and 50/50 2-person profit split.

## Features
- **PIN-Protected Access**: Login screen with configurable PIN (`DASHBOARD_PIN` env var or Settings modal; default `1234`).
- **Multi-Language UI**: Instant switcher for **English**, **Hindi (हिन्दी)**, and **Kannada (ಕನ್ನಡ)**.
- **Profit Sheet Overview**:
  - Total Harvest Sales (Gross Revenue)
  - Overall Harvest Labor & Other Expenses
  - Total Net Profit & Profit Margin %
  - 50/50 Profit Split Per Person
- **Easy Online Updates**: `+ Add Crop Sale`, `+ Harvest Labor/Cost`, and inline Edit/Delete.
- **Excel Import & Export**: Upload `Profit Sheet.xlsx` or export a clean `.xlsx` workbook with live Excel formulas.
- **Dual Database Support**: Uses SQLite locally (`data/farm.db`) or PostgreSQL when `DATABASE_URL` is set (for free cloud hosting without ephemeral data loss).

## Run Locally (Windows PowerShell)

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Open `http://localhost:8000` in your browser and unlock with PIN `1234` (change it in **Settings**).

## Deploy Free on Vercel + Neon (Recommended, No Credit Card, No 15-Min Sleep)
Vercel natively detects FastAPI via `main.py` and `requirements.txt`:
1. Sign in at [vercel.com](https://vercel.com) with GitHub -> **Add New... -> Project** -> import `ManojGudagi/Agriculture_Investment`.
2. In **Environment Variables**, add:
   - `DATABASE_URL` = your Neon PostgreSQL connection string (from `.env` or Neon Console)
   - `DASHBOARD_PIN` = your private PIN
   - `SESSION_SECRET` = any random 32+ character string
3. Click **Deploy**. Once live, open your `https://...vercel.app` URL, unlock, click **Excel Import/Export**, and upload `Profit Sheet.xlsx`.

## Alternative: Deploy on Render.com Free Tier
Render Free Web Services have an ephemeral disk (local files reset on restart/redeploy), so connect a free external PostgreSQL database (such as **Neon.tech** or **Supabase**):
1. Create a free PostgreSQL database on [Neon](https://neon.tech) or [Supabase](https://supabase.com) and copy the `postgresql://...` connection string.
2. Push this project to a private GitHub repository.
3. On [Render](https://render.com), click **New -> Blueprint** (uses `render.yaml` on `plan: free`), or **New -> Web Service** (`pip install -r requirements.txt`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
4. In Render **Environment**, set:
   - `DATABASE_URL` = your Neon/Supabase PostgreSQL URL
   - `DASHBOARD_PIN` = your private PIN
5. Open your `https://...onrender.com` URL, unlock, click **Excel Import/Export**, and upload `Profit Sheet.xlsx` once.
6. *(Optional for 24/7 warm response)* Render Free spins down after 15 minutes of inactivity; add a free monitor on UptimeRobot or Cron-job.org pinging `https://your-app.onrender.com/api/health` every 10 minutes.
