# Medical Accessory Traceability & Asset Management System (CMCH)

Full-stack web application for clinical inventory control, failure & downtime tracking (MTTR), QR physical asset labeling, hospital KPI analytics, immutable audit logging, user administration, HL7 FHIR R4 interoperability, and Cloudflare R2 document storage across hospital services (UPSS).

## Architecture

```text
Netlify (Static Frontend)  --->  Render (FastAPI + Uvicorn)  --->  NeonDB (PostgreSQL + Immutable Audit_Log)
   frontend/index.html              main.py                       schema.sql
   frontend/config.js               HMAC + RBAC + FHIR R4    --->  Cloudflare R2 (S3 Object Storage for PDF/DOCX)
```

## Key Features
- **Authentication, Rate Limiting & Session Revocation:**
  - `PBKDF2-SHA256` salted password hashing with stateless HMAC-SHA256 Bearer tokens validated against live database `activo` and `token_version` flags.
  - Sliding-window login rate limiter (`LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS`) returning `429 Too Many Requests` and auditing failed login attempts.
- **Role-Based Access Control (RBAC) & In-App User Administration:**
  - **Level 3 (`Administrador`):** full cross-area access, User Management UI (`GET/POST/PATCH /api/usuarios`), Immutable Audit Viewer (`GET /api/auditoria`), and official reports.
  - **Level 2 (`Ingeniero Biomédico` / `Practicante`):** inventory, soft-delete, and official reports scoped to the assigned service area.
  - **Level 1 (`Operador Clínico`):** operational inventory tracking and status updates scoped to the assigned service area (no report access or deactivation).
- **Immutable Audit Trail & Soft-Delete:**
  - Accessories and official reports use logical deactivation (`activo = FALSE`) instead of destructive deletion.
  - Every mutation (`CREATE`, `UPDATE`, `MOVE`, `STATUS_CHANGE`, `SOFT_DELETE`, `UPLOAD_REPORT`, `USER_CREATE`, `USER_UPDATE`, `LOGIN_*`) writes an atomic JSON diff to `Audit_Log`, protected at the database level by the `trg_audit_inmutable` PostgreSQL trigger preventing `UPDATE` or `DELETE`.
- **GS1 / UDI & HL7 FHIR R4 Interoperability:**
  - Optional GS1 / UDI field (`codigo_udi`) on every accessory, searchable alongside internal codes.
  - Authenticated FHIR R4 endpoints (`GET /api/fhir/Device` and `GET /api/fhir/Device/{codigo}`) returning standard `Bundle` / `Device` JSON resources (also downloadable directly from the UI).
- **QR Code Labeling & Physical Traceability:** client-side PNG QR generation (`QRious`) encoding each accessory's unique code (`codigo`) or batch identifiers (`ACC-XXXX`). In practice, these QR labels are printed and attached to physical medical accessories so biomedical engineers can scan them on-site to look up asset details and update their status or UPSS location.
- **Automated Failure & MTTR Tracking:** setting an accessory status to `Inoperativo` opens a `Falla Reportada` incident in `Historial_Eventos`; restoring it to `En uso` or `Almacén` closes the incident and updates **MTTR** automatically.
- **Cloudflare R2 Object Storage (with PostgreSQL Fallback):**
  - Uploads `.pdf`, `.doc`, and `.docx` reports (up to 10 MB) to **Cloudflare R2** via the S3-compatible `boto3` API, storing `r2_object_key`, file size, and `SHA-256` checksum in NeonDB (`X-Content-SHA256` header on download).
  - If R2 environment variables are omitted, the backend automatically falls back to storing reports in `Reportes_Guardados.archivo_bytes` (`BYTEA`) so local/demo environments work immediately without extra setup.
- **Automated Tests & CI:** offline `pytest` suite (`tests/test_api.py`) plus GitHub Actions workflow (`.github/workflows/ci.yml`) checking API routes, RBAC, token revocation, rate limiting, audit trail, FHIR R4 output, R2/BYTEA storage, and frontend JS syntax.

## Operational Workflow

```mermaid
flowchart LR
    A["1. Asset Registration (Code, UDI, UPSS)"] --> B["2. QR Generation and Printing (Label Attached)"]
    B --> C["3. On-Site Engineer Scan (Lookup by Code)"]
    C --> D["4. Status and Location Update (Almacen / En uso / Inoperativo)"]
    D --> E["5. Automated Event and Audit Logging (MTTR and Audit_Log)"]
    E --> F["6. KPI Analytics, FHIR Export and R2 Reports"]
```

