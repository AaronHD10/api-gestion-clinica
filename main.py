import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import psycopg2
from psycopg2 import IntegrityError
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cmch_api")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
_env_secret = os.getenv("SECRET_KEY", "").strip()
if _env_secret:
    SECRET_KEY = _env_secret
else:
    SECRET_KEY = secrets.token_hex(32)
    logger.warning(
        "SECRET_KEY no configurada; usando clave efímera para esta sesión."
    )

TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", "28800"))
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
] or ["*"]

CARPETA_ALMACENAMIENTO = os.getenv("UPLOAD_DIR", "reportes_firmados")
MAX_REPORT_BYTES = 10 * 1024 * 1024

TIPOS_VALIDOS = {"Sensor", "Cable", "Circuito", "Manguito"}
UBICACIONES_VALIDAS = {
    "Almacén Central",
    "UCI",
    "Emergencia",
    "Hospitalización",
    "Quirófano",
}
ESTADOS_VALIDOS = {"Almacén", "En uso", "Inoperativo"}
CRITICIDAD_POR_DEFECTO = {
    "Cable": 85,
    "Sensor": 80,
    "Circuito": 95,
    "Manguito": 65,
}
EXTENSIONES_REPORTE = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
}

app = FastAPI(
    title="API Trazabilidad de Activos Clínicos - CMCH",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer(auto_error=False)


@contextmanager
def obtener_cursor(commit: bool = False):
    if not DATABASE_URL:
        raise HTTPException(
            status_code=500,
            detail="DATABASE_URL no está configurada en el servidor.",
        )

    conn = None
    cursor = None
    try:
        conn = psycopg2.connect(
            DATABASE_URL,
            cursor_factory=RealDictCursor,
            connect_timeout=10,
        )
        cursor = conn.cursor()
        yield cursor
        if commit:
            conn.commit()
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except IntegrityError:
        if conn:
            conn.rollback()
        raise
    except psycopg2.Error as exc:
        if conn:
            conn.rollback()
        logger.exception("Error de base de datos: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Error interno al consultar la base de datos.",
        ) from exc
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        200_000,
    ).hex()
    return f"pbkdf2_sha256${salt_hex}${digest}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False

    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$")
        if len(parts) != 3:
            return False
        _, salt_hex, expected_hex = parts
        try:
            computed_hex = hashlib.pbkdf2_hmac(
                "sha256",
                plain_password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                200_000,
            ).hex()
        except ValueError:
            return False
        return hmac.compare_digest(computed_hex, expected_hex)

    return hmac.compare_digest(plain_password, stored_hash)


