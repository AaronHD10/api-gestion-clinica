# Medical Accessory Traceability & Asset Management System (CMCH)

Full-stack web application for clinical inventory control, failure & downtime tracking (MTTR), QR code labeling, hospital KPI analytics, and role-based official report management across hospital services (UPSS).

## Architecture

```text
Netlify (Static Frontend)  --->  Render (FastAPI + Uvicorn)  --->  NeonDB (PostgreSQL)
   frontend/index.html              main.py                       schema.sql
   frontend/config.js               HMAC Token + RBAC             Tables + BYTEA reports
```

## Key Features
- **Authentication & Role-Based Access Control (RBAC):**
  - **Level 3 (`Administrador`):** full access across all areas (`Almacén Central`, `UCI`, `Emergencia`, `Hospitalización`, `Quirófano`), KPIs, and official reports.
  - **Level 2 (`Ingeniero Biomédico` / `Practicante`):** inventory and report management scoped to the assigned service area.
  - **Level 1 (`Operador Clínico`):** operational inventory tracking and status updates scoped to the assigned service area (no report access or permanent deletion).
- **Automated Failure & MTTR Tracking:** setting an accessory status to `Inoperativo` automatically opens a `Falla Reportada` event in `Historial_Eventos`; switching it back to `En uso` or `Almacén` closes the incident and updates the **MTTR** metric.
- **Dynamic KPI Dashboard (Chart.js):** tracks `% inoperativos`, `MTTR (hours)`, inventory rotation, stock coverage (days), obsolescence rate, clinical criticality index, and analytical breakdowns by service or accessory type.
- **QR Code Generation:** client-side PNG QR generation for individual assets or batch labels (`QRious`).
- **Persistent Official Reports:** authenticated upload and download of `.pdf`, `.doc`, and `.docx` files (up to 10 MB) stored directly in PostgreSQL (`BYTEA`) so files persist across ephemeral container restarts on Render.

## Project Structure

```text
proyecto_CMCH/
├── main.py                # FastAPI REST API with HMAC Bearer auth & RBAC
├── schema.sql             # Idempotent PostgreSQL schema + demo seed data
├── requirements.txt       # Production Python dependencies
├── render.yaml            # Render deployment blueprint
├── netlify.toml           # Netlify build config (publishes frontend/)
├── .python-version        # Pinned Python version for Render (3.11.11)
├── .env.example           # Environment variable template
└── frontend/
    ├── index.html         # Single-page web application
    └── config.js          # Backend API URL (auto-detects local vs production)
```

## Local Setup

1. Create a PostgreSQL database on **NeonDB** and run `schema.sql` in the Neon **SQL Editor**.
2. Create a local `.env` file from `.env.example`:
   ```bash
   cp .env.example .env
   ```
   Set `DATABASE_URL` to your Neon connection string and provide a random `SECRET_KEY`.
3. Create a virtual environment, install dependencies, and start the API:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn main:app --reload --port 8000
   ```
4. Serve the `frontend/` directory (e.g., `python -m http.server 5500 -d frontend`) and open `http://127.0.0.1:5500`.

### Demo Accounts (from `schema.sql`)
| Role | Email | Password | Scope |
|---|---|---|---|
| Administrador | `admin@upch.pe` | `Admin2026!` | All areas + Reports |
| Ingeniero Biomédico | `ingeniero@upch.pe` | `Uci2026!` | `UCI` only + Reports |
| Operador Clínico | `operador@upch.pe` | `Quirofano2026!` | `Quirófano` only (no reports) |

> **Security Note:** Replace or remove the seeded demo accounts before deploying with production data.

## Deployment Guide (Neon + Render + Netlify)

1. **NeonDB:** Create a new project at [neon.tech](https://neon.tech), run `schema.sql` in the **SQL Editor**, and copy the `DATABASE_URL`.
2. **Render:** Create a **Web Service** connected to your GitHub repository (or import via `render.yaml`):
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
   - **Environment Variables:** `DATABASE_URL`, `SECRET_KEY`, and `ALLOWED_ORIGINS` (your Netlify URL, e.g. `https://your-site.netlify.app`).
3. **Netlify:**
   - Update `API_URL` in `frontend/config.js` with your deployed Render URL (`https://...onrender.com/api`).
   - Connect the repository to Netlify (using `netlify.toml`, which publishes `frontend/`) or upload the `frontend/` folder directly.
