import base64
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from typing import Any, Optional

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import psycopg2
from psycopg2 import IntegrityError
from psycopg2.extras import Json, RealDictCursor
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
    logger.warning("SECRET_KEY no configurada; usando clave efímera para esta sesión.")

TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", "28800"))
LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_WINDOW_SECONDS = int(os.getenv("LOGIN_WINDOW_SECONDS", "300"))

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
AREAS_USUARIO_VALIDAS = UBICACIONES_VALIDAS | {"Todas"}
ESTADOS_VALIDOS = {"Almacén", "En uso", "Inoperativo"}
ROLES_VALIDOS = {
    "Administrador",
    "Ingeniero Biomédico",
    "Practicante",
    "Operador Clínico",
}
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

_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
_LOGIN_LOCK = threading.Lock()
_R2_CACHE: dict[str, Any] = {"cfg": None, "client": None}

app = FastAPI(
    title="API Trazabilidad de Activos Clínicos - CMCH",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer(auto_error=False)


def _r2_config() -> tuple[str, str, str, str]:
    return (
        os.getenv("R2_ACCOUNT_ID", "").strip(),
        os.getenv("R2_ACCESS_KEY_ID", "").strip(),
        os.getenv("R2_SECRET_ACCESS_KEY", "").strip(),
        os.getenv("R2_BUCKET_NAME", "").strip(),
    )


def r2_habilitado() -> bool:
    return all(bool(v) for v in _r2_config())


def obtener_cliente_r2():
    cfg = _r2_config()
    if not all(cfg):
        return None, ""
    if _R2_CACHE["cfg"] != cfg or _R2_CACHE["client"] is None:
        account_id, access_key, secret_key, _ = cfg
        r2_cfg = Config(
            region_name="auto",
            signature_version="s3v4",
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        )
        _R2_CACHE["client"] = boto3.client(
            service_name="s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=r2_cfg,
        )
        _R2_CACHE["cfg"] = cfg
    return _R2_CACHE["client"], cfg[3]


def subir_objeto_r2(object_key: str, contenido: bytes, content_type: str, sha256_hex: str) -> None:
    client, bucket = obtener_cliente_r2()
    if client is None:
        raise RuntimeError("Cloudflare R2 no está configurado.")
    try:
        client.put_object(
            Bucket=bucket,
            Key=object_key,
            Body=contenido,
            ContentType=content_type,
            Metadata={"sha256": sha256_hex},
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Error subiendo objeto a R2: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="No se pudo almacenar el documento en Cloudflare R2.",
        ) from exc


def descargar_objeto_r2(object_key: str) -> bytes:
    client, bucket = obtener_cliente_r2()
    if client is None:
        raise HTTPException(
            status_code=500,
            detail="El documento está en R2 pero las credenciales R2 no están configuradas.",
        )
    try:
        resp = client.get_object(Bucket=bucket, Key=object_key)
        return resp["Body"].read()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchKey", "404"):
            raise HTTPException(status_code=404, detail="Archivo no encontrado en R2.") from exc
        logger.exception("Error leyendo objeto de R2: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Error al descargar el documento desde Cloudflare R2.",
        ) from exc
    except BotoCoreError as exc:
        logger.exception("Error de red leyendo R2: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Error de conexión con Cloudflare R2.",
        ) from exc


@contextmanager
def obtener_cursor(commit: bool = False):
    db_url = os.getenv("DATABASE_URL", "").strip() or DATABASE_URL
    if not db_url:
        raise HTTPException(
            status_code=500,
            detail="DATABASE_URL no está configurada en el servidor.",
        )

    conn = None
    cursor = None
    try:
        conn = psycopg2.connect(
            db_url,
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


def extraer_ip_cliente(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return ""


def _purgar_intentos(bucket: deque[float], ahora: float) -> None:
    limite = ahora - LOGIN_WINDOW_SECONDS
    while bucket and bucket[0] < limite:
        bucket.popleft()


def verificar_rate_limit(client_ip: str, email: str) -> None:
    clave = f"{client_ip}:{email}"
    ahora = time.time()
    with _LOGIN_LOCK:
        bucket = _LOGIN_ATTEMPTS[clave]
        _purgar_intentos(bucket, ahora)
        if len(bucket) >= LOGIN_MAX_ATTEMPTS:
            retry_after = max(1, int(LOGIN_WINDOW_SECONDS - (ahora - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Demasiados intentos fallidos. Espera {retry_after} segundos e inténtalo de nuevo.",
                headers={"Retry-After": str(retry_after)},
            )


def registrar_fallo_login(client_ip: str, email: str) -> None:
    clave = f"{client_ip}:{email}"
    ahora = time.time()
    with _LOGIN_LOCK:
        bucket = _LOGIN_ATTEMPTS[clave]
        _purgar_intentos(bucket, ahora)
        bucket.append(ahora)


def limpiar_fallos_login(client_ip: str, email: str) -> None:
    clave = f"{client_ip}:{email}"
    with _LOGIN_LOCK:
        _LOGIN_ATTEMPTS.pop(clave, None)


def obtener_usuario_actual(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida.",
        )
    payload = verificar_token(credentials.credentials)

    with obtener_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, nombre, rol, area_asignada, activo, token_version
            FROM Usuarios
            WHERE id = %s
            """,
            (payload.get("sub"),),
        )
        usuario_db = cursor.fetchone()

    if (
        not usuario_db
        or not usuario_db.get("activo", True)
        or int(usuario_db.get("token_version", 1)) != int(payload.get("tv", -1))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión revocada o usuario desactivado. Inicia sesión nuevamente.",
        )

    nivel = calcular_nivel(usuario_db["rol"])
    area = "Todas" if nivel == 3 or not usuario_db["area_asignada"] else usuario_db["area_asignada"]
    return {
        "sub": usuario_db["id"],
        "nombre": usuario_db["nombre"],
        "rol": usuario_db["rol"],
        "area": area,
        "nivel": nivel,
        "tv": usuario_db["token_version"],
    }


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


def exigir_admin(usuario: dict) -> None:
    if usuario.get("nivel", 1) < 3:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta operación requiere permisos de Administrador.",
        )


def registrar_auditoria(
    cursor,
    usuario_id: Optional[int],
    usuario_nombre: str,
    usuario_rol: str,
    accion: str,
    entidad: str,
    registro_id: str,
    valor_anterior: Optional[dict] = None,
    valor_nuevo: Optional[dict] = None,
    ip_origen: str = "",
) -> None:
    cursor.execute(
        """
        INSERT INTO Audit_Log (
            usuario_id, usuario_nombre, usuario_rol, accion,
            entidad, registro_id, valor_anterior, valor_nuevo, ip_origen
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            usuario_id,
            usuario_nombre,
            usuario_rol,
            accion,
            entidad,
            str(registro_id),
            Json(valor_anterior) if valor_anterior is not None else None,
            Json(valor_nuevo) if valor_nuevo is not None else None,
            ip_origen[:64],
        ),
    )


def normalizar_udi(udi: Optional[str]) -> str:
    valor = (udi or "").strip()
    if len(valor) > 120:
        raise HTTPException(status_code=400, detail="El código UDI no puede superar 120 caracteres.")
    return valor


def extraer_di_gs1(udi: str) -> str:
    match = re.search(r"\(01\)([0-9A-Za-z\-]+)", udi)
    if match:
        return match.group(1)
    return udi


def construir_fhir_device(acc: dict) -> dict:
    estado_fhir = "inactive" if acc.get("estado") == "Inoperativo" else "active"
    device: dict[str, Any] = {
        "resourceType": "Device",
        "id": str(acc["id"]),
        "identifier": [
            {
                "system": "urn:cmch:asset-code",
                "value": acc["codigo"],
            }
        ],
        "status": estado_fhir,
        "deviceName": [
            {
                "name": acc["nombre"],
                "type": "user-friendly-name",
            }
        ],
        "type": {
            "text": acc["tipo"],
        },
        "modelNumber": acc.get("marca_modelo") or "N/A",
        "location": {
            "display": acc["ubicacion"],
        },
        "note": [
            {
                "text": f"Estado clínico: {acc['estado']} | Criticidad: {acc.get('nivel_criticidad', 70)} | Cantidad: {acc.get('cantidad', 1)}"
            }
        ],
    }
    codigo_udi = (acc.get("codigo_udi") or "").strip()
    if codigo_udi:
        device["udiCarrier"] = [
            {
                "deviceIdentifier": extraer_di_gs1(codigo_udi),
                "carrierHRF": codigo_udi,
                "entryType": "barcode",
            }
        ]
    return device


def serializar_accesorio_audit(acc: dict) -> dict:
    return {
        "codigo": acc.get("codigo"),
        "codigo_udi": acc.get("codigo_udi", ""),
        "nombre": acc.get("nombre"),
        "tipo": acc.get("tipo"),
        "marca_modelo": acc.get("marca_modelo"),
        "cantidad": acc.get("cantidad"),
        "ubicacion": acc.get("ubicacion"),
        "estado": acc.get("estado"),
        "activo": acc.get("activo", True),
    }


class LoginRequest(BaseModel):
    email: str
    password: str


class AccesorioRequest(BaseModel):
    codigo: str = Field(..., min_length=1, max_length=60)
    codigo_udi: str = Field(default="", max_length=120)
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
    nuevo_udi: str = Field(default="", max_length=120)
    nuevo_nombre: str = Field(..., min_length=1, max_length=150)
    nuevo_tipo: str
    nuevo_marca_modelo: str = Field(default="N/A", max_length=120)


class CrearUsuarioRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    rol: str
    area_asignada: str = Field(default="Todas")


class ActualizarUsuarioRequest(BaseModel):
    rol: Optional[str] = None
    area_asignada: Optional[str] = None
    activo: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


@app.get("/")
def raiz():
    return {"mensaje": "Servidor de Gestión de Activos funcionando", "estado": "ok"}


@app.get("/api/health")
def health_check():
    with obtener_cursor() as cursor:
        cursor.execute("SELECT 1 AS ok")
        cursor.fetchone()
    return {
        "status": "ok",
        "database": "connected",
        "storage_mode": "cloudflare_r2" if r2_habilitado() else "postgres_bytea",
    }


@app.post("/api/login")
def login(datos: LoginRequest, request: Request):
    email = datos.email.strip().lower()
    ip_cliente = extraer_ip_cliente(request)
    verificar_rate_limit(ip_cliente, email)

    auth_error: Optional[HTTPException] = None
    respuesta_login: Optional[dict] = None

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            """
            SELECT id, nombre, rol, area_asignada, password_hash, activo, token_version
            FROM Usuarios
            WHERE LOWER(email) = %s
            """,
            (email,),
        )
        usuario = cursor.fetchone()

        if not usuario or not verify_password(datos.password, usuario["password_hash"]):
            registrar_fallo_login(ip_cliente, email)
            registrar_auditoria(
                cursor,
                usuario["id"] if usuario else None,
                usuario["nombre"] if usuario else email,
                usuario["rol"] if usuario else "Desconocido",
                "LOGIN_FAILED",
                "Auth",
                email,
                None,
                {"motivo": "credenciales_invalidas"},
                ip_cliente,
            )
            auth_error = HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Credenciales incorrectas",
            )
        elif not usuario.get("activo", True):
            registrar_auditoria(
                cursor,
                usuario["id"],
                usuario["nombre"],
                usuario["rol"],
                "LOGIN_BLOCKED",
                "Auth",
                email,
                None,
                {"motivo": "usuario_inactivo"},
                ip_cliente,
            )
            auth_error = HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cuenta desactivada. Contacta al Administrador.",
            )
        else:
            limpiar_fallos_login(ip_cliente, email)
            nivel = calcular_nivel(usuario["rol"])
            area = "Todas" if nivel == 3 or not usuario["area_asignada"] else usuario["area_asignada"]
            token = crear_token(
                {
                    "sub": usuario["id"],
                    "nombre": usuario["nombre"],
                    "rol": usuario["rol"],
                    "area": area,
                    "nivel": nivel,
                    "tv": usuario.get("token_version", 1),
                }
            )
            registrar_auditoria(
                cursor,
                usuario["id"],
                usuario["nombre"],
                usuario["rol"],
                "LOGIN_SUCCESS",
                "Auth",
                email,
                None,
                {"nivel": nivel, "area": area},
                ip_cliente,
            )
            respuesta_login = {
                "nombre": usuario["nombre"],
                "rol": usuario["rol"],
                "area": area,
                "nivel": nivel,
                "token": token,
            }

    if auth_error is not None:
        raise auth_error

    return respuesta_login


@app.get("/api/accesorios")
def listar_accesorios(
    area: str = "Todas",
    usuario: dict = Depends(obtener_usuario_actual),
):
    area_efectiva = usuario["area"] if es_area_restringida(usuario) else area
    with obtener_cursor() as cursor:
        if area_efectiva and area_efectiva != "Todas":
            cursor.execute(
                """
                SELECT * FROM Accesorios
                WHERE activo = TRUE AND ubicacion = %s
                ORDER BY id DESC
                """,
                (area_efectiva,),
            )
        else:
            cursor.execute(
                "SELECT * FROM Accesorios WHERE activo = TRUE ORDER BY id DESC"
            )
        return cursor.fetchall()


@app.post("/api/accesorios", status_code=status.HTTP_201_CREATED)
def guardar_accesorio(
    datos: AccesorioRequest,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    codigo = datos.codigo.strip()
    codigo_udi = normalizar_udi(datos.codigo_udi)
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
    ip_cliente = extraer_ip_cliente(request)

    try:
        with obtener_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO Accesorios (
                    codigo, codigo_udi, nombre, tipo, marca_modelo, cantidad,
                    ubicacion, estado, nivel_criticidad, activo, usuario_registro_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'Almacén', %s, TRUE, %s)
                RETURNING *;
                """,
                (
                    codigo,
                    codigo_udi,
                    nombre,
                    datos.tipo,
                    marca_modelo,
                    datos.cantidad,
                    datos.ubicacion,
                    nivel_crit,
                    usuario["sub"],
                ),
            )
            nuevo = cursor.fetchone()
            registrar_auditoria(
                cursor,
                usuario["sub"],
                usuario["nombre"],
                usuario["rol"],
                "CREATE",
                "Accesorios",
                codigo,
                None,
                serializar_accesorio_audit(nuevo),
                ip_cliente,
            )
        return {"estado": "Éxito", "id_registrado": nuevo["id"]}
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un accesorio con el código '{codigo}'.",
        ) from exc


@app.delete("/api/accesorios/{codigo}")
def eliminar_accesorio(
    codigo: str,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)
    ip_cliente = extraer_ip_cliente(request)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT * FROM Accesorios WHERE codigo = %s AND activo = TRUE",
            (codigo,),
        )
        acc = cursor.fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

        validar_acceso_area(usuario, acc["ubicacion"])
        cursor.execute("UPDATE Accesorios SET activo = FALSE WHERE id = %s", (acc["id"],))
        valor_nuevo = {**serializar_accesorio_audit(acc), "activo": False}
        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "SOFT_DELETE",
            "Accesorios",
            codigo,
            serializar_accesorio_audit(acc),
            valor_nuevo,
            ip_cliente,
        )
    return {"estado": "Éxito", "mensaje": f"Accesorio {codigo} dado de baja (soft-delete)"}


@app.put("/api/accesorios/{codigo}/ubicacion")
def actualizar_ubicacion(
    codigo: str,
    datos: UbicacionRequest,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    if datos.ubicacion not in UBICACIONES_VALIDAS:
        raise HTTPException(status_code=400, detail="Ubicación inválida.")
    ip_cliente = extraer_ip_cliente(request)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT * FROM Accesorios WHERE codigo = %s AND activo = TRUE",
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
        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "MOVE",
            "Accesorios",
            codigo,
            {"ubicacion": acc["ubicacion"]},
            {"ubicacion": datos.ubicacion},
            ip_cliente,
        )
    return {"estado": "Éxito"}


@app.put("/api/accesorios/{codigo}")
def editar_accesorio_general(
    codigo: str,
    datos: EditarAccesorioRequest,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    nuevo_codigo = datos.nuevo_codigo.strip()
    nuevo_udi = normalizar_udi(datos.nuevo_udi)
    nuevo_nombre = datos.nuevo_nombre.strip()
    nuevo_marca = datos.nuevo_marca_modelo.strip() or "N/A"
    if not nuevo_codigo or not nuevo_nombre:
        raise HTTPException(status_code=400, detail="Código y nombre son obligatorios.")
    if datos.nuevo_tipo not in TIPOS_VALIDOS:
        raise HTTPException(status_code=400, detail="Tipo de accesorio inválido.")
    ip_cliente = extraer_ip_cliente(request)

    try:
        with obtener_cursor(commit=True) as cursor:
            cursor.execute(
                "SELECT * FROM Accesorios WHERE codigo = %s AND activo = TRUE",
                (codigo,),
            )
            acc = cursor.fetchone()
            if not acc:
                raise HTTPException(status_code=404, detail="Accesorio no encontrado.")

            validar_acceso_area(usuario, acc["ubicacion"])
            cursor.execute(
                """
                UPDATE Accesorios
                SET codigo = %s, codigo_udi = %s, nombre = %s, tipo = %s, marca_modelo = %s
                WHERE id = %s
                """,
                (nuevo_codigo, nuevo_udi, nuevo_nombre, datos.nuevo_tipo, nuevo_marca, acc["id"]),
            )
            registrar_auditoria(
                cursor,
                usuario["sub"],
                usuario["nombre"],
                usuario["rol"],
                "UPDATE",
                "Accesorios",
                nuevo_codigo,
                serializar_accesorio_audit(acc),
                {
                    **serializar_accesorio_audit(acc),
                    "codigo": nuevo_codigo,
                    "codigo_udi": nuevo_udi,
                    "nombre": nuevo_nombre,
                    "tipo": datos.nuevo_tipo,
                    "marca_modelo": nuevo_marca,
                },
                ip_cliente,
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
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    if datos.estado not in ESTADOS_VALIDOS:
        raise HTTPException(status_code=400, detail="Estado inválido.")
    ip_cliente = extraer_ip_cliente(request)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, estado, ubicacion FROM Accesorios WHERE codigo = %s AND activo = TRUE",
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

        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "STATUS_CHANGE",
            "Accesorios",
            codigo,
            {"estado": estado_anterior},
            {"estado": datos.estado},
            ip_cliente,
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

    where_acc = ["activo = TRUE"]
    where_hist = ["a.activo = TRUE"]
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
        where_acc.append("(codigo ILIKE %s OR nombre ILIKE %s OR codigo_udi ILIKE %s)")
        where_hist.append("(a.codigo ILIKE %s OR a.nombre ILIKE %s OR a.codigo_udi ILIKE %s)")
        params.extend([like_term, like_term, like_term])

    filtro_acc_sql = "WHERE " + " AND ".join(where_acc)
    filtro_hist_sql = " AND " + " AND ".join(where_hist)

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


@app.get("/api/fhir/Device")
def fhir_listar_devices(
    ubicacion: str = "Todas",
    usuario: dict = Depends(obtener_usuario_actual),
):
    ubicacion_efectiva = usuario["area"] if es_area_restringida(usuario) else ubicacion
    with obtener_cursor() as cursor:
        if ubicacion_efectiva and ubicacion_efectiva != "Todas":
            cursor.execute(
                "SELECT * FROM Accesorios WHERE activo = TRUE AND ubicacion = %s ORDER BY id DESC",
                (ubicacion_efectiva,),
            )
        else:
            cursor.execute("SELECT * FROM Accesorios WHERE activo = TRUE ORDER BY id DESC")
        accesorios = cursor.fetchall()

    entries = [
        {
            "fullUrl": f"urn:cmch:Device:{acc['id']}",
            "resource": construir_fhir_device(acc),
        }
        for acc in accesorios
    ]
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(entries),
        "entry": entries,
    }


@app.get("/api/fhir/Device/{codigo}")
def fhir_obtener_device(
    codigo: str,
    usuario: dict = Depends(obtener_usuario_actual),
):
    with obtener_cursor() as cursor:
        cursor.execute(
            "SELECT * FROM Accesorios WHERE codigo = %s AND activo = TRUE",
            (codigo,),
        )
        acc = cursor.fetchone()
    if not acc:
        raise HTTPException(status_code=404, detail="Device no encontrado.")
    validar_acceso_area(usuario, acc["ubicacion"])
    return construir_fhir_device(acc)


@app.post("/api/reportes/subir", status_code=status.HTTP_201_CREATED)
async def subir_reporte_externo(
    request: Request,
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

    ubicacion_limpia = ubicacion.strip()
    if es_area_restringida(usuario) and ubicacion_limpia != usuario["area"]:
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

    sha256_hex = hashlib.sha256(contenido).hexdigest()
    tamano_bytes = len(contenido)
    nombre_guardado = f"doc_{secrets.token_hex(6)}_{nombre_original}"
    media_type = EXTENSIONES_REPORTE[extension]

    r2_key = None
    bytea_payload = None
    if r2_habilitado():
        area_slug = re.sub(r"[^a-z0-9]+", "-", ubicacion_limpia.lower()).strip("-") or "general"
        r2_key = f"reportes/{area_slug}/{nombre_guardado}"
        subir_objeto_r2(r2_key, contenido, media_type, sha256_hex)
    else:
        bytea_payload = psycopg2.Binary(contenido)

    ip_cliente = extraer_ip_cliente(request)
    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO Reportes_Guardados (
                nombre_original, nombre_guardado, formato,
                subido_por, ubicacion, tipo_accesorio,
                archivo_bytes, r2_object_key, sha256_hash, tamano_bytes, activo
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id;
            """,
            (
                nombre_original,
                nombre_guardado,
                extension,
                usuario["sub"],
                ubicacion_limpia,
                tipo_accesorio.strip(),
                bytea_payload,
                r2_key,
                sha256_hex,
                tamano_bytes,
            ),
        )
        nuevo_id = cursor.fetchone()["id"]
        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "UPLOAD_REPORT",
            "Reportes_Guardados",
            str(nuevo_id),
            None,
            {
                "nombre_original": nombre_original,
                "ubicacion": ubicacion_limpia,
                "tipo_accesorio": tipo_accesorio.strip(),
                "sha256": sha256_hex,
                "storage": "cloudflare_r2" if r2_key else "postgres_bytea",
            },
            ip_cliente,
        )

    return {
        "estado": "Éxito",
        "mensaje": "Guardado",
        "id": nuevo_id,
        "storage": "cloudflare_r2" if r2_key else "postgres_bytea",
        "sha256": sha256_hex,
    }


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
               r.sha256_hash, r.tamano_bytes,
               CASE WHEN r.r2_object_key IS NOT NULL THEN 'cloudflare_r2' ELSE 'postgres_bytea' END AS storage_backend,
               TO_CHAR(r.fecha_subida, 'YYYY-MM-DD HH24:MI') AS fecha,
               u.nombre AS subido_por
        FROM Reportes_Guardados r
        LEFT JOIN Usuarios u ON r.subido_por = u.id
        WHERE r.activo = TRUE
    """
    params = []

    if usuario["nivel"] == 2 and usuario["area"] != "Todas":
        query += " AND (TRIM(r.ubicacion) = %s OR TRIM(r.ubicacion) = 'Todas')"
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
            SELECT nombre_guardado, nombre_original, formato, ubicacion,
                   archivo_bytes, r2_object_key, sha256_hash
            FROM Reportes_Guardados
            WHERE id = %s AND activo = TRUE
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
    headers = {"Content-Disposition": f'attachment; filename="{safe_filename}"'}
    if reporte.get("sha256_hash"):
        headers["X-Content-SHA256"] = reporte["sha256_hash"]

    if reporte.get("r2_object_key"):
        contenido = descargar_objeto_r2(reporte["r2_object_key"])
        return Response(content=contenido, media_type=media_type, headers=headers)

    if reporte.get("archivo_bytes") is not None:
        return Response(
            content=bytes(reporte["archivo_bytes"]),
            media_type=media_type,
            headers=headers,
        )

    ruta_archivo = os.path.join(CARPETA_ALMACENAMIENTO, reporte["nombre_guardado"])
    if not os.path.exists(ruta_archivo):
        raise HTTPException(status_code=404, detail="Archivo físico no existe")

    return FileResponse(
        path=ruta_archivo,
        media_type=media_type,
        filename=safe_filename,
        headers=headers,
    )


@app.delete("/api/reportes/{reporte_id}")
def eliminar_reporte(
    reporte_id: int,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_nivel_reportes(usuario)
    ip_cliente = extraer_ip_cliente(request)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            """
            SELECT nombre_original, nombre_guardado, ubicacion, r2_object_key
            FROM Reportes_Guardados
            WHERE id = %s AND activo = TRUE
            """,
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

        cursor.execute(
            "UPDATE Reportes_Guardados SET activo = FALSE WHERE id = %s",
            (reporte_id,),
        )
        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "SOFT_DELETE",
            "Reportes_Guardados",
            str(reporte_id),
            {"nombre_original": reporte["nombre_original"], "activo": True},
            {"nombre_original": reporte["nombre_original"], "activo": False},
            ip_cliente,
        )

    return {"estado": "Éxito", "mensaje": "Reporte archivado (soft-delete)"}


@app.get("/api/auditoria")
def listar_auditoria(
    entidad: str = "Todas",
    accion: str = "Todas",
    limit: int = 50,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_admin(usuario)
    limit_seguro = max(1, min(limit, 200))

    where_clauses = []
    params: list[Any] = []
    if entidad and entidad != "Todas":
        where_clauses.append("entidad = %s")
        params.append(entidad)
    if accion and accion != "Todas":
        where_clauses.append("accion = %s")
        params.append(accion)

    where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
    params.append(limit_seguro)

    with obtener_cursor() as cursor:
        cursor.execute(
            f"""
            SELECT id, usuario_nombre, usuario_rol, accion, entidad, registro_id,
                   valor_anterior, valor_nuevo, ip_origen,
                   TO_CHAR(fecha_utc, 'YYYY-MM-DD HH24:MI:SS') AS fecha_utc
            FROM Audit_Log
            {where_sql}
            ORDER BY id DESC
            LIMIT %s
            """,
            tuple(params),
        )
        return cursor.fetchall()


@app.get("/api/usuarios")
def listar_usuarios(usuario: dict = Depends(obtener_usuario_actual)):
    exigir_admin(usuario)
    with obtener_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, nombre, email, rol, area_asignada, activo,
                   TO_CHAR(fecha_creacion, 'YYYY-MM-DD HH24:MI') AS fecha_creacion
            FROM Usuarios
            ORDER BY id ASC
            """
        )
        return cursor.fetchall()