1. **Asset Registration & Initial Stock:** Authorized staff register medical accessories (`Sensor`, `Cable`, `Circuito`, `Manguito`) with internal code, optional GS1/UDI, model, quantity, and hospital service area (`Almacén Central`, `UCI`, `Emergencia`, `Hospitalización`, `Quirófano`).
2. **QR Code Generation & Physical Labeling:** From the inventory table or quick actions, the platform generates a downloadable PNG QR code encoding the accessory's code. Labels are printed and placed directly onto the physical medical accessories.
3. **Field Inspection & Scanning:** During clinical rounds or maintenance checks, biomedical engineers scan the printed QR label to obtain the accessory code, look up the item in the system, and review its operational state, UDI, and specifications.
4. **Real-Time Status & Location Updates:** Engineers or operators update the accessory's location (UPSS transfer) or operational state (`Almacén`, `En uso`, `Inoperativo`), with periodic background sync keeping dashboards updated.
5. **Failure, MTTR & Immutable Audit:** Moving an accessory to `Inoperativo` records a `Falla Reportada` incident in `Historial_Eventos`; restoring it closes the timestamp (`fecha_fin`) for automatic **MTTR** calculation, while every change is permanently recorded in `Audit_Log`.
6. **KPI Monitoring, FHIR Export & Official Reports:** Supervisors and engineers monitor clinical KPIs, export HL7 FHIR R4 `Device` bundles, and upload signed `.pdf` / `.docx` technical reports to Cloudflare R2.

## Project Structure

```text
proyecto_CMCH/
├── main.py                      # FastAPI API (RBAC, Audit, FHIR R4, R2/BYTEA, Rate Limit)
├── schema.sql                   # Idempotent PostgreSQL schema, immutability trigger & seed data
├── requirements.txt             # Production Python dependencies
├── requirements-dev.txt         # Dev & CI dependencies (pytest, httpx)
├── render.yaml                  # Render deployment blueprint
├── netlify.toml                 # Netlify build config (publishes frontend/)
├── .python-version              # Pinned Python version for Render (3.11.11)
├── .env.example                 # Environment variable template
├── .github/workflows/ci.yml     # GitHub Actions CI pipeline
├── tests/
│   └── test_api.py              # Offline FastAPI integration tests
└── frontend/
    ├── index.html               # Single-page web application
    └── config.js                # Backend API URL (auto-detects local vs production)
```

## Local Setup

1. Create a PostgreSQL database on **NeonDB** and run `schema.sql` in the Neon **SQL Editor**.
2. Create a local `.env` file from `.env.example`:
   ```bash
   cp .env.example .env
   ```
   Set `DATABASE_URL`, `SECRET_KEY`, and optionally your Cloudflare R2 credentials (`R2_*`).
3. Create a virtual environment, install dependencies, and start the API:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   uvicorn main:app --reload --port 8000
   ```
4. Run the automated test suite:
   ```bash
   pytest -v
   ```
5. Serve the `frontend/` directory (e.g., `python -m http.server 5500 -d frontend`) and open `http://127.0.0.1:5500`.

### Demo Accounts (from `schema.sql`)
| Role | Email | Password | Scope |
|---|---|---|---|
| Administrador | `admin@upch.pe` | `Admin2026!` | All areas + Reports + Audit + Users |
| Ingeniero Biomédico | `ingeniero@upch.pe` | `Uci2026!` | `UCI` only + Reports |
| Operador Clínico | `operador@upch.pe` | `Quirofano2026!` | `Quirófano` only (no reports) |

> **Security Note:** Replace or deactivate the seeded demo accounts via the **Usuarios** tab before using the application with real hospital data.

## Deployment Guide (Neon + Cloudflare R2 + Render + Netlify)

1. **NeonDB:** Create a project at [neon.tech](https://neon.tech), run `schema.sql` in the **SQL Editor**, and copy `DATABASE_URL`. *(If updating an existing database, re-running `schema.sql` safely adds the new columns and `Audit_Log` trigger without deleting existing records.)*
2. **Cloudflare R2 (Free Tier — 10 GB/month, zero egress fees):**
   - Create a free account at [dash.cloudflare.com](https://dash.cloudflare.com) and open **R2 Object Storage**.
   - Click **Create bucket** (e.g., `cmch-reportes`). Keep public access disabled (files are served securely through FastAPI after RBAC verification).
   - Copy your **Account ID** from the R2 overview sidebar.
   - Go to **Manage R2 API Tokens → Create API token** with **Object Read & Write** permissions scoped to your bucket, then copy the **Access Key ID** and **Secret Access Key**.
3. **Render:** Create a **Web Service** connected to your GitHub repository (or import via `render.yaml`):
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
   - **Environment Variables:** `DATABASE_URL`, `SECRET_KEY`, `ALLOWED_ORIGINS` (`https://your-site.netlify.app`), and your 4 R2 variables (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`).
   - Verify `/api/health` returns `"storage_mode": "cloudflare_r2"`.
4. **Netlify:**
   - Update `API_URL` in `frontend/config.js` with your deployed Render URL (`https://...onrender.com/api`).
   - Connect the repository to Netlify (using `netlify.toml`, which publishes `frontend/`) or upload the `frontend/` folder directly.