def calcular_nivel(rol: str) -> int:
    rol_norm = rol or ""
    if "Administrador" in rol_norm:
        return 3
    if "Practicante" in rol_norm or "Ingeniero" in rol_norm:
        return 2
    return 1


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def crear_token(payload: dict) -> str:
    data = {**payload, "exp": int(time.time()) + TOKEN_TTL_SECONDS}
    body_b64 = _b64url_encode(json.dumps(data, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        SECRET_KEY.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{body_b64}.{_b64url_encode(sig)}"


def verificar_token(token: str) -> dict:
    try:
        body_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            SECRET_KEY.encode("utf-8"),
            body_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise ValueError("Firma inválida")
        payload = json.loads(_b64url_decode(body_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expirado")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida o expirada. Inicia sesión nuevamente.",
        ) from exc


def obtener_usuario_actual(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida.",
        )
    return verificar_token(credentials.credentials)


def es_area_restringida(usuario: dict) -> bool:
    return usuario.get("nivel", 1) <= 2 and usuario.get("area", "Todas") != "Todas"


def validar_acceso_area(usuario: dict, ubicacion: str) -> None:
    if es_area_restringida(usuario) and ubicacion != usuario["area"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para modificar registros de otra área.",
        )


def exigir_nivel_reportes(usuario: dict) -> None:
    if usuario.get("nivel", 1) < 2:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no tiene acceso al módulo de reportes o eliminación.",
        )


class LoginRequest(BaseModel):
    email: str
    password: str


class AccesorioRequest(BaseModel):
    codigo: str = Field(..., min_length=1, max_length=60)
    nombre: str = Field(..., min_length=1, max_length=150)
    tipo: str
    marca_modelo: str = Field(default="N/A", max_length=120)
    cantidad: int = Field(default=1, ge=1, le=100000)
    ubicacion: str
    usuario_nombre: Optional[str] = None


class UbicacionRequest(BaseModel):
    ubicacion: str


class EstadoRequest(BaseModel):
    estado: str
    usuario_nombre: Optional[str] = None


class EditarAccesorioRequest(BaseModel):
    nuevo_codigo: str = Field(..., min_length=1, max_length=60)
    nuevo_nombre: str = Field(..., min_length=1, max_length=150)
    nuevo_tipo: str
    nuevo_marca_modelo: str = Field(default="N/A", max_length=120)


@app.get("/")
def raiz():
    return {"mensaje": "Servidor de Gestión de Activos funcionando", "estado": "ok"}


@app.get("/api/health")
def health_check():
    with obtener_cursor() as cursor:
        cursor.execute("SELECT 1 AS ok")
        cursor.fetchone()
    return {"status": "ok", "database": "connected"}


@app.post("/api/login")
def login(datos: LoginRequest):
    email = datos.email.strip().lower()
    with obtener_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, nombre, rol, area_asignada, password_hash
            FROM Usuarios
            WHERE LOWER(email) = %s
            """,
            (email,),
        )
        usuario = cursor.fetchone()

    if not usuario or not verify_password(datos.password, usuario["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )

    nivel = calcular_nivel(usuario["rol"])
    area = "Todas" if nivel == 3 or not usuario["area_asignada"] else usuario["area_asignada"]
    token = crear_token(
        {
            "sub": usuario["id"],
            "nombre": usuario["nombre"],
            "rol": usuario["rol"],
            "area": area,
            "nivel": nivel,
        }
    )
    return {
        "nombre": usuario["nombre"],
        "rol": usuario["rol"],
        "area": area,
        "nivel": nivel,
        "token": token,
    }


@app.get("/api/accesorios")
def listar_accesorios(
    area: str = "Todas",
    usuario: dict = Depends(obtener_usuario_actual),
):
    area_efectiva = usuario["area"] if es_area_restringida(usuario) else area
    with obtener_cursor() as cursor:
        if area_efectiva and area_efectiva != "Todas":
            cursor.execute(
                "SELECT * FROM Accesorios WHERE ubicacion = %s ORDER BY id DESC",
                (area_efectiva,),
            )
        else:
            cursor.execute("SELECT * FROM Accesorios ORDER BY id DESC")
        return cursor.fetchall()


@app.post("/api/accesorios", status_code=status.HTTP_201_CREATED)
def guardar_accesorio(
    datos: AccesorioRequest,
    usuario: dict = Depends(obtener_usuario_actual),
):
    codigo = datos.codigo.strip()
    nombre = datos.nombre.strip()
    marca_modelo = datos.marca_modelo.strip() or "N/A"
    if not codigo or not nombre:
        raise HTTPException(status_code=400, detail="Código y nombre son obligatorios.")
    if datos.tipo not in TIPOS_VALIDOS:
        raise HTTPException(status_code=400, detail="Tipo de accesorio inválido.")
    if datos.ubicacion not in UBICACIONES_VALIDAS:
        raise HTTPException(status_code=400, detail="Ubicación inválida.")

    validar_acceso_area(usuario, datos.ubicacion)
    nivel_crit = CRITICIDAD_POR_DEFECTO.get(datos.tipo, 70)

    try:
        with obtener_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO Accesorios (
                    codigo, nombre, tipo, marca_modelo, cantidad,
                    ubicacion, estado, nivel_criticidad, usuario_registro_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'Almacén', %s, %s)
                RETURNING id;
                """,
                (
                    codigo,
                    nombre,
                    datos.tipo,
                    marca_modelo,
                    datos.cantidad,
                    datos.ubicacion,
                    nivel_crit,
                    usuario["sub"],
                ),
            )
            nuevo_id = cursor.fetchone()["id"]
        return {"estado": "Éxito", "id_registrado": nuevo_id}
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un accesorio con el código '{codigo}'.",
        ) from exc


@app.delete("/api/accesorios/{codigo}")
def eliminar_accesorio(
    codigo: str,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)
    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, ubicacion FROM Accesorios WHERE codigo = %s",
            (codigo,),
        )
        acc = cursor.fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

        validar_acceso_area(usuario, acc["ubicacion"])
        cursor.execute("DELETE FROM Accesorios WHERE id = %s", (acc["id"],))
    return {"estado": "Éxito", "mensaje": f"Accesorio {codigo} eliminado correctamente"}