@app.post("/api/usuarios", status_code=status.HTTP_201_CREATED)
def crear_usuario(
    datos: CrearUsuarioRequest,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_admin(usuario)
    nombre = datos.nombre.strip()
    email = datos.email.strip().lower()
    if datos.rol not in ROLES_VALIDOS:
        raise HTTPException(status_code=400, detail="Rol inválido.")
    if datos.area_asignada not in AREAS_USUARIO_VALIDAS:
        raise HTTPException(status_code=400, detail="Área asignada inválida.")

    area_final = "Todas" if datos.rol == "Administrador" else datos.area_asignada
    pw_hash = hash_password(datos.password)
    ip_cliente = extraer_ip_cliente(request)

    try:
        with obtener_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO Usuarios (nombre, email, password_hash, rol, area_asignada, activo, token_version)
                VALUES (%s, %s, %s, %s, %s, TRUE, 1)
                RETURNING id, nombre, email, rol, area_asignada, activo;
                """,
                (nombre, email, pw_hash, datos.rol, area_final),
            )
            nuevo = cursor.fetchone()
            registrar_auditoria(
                cursor,
                usuario["sub"],
                usuario["nombre"],
                usuario["rol"],
                "USER_CREATE",
                "Usuarios",
                str(nuevo["id"]),
                None,
                {"nombre": nombre, "email": email, "rol": datos.rol, "area_asignada": area_final},
                ip_cliente,
            )
        return nuevo
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un usuario registrado con ese correo.",
        ) from exc


@app.patch("/api/usuarios/{usuario_id}")
def actualizar_usuario(
    usuario_id: int,
    datos: ActualizarUsuarioRequest,
    request: Request,
    usuario: dict = Depends(obtener_usuario_actual),
):
    exigir_admin(usuario)
    if datos.rol is not None and datos.rol not in ROLES_VALIDOS:
        raise HTTPException(status_code=400, detail="Rol inválido.")
    if datos.area_asignada is not None and datos.area_asignada not in AREAS_USUARIO_VALIDAS:
        raise HTTPException(status_code=400, detail="Área asignada inválida.")
    if usuario_id == usuario["sub"] and datos.activo is False:
        raise HTTPException(
            status_code=400,
            detail="No puedes desactivar tu propia cuenta activa.",
        )

    ip_cliente = extraer_ip_cliente(request)

    with obtener_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, nombre, email, rol, area_asignada, activo FROM Usuarios WHERE id = %s",
            (usuario_id,),
        )
        objetivo = cursor.fetchone()
        if not objetivo:
            raise HTTPException(status_code=404, detail="Usuario no encontrado.")

        nuevo_rol = datos.rol if datos.rol is not None else objetivo["rol"]
        nueva_area = (
            "Todas"
            if nuevo_rol == "Administrador"
            else (datos.area_asignada if datos.area_asignada is not None else objetivo["area_asignada"])
        )
        nuevo_activo = datos.activo if datos.activo is not None else objetivo["activo"]

        if datos.password is not None:
            pw_hash = hash_password(datos.password)
            cursor.execute(
                """
                UPDATE Usuarios
                SET rol = %s, area_asignada = %s, activo = %s,
                    password_hash = %s, token_version = token_version + 1
                WHERE id = %s
                """,
                (nuevo_rol, nueva_area, nuevo_activo, pw_hash, usuario_id),
            )
        else:
            cursor.execute(
                """
                UPDATE Usuarios
                SET rol = %s, area_asignada = %s, activo = %s,
                    token_version = token_version + 1
                WHERE id = %s
                """,
                (nuevo_rol, nueva_area, nuevo_activo, usuario_id),
            )

        registrar_auditoria(
            cursor,
            usuario["sub"],
            usuario["nombre"],
            usuario["rol"],
            "USER_UPDATE",
            "Usuarios",
            str(usuario_id),
            {
                "rol": objetivo["rol"],
                "area_asignada": objetivo["area_asignada"],
                "activo": objetivo["activo"],
            },
            {
                "rol": nuevo_rol,
                "area_asignada": nueva_area,
                "activo": nuevo_activo,
                "password_cambiado": datos.password is not None,
            },
            ip_cliente,
        )

    return {"estado": "Éxito", "mensaje": "Usuario actualizado y sesiones previas revocadas"}
