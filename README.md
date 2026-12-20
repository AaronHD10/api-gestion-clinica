# Sistema de Trazabilidad y Gestión de Accesorios Médicos (CMCH)

Aplicación web full-stack para el control de inventario, seguimiento de fallas (MTTR), generación de códigos QR, analítica de KPIs hospitalarios y gestión de reportes técnicos por servicio clínico (UPSS).

## Arquitectura

```text
Netlify (Static Frontend)  --->  Render (FastAPI + Uvicorn)  --->  NeonDB (PostgreSQL)
   frontend/index.html              main.py                       schema.sql
   frontend/config.js               Token HMAC + RBAC             Tablas + BYTEA reportes
```

## Funcionalidades principales
- **Autenticación y control de acceso por roles (RBAC):**
  - **Nivel 3 (`Administrador`):** acceso total a todas las áreas (`Almacén Central`, `UCI`, `Emergencia`, `Hospitalización`, `Quirófano`), KPIs y reportes.
  - **Nivel 2 (`Ingeniero Biomédico` / `Practicante`):** gestión restringida a su área asignada y módulo de reportes oficiales.
  - **Nivel 1 (`Operador Clínico`):** consulta y actualización operativa de accesorios de su área.
- **Trazabilidad automática de fallas:** al cambiar un accesorio a `Inoperativo` se registra un evento en `Historial_Eventos`; al volver a `En uso` o `Almacén` se cierra automáticamente y actualiza el cálculo de **MTTR**.
- **KPIs dinámicos (Chart.js):** `% inoperativos`, `MTTR (horas)`, rotación de inventario, cobertura en días, obsolescencia, criticidad global y comparativa por servicio o tipo.
- **Códigos QR:** generación y descarga en PNG para lotes o activos específicos (`QRious`).
- **Reportes oficiales persistentes:** subida y descarga autenticada de `.pdf`, `.doc` y `.docx` almacenados directamente en PostgreSQL (`BYTEA`) para evitar pérdida de archivos en reinicios de contenedores efímeros.

## Estructura del proyecto

```text
proyecto_CMCH/
├── main.py                # API REST en FastAPI con auth HMAC y RBAC
├── schema.sql             # Esquema PostgreSQL + datos demo iniciales
├── requirements.txt       # Dependencias Python para producción
├── render.yaml            # Blueprint de despliegue para Render
├── netlify.toml           # Configuración de publicación (carpeta frontend/)
├── .python-version        # Versión de Python fijada para Render (3.11.11)
├── .env.example           # Plantilla de variables de entorno locales
└── frontend/
    ├── index.html         # Interfaz web SPA
    └── config.js          # URL del backend (auto-detecta local vs producción)
```

## Ejecución local

1. Crea una base de datos en **NeonDB** y ejecuta el contenido de `schema.sql` en el **SQL Editor** de Neon.
2. Configura tus variables de entorno:
   ```bash
   cp .env.example .env
   # Edita .env con tu DATABASE_URL de Neon y una SECRET_KEY aleatoria
   ```
3. Instala dependencias y levanta el backend:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn main:app --reload --port 8000
   ```
4. Abre `frontend/index.html` con Live Server (o `python -m http.server 5500 -d frontend`) y entra en `http://127.0.0.1:5500`.

### Usuarios demo incluidos en `schema.sql`
| Rol | Correo | Contraseña | Alcance |
|---|---|---|---|
| Administrador | `admin@upch.pe` | `Admin2026!` | Todas las áreas + Reportes |
| Ingeniero Biomédico | `ingeniero@upch.pe` | `Uci2026!` | Solo `UCI` + Reportes |
| Operador Clínico | `operador@upch.pe` | `Quirofano2026!` | Solo `Quirófano` (sin reportes) |

> **Nota de seguridad:** Si usaste una contraseña real antes, cámbiala o elimina las cuentas demo antes de usar el sistema con datos reales.

## Guía rápida de redespliegue (Neon + Render + Netlify)

1. **NeonDB:** Crea un proyecto en [neon.tech](https://neon.tech), abre el **SQL Editor** y ejecuta `schema.sql`. Copia la cadena `DATABASE_URL`.
2. **Render:** Crea un **Web Service** conectado a tu repositorio (o usando `render.yaml`):
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
   - **Variables de entorno:** `DATABASE_URL` (de Neon), `SECRET_KEY` (clave aleatoria), `ALLOWED_ORIGINS` (URL de tu sitio en Netlify, ej. `https://tu-app.netlify.app`).
3. **Netlify:**
   - Actualiza `API_URL` en `frontend/config.js` con la URL `https://...onrender.com/api` que te dio Render.
   - Despliega la carpeta `frontend/` (por GitHub usando `netlify.toml` o arrastrando la carpeta `frontend/` a Netlify Drop).