@app.put("/api/accesorios/{codigo}/ubicacion")
def actualizar_ubicacion(
    codigo: str,
    datos: UbicacionRequest,
    usuario: dict = Depends(obtener_usuario_actual),
):
    if datos.ubicacion not in UBICACIONES_VALIDAS:
        raise HTTPException(status_code=400, detail="Ubicación inválida.")

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, ubicacion FROM Accesorios WHERE codigo = %s",
            (codigo,),
        )
        acc = cursor.fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

        validar_acceso_area(usuario, acc["ubicacion"])
        cursor.execute(
            "UPDATE Accesorios SET ubicacion = %s WHERE id = %s",
            (datos.ubicacion, acc["id"]),
        )
    return {"estado": "Éxito"}


@app.put("/api/accesorios/{codigo}")
def editar_accesorio_general(
    codigo: str,
    datos: EditarAccesorioRequest,
    usuario: dict = Depends(obtener_usuario_actual),
):
    nuevo_codigo = datos.nuevo_codigo.strip()
    nuevo_nombre = datos.nuevo_nombre.strip()
    nuevo_marca = datos.nuevo_marca_modelo.strip() or "N/A"
    if not nuevo_codigo or not nuevo_nombre:
        raise HTTPException(status_code=400, detail="Código y nombre son obligatorios.")
    if datos.nuevo_tipo not in TIPOS_VALIDOS:
        raise HTTPException(status_code=400, detail="Tipo de accesorio inválido.")

    try:
        with obtener_cursor(commit=True) as cursor:
            cursor.execute(
                "SELECT id, ubicacion FROM Accesorios WHERE codigo = %s",
                (codigo,),
            )
            acc = cursor.fetchone()
            if not acc:
                raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

            validar_acceso_area(usuario, acc["ubicacion"])
            cursor.execute(
                """
                UPDATE Accesorios
                SET codigo = %s, nombre = %s, tipo = %s, marca_modelo = %s
                WHERE id = %s
                """,
                (nuevo_codigo, nuevo_nombre, datos.nuevo_tipo, nuevo_marca, acc["id"]),
            )
        return {"estado": "Éxito", "mensaje": "Accesorio actualizado correctamente"}
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Error al actualizar. Posible código duplicado.",
        ) from exc


@app.put("/api/accesorios/{codigo}/estado")
def actualizar_estado(
    codigo: str,
    datos: EstadoRequest,
    usuario: dict = Depends(obtener_usuario_actual),
):
    if datos.estado not in ESTADOS_VALIDOS:
        raise HTTPException(status_code=400, detail="Estado inválido.")

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, estado, ubicacion FROM Accesorios WHERE codigo = %s",
            (codigo,),
        )
        acc = cursor.fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

        validar_acceso_area(usuario, acc["ubicacion"])
        estado_anterior = acc["estado"]

        cursor.execute(
            "UPDATE Accesorios SET estado = %s WHERE id = %s",
            (datos.estado, acc["id"]),
        )

        if datos.estado == "Inoperativo" and estado_anterior != "Inoperativo":
            cursor.execute(
                """
                INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por)
                VALUES (%s, 'Falla Reportada', 'Equipo reportado como Inoperativo', %s)
                """,
                (acc["id"], usuario["sub"]),
            )
        elif datos.estado in ("En uso", "Almacén") and estado_anterior == "Inoperativo":
            cursor.execute(
                """
                UPDATE Historial_Eventos
                SET fecha_fin = CURRENT_TIMESTAMP,
                    detalles = detalles || ' | Reparado'
                WHERE accesorio_id = %s
                  AND fecha_fin IS NULL
                  AND tipo_evento = 'Falla Reportada'
                """,
                (acc["id"],),
            )

    return {"estado": "Éxito"}


@app.get("/api/kpis/graficos")
def obtener_datos_graficos(
    ubicacion: str = "Todas",
    tipo: str = "Todos",
    codigo: str = "",
    usuario: dict = Depends(obtener_usuario_actual),
):
    ubicacion_efectiva = usuario["area"] if es_area_restringida(usuario) else ubicacion

    where_acc = []
    where_hist = []
    params = []

    if ubicacion_efectiva and ubicacion_efectiva != "Todas":
        where_acc.append("ubicacion = %s")
        where_hist.append("a.ubicacion = %s")
        params.append(ubicacion_efectiva)

    if tipo and tipo != "Todos":
        where_acc.append("tipo = %s")
        where_hist.append("a.tipo = %s")
        params.append(tipo)

    if codigo.strip():
        like_term = f"%{codigo.strip()}%"
        where_acc.append("(codigo ILIKE %s OR nombre ILIKE %s)")
        where_hist.append("(a.codigo ILIKE %s OR a.nombre ILIKE %s)")
        params.extend([like_term, like_term])

    filtro_acc_sql = "WHERE " + " AND ".join(where_acc) if where_acc else ""
    filtro_hist_sql = " AND " + " AND ".join(where_hist) if where_hist else ""

    with obtener_cursor() as cursor:
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total_equipos,
                COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END), 0) AS inoperativos,
                COALESCE(SUM(CASE WHEN estado = 'En uso' THEN 1 ELSE 0 END), 0) AS en_uso,
                COALESCE(SUM(CASE WHEN estado = 'Almacén' THEN 1 ELSE 0 END), 0) AS en_almacen,
                COALESCE(AVG(nivel_criticidad), 0) AS criticidad_global
            FROM Accesorios {filtro_acc_sql}
            """,
            tuple(params),
        )
        base_stats = cursor.fetchone()

        cursor.execute(
            f"""
            SELECT
                COUNT(h.id) AS total_fallas,
                COALESCE(
                    EXTRACT(EPOCH FROM AVG(COALESCE(h.fecha_fin, CURRENT_TIMESTAMP) - h.fecha_inicio)) / 3600.0,
                    0
                ) AS mttr_horas
            FROM Historial_Eventos h
            JOIN Accesorios a ON h.accesorio_id = a.id
            WHERE h.tipo_evento = 'Falla Reportada' {filtro_hist_sql}
            """,
            tuple(params),
        )
        hist_stats = cursor.fetchone()

        columna_agrupacion = "tipo" if ubicacion_efectiva != "Todas" else "ubicacion"
        cursor.execute(
            f"""
            SELECT {columna_agrupacion} AS categoria,
                ROUND(COALESCE(AVG(nivel_criticidad), 0)::numeric, 1) AS promedio_criticidad,
                ROUND(COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 0)::numeric, 1) AS porc_inoperativos
            FROM Accesorios {filtro_acc_sql}
            GROUP BY {columna_agrupacion}
            ORDER BY categoria;
            """,
            tuple(params),
        )
        kpis_desglose = cursor.fetchall()

    total = int(base_stats["total_equipos"])
    inop = int(base_stats["inoperativos"])
    en_uso = int(base_stats["en_uso"])
    almacen = int(base_stats["en_almacen"])
    crit = float(base_stats["criticidad_global"])
    fallas = int(hist_stats["total_fallas"])
    mttr_real = float(hist_stats["mttr_horas"]) if fallas > 0 else 0.0

    pct_inoperativos = (inop / total * 100) if total > 0 else 0.0
    rotacion_pct = (en_uso / total * 100) if total > 0 else 0.0
    fallas_por_dia = (fallas / 30.0) if fallas > 0 else 0.033
    cobertura_dias = almacen / fallas_por_dia if total > 0 else 0.0
    tasa_obsolescencia = (almacen / total * 100) if total > 0 else 0.0
    tasa_fallas_general = (fallas / total * 100) if total > 0 else 0.0

    return {
        "general": {
            "criticidad": round(crit, 1),
            "inoperatividad": round(pct_inoperativos, 1),
            "tasa_fallas": round(tasa_fallas_general, 1),
            "mttr": round(mttr_real, 1),
            "vida_util": 0,
        },
        "evidencia": {
            "inoperativos_pct": round(pct_inoperativos, 1),
            "mttr_horas": round(mttr_real, 1),
            "rotacion_pct": round(rotacion_pct, 1),
            "cobertura_dias": int(round(cobertura_dias)),
            "obsolescencia_pct": round(tasa_obsolescencia, 1),
            "criticidad_idx": round(crit, 1),
        },
        "desglose": kpis_desglose,
        "agrupado_por": columna_agrupacion,
    }


@app.post("/api/reportes/subir", status_code=status.HTTP_201_CREATED)
async def subir_reporte_externo(
    file: UploadFile = File(...),
    ubicacion: str = Form(...),
    tipo_accesorio: str = Form(...),
    usuario_nombre: Optional[str] = Form(default=None),
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)

    nombre_original = os.path.basename(file.filename or "")
    if "." not in nombre_original:
        raise HTTPException(status_code=400, detail="El archivo debe tener extensión .pdf o .docx")

    extension = nombre_original.rsplit(".", 1)[-1].lower()
    if extension not in EXTENSIONES_REPORTE:
        raise HTTPException(status_code=400, detail="Solo se aceptan .pdf, .doc o .docx")

    if es_area_restringida(usuario) and ubicacion.strip() != usuario["area"]:
        raise HTTPException(
            status_code=403,
            detail="Solo puedes subir reportes para tu área asignada.",
        )

    contenido = await file.read(MAX_REPORT_BYTES + 1)
    if len(contenido) > MAX_REPORT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite máximo permitido de 10 MB.",
        )
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")

    nombre_guardado = f"doc_{secrets.token_hex(6)}_{nombre_original}"

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO Reportes_Guardados (
                nombre_original, nombre_guardado, formato,
                subido_por, ubicacion, tipo_accesorio, archivo_bytes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (
                nombre_original,
                nombre_guardado,
                extension,
                usuario["sub"],
                ubicacion.strip(),
                tipo_accesorio.strip(),
                psycopg2.Binary(contenido),
            ),
        )
        nuevo_id = cursor.fetchone()["id"]

    return {"estado": "Éxito", "mensaje": "Guardado", "id": nuevo_id}


@app.get("/api/reportes")
def listar_reportes(
    ubicacion_usuario: str = "Todas",
    nivel: int = 3,
    usuario: dict = Depends(obtener_usuario_actual),
):
    if usuario["nivel"] <= 1:
        return []

    query = """
        SELECT r.id, r.nombre_original, r.formato, r.ubicacion, r.tipo_accesorio,
               TO_CHAR(r.fecha_subida, 'YYYY-MM-DD HH24:MI') AS fecha,
               u.nombre AS subido_por
        FROM Reportes_Guardados r
        LEFT JOIN Usuarios u ON r.subido_por = u.id
    """
    params = []

    if usuario["nivel"] == 2 and usuario["area"] != "Todas":
        query += " WHERE TRIM(r.ubicacion) = %s OR TRIM(r.ubicacion) = 'Todas'"
        params.append(usuario["area"].strip())

    query += " ORDER BY r.id DESC"

    with obtener_cursor() as cursor:
        cursor.execute(query, tuple(params))
        return cursor.fetchall()


@app.get("/api/reportes/descargar/{reporte_id}")
def descargar_reporte(
    reporte_id: int,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)

    with obtener_cursor() as cursor:
        cursor.execute(
            """
            SELECT nombre_guardado, nombre_original, formato, ubicacion, archivo_bytes
            FROM Reportes_Guardados
            WHERE id = %s
            """,
            (reporte_id,),
        )
        reporte = cursor.fetchone()

    if not reporte:
        raise HTTPException(status_code=404, detail="No encontrado")

    if (
        usuario["nivel"] == 2
        and usuario["area"] != "Todas"
        and reporte["ubicacion"].strip() not in (usuario["area"].strip(), "Todas")
    ):
        raise HTTPException(status_code=403, detail="No tienes acceso a este reporte.")

    media_type = EXTENSIONES_REPORTE.get(
        (reporte["formato"] or "").lower(), "application/octet-stream"
    )
    safe_filename = os.path.basename(reporte["nombre_original"]).replace('"', "")

    if reporte.get("archivo_bytes") is not None:
        return Response(
            content=bytes(reporte["archivo_bytes"]),
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_filename}"'
            },
        )

    ruta_archivo = os.path.join(CARPETA_ALMACENAMIENTO, reporte["nombre_guardado"])
    if not os.path.exists(ruta_archivo):
        raise HTTPException(status_code=404, detail="Archivo físico no existe")

    return FileResponse(
        path=ruta_archivo,
        media_type=media_type,
        filename=safe_filename,
    )


@app.delete("/api/reportes/{reporte_id}")
def eliminar_reporte(
    reporte_id: int,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT nombre_guardado, ubicacion FROM Reportes_Guardados WHERE id = %s",
            (reporte_id,),
        )
        reporte = cursor.fetchone()
        if not reporte:
            raise HTTPException(status_code=404, detail="Reporte no encontrado")

        if (
            usuario["nivel"] == 2
            and usuario["area"] != "Todas"
            and reporte["ubicacion"].strip() != usuario["area"].strip()
        ):
            raise HTTPException(
                status_code=403,
                detail="No puedes eliminar reportes de otra área.",
            )

        cursor.execute("DELETE FROM Reportes_Guardados WHERE id = %s", (reporte_id,))

    ruta_archivo = os.path.join(CARPETA_ALMACENAMIENTO, reporte["nombre_guardado"])
    if os.path.exists(ruta_archivo):
        os.remove(ruta_archivo)

    return {"estado": "Éxito", "mensaje": "Reporte eliminado"}
